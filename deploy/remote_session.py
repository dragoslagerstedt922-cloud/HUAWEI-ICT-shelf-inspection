"""Interactive deployment transport; credentials stay in memory only."""
import getpass
import json
import sys
import time
import base64
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'work' / 'deploy-tools'))
import paramiko

client = paramiko.SSHClient()
client.load_system_host_keys(str(Path.home() / '.ssh' / 'known_hosts'))
client.set_missing_host_key_policy(paramiko.RejectPolicy())
password = getpass.getpass('SSH password (not saved): ')
def connect():
    for attempt in range(4):
        try:
            client.connect('124.223.197.235', username='root', password=password,
                           look_for_keys=False, allow_agent=False, timeout=30, auth_timeout=45)
            break
        except (OSError, EOFError, paramiko.SSHException):
            client.close()
            if attempt == 3:
                raise
            time.sleep(3)
    client.get_transport().set_keepalive(10)
connect()
print('CONNECTED', flush=True)
def shell_command(command, timeout=90):
    channel = client.invoke_shell(width=220, height=40)
    channel.settimeout(timeout)
    channel.sendall("stty -echo; PS1=''; PS2=''; bind 'set enable-bracketed-paste off'; printf '\\n__SHELF_READY__\\n'\n")
    ready = b''
    while b'\r\n__SHELF_READY__\r\n' not in ready:
        ready += channel.recv(65536)
    marker = '__SHELF_COMMAND_FINISHED__'
    output = b''
    payload = (command + '\nprintf "\\n' + marker + '\\n"\n').encode()
    sender = threading.Thread(target=channel.sendall, args=(payload,), daemon=True)
    sender.start()
    while marker.encode() not in output:
        block = channel.recv(65536)
        if not block:
            raise EOFError('shell closed')
        output += block
    channel.close()
    return output.decode('utf8', 'replace').split(marker)[0]
for line in sys.stdin:
    try:
        item = json.loads(line)
        if not client.get_transport() or not client.get_transport().is_active():
            connect()
        if 'exec_put' in item:
            import hashlib
            import shlex
            content = Path(item['exec_put']).read_bytes()
            snippet = "import sys,pathlib,hashlib; print('READY',flush=True); data=sys.stdin.buffer.read("+str(len(content))+"); pathlib.Path("+repr(item['to'])+").write_bytes(data); print('UPLOADED',len(data),hashlib.sha256(data).hexdigest(),flush=True)"
            stdin, stdout, stderr = client.exec_command('stty raw -echo; /usr/bin/python3 -c '+shlex.quote(snippet), get_pty=True, timeout=180)
            first = stdout.readline()
            if 'READY' not in first:
                raise RuntimeError(first)
            stdin.write(content)
            stdin.flush()
            print(stdout.read().decode('utf8','replace'), flush=True)
        elif 'shell_put' in item:
            content = Path(item['shell_put']).read_bytes()
            text = base64.encodebytes(content).decode('ascii')
            cmd = "base64 -d > '" + item['to'] + "' <<'SHELF_UPLOAD_END'\n" + text + 'SHELF_UPLOAD_END'
            print(shell_command(cmd, 180), flush=True)
            print('UPLOADED', flush=True)
        elif 'shell' in item:
            print(shell_command(item['shell'], item.get('timeout',90)), flush=True)
        elif 'put' in item:
            source = Path(item['put'])
            for attempt in range(30):
                try:
                    if not client.get_transport() or not client.get_transport().is_active():
                        connect()
                    with client.open_sftp() as sftp:
                        sftp.get_channel().settimeout(30)
                        try:
                            offset = sftp.stat(item['to']).st_size
                        except IOError:
                            offset = 0
                        if offset > source.stat().st_size:
                            raise ValueError('remote file larger than source')
                        with source.open('rb') as src, sftp.open(item['to'], 'ab') as dst:
                            src.seek(offset)
                            while data := src.read(16384):
                                dst.write(data)
                                time.sleep(0.1)
                    break
                except (OSError, EOFError, paramiko.SSHException) as exc:
                    print('TRANSFER_RETRY', attempt + 1, type(exc).__name__, flush=True)
                    client.close()
                    time.sleep(1)
            else:
                raise RuntimeError('transfer retries exhausted')
            print('UPLOADED', flush=True)
        elif 'get' in item:
            with client.open_sftp() as sftp:
                sftp.get(item['get'], item['to'])
            print('DOWNLOADED', flush=True)
        else:
            _, stdout, stderr = client.exec_command(item['cmd'], get_pty=True, timeout=item.get('timeout', 40))
            print(stdout.read().decode('utf8', 'replace'), flush=True)
            print(stderr.read().decode('utf8', 'replace'), flush=True)
            print('EXIT', stdout.channel.recv_exit_status(), flush=True)
    except Exception as exc:
        print(type(exc).__name__, str(exc), flush=True)
