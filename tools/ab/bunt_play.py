#!/usr/bin/env python3
"""Automated bunt-in-play driver for MLB The Show 16.

Used after nav3.py (with NAV_AWAY=1 so we bat top of the 1st immediately)
reaches live play. Continuously holds Triangle (0x1000) to square around and
bunt every pitch into play — reliably triggering infield charges, baserunning,
wide-stadium cameras, and inning transitions to stress-test frametimes and
capture close-up screenshots of batter, umpire, and pitcher.

Usage:
    bunt_play.py <out_dir> [duration_secs]
"""
import os
import shutil
import sys
import time
from PIL import Image, ImageChops, ImageStat

S = os.environ.get("MLB16_AB_DIR") or os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(S))
W = os.environ.get("MLB16_WORK") or os.path.join(os.path.dirname(REPO), "recomp-work")
# frame dump in RAM (docs/notes/bunt-stutters.md); tools/ab/common.sh sets the same default
FRAME_PPM = os.environ.get("MLB16_FRAME_PPM") or "/dev/shm/mlb16_frame.ppm"

BTN_TRIANGLE = 0x1000
BTN_CROSS = 0x4000


def pad_set(mask):
    p = os.environ.get("PAD_FILE", os.path.join(W, "pad.txt"))
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        f.write(f"0x{mask:04X}\n" if mask else "")
    os.replace(tmp, p)


def grab_frame(save_path=None):
    src = FRAME_PPM
    tmp = os.path.join(W, "bunt_play.ppm")
    for _ in range(4):
        try:
            shutil.copy(src, tmp)
            rgb = Image.open(tmp).convert("RGB")
            if save_path:
                rgb.save(save_path)
            return rgb.resize((640, 360)).convert("L")
        except Exception:
            time.sleep(0.05)
    return None


def luma_diff(a, b):
    if a is None or b is None:
        return 999.0
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def main():
    if len(sys.argv) < 2:
        print("usage: bunt_play.py <out_dir> [duration_secs]", file=sys.stderr)
        sys.exit(2)
    out_dir = sys.argv[1]
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 75.0
    os.makedirs(out_dir, exist_ok=True)

    t0 = time.time()
    prev = grab_frame(os.path.join(out_dir, "bunt_000_start.png"))
    last_shot = t0
    last_x = t0
    cuts = 0
    shot_idx = 1

    print(f"{time.strftime('%H:%M:%S')} [bunt_play] holding Triangle (0x1000) for {dur:.0f}s", flush=True)
    try:
        while time.time() - t0 < dur:
            # Hold Triangle to square around for a bunt.
            pad_set(BTN_TRIANGLE)
            time.sleep(0.35)
            cur = grab_frame()
            now = time.time()
            diff = luma_diff(cur, prev)
            if diff > 22.0 and now - last_shot >= 1.8:
                cuts += 1
                fn = os.path.join(out_dir, f"bunt_{shot_idx:03d}_{int((now - t0) * 1000):05d}.png")
                grab_frame(fn)
                shot_idx += 1
                last_shot = now
                print(f"{time.strftime('%H:%M:%S')} [bunt_play] camera switch / bunt in play #{cuts} (diff={diff:.1f})", flush=True)
            elif now - last_shot >= 8.0:
                fn = os.path.join(out_dir, f"bunt_{shot_idx:03d}_{int((now - t0) * 1000):05d}.png")
                grab_frame(fn)
                shot_idx += 1
                last_shot = now
            # Periodically tap X briefly if stuck in a replay/cutscene/inning banner
            if now - last_x >= 6.0:
                pad_set(BTN_CROSS)
                time.sleep(0.18)
                pad_set(BTN_TRIANGLE)
                last_x = now
            if cur is not None:
                prev = cur
    finally:
        pad_set(0)
    print(f"{time.strftime('%H:%M:%S')} [bunt_play] done: {cuts} camera switches / balls in play, {shot_idx} full-res PNGs", flush=True)


if __name__ == "__main__":
    main()
