# Plan history (snapshot of docs/plan.md, 2026-12-01)

Full text of the plan before it was cleaned up: completed work, measurements, baselines and dropped items.
Not maintained. The current plan is [../plan.md](../plan.md).

---

# Plan: road to 60 fps

**This is the main plan and todo list.** Work the checklist in order and update it alongside measurements. Detailed frame attribution lives in [`critical-path.md`](critical-path.md); older history is in [`targets-and-backlog.md`](targets-and-backlog.md).

## Current Status (2026-11-28, `build-soa`, Pitch Meter)

After finishing **Item 2**, **Item 3**, **Item 4 Stage 2** (`0xD080+0xDB58`, `0xF520`, `0x6D68`), SPU dispatch/coherency fast paths, and RSX walker UBO/fingerprint opts (see [`notes/item4-cull-unpack-coherency.md`](../notes/item4-cull-unpack-coherency.md)):

| Metric | Nov 6 (`build-depth`) | Nov 17 post-Item 3 (`build-soa`) | Nov 28 (`build-soa`, `exp/item4-c690`) | Source |
|---|---:|---:|---:|---|
| Pitch meter FPS (paired A/B, `SCENE_SHOTS=1`) | `~34.5-35.0` fps | `38.86` -> `40.26` (`+1.40` fps) | **`37.43` -> `41.96 ± 0.52` fps (`+4.53 ± 1.30` fps, `std=0.33`)** | `ab_live_final_soa_ab_20261128_141133` (N=4) |
| Pitch meter FPS (`measure_fast.sh`, `SCENE_SHOTS=0`) | `~35` fps | `40.68-42.00` fps | **`44.95-45.47` fps** (`0` frozen s) | `ab_live_perf_v2`, `ab_live_fast_20261128_172851` |
| Active play / ball-in-play (75 s, 720p) | — | `27.87` fps (`p99 261.9` ms) | **`36.39` fps (`+30.7%`), `p95 46.3` / `p99 52.0` ms, `>=50ms: 49`** | `bip_bip_20261128_173244` |
| Active play / ball-in-play (75 s, **1080p + 16× AF + CAS + GPU `depth_as_color`**) | — | — | **`34.76` fps, `p95 37.05` ms (`-20%`), `p99 48.56` ms, `>=50ms: 24` (`-51%`)** | `bip_1080p_dac_20261128_183103` |
| Bunt-in-play stress, clean machine (60 s, 1080p vs 720p) | — | — | **1080p `38.59` fps (`p95 32.8`, `p99 38.0` ms, `>=60ms: 10`) vs 720p `39.59` fps (`p99 38.5` ms, `>=60ms: 8`)** | `bunt_clean_1080p_20261128_193436`, `bunt_clean_720p_20261128_193732` |
| Walker `bind` / `pipe_p95` / `tex_p95` (play) | — | `0.44` / `15.73` / `116.9` ms | **`0.21` (`-52%`) / `11.03` (`-30%`) / `59.2` ms (`-49%`)** | `ab_live_perf_v3_db58`, `bip_bip_20261128_173244` |
| Intro video pacing (`t=12-32s`) | — | bimodal `13.0 / 20.7` ms | **unimodal `16.5-16.8` ms (`60.9` fps)** | `bip_bip_20261128_173244` |
| Live shadow verification (`SOA=2`) | — | `20.1M` (`0x7998/8160`) | **`15.44M` checks, `mismatch=0`** (`d080 100%`, `f520 100%`, `6d68 99.94%`) | `ab_live_shadow_final_20261128_140724` |

**Takeaway:** Item 3 cut walker vertex fetch (`-3 ms`) and shrunk the RSX walker behind SPU+PPU production (`wait > walker`). Nearly three quarters of all CPU cycles (`73.30%`) are now in SPU worker threads (`spurs pm`), so accelerating `c690` + SPU dispatch/runtime is the primary unlock before multi-threaded walker split or main-thread optimization can translate into large FPS gains.

## Completed

