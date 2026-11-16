#!/bin/bash
set -e
# YouTube Downloader - macOS App Launcher

PROJECT_DIR="$(cd -P "$(dirname "$0")/../../.." && pwd)"

cd "$PROJECT_DIR"

# mlx-whisper crashes on startup on this machine; use the stable fallback backend.
export YTDL_DISABLE_MLX=1

# Use venv python directly to avoid system Python fallback
if [ -x "$PROJECT_DIR/venv/bin/python3" ]; then
    exec "$PROJECT_DIR/venv/bin/python3" main.py
else
    exec python3 main.py
fi
