"""JSON bridge checks: simulated OBS transport, actual local model, real HTTP rejects."""
import asyncio
from datetime import datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from fastapi import HTTPException
import image_fetch
import main
from verify_detection_http import start_server, stop_server


class Response(BytesIO):
    def __init__(self, content, headers=None):
        super().__init__(content)
        self.headers = headers or {}


class Opener:
    def __init__(self, content, headers=None):
        self.content, self.headers = content, headers
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return Response(self.content, self.headers)


def expect_error(fn, status):
    try:
        fn()
    except HTTPException as exc:
        assert exc.status_code == status, exc
        assert 'Signature' not in exc.detail
    else:
        raise AssertionError('Expected error '+str(status))


def main_test():
    host = image_fetch.DEFAULT_HOST
    url = f'https://{host}:443/file/sample.jpg?Signature=fixture%3D&Expires=123'
    raw = next((ROOT/'datasets'/'soda-bottles-v4-detect'/'valid'/'images').glob('*.jpg')).read_bytes()
    opener = Opener(raw)
    checks = []
    with patch.object(image_fetch, 'build_opener', return_value=opener):
        content, filename = image_fetch.download_image(url)
        assert content == raw and filename == 'sample.jpg'
        assert opener.request.full_url == url
        result = asyncio.run(main.detect_image_url(main.ImageURLRequest(image_url=url)))
        assert result['yolo_connected'] and result['total_visible'] == len(result['detections'])
        assert sum(result['counts'].values()) == result['total_visible']
        assert 'image_url' not in result
    checks.append('Simulated OBS bytes pass through real image decoding and GPU detection; signed query unchanged')
    assert 'preview_path' not in result
    with patch.object(image_fetch, 'build_opener', return_value=opener):
        preview_result = asyncio.run(main.detect_image_url(
            main.ImageURLRequest(image_url=url, include_preview=True)
        ))
    assert preview_result['counts'] == result['counts']
    inspected_at = datetime.fromisoformat(preview_result['inspected_at'])
    assert inspected_at.utcoffset() == timedelta(hours=8)
    assert abs((datetime.now(inspected_at.tzinfo) - inspected_at).total_seconds()) < 30
    preview_key = Path(preview_result['preview_path']).stem
    response = main.get_detection_preview(preview_key)
    assert response.media_type == 'image/jpeg'
    assert response.headers['cache-control'] == 'private, no-store'
    from PIL import Image
    with Image.open(BytesIO(response.body)) as marked:
        assert marked.format == 'JPEG' and max(marked.size) <= 1600
        marked.verify()
    expect_error(lambda: main.get_detection_preview('unknown-preview'), 404)
    from runpy import run_path
    format_result = run_path(str(ROOT/'outputs'/'17-整理视觉结果代码.py'))['main']
    reply = format_result({'code': 200, 'body': json.dumps(preview_result),
                           'preview_base_url': 'https://preview.example'})
    assert reply['message'].startswith('检测时间：' + preview_result['inspected_at'].replace('T', ' ', 1))
    assert '![货架检测标注图](https://preview.example/' in reply['message']
    assert '[打开标注图](https://preview.example/' in reply['message']
    (ROOT/'work'/'detection-preview-example.jpg').write_bytes(response.body)
    checks.append('Opt-in annotated JPEG, unknown preview rejected, and chat image/link formatting')
    for invalid in ['http://'+host+'/file/a.jpg', 'https://127.0.0.1/file/a.jpg',
                    'https://localhost/file/a.jpg', 'file:///C:/image.jpg',
                    'https://'+host+'.evil.example/file/a.jpg',
                    'https://user:password@'+host+'/file/a.jpg',
                    'https://'+host+':8000/file/a.jpg',
                    'https://'+host+'/file/a.jpg#fragment',
                    'https://'+host+'/not-files/a.jpg']:
        expect_error(lambda: image_fetch.download_image(invalid), 400)
    checks.append('Reject HTTP, local addresses, unapproved hosts, credentials, alternate ports, fragments and invalid paths')
    for fake in [Opener(b'', {'Content-Length': str(image_fetch.MAX_BYTES+1)}),
                 Opener(b'x'*(image_fetch.MAX_BYTES+1))]:
        with patch.object(image_fetch, 'build_opener', return_value=fake):
            expect_error(lambda: image_fetch.download_image(url), 413)
    checks.append('Enforce byte limit with or without Content-Length')
    for status, expected in [(403, 400), (404, 400), (302, 502), (500, 502)]:
        with patch.object(image_fetch, 'build_opener') as factory:
            factory.return_value.open.side_effect = HTTPError(url, status, 'fixture', {}, None)
            expect_error(lambda: image_fetch.download_image(url), expected)
    assert image_fetch.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://127.0.0.1') is None
    checks.append('Reject redirects and report expired/unavailable sources without echoing signed URLs')
    with patch.object(image_fetch, 'build_opener', return_value=Opener(b'invalid')):
        expect_error(lambda: asyncio.run(main.detect_image_url(main.ImageURLRequest(image_url=url))), 400)
    checks.append('Download success with invalid image bytes: 400')
    process, log, base = start_server('url-bridge-http-server.log')
    try:
        for payload, expected in [({'image_url': 'https://127.0.0.1/file/test.jpg'}, 400),
                                  ({}, 422), ({'image_url': url, 'confidence': 2}, 422)]:
            req = Request(base+'/images/detect-url', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json'})
            try:
                with urlopen(req, timeout=10) as response:
                    status = response.status
            except HTTPError as exc:
                status = exc.code
                exc.close()
            assert status == expected, status
    finally:
        stop_server(process, log)
    checks.append('Real loopback HTTP JSON route: invalid host 400, missing field/confidence invalid 422')
    report = {'checks': checks, 'sample_counts': result['counts'],
              'upstream_transport': 'simulated OBS for tests; actual AgentArts OBS request remains to verify',
              'local_model_inference': 'actual', 'test_servers_stopped': True}
    (ROOT/'work'/'image-url-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main_test()
