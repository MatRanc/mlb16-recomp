#!/bin/bash
# Automated intro-video pacing + active ball-in-play spike capture.
#
# Launches MLB 16 windowed with standard game_env.sh defaults, lets the intro
# video play for BOOT seconds (capturing full flip-log + HUD CSV frametimes),
# navigates to the pitch screen via nav3.py, then runs pitch_play.py to throw
# repeated middle-middle fastballs so the batter puts balls in play.
#
# Usage:
#   TAG=bip_run PLAY_SECS=75 ./ball_in_play.sh
set -u
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$S/common.sh"

TAG=${TAG:-bip}
BOOT=${BOOT:-35}
PLAY_SECS=${PLAY_SECS:-75}
WCB=${WCB:-2}
VIDEODRIVER=${VIDEODRIVER:-x11}
LIMIT=${LIMIT:-420}

TS=$(date +%Y%m%d_%H%M%S)
OUT="$W/bip_${TAG}_${TS}"
LOG="$W/bip_${TAG}_${TS}.log"
mkdir -p "$OUT"

EXE="$W/$MLB16_BUILD/$MLB16_BIN"
ELF="$MLB16_EBOOT"

log() { printf '%s [bip] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$LOG"; }

if pgrep -x "$MLB16_BIN" >/dev/null 2>&1; then
    log "STOP: $MLB16_BIN is already running"
    exit 2
fi
[ -x "$EXE" ] || { log "STOP: missing binary $EXE"; exit 2; }
[ -f "$ELF" ] || { log "STOP: missing ELF $ELF"; exit 2; }

. "$S/game_env.sh"
export PAD_FILE="$W/pad.txt"
export SDL_VIDEODRIVER="$VIDEODRIVER"
export PS3RECOMP_PIPE_TIMING=1
export PS3RECOMP_FLIP_LOG=1
export PS3RECOMP_HUD=1
export PS3RECOMP_HUD_CSV="$OUT"
export PS3RECOMP_TIMELINE="$OUT/hitches.pstl"
export PS3RECOMP_TIMELINE_HITCH_US="${PS3RECOMP_TIMELINE_HITCH_US:-60000}"
export PS3RECOMP_TIMELINE_RING_MB=16
export PS3RECOMP_TIMELINE_FLUSH_MB=2
export PS3RECOMP_VK_DUMP="${MLB16_FRAME_PPM:-/dev/shm/mlb16_frame.ppm}"
export PS3RECOMP_VK_DUMP_EVERY="${PS3RECOMP_VK_DUMP_EVERY:-5}"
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
        sleep 2
        kill -KILL "$GPID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

log "waiting ${BOOT}s for boot + intro video..."
sleep "$BOOT"
kill -0 "$GPID" 2>/dev/null || { log "ERROR: game exited during boot"; exit 3; }

log "navigating menus to match load..."
NAV_HOME=1 NAV_FAST=1 python3 "$S/nav3.py" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
[ "$rc" = 0 ] || { log "ERROR: nav3 menus failed (rc=$rc)"; exit 4; }

log "navigating pregame cinematics to pitch screen..."
NAV_FAST=1 python3 "$S/nav3.py" --to-pitch 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" != 0 ] && [ "$rc" != 10 ]; then
    log "ERROR: nav3 --to-pitch failed (rc=$rc)"
    exit 5
fi

log "pitch screen reached; running pitch_play.py for ${PLAY_SECS}s..."
python3 "$S/pitch_play.py" "$OUT" "$PLAY_SECS" 2>&1 | tee -a "$LOG"

log "stopping game cleanly..."
kill -INT "$GPID" 2>/dev/null || true
wait "$GPID" 2>/dev/null || true

log "done; log=$LOG out=$OUT"
