# Intro video start/end hitches: native fill/checksum paths (`PS3RECOMP_NATIVE_FILL`)

2026-11-28. The 1080p intro video plays at an even ~60 fps (p50 16.5 ms, same at 720p) but has
one long frame as it starts and another just after it ends.

## What the frames were

Three boot-only runs on `build-soa` (no menu input, `PS3RECOMP_FLIP_LOG=1`; the gap is
between two guest flip *requests*, so the guest itself is late):

| moment | baseline flip gap | where the time went |
|---|---:|---|
| video start (`MLB_INTRO.BIK` opened, Bink threads created) | 45.0 / 47.4 / 48.0 ms | ppu main running ~26 ms of guest code |
| right after the video (next screen loads) | 98 / 109 / 113 ms | ppu main running ~55 ms in one function |

The hitch-window timeline (`PS3RECOMP_TIMELINE_HITCH_US=35000`) showed every thread waiting,
with no traced work. `/proc/<tid>/stat` sampled at 2 kHz showed ppu main runnable with utime
rising, and `perf record -k CLOCK_MONOTONIC` on the leader thread pinned it to three guest loops:

| guest function | Ghidra | samples in the gap | cost |
|---|---|---:|---:|
| `0x00A42468` | `memset` | 59 | ~15 ms |
| `0x004F7A80` | `Texture_FillLevel` (clears the movie textures by format) | 34 | ~8.5 ms |
| `0x0090FE40` | adler32 (zlib checksum, signed bytes) | 218 | ~55 ms |

The lifted loops are correct but do one checked guest store (or load) per 8 bytes (1 byte for the
checksum) over many MB.

## Fix

`tools/native_fill/mlb_native_fill.h` adds native versions, hooked one line after `PPU_MM_SNAP` by
`tools/native_fill/patch_native_fill.py` (step 4 of `tools/apply_patches.sh`). A helper only takes
a call (memset and fills: >= 4096 bytes; adler32: any length) when every byte would also take the inline store/load fast path:
inside the inline range, no store diagnostic or null-page sweep armed, and no SPU reservation on
any 128-byte line of the range. Otherwise the lifted body runs unchanged. Texture page-dirty
tracking is page-protection based, so a host `memset` faults exactly as lifted stores do.

- memset: host `memset`, r3 unchanged (as lifted).
- Texture_FillLevel: same reads and branch order; fills the same byte pattern per format
  (7: `FFFFFFFF FFFFFFFF 0 0`, 5/0xD: zero, 2: big-endian `0xFF000000`, 0xE: zero bytes);
  r3 left where the lifted loops leave it.
- adler32: exact closed form per 5550-byte block (a += S, b += c*a0 + sum (c-i)*s_i, 64-bit),
  then the guest's 32-bit `divwu` reduction.

Runtime key `PS3RECOMP_NATIVE_FILL` (default off in code).

## Verification

`tools/native_fill/test_native_fill.py <recompiled>` compiles the *unpatched* lifted bodies next to
the native helpers and compares the full 64 MB guest image plus r3 on randomized inputs: 300
memsets (unaligned, up to 3 MB), 400 Texture_FillLevel calls (all formats/flags, negative and tiny
counts), 300 checksums (incl. all-0x80 / all-0x7F buffers), and an SPU reservation in a memset
range (must decline). Result: 849 native calls, 0 mismatches.

Live (boot-only runs, same harness, flip-request gaps): video start 47.4 / 48.0 ms (baseline) -> no gap > 28 ms
(`captures/intro_nf_20261128_201018`); post-video 110.4 / 109.4 -> 63.2 ms. The first build kept a 4 KiB floor on
adler32 and perf still showed it in the post-video frame (zlib feeds it small chunks); the floor was removed
(exact at any length, test re-run: 858 native calls, 0 mismatches). Default on in `tools/ab/game_env.sh` and the
launcher.

**Rebuilding after a pull:** the hooks live in the lifted PPU sources, which are not in git. Run
`tools/native_fill/patch_native_fill.py <recompiled>` (step 4 of `tools/apply_patches.sh`) before compiling, or the
key does nothing.
