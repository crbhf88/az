#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
ip=${1:?Usage: install-camera-web.sh LAN_IPV4}
python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$ip"
conf="/www/server/panel/vhost/nginx/extension/$ip/desk-camera.conf"
install -d -m 700 /etc/droiddesk
if ! test -e /etc/droiddesk/lan.key; then
    umask 077
    openssl req -newkey rsa:2048 -nodes -x509 -days 365 -sha256 \
      -subj "/CN=$ip" -addext "subjectAltName=IP:$ip" \
      -addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth \
      -keyout /etc/droiddesk/lan.key -out /etc/droiddesk/lan.crt
fi
pattern=$(printf '%s' "$ip" | sed 's/\./[.]/g')
sed "s/__LAN_IP_PATTERN__/$pattern/g" deploy/camera-nginx.conf >"$conf"
chmod 644 "$conf"
/www/server/nginx/sbin/nginx -t
/www/server/nginx/sbin/nginx -s reload
