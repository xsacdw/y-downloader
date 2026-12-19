#!/bin/bash
set -e
# YouTube Downloader - macOS App Launcher

PROJECT_DIR="$(cd -P "$(dirname "$0")/../../.." && pwd)"

cd "$PROJECT_DIR"

# Use venv python directly to avoid system Python fallback
if [ -x "$PROJECT_DIR/venv/bin/python3" ]; then
    exec "$PROJECT_DIR/venv/bin/python3" main.py
else
    exec python3 main.py
fi
