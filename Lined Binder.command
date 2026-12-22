#!/bin/bash
# Double-click launcher (interim, until the app is bundled with build_app.sh).
cd "$(dirname "$0")"
exec ./.venv/bin/python app.py
