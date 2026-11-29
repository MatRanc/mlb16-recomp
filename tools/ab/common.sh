# shellcheck shell=bash
# Shared defaults for the MLB 16 helper scripts. Source this file, do not run it.
#
# Defaults reproduce the user's existing layout: this repo and recomp-work are
# siblings, the decrypted EBOOT sits beside them, the ISO is mounted where the
# disc auto-mounts on Fedora, and the ps3recomp checkout is ps3recomp-soa (the
# dev branch worktree; build-soa is its game build).
# Override any of them in the environment for another machine.

MLB16_AB_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
MLB16_REPO_DIR=$(cd "$MLB16_AB_DIR/../.." && pwd)
MLB16_WORK=${MLB16_WORK:-$(cd "$MLB16_REPO_DIR/.." && pwd)/recomp-work}
MLB16_ROOT=${MLB16_ROOT:-$(cd "$MLB16_WORK/.." && pwd)}
MLB16_EBOOT=${MLB16_EBOOT:-$MLB16_ROOT/EBOOT.elf}
MLB16_ISO_MOUNT=${MLB16_ISO_MOUNT:-/run/media/$USER/PS3VOLUME/PS3_GAME}
MLB16_PS3RECOMP=${MLB16_PS3RECOMP:-${PS3RECOMP_DIR:-$MLB16_ROOT/ps3recomp-soa}}
MLB16_BUILD=${MLB16_BUILD:-${BUILD:-build-soa}}
MLB16_BIN=${MLB16_BIN:-MyGameRecomp}

W=$MLB16_WORK
# The frame dump (PS3RECOMP_VK_DUMP) lives in RAM. A 1080p PPM every 10-30
# frames is 8-25 MB/s; on the session disk (a DRAM-less SATA SSD that also holds
# the ISO) that write load stalled the walker for 0.3-1.8 s at a time
# (docs/notes/bunt-stutters.md). One file, replaced in place, so it never grows.
MLB16_FRAME_PPM=${MLB16_FRAME_PPM:-/dev/shm/mlb16_frame.ppm}
export MLB16_FRAME_PPM
S=$MLB16_AB_DIR
# Screen references for nav3.py / meter_lib.sh are game screenshots and are not
# committed: use tools/ab/ref if it exists, else recomp-work/ab-tools/ref.
if [ -z "${REF_DIR:-}" ]; then
    if [ -d "$S/ref" ]; then REF_DIR=$S/ref; else REF_DIR=$MLB16_WORK/ab-tools/ref; fi
fi
export REF_DIR

export MLB16_WORK MLB16_ROOT MLB16_EBOOT MLB16_ISO_MOUNT MLB16_PS3RECOMP
export MLB16_BUILD MLB16_BIN
