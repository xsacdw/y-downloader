#!/bin/bash
# YouTube Downloader - macOS Shortcut Installer
# Creates a symlink in /Applications or on the Desktop
#
# Usage:
#   ./scripts/install_shortcut.sh              # Install to /Applications
#   ./scripts/install_shortcut.sh --desktop    # Create Desktop shortcut
#   ./scripts/install_shortcut.sh --both       # Both locations
#   ./scripts/install_shortcut.sh --uninstall  # Remove shortcuts

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
APP_BUNDLE="$PROJECT_DIR/YouTubeDownloader.app"
APP_NAME="YouTubeDownloader.app"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

print_success() { echo -e "${GREEN}✓${NC} $1"; }
print_warning() { echo -e "${YELLOW}!${NC} $1"; }
print_error()   { echo -e "${RED}✗${NC} $1"; }

# Check that the .app bundle exists
if [ ! -d "$APP_BUNDLE" ]; then
    print_error "YouTubeDownloader.app not found at: $APP_BUNDLE"
    echo "  Please build the app first by running:"
    echo "    python3 scripts/create_icon.py"
    exit 1
fi

install_to_applications() {
    local target="/Applications/$APP_NAME"

    if [ -e "$target" ] || [ -L "$target" ]; then
        print_warning "Existing installation found at $target"
        read -p "  Replace it? [y/N] " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            rm -rf "$target"
        else
            echo "  Skipped."
            return
        fi
    fi

    # Create symlink (not copy, so it stays in sync)
    ln -s "$APP_BUNDLE" "$target"
    print_success "Installed to /Applications/$APP_NAME"
    echo "  (Symlink pointing to: $APP_BUNDLE)"
}

install_to_desktop() {
    local desktop="$HOME/Desktop"
    local target="$desktop/$APP_NAME"

    if [ -e "$target" ] || [ -L "$target" ]; then
        print_warning "Existing shortcut found on Desktop"
        read -p "  Replace it? [y/N] " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            rm -rf "$target"
        else
            echo "  Skipped."
            return
        fi
    fi

    ln -s "$APP_BUNDLE" "$target"
    print_success "Created Desktop shortcut: ~/Desktop/$APP_NAME"
    echo "  (Symlink pointing to: $APP_BUNDLE)"
}

uninstall() {
    local removed=0

    if [ -L "/Applications/$APP_NAME" ]; then
        rm "/Applications/$APP_NAME"
        print_success "Removed /Applications/$APP_NAME"
        removed=1
    fi

    if [ -L "$HOME/Desktop/$APP_NAME" ]; then
        rm "$HOME/Desktop/$APP_NAME"
        print_success "Removed ~/Desktop/$APP_NAME"
        removed=1
    fi

    if [ $removed -eq 0 ]; then
        print_warning "No shortcuts found to remove."
    fi
}

show_usage() {
    echo "YouTube Downloader - macOS Shortcut Installer"
    echo ""
    echo "Usage: $0 [OPTION]"
    echo ""
    echo "Options:"
    echo "  (no option)    Install symlink to /Applications"
    echo "  --desktop      Create symlink on Desktop"
    echo "  --both         Install to both /Applications and Desktop"
    echo "  --uninstall    Remove all shortcuts"
    echo "  --help         Show this help message"
}

case "${1:-}" in
    --desktop)
        install_to_desktop
        ;;
    --both)
        install_to_applications
        install_to_desktop
        ;;
    --uninstall)
        uninstall
        ;;
    --help|-h)
        show_usage
        ;;
    "")
        install_to_applications
        ;;
    *)
        print_error "Unknown option: $1"
        show_usage
        exit 1
        ;;
esac

echo ""
echo "Note: On first launch, macOS may ask you to confirm opening"
echo "the app. Right-click > Open to bypass Gatekeeper if needed."
