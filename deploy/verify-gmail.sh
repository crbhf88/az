#!/usr/bin/env bash
# Run on the build host, before staging the same file privately on each server.
set -euo pipefail
apk=${1:?Usage: verify-gmail.sh /path/to/gmail.apk}
cd "$(dirname "$0")/.."
expected=$(sed -n "s/^GMAIL_DIGEST = '\([a-f0-9]\{64\}\)'/\1/p" agent/preinstall.py)
[[ -n $expected && $(sha256sum -- "$apk" | cut -d' ' -f1) = "$expected" ]]
info=$(aapt dump badging "$apk")
grep -q "^package: name='com.google.android.gm' " <<<"$info"
grep -q "^native-code: .*'x86_64'" <<<"$info"
sdk=$(sed -n "s/^sdkVersion:'\([0-9]*\)'/\1/p" <<<"$info")
[[ -n $sdk && $sdk -le 33 ]]
signers=$(apksigner verify --min-sdk-version 24 --max-sdk-version 33 --print-certs "$apk")
grep -q '^Signer .*certificate SHA-256 digest: f0fd6c5b410f25cb25c3b53346c8972fae30f8ee7411df910480ad6b2d60db83$' <<<"$signers"
grep -q '^Signer .*certificate SHA-256 digest: 7ce83c1b71f3d572fed04c8d40c5cb10ff75e6d87d9df6fbd53f0468c2905053$' <<<"$signers"
echo "Verified Gmail for Android 13 x86_64 ($expected)"
