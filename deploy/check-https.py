"""Public HTTPS smoke check with normal certificate verification."""
import json
import ssl
import urllib.request
from pathlib import Path

boundary = 'shelf-public-https-smoke-20261120'
data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
        + Path('work/server-smoke.jpg').read_bytes() + f'\r\n--{boundary}--\r\n'.encode())
request = urllib.request.Request('https://124.223.197.235:16666/images/detect', data=data,
    headers={'Content-Type':f'multipart/form-data; boundary={boundary}'})
with urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context()) as response:
    result = json.load(response)
    print(json.dumps({'status':response.status, 'model_id':result['model_id'],
        'device':result['device'], 'total_visible':result['total_visible']}))
