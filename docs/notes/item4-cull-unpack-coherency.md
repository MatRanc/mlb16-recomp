# Item 4 (c690 Cull/RLE/Unpack), SPU Runtime & RSX Walker Fast Paths (2026-11-28)

Verified on `ps3recomp-soa` (`exp/item4-c690`) + `build-soa` (`MyGameRecomp`, Ryzen 5 2600X, RTX 3060 Ti driver `620.70.06`, X11 windowed, `WCB=2`, `PS3RECOMP_HUD=1`).

## Summary of Changes (`ps3recomp-soa`)

1. **SPU Dispatch, Drain & Lock-Line Coherency Fast Paths (`spu_channels.c`, `spu_drain.c`, `spu_coherency.c`):**
   - Added `spu_lifted_lookup_fast()` so resident code (`c690` `image_id=204`) hits the flat lookup table instead of falling through to `spu_lifted_lookup_full`; added an inline fast path for `SPURS_PM_SELECT_WORKLOAD_LS` in `spu_indirect_branch()`.
   - Added a zero-overhead fast return at the top of `spu_drain_call()` when `ctx->pc == return_pc` and no trampoline is pending.
   - Replaced the heap linked-list walk in `spu_coherency.c` with a contiguous `s_coh_slots[256]` array indexed in O(1) via `ctx->coh_listed`, added a lock-free `GETLLAR` re-reservation fast path (`spu_coh_reserve_fast()` paired with release/acquire ordering on `resv_valid`), and deferred `clock_gettime(CLOCK_MONOTONIC)` in `spu_lockline_lock()` past brief spins (`backoff <= 128`).
2. **Item 4 Native AVX2 `c690` Kernels (`c690_cull_kernels.inc`, `c690_unpack_kernels.inc`, `c690_native_soa.c`, `patch_native_soa.py`, `test_native_soa.c`):**
   - **`0x0D080` + `0xDB58`** (`7.59%` CPU in `item3_perf.data`): 8-wide AVX2 screen-space projection + triangle cull with `ctz` sparse compaction, plus full `r9 > 0` vertex compaction (`0xDB58`), eliminating all 24.6% `r9` fallbacks.
   - **`0x0F520`** (`1.80%` CPU): native index-run RLE expander + `0xE6B8` bump allocator.
   - **`0x06D68`** (`3.37%` CPU): 256-bit AVX2 unaligned vertex-stream unpacker (`pshufb` + `vpsllvd/vpsrlvd` + `vfmadd` + contiguous 32-byte stores) with full 23-GPR writeback.
3. **RSX Walker Hot Paths (`rsx_vulkan_backend.c`, `rsx_draw_engine.c`):**
   - Eliminated double staging `memcpy` through `s_e2.ucpu` in `vk_eng_bind_vs_constants`, `vk_eng_bind_vs_constants_range`, and `vk_eng_bind_ps_constants` (`bind` phase `-52%`: `0.44 -> 0.21 ms/frame`).
   - Replaced byte-by-byte FNV-1a in `eng_pipe_fingerprint` and `eng_pipe_hash_texture_state` with 64-bit word mixing (`pipe` phase `-16%`: `3.32 -> 2.78 ms/frame`).

## Verification Gates

### 1. Offline 3-Twin Gate (`test_native_soa` — `base`, `ftz`, `approx`)
Zero LS/GPR/PC differences across all 3 float twins:
- `0x0D080` (`r9 == 0`, 4 captures): `base 1.48x`, `ftz 1.94x`, `approx 2.88x` (`9.01 -> 3.13 us`) — **PASS**
- `0x0D080 + 0xDB58` (`r9 > 0`, 15 captures including `out_tris=0` and `out_verts < 8`): `base 1.64x`, `ftz 1.76x`, `approx 2.71x` (`8.03 -> 2.97 us`) — **PASS**
- `0x0F520` (4 captures): `base 5.42x`, `ftz 7.16x`, `approx 3.26x` (`0.90 -> 0.28 us`) — **PASS**
- `0x06D68` (4 captures, all 128 GPRs + 256 KiB LS + PC): `base 1.20x`, `ftz 1.30x`, `approx 1.43x` (`1.32 -> 0.92 us`) — **PASS**

### 2. Live Shadow Gate (`PS3RECOMP_C690_SOA=2`)
- `ab_live_shadow_final_20261128_140724.log`: **`15,437,824` live shadow checks, `mismatch=0`**:
  - `d080`: `279,334 / 0` (`100.00%` native, `aln=0 r9=0 vtx=0 msaa=0`)
  - `f520`: `429,325 / 0` (`100.00%` native)
  - `u6d68`: `1,807,160 / 1,142` (`99.94%` native)

### 3. Live Paired A/B, Throughput & Visual Verification
- **Paired in-run A/B (`ab_live_final_soa_ab_20261128_141133`, N=4, SEG=10s, `SCENE_SHOTS=1`):**
  - `SOA=0` (with dispatch/drain, coherency, and walker opts): `37.43 ± 1.18 fps` (`std=0.74`)
  - `SOA=1` (all native kernels): **`41.96 ± 0.52 fps` (`std=0.33`, range `41.64-42.31`)**
  - Paired gain: **`+4.53 ± 1.30 fps`** (`95% CI: [+3.23, +5.83] fps`), **`0` frozen seconds over `248 s`**, `8/8` A/B band self-check PASS.
  - Visual check: all 43 frames of `ab_live_final_soa_ab_20261128_141133/scene_sheet.png` verified clean with zero artifacts or flicker between arms.
- **Unthrottled `measure_fast.sh` (`SCENE_SHOTS=0`, under ~45% host IDE background load):**
  - `ab_live_fast_post_d080` (pre-coherency / pre-AVX2 `0xD080`): `44.52 fps`
  - `ab_live_perf_v2` (post-coherency + AVX2 `0xD080`): **`45.47 fps`** (`45.54 / 45.39`), `0` frozen seconds
  - `ab_live_perf_v3_db58` (post-`0xDB58` + walker opts): `45.12 fps`, walker `bind 0.44 -> 0.21 ms` (`-52%`), `pipe 3.32 -> 2.78 ms` (`-16%`), `wait 12.83 -> 12.55 ms`.
- **Unit tests (`build-tests-soa`):** `17/17` CTests PASSED (`spu_lockline_wait`, `lock_line`, `spu_float_exact`, `frame_trace`, `draw_queue`, `mt_turns`, `c690_holes_merge`, `log_first`, `rsx_present_policy`, `mutex_destroy`, `lwcond_real_*`, `flip_deadline`, `gcm_reports`).
