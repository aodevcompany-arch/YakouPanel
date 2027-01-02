#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
cd gps
python3 -B -m unittest -v test_gps
cd ../hosting
node --test test-installer.mjs
node --check installer-ui.mjs
node --check ../gps/static/ui.js
