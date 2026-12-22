#!/bin/bash
# One-time setup. This is the only step that uses the network (to download
# PySide6 and pypdf from PyPI). The app itself never connects to anything.
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt
echo "Done. Start the app with ./run.sh"
