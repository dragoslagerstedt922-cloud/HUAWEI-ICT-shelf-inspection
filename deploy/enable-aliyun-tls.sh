#!/usr/bin/env bash
set -euo pipefail
base=/opt/shelf-agent
certbot="$base/certbot-venv/bin/certbot"
if [ ! -s /etc/shelf-agent-tls/live/shelf-agent-ip/fullchain.pem ]; then
    "$certbot" certonly --non-interactive --agree-tos --register-unsafely-without-email \
      --webroot --webroot-path /var/lib/shelf-agent-acme \
      --preferred-profile shortlived --ip-address 123.57.65.127 --cert-name shelf-agent-ip \
      --config-dir /etc/shelf-agent-tls --work-dir /var/lib/shelf-agent-certbot \
      --logs-dir /var/log/shelf-agent-certbot
fi
cp "$base/shelf-agent-aliyun-tls.conf" /etc/nginx/sites-available/shelf-agent
nginx -t
systemctl reload nginx
cp "$base/shelf-agent-cert-renew.service" /etc/systemd/system/shelf-agent-cert-renew.service
cp "$base/shelf-agent-cert-renew.timer" /etc/systemd/system/shelf-agent-cert-renew.timer
systemctl daemon-reload
systemctl enable --now shelf-agent-cert-renew.timer
curl --fail https://123.57.65.127/health
echo HTTPS_ENABLED
