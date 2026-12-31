#!/bin/bash
# Install the app's packages and build the web app. Used by install.sh and update.sh.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade -r requirements.txt
cd web
npm ci --no-audit --no-fund
npm run build
