"""Run on the server as root; never prints authentication credentials."""
import json
import subprocess
import time
import sys
from pathlib import Path
import urllib.request
import urllib.error

base = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:18090'
env = dict(line.split('=', 1) for line in Path('/etc/shelf-agent.env').read_text().splitlines() if '=' in line)
payload = dict(request_id='server-deployment-smoke-20261120', shelf_id=1,
               product='coca-cola', counted_on_shelf=2, available_in_backroom=1, confirmed=True)

def call(path, body=None, key=True):
    headers = {'Content-Type': 'application/json'}
    if key:
        headers['X-Restock-Key'] = env['SHELF_RESTOCK_API_KEY']
    req = urllib.request.Request(base+path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf8', 'replace')
        try:
            body = json.loads(raw)
        except ValueError:
            body = {'detail': 'non-JSON proxy response'}
        return exc.code, body

result = {'base': base}
result['health'] = call('/health', key=False)[0]
result['shelf'] = call('/shelves/1', key=False)[0]
result['missing_shelf'] = call('/shelves/99', key=False)[0]
result['unauthorized'] = call('/restock/tasks', payload, key=False)[0]
result['unconfirmed'] = call('/restock/tasks', {**payload, 'confirmed':False})[0]
first, task = call('/restock/tasks', payload)
second, retry = call('/restock/tasks', payload)
assert first in (200,201) and second == 200 and task['task_id'] == retry['task_id']
assert task['restock_quantity'] == 1
result.update(first_submit=first, retry=second, same_task=True, restock_quantity=1)
subprocess.run(['systemctl','restart','shelf-agent'], check=True)
for _ in range(25):
    try:
        if call('/health', key=False)[0] == 200:
            break
    except OSError:
        pass
    time.sleep(1)
code, persisted = call('/restock/tasks', payload)
assert code == 200 and persisted['task_id'] == task['task_id']
result['persistent_after_restart'] = True
assert result['unauthorized'] == 401 and result['unconfirmed'] == 400
Path('/opt/shelf-agent/state/verification.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result))
