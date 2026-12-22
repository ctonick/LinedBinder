#!/bin/bash
# Dry run: shows how each page of the given PDF(s) would be filed.
# Usage: bash inspect.sh /full/path/to/delivery.pdf [more.pdf ...]
DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$DIR/.venv/bin/python" "$DIR/inspect_pdf.py" "$@"
