"""Rotate the server key and copy it to Windows clipboard without displaying it."""
import base64
import getpass
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'work' / 'deploy-tools'))
import paramiko

remote = r'''
import json, os, secrets, subprocess, time, urllib.request, urllib.error
from pathlib import Path
p = Path('/etc/shelf-agent.env')
original = p.read_text()
env = dict(line.split('=', 1) for line in original.splitlines() if '=' in line)
old = env.get('SHELF_RESTOCK_API_KEY', '')
mode = MODE
key = old if mode == 'copy' else secrets.token_hex(32)
assert key
def write_config(text):
    temporary = p.with_name('shelf-agent.env.rotate-tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    os.chmod(temporary, 0o600)
    os.replace(temporary, p)
def check(value):
    data = json.dumps(dict(request_id='key-rotation-check',shelf_id=1,product='coca-cola',counted_on_shelf=2,available_in_backroom=1,confirmed=False)).encode()
    req = urllib.request.Request('http://127.0.0.1:18090/restock/tasks', data=data,
        headers={'Content-Type':'application/json','X-Restock-Key':value})
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
if mode != 'copy':
    lines = [line for line in original.splitlines() if not line.startswith('SHELF_RESTOCK_API_KEY=')]
    write_config('\n'.join(lines)+'\nSHELF_RESTOCK_API_KEY='+key+'\n')
    try:
        subprocess.run(['systemctl','restart','shelf-agent'],check=True)
        verified = False
        for _ in range(30):
            try:
                if check(key) == 400:
                    verified = True
                    break
            except OSError:
                pass
            time.sleep(1)
        assert verified
        assert not old or check(old) == 401
    except Exception:
        write_config(original)
        subprocess.run(['systemctl','restart','shelf-agent'],check=True)
        raise RuntimeError('rotation failed; original key restored') from None
else:
    assert check(key) == 400
print('SHELF_KEY_RESULT:'+json.dumps({'key':key,'verified':True,'rotated':mode!='copy'}),flush=True)
'''
remote = remote.replace('mode = MODE', "mode = 'copy'" if '--copy-current' in sys.argv else "mode = 'rotate'")
client = paramiko.SSHClient()
client.load_system_host_keys(str(Path.home()/'.ssh'/'known_hosts'))
client.set_missing_host_key_policy(paramiko.RejectPolicy())
password = getpass.getpass('SSH password (not saved): ')
try:
    for attempt in range(4):
        try:
            client.connect('124.223.197.235',username='root',password=password,
                look_for_keys=False,allow_agent=False,timeout=25,auth_timeout=40)
            break
        except (OSError,EOFError,paramiko.SSHException):
            client.close()
            if attempt == 3:
                raise
            time.sleep(3)
    del password
    client.get_transport().set_keepalive(10)
    print('SSH_CONNECTED',flush=True)
    encoded = base64.b64encode(remote.encode()).decode()
    command = '/usr/bin/python3 -c '+shlex.quote('import base64;exec(base64.b64decode('+repr(encoded)+'))')
    _, stdout, _ = client.exec_command(command,get_pty=True,timeout=100)
    output = stdout.read().decode('utf8','replace')
    if stdout.channel.recv_exit_status() != 0:
        raise RuntimeError('remote operation did not complete')
    marker = 'SHELF_KEY_RESULT:'
    line = next(line for line in output.splitlines() if line.startswith(marker))
    result = json.loads(line[len(marker):])
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
        '$secret=[Console]::In.ReadToEnd(); Set-Clipboard -Value $secret'],
        input=result.pop('key'),text=True,check=True,capture_output=True)
    print(json.dumps({**result,'clipboard':'copied','task_created':False}),flush=True)
except Exception as e:
    print('OPERATION_FAILED',type(e).__name__,flush=True)
    sys.exit(1)
finally:
    client.close()
