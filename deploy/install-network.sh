#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker image inspect droiddesk-gateway:1 >/dev/null
./deploy/install-agent.sh
for svc in monitor worker; do
    command="desk:monitor"
    if [[ $svc == worker ]]; then command="queue:work redis --queue=droiddesk-net --sleep=1 --tries=1 --timeout=65"; fi
    cat > "/etc/systemd/system/droiddesk-$svc.service" <<UNIT
[Unit]
Description=DroidDesk network $svc
After=droiddesk.service redis.service mysql.service
Wants=droiddesk.service

[Service]
User=www
Group=www
WorkingDirectory=$PWD
ExecStart=/usr/bin/php -d disable_functions= artisan $command
Environment=QUEUE_FAILED_DRIVER=null
Restart=always
RestartSec=4
NoNewPrivileges=yes
UMask=0027

[Install]
WantedBy=multi-user.target
UNIT
done
systemctl daemon-reload
systemctl enable droiddesk-{monitor,worker}
systemctl restart droiddesk-{monitor,worker}
