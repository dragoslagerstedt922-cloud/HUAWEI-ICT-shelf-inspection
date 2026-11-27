"""检查真实UploadFile处理逻辑，不启动或终止用户的服务。"""
import asyncio
from io import BytesIO
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from PIL import Image
from fastapi import UploadFile, HTTPException
from main import check_image, app

async def run():
    buf = BytesIO()
    Image.new('RGB', (320, 240), 'white').save(buf, format='PNG')
    result = await check_image(UploadFile(filename='sample.png', file=BytesIO(buf.getvalue())))
    assert result['width'] == 320 and result['height'] == 240
    assert result['format'] == 'PNG' and result['yolo_connected'] is False
    print('valid PNG: passed')
    for raw, code, label in [
        (b'not an image', 400, 'invalid image'),
        (b'', 400, 'empty upload'),
        (b'x' * (5 * 1024 * 1024 + 1), 413, 'oversize upload'),
    ]:
        try:
            await check_image(UploadFile(filename='test.png', file=BytesIO(raw)))
        except HTTPException as e:
            assert e.status_code == code
            print(label + ': passed')
        else:
            raise AssertionError(label)
    assert '/images/check' in app.openapi()['paths']
    print('OpenAPI registration: passed')

asyncio.run(run())
