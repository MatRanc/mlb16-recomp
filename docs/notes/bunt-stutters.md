# Bunt-view stutters: frame dump on a slow disk, pipeline cache never saved, cold shader reads, lost SPU signal wakes

2026-11-28 night. `ps3recomp-soa` (`exp/item4-c690`) working tree + `tools/native_fill`. Harness:
`tools/ab/bunt_play.sh` (60 s of bunting, 1080p defaults). Stats are the bunting window only
(`[bunt] running bunt_play.py` + 2 s .. + 58 s), from the HUD frame-time CSV.

## What the freezes were

Every bunt run had several 0.3-4.7 s freezes inside the bunting window (clean baseline:
554 / 666 / 1135 ms). Three independent causes, found with the hitch timeline, `perf`
(`--user-callchains` is required: `perf_event_paranoid=2` refuses kernel callchains), and
`/proc/<tid>` sampling:

1. **The Vulkan pipeline cache was never saved.** The 14:36 change moved saves to clean
   shutdown, but closing the window ends the process with `exit(0)` from the quit thread
   (`libs/system/cellSysutil.c`, after the title's 3 s exit grace), so the backend shutdown, the
   only save site, never ran. The file stayed at its 17:53 state (before the 1080p switch), and
   every session recompiled its pipelines mid-play. Fix: `atexit(vk_pipe_cache_save_at_exit)` when
   the cache is created (`rsx_vulkan_backend.c`). The cache is internally synchronised and written
   to `.tmp` + rename, so saving while the walker still runs is safe. Verified: `... bytes saved`
   on every quit since.
2. **Shader disk-cache hits read cold from a slow SATA SSD.** `[pipe-timing] src=disk` lookups
   took 80-384 ms each in the bunt view (`/home` is a DRAM-less Kingston A400). The page-cache
   prefetch existed but only the async pipeline worker (`PS3RECOMP_PIPE_ASYNC`, off) ran it, and it
   stopped at 64 MB of a 234 MB cache. Fix: a background thread prefetches the whole cache when the
   disk cache opens (`rsx_shader_spirv.cpp`; cap 1 GiB, page cache only, the bytes are not kept;
   `PS3RECOMP_SHADER_CACHE_PREFETCH=0` skips it). Verified: `prefetched 5556 files, 234.2 MiB`
   during boot, no slow `src=disk` hits after.
3. **Lost SPURS task signal wakes, rescued only by a 1 s timed wait.** In a freeze the whole
   process went idle (perf: ~0.25 cores busy for 0.9 s), the walker parked on SPU-built command
   buffers, the c690 lanes and ppu main asleep; an SPU lane woke first, then everything resumed.
   `spu_taskset_wait_signal` waits on `s_sig_cv` with a 1 s timeout and re-checks the latched
   `CSTS_SIGNALLED` bit; the wake paths use a deliberately racy `s_parked` hint ("A missed entry
   costs one 1s poll timeout in the waiter"). Fix: the timed wait is now `PS3RECOMP_SPU_SIGNAL_POLL_MS`
   (default 2 ms, 1000 = old behaviour); the per-second log and `LBP_WS_DRAIN` run on wall time.
   The predicate is guest-latched, so polling more often is always correct; a missed wake now costs
   <= 2 ms. `test_spu_taskset_wake.c` 11/11 at 2 ms and at 1000 ms (incl. the must-stay-parked
   cases).

4. **The frame dump saturated the session disk.** With all of the above in, freezes of 0.16-1.8 s
   remained. Sampling `/proc/<tid>/syscall` of every thread every 20 ms through a run showed the
   real walker (the `rsx walker` thread that is mostly `R`; the async dump writer and other children
   inherit the name) in `D` inside `write(2, ...)` for a whole 1.8 s freeze, and in the shorter ones
   waiting on a heap futex while the dump writer sat in `D` in `rename()`. The harness dumps a 6 MB
   1080p `frame.ppm` every 10 frames (~25 MB/s; `play_windowed.sh`: every 30, ~8.7 MB/s) onto the
   DRAM-less SSD that also holds the ISO and the game log; under that load any write or lock behind
   a write blocked the render path. Fix (tools only): `MLB16_FRAME_PPM`, default
   `/dev/shm/mlb16_frame.ppm`, set in `tools/ab/common.sh` and used by every writer/reader
   (`bunt_play`, `ab_live`, `ball_in_play`, `start`, `shot`, `meter_lib`, `nav3`, `pitch_play`,
   `play_windowed`). One file replaced in place, so RAM use stays at one frame. The launcher's
   frame dump is opt-in and unchanged. **Measurements taken before this change ran with the dump on
   disk; compare new A/Bs only with runs after it.**

The ~930 ms freeze 9-22 s before bunting starts is the match intro -> batting transition
(load), not bunting.

## Measurements (single runs; same build family, bunting window)

| run | build | fps | p50 | p95 | p99 | freezes in window |
|---|---|---:|---:|---:|---:|---|
| `bunt_clean_1080p_20261128_193436` | before tonight | 37.89 | 25.0 | 33.0 | 38.0 | 554, 666, 1135 ms |
| `bunt_pc1_20261128_204123` | + native fill + cache save (cold cache) | 39.69 | 25.0 | 31.0 | 35.4 | 358 ms |
| `bunt_pc2_20261128_204411` | same, warm cache | 43.56 | 23.6 | 29.0 | 32.7 | 299, 178 ms |
| `bunt_pc3_20261128_204751` | + shader prefetch | 38.70 | 24.6 | 31.0 | 36.7 | 2699, 4693 ms (lost wakes) |
| `bunt_sig_20261128_210138` | + signal poll 2 ms | 43.34 | 22.4 | 30.0 | 33.9 | 340, 338 ms |
| `bunt_sys_20261128_210501` | same + /proc sampler (diagnostic) | 36.12 | 26.3 | 33.2 | 38.3 | 161, 387, 1824, 192 ms |
| `bunt_shm1_20261128_211000` | + frame dump in RAM | 40.10 | 25.3 | 31.9 | 37.3 | **none** |
| `bunt_shm2_20261128_211244` | same | 40.22 | 25.2 | 32.3 | 36.0 | **none** |
| `bunt_shm3_20261128_212410` | same | 41.90 | 24.6 | 29.6 | 34.6 | **none** |

Single runs per arm: fps moves +/-2-3 with which pitches and camera cuts a run gets, so read fps
loosely; the freeze column is the robust signal. Remaining long frames are boot and the match
intro -> batting load (~0.9 s at -13 s), both outside play.

## What is left: >= 40 ms frames in ball-in-play (6-13 per minute)

Not stalls. Runs with perf + the 35 ms hitch timeline (`bunt_ph_20261128_213401`) and the lane-barrier log
(`bunt_lane_20261128_214602`, `PS3RECOMP_LANE_DIAG=1`, a read-only hook in the lifted `func_009FAD08`):

* most spikes: ppu main 16-34 ms busy, walker 24-42 ms, SPU lanes *less* busy than in normal frames (2.5 vs 3.6
  lanes); event-only job modules (`c566497c7d03`, `96de5443c6f4`, `647a2bf49000`) appear;
* a few: ppu main runs 50-80 ms of game logic in one frame (event bursts);
* the lane barrier ppu main polls (`FUN_0006e8e0` -> `FUN_009fad08`, `usleep(200)`) clears in 5-10 ms; only 1-2 lanes
  take part. `SPURS_NO_IDLE_PROBE` unset = boot wedge (confirmed again);
* walker-wait attribution on the bunt trace (`captures/bunt_prof/walker_wait.md`): 9.4 ms/frame, 50 % job not yet
  pushed by the PPU, 35 % caught up with the PPU's put, 13 % resume lag, 1.6 % SPU compute.

So the producer is ppu main. Next levers are in `docs/plan.md` (F1 ppu main speed, F2 two frames in flight).
