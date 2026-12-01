# Plan: more fps, better visuals, more stability

**This is the main plan and todo list.** Update it alongside measurements. Completed work in detail, older baselines
and A/Bs: [archive/plan-history.md](archive/plan-history.md). Day-by-day log: [progress.md](progress.md).

## How to measure

- `tools/ab/bunt_play.sh` (ball-in-play stress) and `measure_fast.sh` (pitch meter).
- The frame dump lives in `/dev/shm`; do not compare with runs before 2026-11-28 21:10.
- Spike metric: frames >= 40 ms per minute of bunting (6-13, max 88-129 ms on 2026-11-28). User's comfort limit in
  ball-in-play is ~30 ms.

## Current numbers

| Scene | Result | When / run |
|---|---|---|
| Pitch meter, `measure_fast.sh` | 44.95-45.47 fps | 2026-11-28, `ab_live_fast_20261128_172851` |
| Pitch meter, paired A/B (N=4) | 41.96 ± 0.52 fps | 2026-11-28, `ab_live_final_soa_ab_20261128_141133` |
| Bunt stress, 1080p, 60 s | 38.59 fps, p99 38.0 ms | 2026-11-28, `bunt_clean_1080p_20261128_193436` |
| Windows qualification, 60 fps VSync cap | 57.3 fps avg, 1+ hr, clean exit | 2026-11-30 |

**Where the time goes** ([notes/bunt-stutters.md](notes/bunt-stutters.md), 2026-11-28): the remaining >40 ms frames are
heavier frames, not stalls. In ball-in-play the walker waits ~9.4 ms/frame, ~85 % of it on ppu main (50 % mesh job not
yet pushed, 35 % caught up with put); SPU compute is 1.6 %. The next fps levers are ppu main and overlapping it with
the walker, not c690 kernels.

## Todo: performance

- [ ] **F1. ppu main speed** (~14 % of ppu main is runtime overhead in bunting): VMX float helpers
  (`vmx_vmaddfp`/`vmx_vaddfp`, ~4 %, need exact SSE versions keeping flush/NaN rules), indirect-call dispatch
  (`ps3_indirect_call_impl`, 3.2 %), stores to SPU-reserved lines (`func_00D99FD0`, ~5.4 %: `ppu_resv_break_line` +
  `spu_coh_notify_write`), `ppu_prof_resolve_host` (0.7 %: store raw RA, resolve on read). Then profile the
  event-frame bursts (`0x004F8D6C`, `0x00D97708`, `0x005398B8`).
- [ ] **F2. Two frames in flight** (`PS3RECOMP_FRAMES_IN_FLIGHT=2`), option A in
  [notes/frames-in-flight-2.md](notes/frames-in-flight-2.md). Gain probe first (one run, mesh corruption tolerated),
  then mesh-ring parity sets and the hazard hunt. Highest payoff and risk; behind a key, off by default.
- [ ] **F3. Walker per-draw cost** (matters once F1/F2 land): `vk_eng_draw_from` driver recording (~4 % of walker),
  FIFO parse (~10 %), vertex pull copy (~9 %), `sink_end_work` index conversion.

## Todo: stability

- [ ] Post-video hitch 63 ms (`0x0090FE40` adler32 still partly lifted).
- [ ] ~0.9 s hitch going from match intro to batting load.
- [ ] Make walker log writes non-blocking (blocked in `write(2)` on a stalled disk).
- [ ] Camera-cut frames with 20-30 texture uploads / 60+ pipeline creations: pre-create persisted pipelines at boot.
- [ ] Harness: decision models (yes/no, via opencode) to check screenshots for visual regressions, if they accept images.

## Todo: visual

- [ ] **Anti-aliasing:** thin distant lines (stands, top of outfield wall) flicker with DOF off. MSAA 4x/8x on the
  game's targets (most robust, costs walker resolve handling + GPU) or SMAA/FXAA beside CAS (cheap, partial).
- [ ] **Sleeve skin poke-through** in close-ups with `NO_SUBPIXEL_CULL=2` (user report). Fps-neutral vs `=1`, so a
  pure cull-correctness fix.
- [ ] **Soft shadows:** PCF on depth-compare fetches in the FP translator (`PS3RECOMP_SHADOW_SOFT`).
- [ ] **Player Max LOD** (`PS3RECOMP_MAX_LOD=1`; a visual feature, not a perf trade): ELF-load patch for the LOD
  distances in `MlbPlayer::Render` (`0x0084B6A0`: `0x0114A388`, `0x0114A38C`, `0x0114A394`, `0x0114A3A0`). Also try a
  higher shadow map resolution (`ShadowCamera_DepthBuffer`, `0x004C8F08`) and crowd lighting.
- [ ] **Known bugs:** pants texture filtering, tiled pattern entering a mound visit, rare black flash.
- [ ] **DLSS 5 neural rendering** ([note](notes/dlss5-neural-rendering.md)): works offline on screenshots. Next
  (deferred): [first live in-game test](notes/dlss5-neural-rendering.md#next-steps).
- [ ] **Frame generation** (DLSS FG / FSR 3 / Lossless Scaling pacing), once native frames hold 45-60 fps.

## Older items, not re-checked since the ppu main finding

- [ ] **Item 4, remaining c690 kernels:** `0xE750` (1.47 % perf) needs `<0x3000` helper support in `test_native_soa`.
  Further SPU wins need whole-command (`op 0x21`) fusion.
- [ ] **Item 5, walker split** (`PS3RECOMP_WALKER_MT`): re-run critical-path trace and `replay_rsx_engine`; check
  whether the worker barriers can go now that compute unpack is removed.
- [ ] **SPURS policy-module / indirect dispatch** (~10.9 % CPU): cache PM entrypoints, faster MFC list transfers.
- [ ] **PPU job pushing / sync:** overlaps F1.
- [ ] **Scene coverage:** re-measure crowd and mound scenes; check host RAM speed.

## Dropped: do not retry without new information

- **Half-rate shadows:** ~2-2.5 fps, but visible self-shadow flicker on moving close-ups.
- **Fused c690 loop kernels** (`0xA798`...`0xB958`): bit-exact but net-neutral (1.52 iterations/call), reverted.
- **Huge pages:** inside launch noise.

## Done (details in [archive/plan-history.md](archive/plan-history.md))

- SPU flat dispatch and coherence cleanup (Item 2).
- Direct SSBO vertex pulling (Item 3): live fetch 4.20 -> 1.16-1.53 ms.
- Native Vulkan HUD and `IMMEDIATE` present.
- AVX2 c690 kernels and SPU/walker fast paths (Item 4 stages 1-2): 37.43 -> 41.96 fps.
- Intro video pacing; mid-play pipeline-cache freezes removed; ball-in-play harness.
- Active-play walker overhaul and v0.20.0 backports: 27.87 -> 36.43 fps.
- 1080p+ scaling, 16x AF, CAS, GPU `depth_as_color`, eye/ear pin-hole fix.
- Bunt harness and engine/Vulkan/WCB stall overhaul.
- `exp/item4-c690` promoted to `mlb16-stable` (2026-11-30).
