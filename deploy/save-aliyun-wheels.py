"""Preserve complete CPU wheels before restarting a slow pip transaction."""
from pathlib import Path
import shutil
import zipfile

dest = Path('/opt/shelf-agent/wheels')
dest.mkdir(exist_ok=True)
for prefix, expected in [('torch-2.14.0+cpu-', 196198101), ('torchvision-0.29.0+cpu-', 1708096)]:
    candidates = [p for p in Path('/tmp').glob('pip-unpack-*/*.whl') if p.name.startswith(prefix) and p.stat().st_size == expected]
    assert candidates, prefix
    source = candidates[0]
    with zipfile.ZipFile(source) as archive:
        assert archive.testzip() is None
    shutil.copyfile(source, dest/source.name)
    print('preserved', source.name, expected)
