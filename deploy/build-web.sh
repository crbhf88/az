#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tools="$HOME/.local/share/droiddesk"
if [[ -x "$tools/node" && -f "$tools/npm/bin/npm-cli.js" ]]; then
    export PATH="$tools:$PATH"
    npm() { node "$tools/npm/bin/npm-cli.js" "$@"; }
fi
if [[ ! -d node_modules ]]; then npm ci; fi
npm run build
