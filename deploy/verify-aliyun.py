"""Server integration checks. Run with sudo and the application's venv."""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

base = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:18090'
env = dict(line.split('=', 1) for line in Path('/etc/shelf-agent.env').read_text().splitlines() if '=' in line)
payload = dict(request_id='aliyun-deployment-smoke-20261124', shelf_id=1,
               product='coca-cola', counted_on_shelf=2, available_in_backroom=1, confirmed=True)

def call(path, body=None, key=False):
    headers = {'Content-Type': 'application/json'}
    if key:
        headers['X-Restock-Key'] = env['SHELF_RESTOCK_API_KEY']
    req = urllib.request.Request(base+path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())

result = {'base': base}
for name, path, expected in [('health', '/health', 200), ('docs_schema', '/openapi.json', 200),
                              ('shelf', '/shelves/1', 200), ('missing_shelf', '/shelves/99', 404)]:
    result[name] = call(path)[0]
    assert result[name] == expected
result['unauthorized'] = call('/restock/tasks', payload)[0]
result['unconfirmed'] = call('/restock/tasks', {**payload, 'confirmed': False}, True)[0]
assert result['unauthorized'] == 401 and result['unconfirmed'] == 400
result['first_submit'], task = call('/restock/tasks', payload, True)
result['retry'], retry = call('/restock/tasks', payload, True)
assert result['first_submit'] in (200, 201) and result['retry'] == 200
assert task['task_id'] == retry['task_id'] and task['restock_quantity'] == 1
result['idempotent'] = True
subprocess.run(['systemctl', 'restart', 'shelf-agent'], check=True)
for attempt in range(30):
    try:
        code, persisted = call('/restock/tasks', payload, True)
        if code == 200:
            break
    except (OSError, ValueError):
        pass
    time.sleep(1)
else:
    raise RuntimeError('API did not recover after restart')
assert persisted['task_id'] == task['task_id']
result['persistent_after_restart'] = True

image = Path('/opt/shelf-agent/smoke.jpg').read_bytes()
boundary = 'ict-aliyun-model-check'
data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
        + image + f'\r\n--{boundary}--\r\n'.encode())
request = urllib.request.Request(base+'/images/detect', data=data,
    headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
start = time.monotonic()
with urllib.request.urlopen(request, timeout=120) as response:
    detected = json.load(response)
    result['image_status'] = response.status
result['image_seconds'] = round(time.monotonic()-start, 2)
assert detected['yolo_connected'] and detected['device'] == 'cpu'
assert detected['weights_sha256'] == 'c50f80eb3e4aa6465610bc8e8de334292f54cfa0d69e5b981d1f4e4488cc7d63'
assert detected['total_visible'] == sum(detected['counts'].values()) > 0
result.update(model_id=detected['model_id'], device=detected['device'], counts=detected['counts'],
              total_visible=detected['total_visible'], model_sha256=detected['weights_sha256'])

# Verify timestamped annotation rendering and the in-memory cache separately.
sys.path.insert(0, '/opt/shelf-agent/app')
from PIL import Image
from backend.preview import create_preview, read_preview
preview = create_preview(image, detected['detections'], Image.open, datetime.now(timezone(timedelta(hours=8))))
content = read_preview(preview.rsplit('/', 1)[1][:-4])
with Image.open(BytesIO(content)) as annotated:
    assert annotated.format == 'JPEG'
result['annotation_rendered'] = True
result['annotation_bytes'] = len(content)
Path('/opt/shelf-agent/state/smoke-annotated.jpg').write_bytes(content)
Path('/opt/shelf-agent/state/verification-aliyun.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result))
