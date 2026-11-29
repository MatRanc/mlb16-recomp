#!/bin/bash
# Automated bunt-in-play + wide-stadium + eye/face verification capture.
#
# Selects the AWAY team (NYM) via nav3.py so we bat immediately in the top of
# the 1st inning, skips pregame cinematics, then runs bunt_play.py which holds
# Triangle (0x1000) continuously to bunt pitches into play and capture full-res
# screenshots + frametime CSV + [hitch] diagnostics.
#
# Usage:
#   TAG=bunt_test PLAY_SECS=75 bash tools/ab/bunt_play.sh
set -u
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$S/common.sh"

TAG=${TAG:-bunt}
BOOT=${BOOT:-10}   # nav3 skips the intro video with X (cinematic step); a long fixed wait let the title time out into the attract game
PLAY_SECS=${PLAY_SECS:-75}
WCB=${WCB:-2}
VIDEODRIVER=${VIDEODRIVER:-x11}
LIMIT=${LIMIT:-420}

TS=$(date +%Y%m%d_%H%M%S)
OUT="$W/bunt_${TAG}_${TS}"
LOG="$W/bunt_${TAG}_${TS}.log"
mkdir -p "$OUT"

EXE="$W/$MLB16_BUILD/$MLB16_BIN"
ELF="$MLB16_EBOOT"

log() { printf '%s [bunt] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$LOG"; }

# Note: MyGameRecomp renames its main thread to "ppu main" via prctl, so
# pgrep -x misses it; match the full binary path instead.
if pgrep -f "$EXE" >/dev/null 2>&1; then
    log "STOP: $MLB16_BIN is already running (check 'pgrep -af MyGameRecomp')"
    exit 2
fi
[ -x "$EXE" ] || { log "STOP: missing binary $EXE"; exit 2; }
[ -f "$ELF" ] || { log "STOP: missing ELF $ELF"; exit 2; }

HITCH_DIAG_OVERRIDE="${PS3RECOMP_HITCH_DIAG:-50}"
. "$S/game_env.sh"
export PAD_FILE="$W/pad.txt"
export SDL_VIDEODRIVER="$VIDEODRIVER"
export PS3RECOMP_PIPE_TIMING=1
export PS3RECOMP_FLIP_LOG=1
export PS3RECOMP_HUD=1
export PS3RECOMP_HUD_CSV="$OUT"
export PS3RECOMP_HITCH_DIAG="$HITCH_DIAG_OVERRIDE"
export PS3RECOMP_TIMELINE="$OUT/hitches.pstl"
export PS3RECOMP_TIMELINE_HITCH_US="${PS3RECOMP_TIMELINE_HITCH_US:-60000}"
export PS3RECOMP_TIMELINE_RING_MB=16
export PS3RECOMP_TIMELINE_FLUSH_MB=2
export PS3RECOMP_VK_DUMP="${MLB16_FRAME_PPM:-/dev/shm/mlb16_frame.ppm}"
export PS3RECOMP_VK_DUMP_EVERY="${PS3RECOMP_VK_DUMP_EVERY:-10}"
[ "$WCB" != 0 ] && export PS3RECOMP_RSX_WCB="$WCB"

rm -f "${MLB16_FRAME_PPM:-/dev/shm/mlb16_frame.ppm}"
: > "$W/pad.txt"
: > "$LOG"

log "start tag=$TAG build=$MLB16_BUILD boot=${BOOT}s play=${PLAY_SECS}s out=$OUT"

timeout --signal=INT --kill-after=15 "$LIMIT" "$EXE" "$ELF" >> "$LOG" 2>&1 &
GPID=$!

cleanup() {
    if kill -0 "$GPID" 2>/dev/null; then
        kill -INT "$GPID" 2>/dev/null || true
        for _ in $(seq 1 30); do
            kill -0 "$GPID" 2>/dev/null || break
            sleep 0.2
        done
        kill -9 "$GPID" 2>/dev/null || true
    fi
    : > "$W/pad.txt"
}
trap cleanup EXIT

log "waiting ${BOOT}s for boot (nav3 skips the intro with X)..."
sleep "$BOOT"

log "navigating menus (AWAY team -> batting top of 1st)..."
if ! NAV_AWAY=1 NAV_FAST=1 SCENE_DIR="$OUT" python3 "$S/nav3.py" 2>&1 | tee -a "$LOG"; then
    log "STOP: nav3.py failed"
    exit 1
fi

log "navigating pregame cinematics to batting screen..."
NAV_FAST=1 SCENE_DIR="$OUT" python3 "$S/nav3.py" --to-pitch 2>&1 | tee -a "$LOG"
RC=$?
if [ "$RC" -ne 0 ] && [ "$RC" -ne 10 ]; then
    log "WARN: --to-pitch returned $RC (batting camera may differ slightly from pitch ref); proceeding to bunt_play.py"
fi

log "running bunt_play.py for ${PLAY_SECS}s..."
python3 "$S/bunt_play.py" "$OUT" "$PLAY_SECS" 2>&1 | tee -a "$LOG"

log "stopping game cleanly..."
cleanup
trap - EXIT
log "done; log=$LOG out=$OUT"