- [x] **Item 2 — SPU flat dispatch, coherence holders & inline store cleanup** (`ps3recomp-soa` `1d3e7b91`, `exp/item2`):
  - Flat `(image, variant, lsa>>2)` SPU dispatch table (`spu_channels.c`), per-line coherence refcount bitmap (`spu_coherency.c`), compile-out of `PS3RECOMP_STORE_DIAG` globals (`ppu_memory.h`).
  - Verified live on pitch meter (`39.3-39.9` fps in `ab_live_item2_test`).
- [x] **Item 3 — Direct SSBO vertex pulling & descriptor cache** (`ps3recomp-soa` `b1dbf448`, `exp/item3-direct-vtx`):
  - Switched `rsx_vp_decompiler.{h,c}` to `rsx_raw_vb` SSBO vertex pulling (96B push constants, modes 0-4) and removed the `vtx_unpack.comp` compute prepass.
  - Added AVX2 index bswap + `eng_try_raw_pull_span` in `rsx_draw_engine.c` and per-batch `vk_desc_cache` + dynamic UBO offsets in `rsx_vulkan_backend.c`.
  - Offline `replay_rsx_engine`: `mcap` `30.32 -> 26.91` ms (`draw 13.92 -> 11.61` ms); `walker_replay_fixed` (`fetch 11.84 -> 9.76` ms, `draw 19.38 -> 15.59` ms). Live fetch `4.20 -> 1.16-1.53` ms; `34/34` video fixtures, `67/67` SPIR-V tests, `3/3` CTests.
- [x] **Native Linux Vulkan HUD & `IMMEDIATE` present** (`ps3recomp-soa` `a660cee2`, `exp/item4-c690` + `mlb16-recomp` `main`):
  - Added in-process `PS3RECOMP_HUD=1` (`275x130` 30 Hz RGBA overlay + `PS3RECOMP_HUD_CSV`) in `libs/video/rsx_hud.h` + `rsx_vulkan_backend.c`, plus `PS3RECOMP_VK_PRESENT_MODE=immediate`; switched `play_windowed.sh`, `ab_live.sh`, and `mlb16_launcher.py` off external MangoHud by default.
  - Verified on `item3_hudcap`: `185 s`, `0` frozen seconds, **`max vkQueuePresentKHR = 3 ms`** (prior `300-2800 ms` present spikes only occurred with external `mangohud=1` + `SCENE_SHOTS=1`). *Needs one quick visual screenshot verify of the on-screen HUD.*
- [x] **Item 4 (Stage 1 + output writers)** (`ps3recomp-soa` `791a26cd`, `c3457bf5`, `def62bbd`, `exp/item4-c690`):
  - Live-verified normals/tangents `0xFA20/FA58/FCB8/FDA0` (`2.4-16.3x` offline on approx twin, `266,240` live shadow calls `0` diffs) and output writers `0x7998/0x8160` (`2.44-4.68x` / `1.97-2.80x` offline vs hardware-`cflts` lifted baseline, `20,164,608` shadow calls `0` diffs).
  - Replaced 15-op software `cflts` bit-twiddling with 4-op hardware `_mm_cvttps_epi32` / `_mm256_cvttps_epi32` in `out_cflts256_142`, `native_cflts256` (`0x7C18`), and constant `127 <= i8 <= 173` `spu_cflts` (`spu_helpers.h`): `0` diffs across all `2^32` float32 inputs (IEEE + FTZ), `spu_float_exact` pass (`1/1`), `0x8160` native `0.31-0.41 us`.
  - Captured 4 real pitch-meter corpus samples each for all 17 hot `c690` functions (`recomp-work/captures/c690_fn_corpus/`) and added `--fn` dirty-page harness in `test_native_soa.c`.

- [x] **Item 4 (Stage 2: Cull + RLE + Unpack), SPU Runtime & RSX Walker Fast Paths** (`ps3recomp-soa`, `exp/item4-c690`, 2026-11-28, [`notes/item4-cull-unpack-coherency.md`](../notes/item4-cull-unpack-coherency.md)):
  - Added AVX2 native `0xD080+0xDB58` cull + vertex compaction (`2.71-2.88x` approx, `0` fallbacks), `0xF520` RLE (`3.26-7.16x`), and `0x6D68` 256-bit vertex unpack (`1.43x` approx, `99.94%` hit): `0` diffs across all 3 float twins and `15,437,824` live shadow checks (`mismatch=0`).
  - Added `spu_lifted_lookup_fast()`, inline PM fast path, `spu_drain_call` fast return, O(1) `s_coh_slots[256]` + lock-free `GETLLAR` re-reservation fast path (`spu_coherency.c`), zero-staging VS/PS UBO copies (`bind -52%`), and 64-bit pipeline fingerprint hashing (`pipe -16%`).
  - Live paired A/B (`ab_live_final_soa_ab`, N=4, `SCENE_SHOTS=1`): `37.43 -> 41.96 ± 0.52 fps` (`+4.53 ± 1.30 fps`, `std=0.33`, `0` frozen seconds over `248 s`, 43-frame visual sheet clean); `measure_fast.sh` up to `45.47 fps`.

