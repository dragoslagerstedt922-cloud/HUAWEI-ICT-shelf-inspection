"""Fetch bounded image bytes only from explicitly allowed AgentArts OBS hosts."""
import os
from pathlib import PurePosixPath
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener

from fastapi import HTTPException

MAX_BYTES = 5 * 1024 * 1024
DEFAULT_HOST = 'agent-arts-01a17dc0e04172a7bbf1424aced7df40.obs.cn-southwest-2.myhuaweicloud.com'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_image_url(url: str):
    # Do not alter signed queries or log full URLs.
    try:
        parsed = urlsplit(url)
        port = parsed.port
        allowed = {host.strip().lower() for host in
                   os.environ.get('SHELF_IMAGE_ALLOWED_HOSTS', DEFAULT_HOST).split(',') if host.strip()}
        valid = (parsed.scheme == 'https' and parsed.hostname in allowed and port in (None, 443)
                 and not parsed.username and not parsed.password and not parsed.fragment
                 and parsed.path.startswith('/file/') and not any(c.isspace() for c in url)
                 and not any(ord(c) < 32 or ord(c) == 127 for c in url) and '\\' not in url)
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(status_code=400, detail='图片地址无效或不在允许的AgentArts图片域名中。')
    return parsed


def download_image(url: str):
    parsed = validate_image_url(url)
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler())
    request = Request(url, headers={'Accept': 'image/jpeg,image/png', 'User-Agent': 'ShelfAgent/0.3'})
    deadline = time.monotonic() + 15
    try:
        with opener.open(request, timeout=8) as response:
            size = response.headers.get('Content-Length')
            if size:
                try:
                    if int(size) > MAX_BYTES:
                        raise HTTPException(status_code=413, detail='图片不能超过5MB。')
                except ValueError:
                    pass
            parts = []
            received = 0
            while True:
                if time.monotonic() >= deadline:
                    raise HTTPException(status_code=504, detail='下载图片超时，请稍后重试。')
                chunk = response.read(min(65536, MAX_BYTES + 1 - received))
                if not chunk:
                    break
                parts.append(chunk)
                received += len(chunk)
                if received > MAX_BYTES:
                    raise HTTPException(status_code=413, detail='图片不能超过5MB。')
            content = b''.join(parts)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        if status in (401, 403, 404, 410):
            raise HTTPException(status_code=400, detail='图片地址已失效、无权限或文件不存在，请在AgentArts重新上传图片。') from None
        raise HTTPException(status_code=502, detail='图片下载服务返回异常，请稍后重试。') from None
    except (TimeoutError, socket.timeout):
        raise HTTPException(status_code=504, detail='下载图片超时，请稍后重试。') from None
    except (URLError, OSError, ValueError):
        raise HTTPException(status_code=502, detail='无法下载图片，请检查服务网络并重新上传。') from None
    filename = PurePosixPath(unquote(parsed.path)).name or 'image'
    return content, filename
