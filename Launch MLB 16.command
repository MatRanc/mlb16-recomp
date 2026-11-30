#!/bin/bash
# Double-click in Finder to open the MLB The Show 16 Launcher (macOS).
# Tip: Once open, click "Create App" to add MLB 16 Launcher.app to ~/Applications
# so you can open it from Spotlight or the Dock with zero Terminal window.

REPO="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO" || exit 1

find_python_with_tk() {
    local candidates=(
        "$REPO/../ps3recomp/.venv/bin/python"
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"
        "/opt/homebrew/bin/python3"
        "/usr/local/bin/python3"
        "$(command -v python3 2>/dev/null || true)"
        "/usr/bin/python3"
    )
    for py in "${candidates[@]}"; do
        if [ -n "$py" ] && [ -x "$py" ]; then
            if "$py" -c "import tkinter" >/dev/null 2>&1; then
                printf '%s\n' "$py"
                return 0
            fi
        fi
    done
    return 1
}

PY="$(find_python_with_tk || true)"
if [ -z "$PY" ]; then
    echo ""
    echo "[MLB 16 Launcher] Could not find a Python 3 installation with Tkinter (GUI support)."
    echo ""
    echo "Fix options:"
    echo "  1. Homebrew:   brew install python-tk"
    echo "  2. python.org: Install Python 3 from https://www.python.org/downloads/macos/"
    echo ""
    read -r -p "Press Enter to close..."
    exit 1
fi

if [ "$#" -gt 0 ]; then
    exec "$PY" "$REPO/tools/launcher/mlb16_launcher.py" "$@"
fi

LOG="/tmp/mlb16_launcher.log"
nohup "$PY" "$REPO/tools/launcher/mlb16_launcher.py" >"$LOG" 2>&1 &
PID=$!
sleep 0.5
if ! kill -0 "$PID" 2>/dev/null; then
    echo "[MLB 16 Launcher] Failed to start:"
    cat "$LOG"
    echo ""
    read -r -p "Press Enter to close..."
    exit 1
fi
disown "$PID" 2>/dev/null || true
exit 0
