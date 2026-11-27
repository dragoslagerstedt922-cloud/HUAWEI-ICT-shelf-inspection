"""Check the deployed public API with normal TLS certificate verification."""
import json
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

base = 'https://123.57.65.127'
ctx = ssl.create_default_context()
results = {'base': base}
for path in ('/health', '/docs', '/openapi.json', '/shelves/1'):
    with urllib.request.urlopen(base+path, timeout=20, context=ctx) as response:
        assert response.status == 200
        results[path] = response.status
try:
    req = urllib.request.Request(base+'/restock/tasks', data=json.dumps({
        'request_id': 'public-auth-check', 'shelf_id': 1, 'product': 'coca-cola',
        'counted_on_shelf': 2, 'available_in_backroom': 1, 'confirmed': False
    }).encode(), headers={'Content-Type': 'application/json'})
    urllib.request.urlopen(req, timeout=20, context=ctx)
    raise AssertionError('restock endpoint allowed an unauthenticated request')
except urllib.error.HTTPError as exc:
    assert exc.code == 401
    results['restock_without_key'] = exc.code
boundary = 'ict-aliyun-public-image-check'
image = Path('work/server-smoke.jpg').read_bytes()
body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
    + image + f'\r\n--{boundary}--\r\n'.encode())
req = urllib.request.Request(base+'/images/detect', data=body,
    headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
start = time.monotonic()
with urllib.request.urlopen(req, timeout=120, context=ctx) as response:
    detected = json.load(response)
    assert response.status == 200 and detected['yolo_connected']
    assert detected['weights_sha256'] == 'c50f80eb3e4aa6465610bc8e8de334292f54cfa0d69e5b981d1f4e4488cc7d63'
    results.update(image_status=response.status, device=detected['device'],
                   counts=detected['counts'], total_visible=detected['total_visible'],
                   image_seconds=round(time.monotonic()-start, 2))
with urllib.request.urlopen('http://123.57.65.127/health', timeout=20, context=ctx) as response:
    assert response.geturl() == base+'/health'
    results['http_redirects_https'] = True
Path('outputs/阿里云公网验收_20261124.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(results, ensure_ascii=False))
