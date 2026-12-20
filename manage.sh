#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ -x .venv/bin/python ]] || { echo "Run bash install.sh first"; exit 1; }
case "${1:-}" in
research) shift; exec .venv/bin/python research.py "$@";;
start) exec .venv/bin/python app.py serve --host 127.0.0.1 --port "${PORT:-8780}";;
backup) shift; exec .venv/bin/python app.py backup "$@";;
reset-password) shift; exec .venv/bin/python app.py reset-password "$@";;
test) exec .venv/bin/python -m unittest discover -s tests -v;;
*) echo "Usage: bash manage.sh {start|research [--once]|backup --output FILE|reset-password|test}"; exit 2;;
esac
