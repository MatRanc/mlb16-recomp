#!/usr/bin/env python3
"""Automated middle-middle fastball pitcher for MLB The Show 16.

Drives PAD_FILE (pad.txt) closed-loop from frame.ppm once nav3.py has reached
the pitch screen. Throws repeated middle-middle fastballs using the 3-press
pitching meter (select fastball -> start meter -> far-left peak -> accuracy
bar alignment) so the CPU batter puts balls in play, letting us capture and
profile intense fielding/camera-pan frametime spikes.

Usage:
    pitch_play.py <out_dir> [duration_secs]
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
REFDIR = os.environ.get("REF_DIR", f"{S}/ref")

# PS3 button masks (matching nav3.py / cellPad.c)
BTN_CROSS = 0x4000
BTN_SQUARE = 0x8000
BTN_CIRCLE = 0x2000

# Sweep timings slightly across pitches to stay locked on even if live FPS shifts
# between 35 and 50 fps. Defaults target ~42-45 fps meter sweep cadence.
T_LEFT_SCHEDULE = [
    float(x) for x in os.environ.get("PITCH_T_LEFT", "0.58,0.64,0.52,0.70").split(",")
]
T_ACC_SCHEDULE = [
    float(x) for x in os.environ.get("PITCH_T_ACC", "0.42,0.46,0.38,0.50").split(",")
]
PITCH_BTN = int(os.environ.get("PITCH_BTN", f"0x{BTN_SQUARE:04X}"), 0)


def load_ref(name):
    p = os.path.join(REFDIR, name)
    return Image.open(p).convert("L").resize((640, 360)) if os.path.isfile(p) else None


PITCH_WAIT = load_ref("pitch_wait.png")
PITCH_METERS = [
    load_ref(n)
    for n in sorted(os.listdir(REFDIR))
    if n.startswith("pitch_meter") and n.endswith(".png")
]
PITCH_METERS = [im for im in PITCH_METERS if im is not None]


def grab_frame(save_path=None):
    src = FRAME_PPM
    tmp = os.path.join(W, "pitch_play.ppm")
    for _ in range(4):
        try:
            shutil.copy(src, tmp)
            rgb = Image.open(tmp).convert("RGB").resize((640, 360))
            if save_path:
                rgb.save(save_path)
            return rgb.convert("L")
        except Exception:
            time.sleep(0.05)
    return None


def luma_diff(a, b, box=None):
    if a is None or b is None:
        return 999.0
    if box:
        a, b = a.crop(box), b.crop(box)
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def is_pitch_wait(img):
    return PITCH_WAIT is not None and luma_diff(img, PITCH_WAIT, (380, 100, 500, 200)) < 28.0


def is_pitch_meter(img):
    return any(luma_diff(img, r, (370, 95, 395, 120)) < 32.0 for r in PITCH_METERS)


def is_pitch_cam(img):
    if img is None:
        return False
    if is_pitch_wait(img) or is_pitch_meter(img):
        return True
    return bool(PITCH_METERS) and luma_diff(img, PITCH_METERS[0], (150, 210, 470, 330)) < 55.0


def press(mask, polls=4):
    with open(os.path.join(W, "pad.txt"), "w") as f:
        f.write(f"0x{mask:04X} {polls}\n")


def log(msg):
    ts = time.strftime("%H:%M:%S")
    print(f"{ts} [pitch_play] {msg}", flush=True)


def main():
    out_dir = sys.argv[1]
    duration = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    os.makedirs(out_dir, exist_ok=True)
    marks_path = os.path.join(out_dir, "pitch_events.txt")
    t_start = time.time()
    t_end = t_start + duration
    pitch_num = 0
    bip_count = 0
    last_shot = 0.0

    def maybe_shot(tag="scene"):
        nonlocal last_shot
        now = time.time()
        if now - last_shot >= 1.5:
            last_shot = now
            p = os.path.join(out_dir, f"{tag}_{int(now * 1000)}.png")
            return grab_frame(p)
        return grab_frame()

    def record_event(kind, detail=""):
        now = time.time()
        with open(marks_path, "a") as f:
            f.write(f"{now:.3f} {now - t_start:.2f} {kind} {detail}\n")

    log(f"starting middle-middle fastball loop for {duration:.0f}s (btn=0x{PITCH_BTN:04X})")

    while time.time() < t_end:
        img = maybe_shot()
        if img is None:
            time.sleep(0.2)
            continue

        # 1. If we're not on the pitch camera (between batters, replay, or batting),
        #    wait briefly or nudge with X if idle > 2.5s.
        if not is_pitch_cam(img):
            non_cam_t0 = time.time()
            while time.time() < t_end:
                img = maybe_shot()
                if is_pitch_cam(img):
                    break
                if time.time() - non_cam_t0 > 2.5:
                    press(BTN_CROSS, 4)
                    log("nudge X (cutscene/batting/replay)")
                    non_cam_t0 = time.time()
                time.sleep(0.35)
            continue

        # 2. On pitch camera: ensure fastball is selected so the pitching meter is up.
        if not is_pitch_meter(img):
            # Give the pitch-selection overlay a brief moment to accept input after a play ends.
            time.sleep(0.35)
            press(PITCH_BTN, 6)
            log(f"pitch #{pitch_num + 1}: select fastball (0x{PITCH_BTN:04X})")
            t_wait = time.time()
            meter_up = False
            while time.time() - t_wait < 2.0 and time.time() < t_end:
                time.sleep(0.2)
                img = grab_frame()
                if is_pitch_meter(img):
                    meter_up = True
                    break
            if not meter_up:
                # Fallback to primary pitch (Cross) in case pitcher's 4SFB is on X
                press(BTN_CROSS, 6)
                log(f"pitch #{pitch_num + 1}: fallback select X")
                time.sleep(0.7)
                img = grab_frame()
                if not is_pitch_meter(img):
                    continue

        # 3. Pitching meter is up with default middle-middle aim: execute the 3 timed presses!
        t_left = T_LEFT_SCHEDULE[pitch_num % len(T_LEFT_SCHEDULE)]
        t_acc = T_ACC_SCHEDULE[pitch_num % len(T_ACC_SCHEDULE)]
        pitch_num += 1
        record_event("PITCH_START", f"n={pitch_num} t_left={t_left:.2f} t_acc={t_acc:.2f}")
        log(f"pitch #{pitch_num}: meter start -> wait {t_left:.2f}s (far left) -> wait {t_acc:.2f}s (accuracy)")

        # Press A: start meter sweeping left
        press(BTN_CROSS, 3)
        time.sleep(t_left)
        # Press B: stop meter at far left (peak velocity)
        press(BTN_CROSS, 3)
        time.sleep(t_acc)
        # Press C: hit accuracy bar alignment (middle-middle strike!)
        press(BTN_CROSS, 3)
        t_throw = time.time()
        record_event("PITCH_RELEASE", f"n={pitch_num}")

        # 4. Watch the pitch + potential ball in play!
        #    Save higher-frequency shots (every 0.6s) during the active play window.
        left_cam_at = None
        bip_logged = False
        while time.time() - t_throw < 11.0 and time.time() < t_end:
            now = time.time()
            shot_p = os.path.join(out_dir, f"play_p{pitch_num:02d}_{int((now - t_throw) * 1000):05d}.png")
            img = grab_frame(shot_p if (now - last_shot >= 0.7) else None)
            if now - last_shot >= 0.7:
                last_shot = now
            on_cam = is_pitch_cam(img)
            if not on_cam:
                if left_cam_at is None:
                    left_cam_at = now
                elif not bip_logged and (now - left_cam_at >= 1.2):
                    bip_logged = True
                    bip_count += 1
                    log(f"pitch #{pitch_num}: BALL IN PLAY / camera switch! (bip #{bip_count})")
                    record_event("BALL_IN_PLAY", f"n={pitch_num} bip={bip_count}")
            else:
                # Returned to pitch camera after pitch completed (strike/ball/play finished)
                if now - t_throw >= 3.2 and (left_cam_at is None or now - left_cam_at >= 2.0):
                    break
            time.sleep(0.25)

    log(f"done: threw {pitch_num} pitches, detected {bip_count} balls-in-play/camera switches")
    record_event("DONE", f"pitches={pitch_num} bip={bip_count}")


if __name__ == "__main__":
    main()
