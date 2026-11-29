#!/bin/bash
# macOS (Apple Silicon + Metal) launcher for MLB The Show 16 (mlb16-recomp).
#
# Usage:
#   tools/play_macos.sh          # built-in Metal HUD on
#   tools/play_macos.sh nohud    # HUD off
#
# Before launching, mount your MLB 16 ISO read-only and symlink PS3_GAME:
#   diskutil image attach --readOnly "/path/to/MLB The Show 16 (USA).iso"
#   ln -sfn "/Volumes/PS3VOLUME/PS3_GAME" ../recomp-work/vfs/PS3_GAME

set -euo pipefail

S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$S/.." && pwd)
ROOT=${MLB16_ROOT:-$(cd "$REPO/.." && pwd)}
W=${MLB16_WORK:-$ROOT/recomp-work}
BUILD=${MLB16_BUILD:-build-macos}
EXE="$W/$BUILD/${MLB16_BIN:-MyGameRecomp}"
ELF=${MLB16_EBOOT:-$ROOT/EBOOT.elf}

HUD=1
for arg in "$@"; do
    case "$arg" in
        nohud) HUD=0 ;;
        -h|--help)
            awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
            exit 0 ;;
        *) echo "play_macos.sh: unknown argument '$arg' (use nohud)" >&2 ;;
    esac
done

if [ ! -x "$EXE" ]; then
    echo "play_macos.sh: $EXE not found; build $BUILD first (see docs/MACOS.md)" >&2
    exit 1
fi
if [ ! -f "$ELF" ]; then
    echo "play_macos.sh: $ELF not found" >&2
    exit 1
fi
if [ ! -d "$W/vfs/PS3_GAME" ]; then
    echo "play_macos.sh: WARNING: $W/vfs/PS3_GAME not found!" >&2
    echo "  Mount your MLB The Show 16 ISO and symlink PS3_GAME there, or the intro video will loop." >&2
fi

export W
# shellcheck source=ab/game_env.sh
source "$S/ab/game_env.sh"

# macOS / Metal overrides
unset SDL_VIDEODRIVER
mkdir -p "$W/msl_cache"
export PS3RECOMP_MSL_CACHE="${PS3RECOMP_MSL_CACHE:-$W/msl_cache}"
if [ -d "$HOME/Library/Application Support/rpcs3/dev_flash" ]; then
    export PS3_DEV_FLASH="${PS3_DEV_FLASH:-$HOME/Library/Application Support/rpcs3/dev_flash}"
fi
export PS3_ANISO="${PS3_ANISO:-16}"
export PS3_SHARPEN="${PS3_SHARPEN:-0.65}"
export PS3RECOMP_METAL_VSYNC="${PS3RECOMP_METAL_VSYNC:-1}"
export PS3RECOMP_RSX_WCB="${PS3RECOMP_RSX_WCB:-2}"
export PS3RECOMP_HUD="$HUD"
export PS3RECOMP_METAL_FPS="$HUD"

TS=$(date +%Y%m%d_%H%M%S)
LOG="$W/play_macos_$TS.log"

echo "[play_macos] exe=$EXE"
echo "[play_macos] elf=$ELF"
echo "[play_macos] vfs=$W/vfs"
echo "[play_macos] msl_cache=$PS3RECOMP_MSL_CACHE"
echo "[play_macos] log=$LOG"

exec "$EXE" "$ELF" 2>&1 | tee "$LOG"
