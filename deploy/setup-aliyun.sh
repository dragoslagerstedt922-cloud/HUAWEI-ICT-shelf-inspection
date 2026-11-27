#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
base=/opt/shelf-agent
apt-get update
apt-get install -y python3-venv python3-pip nginx curl ca-certificates libgl1 libglib2.0-0
if [ -z "$(swapon --show --noheadings)" ] && [ ! -e /swap-shelf ]; then
    fallocate -l 2G /swap-shelf
    chmod 600 /swap-shelf
    mkswap /swap-shelf
    swapon /swap-shelf
    grep -q '^/swap-shelf ' /etc/fstab || printf '\n/swap-shelf none swap sw 0 0\n' >> /etc/fstab
fi
mkdir -p "$base/app" "$base/state" /var/lib/shelf-agent-acme/.well-known/acme-challenge
tar -xzf "$base/release.tar.gz" -C "$base/app"
mkdir -p "$base/app/work"
id shelf-agent >/dev/null 2>&1 || useradd --system --home-dir "$base/state" --shell /usr/sbin/nologin shelf-agent
chown -R shelf-agent:shelf-agent "$base/state" "$base/app/work"
if [ ! -e /etc/shelf-agent.env ]; then
    (umask 077; python3 - <<'PY'
from pathlib import Path
from secrets import token_hex
Path('/etc/shelf-agent.env').write_text('SHELF_RESTOCK_API_KEY='+token_hex(32)+'\nSHELF_RESTOCK_DB=/opt/shelf-agent/state/restock.sqlite3\n')
PY
    )
fi
chmod 600 /etc/shelf-agent.env
python3 -m venv "$base/venv"
"$base/venv/bin/pip" install --upgrade pip
if [ -f "$base/wheels/torch-2.14.0+cpu-cp310-cp310-manylinux_2_28_x86_64.whl" ] && [ -f "$base/wheels/torchvision-0.29.0+cpu-cp310-cp310-manylinux_2_28_x86_64.whl" ]; then
    "$base/venv/bin/pip" install --no-cache-dir --timeout 30 --retries 3 --find-links "$base/wheels" "$base"/wheels/torch-*.whl "$base"/wheels/torchvision-*.whl
else
    mkdir -p "$base/wheels"
    "$base/venv/bin/pip" download --no-deps --dest "$base/wheels" --timeout 60 --retries 3 torch==2.14.0 torchvision==0.29.0 --index-url https://download.pytorch.org/whl/cpu
    "$base/venv/bin/pip" install --no-cache-dir --timeout 30 --retries 3 --find-links "$base/wheels" "$base"/wheels/torch-*.whl "$base"/wheels/torchvision-*.whl
fi
"$base/venv/bin/pip" install --no-cache-dir --timeout 60 --retries 3 -r "$base/requirements-linux.txt"
"$base/venv/bin/pip" check
"$base/venv/bin/pip" freeze > "$base/requirements-resolved.txt"
cp "$base/shelf-agent.service" /etc/systemd/system/shelf-agent.service
systemctl daemon-reload
systemctl enable --now shelf-agent
curl --fail --retry 15 --retry-connrefused --retry-delay 2 http://127.0.0.1:18090/health
cp "$base/shelf-agent-http.conf" /etc/nginx/sites-available/shelf-agent
ln -sfn /etc/nginx/sites-available/shelf-agent /etc/nginx/sites-enabled/shelf-agent
if [ -L /etc/nginx/sites-enabled/default ]; then unlink /etc/nginx/sites-enabled/default; fi
nginx -t
systemctl enable --now nginx
systemctl reload nginx
python3 -m venv "$base/certbot-venv"
"$base/certbot-venv/bin/pip" install --no-cache-dir certbot==5.10.0
echo DEPLOY_INSTALL_COMPLETE