- [x] **Intro Video Bimodal Pacing Fix, Mid-Play Pipeline Cache Freeze Fix & Ball-in-Play Automation** (`ps3recomp-soa` `5f0946b7`, `exp/item4-c690` + `mlb16-recomp` `7d5ca6f`, 2026-11-28, [`notes/intro-pacing-and-ball-in-play.md`](../notes/intro-pacing-and-ball-in-play.md)):
  - Fixed 4:1 asymmetric EWMA bias in `vk_pace_frame_due()` (`rsx_vulkan_backend.c`) with symmetric `alpha=16` EWMA (4-frame streak gate for downward snap) + gentle PLL phase bleed (`slack >> 4`); intro video `p10..p90` tightened from `13.0..20.7 ms` to `15.4..18.0 ms` (`std=1.00-1.23 ms`).
  - Added closed-loop middle-middle fastball pitcher (`tools/ab/pitch_play.py` + `tools/ab/ball_in_play.sh`) to put balls in play and capture active-play hitches (`hitches.pstl`, `>=60 ms`).
  - Eliminated `409-3,561 ms` mid-play freezes (`6.3 s` total in 75 s of play) caused by `vk_pipe_cache_tick()` calling `vk_pipe_cache_save()` (8.2 MB NVIDIA cache write) synchronously on the RSX walker thread every 2 s (`>50 ms` spikes `-34%`: `176 -> 117`).

- [x] **Active-Play RSX Walker Overhaul & `v0.20.0` Backports** (`ps3recomp-soa` `exp/item4-c690` + `mlb16-recomp` `main`, 2026-11-28):
  - Backported upstream `v0.20.0` `#782` (`SET_BLEND_COLOR` + constant blend factors) and `#822` (Windows `lwmutex` FIFO fairness).
  - Enabled `ENG_TEXCACHE=1` (4096 cache), `ENG_TARGET_BLOOM=1`, `ENG_TEXMEMO_LOCAL=1`, `VK_VIEW_MEMO=1`, `VK_BATCH_CREATES=1`, and `ENG_ANISO=1` in `game_env.sh`; raised `ENG_MAX_SURFACES` `64 -> 256` and `ENG_MAX_ZDEPTHS` `64 -> 128` (zero stuck evictions).
  - Batched `vk_cube_rt_copy()` into the open Vulkan draw batch, added O(1) surface/depth lookup tables, removed per-asset VRAM offsets/sizes from `eng_pipe_hash_texture_state()`, added `vp_wgen`, and resolved `eng_guest_programs()` once per draw: active play `27.87 -> 36.43 fps` (**`+30.7%`**), `p99 261.9 -> 50.5 ms` (**`-80.7%`**).

