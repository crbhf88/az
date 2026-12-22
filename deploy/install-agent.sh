#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
modprobe binder_linux
modprobe tun
# A stale device node can exist without a working kernel driver.
if [[ ! -c /dev/net/tun ]] || ! (exec 3<>/dev/net/tun); then
    echo '代理网关无法打开 /dev/net/tun，请检查内核 TUN 支持和设备权限' >&2
    exit 1
fi
printf '%s\n' binder_linux tun > /etc/modules-load.d/droiddesk.conf
docker network inspect droiddesk >/dev/null 2>&1 || docker network create -o com.docker.network.bridge.enable_icc=false droiddesk
install -D -m 0644 agent/desk.py /opt/droiddesk/desk.py
install -m 0644 agent/network.py /opt/droiddesk/network.py
install -m 0644 agent/keyboard.py agent/keyboard.apk /opt/droiddesk/
install -m 0644 agent/camera.py /opt/droiddesk/
install -m 0644 agent/preinstall.py /opt/droiddesk/
install -d -m 0750 -o root -g www /opt/droiddesk/apps
docker build -t gg-redroid:13-gms-camera agent/camera
install -m 0644 deploy/droiddesk.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable droiddesk
systemctl restart droiddesk
