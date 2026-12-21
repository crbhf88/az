#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
sdk=/usr/lib/android-sdk/platforms/android-23/android.jar
keydir="$HOME/.local/share/droiddesk"
mkdir -p "$keydir" "$work/classes"
key="$keydir/keyboard.jks"
if [[ ! -f "$key" ]]; then
    openssl rand -hex 24 >"$key.pass"
    keytool -genkeypair -keyalg RSA -keysize 2048 -alias desk -keystore "$key" \
        -storepass:file "$key.pass" -dname "CN=DroidDesk" -validity 10000
fi
javac --release 8 -classpath "$sdk" -d "$work/classes" android/keyboard/*.java
dalvik-exchange --dex --output="$work/classes.dex" "$work/classes"
aapt package -f -M android/keyboard/AndroidManifest.xml -S android/keyboard/res -I "$sdk" -F "$work/unsigned.apk"
(cd "$work"; zip -q unsigned.apk classes.dex)
apksigner sign --ks "$key" --ks-pass "file:$key.pass" --out "$work/keyboard.apk" "$work/unsigned.apk"
apksigner verify "$work/keyboard.apk"
install -m 0644 "$work/keyboard.apk" agent/keyboard.apk
