import urllib.request
import urllib.error
import sys

base = sys.argv[1].rstrip('/') if len(sys.argv) > 1 else 'http://127.0.0.1:8000'

for path in ['/health', '/shelves/1', '/shelves/99']:
    try:
        with urllib.request.urlopen(base + path, timeout=15) as r:
            print(path, r.status, r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        print(path, e.code, e.read().decode('utf-8'))
    except Exception as e:
        print(path, type(e).__name__, str(e))
