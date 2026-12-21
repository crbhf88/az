#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tarball=${1:-"$work/sing-box.tar.gz"}
if [[ ! -f $tarball ]]; then
    curl -fLSs --retry 3 https://github.com/SagerNet/sing-box/releases/download/v1.14.9/sing-box-1.14.9-linux-amd64-musl.tar.gz -o "$tarball"
fi
echo "c2fb424dcdea87e0e17df60dfc87d42bed3e729c8b5ef01d3343c26ac3509f71  $tarball" | sha256sum -c
mkdir "$work/context"
cp gateway/* "$work/context/"
tar xzf "$tarball" --strip-components=1 -C "$work/context" sing-box-1.14.9-linux-amd64-musl/sing-box
docker build -t droiddesk-gateway:1 "$work/context"
