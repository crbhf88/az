#!/usr/bin/env bash
set -euo pipefail
release=MindTheGapps-13.0.0-x86_64-20231025_201203
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
zip=${1:-"$dir/gms.zip"}
if [[ ! -f "$zip" ]]; then
    curl -fL --retry 3 "https://github.com/MindTheGapps/13.0.0-x86_64/releases/download/$release/$release.zip" -o "$zip"
fi
echo "2076179bcb6f30e78853d52cf70a4bd1d27502c3852332195e5356816cddfdd9  $zip" | sha256sum --check
mkdir "$dir/context"
unzip -q "$zip" 'system/product/*' 'system/system_ext/*' -d "$dir/context"
cd "$dir/context"
find system -type d -exec chmod 755 {} +
find system -type f -exec chmod 644 {} +
docker build -t gg-redroid:13-gms -f- . <<'DOCKER'
FROM redroid/redroid:13.0.0-latest@sha256:41e5f0c1ff27a4a474c474e5595168cedf6c40fc5dd102c5617f48c80f511e9e
COPY --chown=0:0 system/ /system/
DOCKER
