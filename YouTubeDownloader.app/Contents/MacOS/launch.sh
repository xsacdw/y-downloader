#!/bin/bash
# YouTube Downloader - macOS App Launcher
# Uses hardcoded project path for reliability

# Project directory (absolute path)
PROJECT_DIR="/Users/junseong/00.PJ/3. youtube_downloader"

cd "$PROJECT_DIR"

# mlx-whisper crashes on startup on this machine; use the stable fallback backend.
export YTDL_DISABLE_MLX=1

# Use venv python directly to avoid system Python fallback
if [ -x "$PROJECT_DIR/venv/bin/python3" ]; then
    exec "$PROJECT_DIR/venv/bin/python3" main.py
else
    exec python3 main.py
fi