- [x] **1080p+ Resolution Scaling, 16× AF, FidelityFX CAS, GPU `depth_as_color`, Eye/Ear Pin-Hole Fix & Hitch Flight Recorder** (`ps3recomp-soa` `exp/item4-c690` + `mlb16-recomp` `main`, 2026-11-28):
  - Added `PS3RECOMP_RES_SCALE` (default `150` = 1080p, `200` = 1440p, `300` = 4K) + smooth `rsx_fp_apply_wpos_scale()`, `PS3RECOMP_ENG_ANISO=16` forced 16× AF, and `PS3RECOMP_VK_SHARP=65` AMD FidelityFX CAS sharpening on present.
  - Implemented Vulkan GPU `vk_eng_depth_as_color` (batched `D32_SFLOAT -> A8R8G8B8 / DEPTH16` pass), eliminating `15-29 ms` depth readback stalls and fixing 1080p cinematic DOF alignment.
  - Added `PS3RECOMP_C690_NO_SUBPIXEL_CULL=1` (2× half-pixel cull grid in AVX2 `0xD080`, 0 extra SIMD instructions), eliminating eye/ear/cap pin-holes cleanly without occluder artifacts or full-cull-bypass FPS loss.
  - Added `PS3RECOMP_HITCH_DIAG=<ms>` zero-overhead-when-smooth per-frame hitch flight recorder in `rsx_draw_engine.c`.
  - Measured 75 s active play at 1080p (`bip_1080p_dac_20261128_183103`): `34.76 fps`, `p95 37.05 ms` (`-20%` vs 720p), `p99 48.56 ms`, `>=50 ms` hitches cut 51% (`49 -> 24`); visuals verified spotless.

- [x] **Bunt-in-Play Automation, Full Eye/Head Fix & Engine/Vulkan/WCB Stall Overhaul** (`ps3recomp-soa` `exp/item4-c690` + `mlb16-recomp` `main`, 2026-11-28):
  - Added automated bunt-in-play stress harness (`tools/ab/bunt_play.{py,sh}`, `NAV_AWAY=1` in `nav3.py`) and verified zero umpire/batter/pitcher eye/ear/head holes at 2×–3× zoom with `PS3RECOMP_C690_NO_SUBPIXEL_CULL=2`.
  - Enabled `PS3RECOMP_ENG_DEPTH_GPU=1` + `PS3RECOMP_ENG_SHADOW_CONST=1` in `game_env.sh` and `mlb16_launcher.py` (WCB `4,647 KB/f -> 2 KB/f`), skipped 8.3 MB full-frame readbacks on non-dump frames (1×1 pixel), and made launcher `frame.ppm` dumping opt-in.
  - Raised `ENG_MAX_SURFACES` `256 -> 1024`, `VK_ENG_FB_CACHE` `64 -> 1024` (O(1) hash), `VK_CUBE_RT_CACHE` `32 -> 256` (O(1) hint), `ENG_FP_MEMO` `16 -> 256` / `ENG_VPA_MEMO` `8 -> 64` / `t_vpsize_memo` `1 -> 512`, and added an 8 KB L1 lock-free WCB 64 KB-chunk bitmap (`layout -81.4%`, `fetch_refs -36.7%`, `surface max 87.8 -> 9.6 ms`, `destroy` flushes `0`).

## Next Up (Prioritized Todo)

**Standing goal (user): more fps, more sexy, more stability.** Measure with `tools/ab/bunt_play.sh` (ball-in-play
stress) and `measure_fast.sh` (pitch meter); the frame dump now lives in `/dev/shm` (do not compare with runs before
2026-11-28 21:10). Spike metric: frames >= 40 ms per minute of bunting (now 6-13, max 88-129 ms); user's comfort
limit is ~30 ms in ball-in-play.

**What tonight's attribution says (2026-11-28, [`notes/bunt-stutters.md`](../notes/bunt-stutters.md), progress log):**
the remaining >40 ms frames are heavier frames, not stalls; in ball-in-play the walker waits ~9.4 ms/frame and
**~85 % of that is waiting on ppu main** (50 % mesh job not yet pushed, 35 % caught up with put); SPU compute is
1.6 %. So the next fps levers are ppu main and overlapping it with the walker, not c690 kernels.

- [ ] **F1. ppu main speed (feeds every frame and the event-frame bursts of 50-80 ms of game logic):**
  runtime overhead is ~14 % of ppu main in bunting: out-of-line VMX float helpers (`vmx_vmaddfp`/`vmx_vaddfp`, ~4 %:
  exact SSE versions keeping the flush/NaN rules), indirect-call dispatch (`ps3_indirect_call_impl` 3.2 %), slow-path
  stores to SPU-reserved lines from job submission (`func_00D99FD0`, ~5.4 %: `ppu_resv_break_line` scan +
  `spu_coh_notify_write`), and the profiler breadcrumb `ppu_prof_resolve_host` on every HLE call/syscall (0.7 %: store
  the raw RA, resolve on read). Then profile the event-frame bursts (`0x004F8D6C`, `0x00D97708`, `0x005398B8` seen).
