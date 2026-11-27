#!/usr/bin/env bash
set -euo pipefail
base=/opt/shelf-agent
test -s "$base/release.tar.gz"
mkdir -p "$base/app" "$base/state" "$base/app/work"
tar -xzf "$base/release.tar.gz" -C "$base/app"
id shelf-agent >/dev/null 2>&1 || useradd --system --home-dir "$base/state" --shell /sbin/nologin shelf-agent
chown -R shelf-agent:shelf-agent "$base/state" "$base/app/work"
chmod 755 "$base" "$base/app"
if [ ! -e /etc/shelf-agent.env ]; then
    umask 077
    /usr/bin/python3 - <<'PY'
from pathlib import Path
from secrets import token_hex
Path('/etc/shelf-agent.env').write_text('SHELF_RESTOCK_API_KEY='+token_hex(32)+'\nSHELF_RESTOCK_DB=/opt/shelf-agent/state/restock.sqlite3\n')
PY
fi
chmod 600 /etc/shelf-agent.env
cp "$base/shelf-agent.service" /etc/systemd/system/shelf-agent.service
systemctl daemon-reload
# Dependencies run outside the SSH session; this log contains no credentials.
"$base/venv/bin/pip" install --disable-pip-version-check --timeout 60 --retries 5 -r "$base/requirements-linux.txt"
"$base/venv/bin/pip" freeze > "$base/requirements-resolved.txt"
systemctl enable --now shelf-agent
curl --fail --retry 10 --retry-connrefused --retry-delay 2 http://127.0.0.1:18090/health
