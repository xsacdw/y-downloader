#!/bin/bash
# YouTube Downloader - macOS App Launcher
# Uses hardcoded project path for reliability

# Project directory (absolute path)
PROJECT_DIR="/Users/junseong/Downloads/04. Project/04-15. youtube_downloader"

cd "$PROJECT_DIR"

# Use venv python directly to avoid system Python fallback
if [ -x "$PROJECT_DIR/venv/bin/python3" ]; then
    exec "$PROJECT_DIR/venv/bin/python3" main.py
else
    exec python3 main.py
fi
