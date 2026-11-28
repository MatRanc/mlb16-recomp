# Intro Video Bimodal Pacing Fix & Ball-in-Play Spike Automation (2026-11-28)

Verified on `ps3recomp-soa` (`exp/item4-c690`) + `build-soa` (`MyGameRecomp`, RTX 3060 Ti driver `620.70.06`, X11 windowed, `WCB=2`, `PS3RECOMP_HUD=1`).

## 1. Intro Video Bimodal Frametime Fix (`rsx_vulkan_backend.c`)

### Root Cause
- During the 30 fps Bink intro video (`t = 10–35 s`), `BinkSPU` runs `~5–6 ms` on every other 60 Hz vblank tick, so guest frame arrivals alternate `21.4 ms / 11.9 ms` around the exact `16.67 ms` mean.
- `vk_pace_frame_due()` used a **4:1 asymmetric EWMA** (`alpha = 4` downward vs `alpha = 16` upward). On alternating `11.9 / 21.4 ms` arrivals, its steady-state fixed point is `(4*11.9 + 21.4) / 5 = 13.80 ms` instead of `16.67 ms`, holding early frames only to `13.8 ms` and locking the display into a permanent **`13.8 / 19.5 ms`** bimodal split (`p10=13.0 ms, p90=20.7 ms`).

### Fix
- Replaced the asymmetric EWMA with a **symmetric `alpha = 16` EWMA** (clamping `>2x` outlier spikes to `2*iv`), reserving fast downward convergence (`alpha = 3`) for genuine framerate speedups (`>= 4` consecutive frames with `d < 0.75*iv`).
- Added gentle PLL phase bleed (`slack >> 4`) on `pace_due_us` so buffered display latency stays minimal (`~2.6 ms` median hold on intro) rather than random-walking up to `1.0*iv`.

### Live Verification (Intro Video `t = 15–30 s`, HUD CSV)
- **Before (`ab_live_final_soa_ab_20261128_141133`):** `p10=13.0–13.5 ms`, `p90=20.5–20.7 ms` (`7.1–7.7 ms` bimodal spread).
- **After Run 1 (`bip_pace_and_bip_20261128_142337`):** `p10=15.16–15.49 ms`, `p50=16.54–16.62 ms`, `p90=18.01–18.48 ms`, **`std=1.03–1.36 ms`** (`fliplog show_gap`: `16.66 ± 1.21 ms` across 951 flips).
- **After Run 2 (`bip_bip_nocachesave_20261128_143113`):** `p10=15.36–15.55 ms`, `p50=16.54–16.61 ms`, `p90=17.88–18.40 ms`, **`std=1.00–1.23 ms`**.

## 2. Automated Ball-in-Play Capture (`tools/ab/pitch_play.py`, `tools/ab/ball_in_play.sh`)

- Throws repeated middle-middle fastballs via closed-loop `PAD_FILE` + `frame.ppm` inspection: selects fastball (`0x8000` Square, with `0x4000` Cross fallback), then executes the 3 timed meter presses (start sweep -> far-left peak -> accuracy bar alignment) and captures `hitches.pstl` (`>= 60 ms`), `[walker-prof]`, `[fliplog]`, HUD CSV, and play contact sheets (`play_sheet.png`).
- **Run 1 (`bip_pace_and_bip`):** threw 5 pitches, put balls in play on Pitch #1 (fly ball to right field) and Pitch #2 (center field), and exposed **five `409–3,561 ms` freezes (`6.3 s` total)** mid-play.

## 3. Mid-Play Pipeline Cache Save Freeze Fix (`rsx_vulkan_backend.c`)

### Root Cause
- `hitches.pstl` showed every `409–3,561 ms` mid-play freeze occurred immediately after a `0.03–0.29 ms` `pipe.create` inside `rsx.drain`: `vk_pipe_create_done()` called `vk_pipe_cache_tick()` -> `vk_pipe_cache_save()` **synchronously on the RSX walker thread every 2 seconds**, serializing and writing the **8.2 MB** NVIDIA pipeline cache to disk right in the middle of live fly balls.

### Fix & Verification
- `vk_pipe_cache_tick()` now marks `s_pipe_cache_dirty = 1` with zero walker-thread work and saves cleanly on shutdown (`PS3RECOMP_VK_PIPELINE_CACHE_TICK=1` restores the old mid-run tick if ever needed).
- **Run 2 (`bip_bip_nocachesave_20261128_143113`):** all `pipe.create` cache-save freezes during active play dropped to **0** (`>50 ms` spikes dropped `176 -> 117`, `-34%`, `p90 48.39 -> 45.91 ms`). Remaining spikes in active play are first-time cold `glslang` shader compiles on brand-new camera/half-inning scenes (now cached on disk for subsequent runs) and one `1.02 s` scene-transition stall during a 1,728-job `DXTJob` texture burst (`t=123.87 s`).
