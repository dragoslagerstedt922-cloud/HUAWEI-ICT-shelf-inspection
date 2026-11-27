#!/usr/bin/env bash
set -euo pipefail
/usr/bin/nginx -t
/usr/bin/systemctl reload nginx
