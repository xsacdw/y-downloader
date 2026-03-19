#!/bin/bash
# YouTube Downloader - macOS App Launcher
# Navigates to the project directory and launches main.py

DIR="$(cd "$(dirname "$(dirname "$(dirname "$(dirname "$0")")")")" && pwd)"
cd "$DIR"

# Activate virtual environment if exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Run the application
exec python3 main.py
