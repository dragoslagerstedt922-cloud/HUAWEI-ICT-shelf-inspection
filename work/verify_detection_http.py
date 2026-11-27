"""Real loopback HTTP tests; own and stop only the temporary test server."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def request(base, path, content=None, filename='sample.jpg'):
    if content is None:
        req = Request(base+path)
    else:
        boundary = uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode()+content+f'\r\n--{boundary}--\r\n'.encode()
        req = Request(base+path, data=body, headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    try:
        with urlopen(req, timeout=90) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            error = json.loads(raw)
        except ValueError:
            error = {'non_json_error': raw[:500]}
        return exc.code, error


def start_server(log_name, env=None):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    log = (ROOT/'work'/log_name).open('w', encoding='utf-8')
    process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', str(port)],
                               cwd=ROOT/'backend', stdout=log, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, env=env)
    base = f'http://127.0.0.1:{port}'
    for _ in range(100):
        if process.poll() is not None:
            log.close()
            raise RuntimeError(f'Test server stopped; inspect work/{log_name}')
        try:
            if request(base, '/health')[0] == 200:
                return process, log, base
        except (URLError, ConnectionError, TimeoutError):
            time.sleep(0.2)
    process.terminate()
    process.wait(timeout=10)
    log.close()
    raise RuntimeError('Test server startup timeout')


def stop_server(process, log):
    process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)
    log.close()


def main():
    checks = []
    process, log, base = start_server('detection-http-server.log')
    try:
        for path, expected in [('/health', 200), ('/shelves/1', 200), ('/shelves/99', 404)]:
            assert request(base, path)[0] == expected
            checks.append(f'{path}: {expected}')
        status, schema = request(base, '/openapi.json')
        assert status == 200 and '/images/detect' in schema['paths']
        assert 'multipart/form-data' in schema['paths']['/images/detect']['post']['requestBody']['content']
        image = next((ROOT/'datasets'/'soda-bottles-v4-detect'/'valid'/'images').glob('*.jpg'))
        raw = image.read_bytes()
        started = time.perf_counter()
        status, result = request(base, '/images/detect', raw)
        cold_seconds = time.perf_counter()-started
        assert status == 200, result
        assert result['yolo_connected'] is True and result['requires_review'] is True
        assert set(result['counts']) == {'coca-cola', 'fanta', 'sprite'}
        assert result['total_visible'] == len(result['detections']) == sum(result['counts'].values())
        counts = Counter(box['class_name'] for box in result['detections'])
        assert all(counts[name] == count for name, count in result['counts'].items())
        for box in result['detections']:
            x1, y1, x2, y2 = box['bbox_xyxy']
            assert 0 <= x1 <= x2 <= result['width']+0.001
            assert 0 <= y1 <= y2 <= result['height']+0.001
            assert 0.25 <= box['confidence'] <= 1
        checks.append('Real JPEG: nonempty detection response with consistent counts and valid pixel boxes')
        assert result['total_visible'] > 0
        started = time.perf_counter()
        status, repeated = request(base, '/images/detect', raw)
        warm_seconds = time.perf_counter()-started
        assert status == 200 and repeated['counts'] == result['counts']
        assert repeated['weights_sha256'] == result['weights_sha256']
        checks.append('Repeated request: stable counts and model identity')
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: request(base, '/images/detect', raw), range(2)))
        assert all(status == 200 and response['counts'] == result['counts'] for status, response in responses)
        checks.append('Two concurrent uploads: serialized model access, stable results')
        assert request(base, '/images/check', raw)[1]['yolo_connected'] is False
        blank = BytesIO()
        Image.new('RGB', (320, 240), 'white').save(blank, format='PNG')
        status, empty = request(base, '/images/detect', blank.getvalue(), 'blank.png')
        assert status == 200 and empty['total_visible'] == 0, empty
        checks.append('Blank PNG: zero detections, zero counts')
        rotated = BytesIO()
        exif = Image.Exif()
        exif[274] = 6
        Image.new('RGB', (120, 80), 'white').save(rotated, format='JPEG', exif=exif)
        status, oriented = request(base, '/images/detect', rotated.getvalue(), 'rotated.jpg')
        assert status == 200 and (oriented['width'], oriented['height']) == (80, 120)
        checks.append('Phone EXIF rotation: returned dimensions follow corrected orientation')
        large_pixels = BytesIO()
        Image.new('RGB', (4001, 4000), 'white').save(large_pixels, format='PNG')
        assert request(base, '/images/detect', large_pixels.getvalue(), 'large.png')[0] == 413
        checks.append('Over 16 million pixels: 413')
        gif = BytesIO()
        Image.new('RGB', (10, 10), 'white').save(gif, format='GIF')
        for content, expected, label in [(b'not an image', 400, 'invalid'), (b'', 400, 'empty'),
                                          (b'x'*(5*1024*1024+1), 413, 'oversize'),
                                          (gif.getvalue(), 415, 'unsupported GIF')]:
            status, _ = request(base, '/images/detect', content)
            assert status == expected, (label, status)
            checks.append(f'{label}: {expected}')
        assert request(base, '/images/detect?confidence=0.001', raw)[0] == 422
        checks.append('Out-of-range confidence: 422')
        (ROOT/'work'/'detection-http-sample.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    finally:
        stop_server(process, log)
    env = os.environ.copy()
    env['SHELF_MODEL_PATH'] = str(ROOT/'work'/'intentionally-missing-model.pt')
    process, log, base = start_server('detection-missing-model-server.log', env)
    try:
        assert request(base, '/images/detect', blank.getvalue(), 'blank.png')[0] == 503
        checks.append('Missing model: 503, no fabricated detection result')
    finally:
        stop_server(process, log)
    report = {'checks': checks, 'sample_counts': result['counts'], 'total_visible': result['total_visible'],
              'device': result['device'], 'cold_request_seconds': round(cold_seconds, 3),
              'warm_request_seconds': round(warm_seconds, 3),
              'temporary_test_servers_stopped': True}
    (ROOT/'work'/'detection-http-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