- [ ] **F2. Two frames in flight (`PS3RECOMP_FRAMES_IN_FLIGHT=2`)**, design in
  [`notes/frames-in-flight-2.md`](../notes/frames-in-flight-2.md) option A: now justified by the attribution above (the
  doc's diagnostic D). Gain probe first (signed-compare + free-limit patches, mesh corruption tolerated, one run), then
  three mesh-ring parity sets and the hazard hunt. Highest payoff, highest risk; behind a key, off by default.
- [ ] **F3. Walker per-draw cost** (matters once F1/F2 land): driver recording in `vk_eng_draw_from` (~4 % of walker),
  FIFO parse (~10 %), vertex pull copy (~9 %), `sink_end_work` index conversion (already AVX2; scales with geometry).
- [ ] **S1. Stability leftovers:** post-video hitch 63 ms (was 110; `0x0090FE40` adler32 still partly lifted in
  that frame); ~0.9 s match intro -> batting load; make walker log writes non-blocking (it blocked in
  `write(2)` when the disk stalled); camera-cut frames with 20-30 texture uploads / 60+ pipeline creations
  (pre-create persisted pipelines at boot).
- [ ] **V. Visual ("more sexy"):**
  1. **Anti-aliasing**: distant thin lines (stands, top of the outfield wall) flicker with DOF off: MSAA 4x/8x on the
     game's targets, or SMAA/FXAA in the present pass beside CAS.
  2. **Sleeve skin poke-through** in close-ups / dugout cinematics with `NO_SUBPIXEL_CULL=2` (user report; not in the
     bunt harness shots). Fps-neutral vs `=1`, so this is purely a cull-correctness fix.
  3. **Soft shadows**: PCF on the depth-compare shadow fetches in the FP translator (`PS3RECOMP_SHADOW_SOFT`).
  4. **Max LOD** (`PS3RECOMP_MAX_LOD=1`, item below): visual feature, not a perf trade.
  5. Known issues still open: pants texture filtering, tiled pattern entering a mound visit, rare black flash.
  6. **Neural rendering ("lifelike" look, DLSS 5 post-process) via DLSS5VKLayer** (`bmitch87/DLSS5VKLayer`, AGPL-3.0,
      external tool, not vendored). Idea: a Vulkan implicit layer intercepts `vkQueuePresentKHR` and forwards each
      final frame to a Windows NGX helper (`dlssnr_helper.exe`) under Wine/Proton, which runs NVIDIA's DLSS-NR model
      (`nvngx_dlssnr.dll`) with synthetic motion vectors from `VK_NV_optical_flow`. No engine motion vectors or jitter
      needed. Plan, in order, each step gated on the previous one:
      a. **Single-frame preview (offline):** build the layer and helper in a scratch directory (no system install),
         run one captured frame through the helper, and compare it with the raw frame. Done offline on screenshots
         (see [the DLSS 5 note](../notes/dlss5-neural-rendering.md)): the model runs with DXVK/NVAPI, using an unsigned 310.9.16 DLL.
         **Next (deferred, not started):** first live in-game test; steps are in the note's
         [Next steps](../notes/dlss5-neural-rendering.md#next-steps).
      b. **Measure cost:** one `measure_fast.sh` pitch-meter run with `VKLayer_DLSS5=1` against the baseline
         (currently ~40-45 fps on the RTX 3060 Ti). Decide from fps cost and image quality.
      c. **Integrate only if (a) and (b) pass:** check present-path compatibility (`vk_queue_present`,
         `PS3RECOMP_VK_PACE`, present thread), fail-open behaviour, and sleeve/face/crowd artefacts.
      Risks: the model adds detail the PS3 assets do not have (faces, skin, crowds may change); the helper is a
      long-lived process; and the Linux route is experimental. Stop and report before any system install or
      running the helper as a daemon.

- [ ] **Harness:** decision models (yes/no, via opencode) could auto-check harness screenshots for visual regressions
  (eye holes, sleeve poke-through, black/pink frames) if they accept images.

- [ ] **Visual Quality & Presentation Roadmap ("More FPS, More Sexy" — Phase 2):**
  *(1080p/1440p/4K resolution scaling, 16× AF, FidelityFX CAS, GPU `depth_as_color`, full eye/ear pin-hole fix `NO_SUBPIXEL_CULL=2`, and engine/Vulkan/WCB stall overhaul are now DONE and default ON!)*
  1. **Player Max LOD (`PS3RECOMP_MAX_LOD=1`) & Shadow/Lighting upgrades (Ghidra):** already located `MlbPlayer::Render` (`0x0084B6A0`) LOD distance globals (`0x0114A388 = 8.0m`, `0x0114A38C = 11.0m`, `0x0114A394 = 10.0m`, `0x0114A3A0 = 11.0m`) and `ShadowCamera_DepthBuffer` (`0x004C8F08`); add an ELF-load patch to keep all players at High LOD and test higher shadow map resolution + crowd lighting.
  2. ~~Clean 1080p vs 720p bunt baseline~~ **DONE**: 1080p `38.59` vs 720p `39.59` fps. A stray orphaned `MyGameRecomp` (292% CPU) had skewed the earlier evening runs (`23-25 fps`); `bunt_play.sh` now guards with `pgrep -f`.
  2b. **Anti-aliasing for thin distant geometry (user, 2026-11-28):** with DOF off, the stands and the top of the outfield wall flicker (sub-pixel lines, plain aliasing). Options: MSAA 4x/8x on the game's colour/depth targets (most robust for geometry, costs walker-side resolve handling + GPU), or a post-process AA (SMAA/FXAA) in the present pass beside CAS (cheap, partial for crawling lines). Also: optional soft shadows (PCF on depth-compare fetches, `PS3RECOMP_SHADOW_SOFT`), and Max LOD stays a *visual* feature (user: not a perf trade).
  3. **Frame Generation (DLSS FrameGen / FSR 3 / Lossless Scaling compatible pacing):** expose clean Vulkan present pacing + motion-vector / optical-flow hook (or NVIDIA Streamline / FSR3 swapchain path once native frames stabilize at 45–60 fps).
  4. ~~**Promote `exp/item4-c690` -> `mlb16-stable`**~~ **DONE (2026-11-30):** Windows qualification passed (57.3 FPS avg under 60 FPS VSync cap, 1+ hr, clean exit); promoted `00a1e1af` and renamed default branch from `mlb16-windows-linux-stable` to `mlb16-stable`.
- [x] ~~**Item 1 — Half-rate shadows behind a key**~~ **DROPPED (2026-11-28, partner track):** reusing the previous frame's shadow depth gave a repeatable ~2-2.5 fps, and the shadow matrices were traced and the matrix mismatch and camera cuts handled, but moving player close-ups still showed visible self-shadow flicker: the previous-frame shadow depth is wrong once players move. Not visually reliable enough to ship; not pursued further.
- [ ] **Item 4 — Remaining hot `c690` kernels (`exp/item4-c690`):**
  - *Note (2026-11-28):* fused loop kernels for `0xA798/AF98/B268/B488/B830/B958` verified 100% bit-exact (`27.1M` live shadow checks, `0` mismatches) but measured net-neutral (`1.52` iters/call avg) and were reverted; next SPU wins need wider whole-command (`op 0x21`) fusion rather than single-block wrappers.
  - **`0xE750`** (`1.47%` perf): wire runtime `<0x3000` helper support in `test_native_soa` and benchmark.
- [ ] **Item 5 — Re-evaluate / Repair Walker Split (`PS3RECOMP_WALKER_MT`, `exp/item5-walker-split`):**
  Re-run critical-path trace + `replay_rsx_engine` (`walker_replay_fixed`, `mcap`, `mound/m2_cap`) once Item 4 lowers SPU stalls. Prior MT attempts failed on sync barriers (`eng_zdepth_snapshot`, `eng_cube_collect`, immediate draws); now that Item 3 removed compute unpack/staging copies, check whether removing worker barriers lets MT cut walker drain (`14.6-18.8 -> <10 ms`) without worker-backlog stalls.
- [ ] **Major Next Levers Beyond Item 4 (SPU runtime & PPU main):**
  - **SPURS Policy-Module / Indirect Dispatch (`~10.9%` CPU in `item3_perf.data`):** `spu_lifted_lookup` + `spu_indirect_branch_slow` + `spu_lifted_lookup_full` + `spu_drain_call` (`7.53%`) plus `spu_lockline_lock` (`1.90%`) and per-job PM DMAs (`__memmove` `3.14%`). Caching PM entrypoints / fast MFC list transfers shrinks non-`c690` SPU worker overhead (`20-23%` of worker wall).
  - **PPU Main & Synchronization (`ppu main` `10.46%` + `Kinematics`/`IMFE`/`MainMultiTask` `~5.9%` CPU; `4.74 ms/frame` PPU/park walker waits):** cut pre-PUT PPU critical path (`spu_coh_notify_write`, atomic overhead) and better overlap PPU job pushing (`a_not_pushed` = `68.9%` of slot waits in `item3_hud_trace.pstl`).
  - **Scene Coverage & Hardware Check:** re-measure crowd and mound scenes post-Item 3/4 (all Nov 17 measurements are pitch-meter only); check host RAM speed (`sudo dmidecode -t memory | grep -i speed`) vs L2 miss signature.

## Historical Baseline (2026-11-06, `build-depth`, Pre-Items 2-4)

Meter scene, build-depth `f8bff427`, play settings, real fps. Effort and gain figures marked "est." are estimates, not measurements. Scripts: `../tools/exp60/` (one-off, with hard-coded local paths). Run logs: `recomp-work/ab_live_{th,ct,px,py,pz}*`.

| measurement | result |
|---|---|
| CPU share of all cycles (`proc_meter.data`) | SPU lanes 69 %, main 10.5 %, walker 10.1 %, other PPU ~6 % |
| of that | c690 job code 41.7 %; lane runtime + memcpy + PM + kernel 22.4 %; SPU indirect dispatch/lookup 6.8 % |
| whole process | 24.9 Gcycles/s = 722 Mcycles/frame, ~6.5 busy threads at the 3.82 GHz measured all-core clock |
| 60 fps capacity of this CPU | 382 Mcycles/frame on 6 cores (~480 with SMT, est.): total work must fall ~35-45 % |
| frame by target (`meter_cap`, 820 draws) | main view 364 draws, 28.5 % refs, 35 % mesh refs; shadows 295, 39.6 %, 47 %; 512 target 146, 31.9 %, 18 % |
| Vulkan | instance apiVersion 1.0; per draw: descriptor set alloc + write, remap, raw copy, compute dispatch |
| hardware counters at the meter | IPC main 0.94, walker 1.15, lanes 1.38; ~13 L2 misses per 1000 cycles on all three |

### Live A/Bs (2026-11-06)

| arm | real fps | note |
|---|---|---|
| huge pages (guest RAM, heap, .text; ~640 MB) | 34.71 -> 35.06 over 4+4 launches | page walks -45 %; inside launch noise. Not a lever |
| shadow casters skipped (`0x853C6C`, camera +0x464 bit 7) | 34.55 -> **38.55** | -233 draws, -43 % mesh packets; the half-rate shipping form was dropped 2026-11-28 (self-shadow flicker on moving close-ups) |
| shadow casters every other frame | 34.55 -> **36.67** | same with depth keys off (36.55). Pacing and image quality not checked |
| `ENG_DEPTH_GPU` + `ENG_SHADOW_CONST` | 34.55 -> 34.69 | neutral; needed for the full skip (without them `tex` 65 ms, 18 fps) |
| players removed from main view | 34.5 -> 45.2 | calibration only, -6.9 ms |
| `FUN_009e6d98` masks 1/8/0x10/0x20/0x400 | no change | not the meter's heavy passes |
| skip `0x8541C8` + `0x2AC53C` | 24.8 | invalid as a shadow test: view setup, culling got worse (+245 draws) |

### Compile tests on one PPU TU (static, sample-weighted, 2026-11-06)

| variant | instructions | ctx accesses |
|---|---|---|
| `__restrict ctx` | +0.2 % | -4 % (`ctx` is captured; `noescape` would be false, `g_active_ctx` exists) |
| all registers local (`ppu_locals.py`) | +12.7 % | -35 % (32 GPRs onto 16, spills) |
| cr/xer/ctr local only (`ppu_flags.py`) | -0.8 % | -13 % |
