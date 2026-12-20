#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then
 echo "Install Python first: Termux: pkg install python; Debian/Ubuntu: sudo apt install python3 python3-venv"; exit 1
fi
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py init
echo "Run: bash manage.sh start"
