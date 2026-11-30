#!/usr/bin/env bash
# Click or run to open the MLB The Show 16 Launcher (Linux).
# Tip: Once open, click "Create Shortcut" to add MLB 16 Launcher to your app menu.

set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO" || exit 1

show_error() {
    local msg="$1"
    printf '%s\n' "$msg" >&2
    if command -v zenity >/dev/null 2>&1; then
        zenity --error --title="MLB 16 Launcher" --text="$msg" >/dev/null 2>&1 || true
    elif command -v kdialog >/dev/null 2>&1; then
        kdialog --title "MLB 16 Launcher" --error "$msg" >/dev/null 2>&1 || true
    fi
}

PY=""
for cand in "$REPO/../ps3recomp/.venv/bin/python" "$(command -v python3 2>/dev/null || true)"; do
    if [ -n "$cand" ] && [ -x "$cand" ]; then
        if "$cand" -c "import tkinter" >/dev/null 2>&1; then
            PY="$cand"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    show_error "Python 3 with Tkinter (GUI support) was not found.

Install it with your package manager:
  Fedora / Nobara: sudo dnf install python3-tkinter
  Ubuntu / Debian: sudo apt install python3-tk
  Arch / SteamOS:  sudo pacman -S tk"
    exit 1
fi

if [ "$#" -gt 0 ] || [ -t 0 ]; then
    exec "$PY" "$REPO/tools/launcher/mlb16_launcher.py" "$@"
fi

nohup "$PY" "$REPO/tools/launcher/mlb16_launcher.py" >/dev/null 2>&1 &
disown 2>/dev/null || true
exit 0
