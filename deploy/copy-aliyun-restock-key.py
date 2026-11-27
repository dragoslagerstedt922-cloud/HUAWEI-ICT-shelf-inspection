"""Verify and copy the existing Aliyun API key; never display or rotate it."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REMOTE = r'''
import json, urllib.request, urllib.error
from pathlib import Path
env=dict(line.split('=',1) for line in Path('/etc/shelf-agent.env').read_text().splitlines() if '=' in line)
key=env['SHELF_RESTOCK_API_KEY']
payload=dict(request_id='key-check-20261126',shelf_id=1,product='coca-cola',counted_on_shelf=2,available_in_backroom=1,confirmed=False)
request=urllib.request.Request('https://123.57.65.127/restock/tasks',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','X-Restock-Key':key})
try:
    with urllib.request.urlopen(request,timeout=15) as response: status=response.status
except urllib.error.HTTPError as exc: status=exc.code
assert status==400
print(json.dumps({'key':key,'verified_status':status}))
'''

def main():
    command=['ssh','-i',str(ROOT/'work/deploy-aliyun/ict_aliyun_runtime'),
        '-o','BatchMode=yes','-o','ConnectTimeout=10','-o','ServerAliveInterval=8',
        '-o','ServerAliveCountMax=2','-o',f'UserKnownHostsFile={ROOT / "work/deploy-aliyun/known_hosts"}',
        '-o','StrictHostKeyChecking=yes','admin@123.57.65.127','sudo -n python3 -']
    for attempt in range(3):
        try:
            response=subprocess.run(command,input=REMOTE,text=True,encoding='utf-8',capture_output=True,timeout=35)
            if response.returncode:
                raise RuntimeError('SSH operation failed')
            result=json.loads(response.stdout)
            break
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
            print(f'Connection retry {attempt+1}/3',flush=True)
    else:
        raise RuntimeError('Unable to access the server key')
    key=result.pop('key')
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
        'Set-Clipboard -Value ([Console]::In.ReadToEnd())'],input=key,text=True,
        capture_output=True,check=True,timeout=15)
    print(json.dumps({**result,'clipboard':'copied','rotated':False,'task_created':False}),flush=True)

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('COPY_FAILED',type(exc).__name__,flush=True)
        sys.exit(1)
