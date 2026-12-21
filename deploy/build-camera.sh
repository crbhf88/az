#!/bin/bash
# Optional rebuild against Android 13 headers and libraries matching the image.
set -euo pipefail
cd "$(dirname "$0")/.."
b=${CAMERA_SDK:?Set CAMERA_SDK to the directory with gen, lib and hardware headers}
ndk=${ANDROID_NDK_HOME:-"$b/android-ndk-r25c"}
t=$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 - <<'PY' >"$tmp/blank.h"
import io
from PIL import Image
b=io.BytesIO()
Image.new("RGB",(640,480)).save(b,"JPEG")
print('static const unsigned char blank[] = {',','.join(map(str,b.getvalue())),'};')
PY
"$t/x86_64-linux-android33-clang++" -std=c++17 -D_LIBCPP_ABI_NAMESPACE=__1 \
  -fno-rtti -fno-exceptions -O1 -ffile-prefix-map="$b"=/sdk -ffile-prefix-map="$ndk"=/ndk \
  -I"$tmp" -I"$b/gen" -nostdlib++ -L"$b/lib" android/camera/provider.cpp \
  "$b"/lib/*.so -llog -o "$tmp/desk-camera" -Wl,--strip-all
"$t/x86_64-linux-android33-clang" -O2 -shared -fPIC -s -I"$b" android/camera/gralloc.c -ldl -o "$tmp/gralloc64.so"
"$t/i686-linux-android33-clang" -O2 -shared -fPIC -s -I"$b" android/camera/gralloc.c -ldl -o "$tmp/gralloc32.so"
install -m755 "$tmp"/{desk-camera,gralloc64.so,gralloc32.so} agent/camera/
