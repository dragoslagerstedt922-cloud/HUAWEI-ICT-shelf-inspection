"""Run with sudo on the project server after uploading source files to ~/.

Backs up code and SQLite, deploys, runs isolated tests, then verifies live reads.
Never completes a production task. Credentials are read in memory only.
"""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request

APP = Path('/opt/shelf-agent/app')
INCOMING = Path('/home/admin')
BACKUP = Path('/opt/shelf-agent/backups') / time.strftime('task-lifecycle-%Y%m%d-%H%M%S')
BACKUP.mkdir(parents=True, mode=0o700)
for filename in ('main.py', 'restock.py'):
    shutil.copy2(APP / 'backend' / filename, BACKUP / filename)
env = dict(line.split('=', 1) for line in Path('/etc/shelf-agent.env').read_text().splitlines() if '=' in line)
db_path = Path(env['SHELF_RESTOCK_DB'])
with sqlite3.connect(db_path) as old, sqlite3.connect(BACKUP / 'restock.sqlite3') as backup:
    old.backup(backup)
    before_count = old.execute('SELECT COUNT(*) FROM restock_tasks').fetchone()[0]
    sample = old.execute('SELECT task FROM restock_tasks LIMIT 1').fetchone()
    old_sample = json.loads(sample[0]) if sample else None
os.chmod(BACKUP / 'restock.sqlite3', 0o600)


def call(path, method='GET', auth=True):
    headers = {'X-Restock-Key': env['SHELF_RESTOCK_API_KEY']} if auth else {}
    request = urllib.request.Request('https://123.57.65.127' + path, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try:
            body = json.load(error)
        except (ValueError, UnicodeDecodeError):
            body = {}
        return error.code, body


try:
    for filename in ('main.py', 'restock.py'):
        subprocess.run(['/opt/shelf-agent/venv/bin/python', '-m', 'py_compile', str(INCOMING / filename)], check=True)
        shutil.copyfile(INCOMING / filename, APP / 'backend' / filename)
        os.chmod(APP / 'backend' / filename, 0o644)
    (APP / 'work').mkdir(exist_ok=True)
    shutil.copyfile(INCOMING / 'verify_task_lifecycle.py', APP / 'work/verify_task_lifecycle.py')
    tests = subprocess.run(['/opt/shelf-agent/venv/bin/python', str(APP / 'work/verify_task_lifecycle.py')],
                           capture_output=True, text=True, check=True, timeout=60)
    verified = json.loads(tests.stdout)
    subprocess.run(['systemctl', 'restart', 'shelf-agent'], check=True)
    for _ in range(30):
        try:
            if call('/health', auth=False)[0] == 200:
                break
        except OSError:
            pass
        time.sleep(0.5)
    else:
        raise RuntimeError('Live service did not become healthy')
    assert call('/restock/tasks', auth=False)[0] == 401
    code, listing = call('/restock/tasks?limit=1')
    assert code == 200 and listing['total'] == before_count
    preserved = True
    if old_sample:
        task_id = old_sample['task_id']
        code, read = call('/restock/tasks/' + task_id)
        preserved = code == 200 and read == old_sample
        assert preserved
        assert call('/restock/tasks/' + task_id + '/complete/query?confirmed=False&completed_quantity=1', 'POST')[0] == 400
        assert call('/restock/tasks/' + task_id)[1] == old_sample
    assert call('/openapi.json', auth=False)[1]['info']['version'] == '0.4.0'
    report = {'isolated_checks_passed': verified['passed'], 'public_https': True,
              'task_count_preserved': before_count, 'existing_task_preserved': preserved,
              'production_tasks_completed_by_test': 0, 'version': '0.4.0', 'backup': str(BACKUP)}
    Path('/opt/shelf-agent/state/task-lifecycle-verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report))
except Exception:
    for filename in ('main.py', 'restock.py'):
        shutil.copyfile(BACKUP / filename, APP / 'backend' / filename)
    subprocess.run(['systemctl', 'restart', 'shelf-agent'], check=False)
    raise
