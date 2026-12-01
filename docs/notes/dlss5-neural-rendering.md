# DLSS 5 neural rendering: single-frame preview (2026-11-30 night / 2026-12-01)

Goal: a more "lifelike" picture for MLB 16 recomp, using NVIDIA's DLSS-NR model as a post-process on finished
frames. Plan item: [`docs/plan.md`](../plan.md), Todo: visual.

Status: **the model runs on real game frames offline** (screenshot input, one helper process). Not integrated
with the renderer, not measured for frame cost, and not verified against the reference (signed) NR build.

## Setup that got us here

Everything below is outside the repo, in scratch folders. Nothing was installed system-wide by the assistant;
packages were installed by the user (Wine, MinGW64, meson).

| Item | Source | Where | Check |
|---|---|---|---|
| Game disc | `MLB The Show 16 (USA).iso`, loop-mounted read-only | `/run/media/m/PS3VOLUME/PS3_GAME` (loop12) | `udisksctl loop-setup -r -f "<iso>"`; does not survive reboot |
| Wine | system package (user-installed) | `/usr/bin/wine`, wine-11.21 Staging | `wine --version` |
| MinGW64 | user-installed | `x86_64-w64-mingw32-g++` (lib64/ccache) + Win32 headers | builds `dlssnr_helper.exe` |
| DLSS5VKLayer | github.com/bmitch87/DLSS5VKLayer @ `c77b64c` (AGPL-3.0, external) | `/tmp/opencode/dlss5vk` | see build notes below |
| Helper binary | built from the above | `/tmp/opencode/dlss5vk/build/windows/windows/dlssnr_helper.exe` | meson cross build |
| NR DLL | `nvngx_dlssnr.dll` 310.9.16, obtained separately (not distributed here) | `/tmp/opencode/nvngx-fetch/x/` | **Unsigned** (no Authenticode table) |
| DXVK | doitsujin/dxvk v3.1 `dxgi.dll` (x64) | `/tmp/opencode/dlssnr-test/xdg/data/dlssnr/binaries` | archive sha256 `30f9cc32...179154` (matches helper script pin) |
| DXVK-NVAPI | jp7677/dxvk-nvapi v0.9.2 `nvapi64.dll` (x64) | same folder | archive sha256 `60c28422...a70d6` (matches pin) |
| Wine prefix | created by the helper | `/tmp/opencode/dlssnr-test/home/.local/share/dlssnr/prefix/wine` | scratch `HOME`, not the real one |

### Build notes (DLSS5VKLayer, scratch copy only)
- Layer: `meson setup build/native --native-file meson/native-clang.ini`. Gui, test_gui and translations subdirs
  commented out in the scratch `meson.build` (no Qt6). The static link failed (no static libstdc++/libc), so
  `libVkLayer_NV_dlssnr.so` was relinked dynamically with `clang++` from the same object files.
- Helper: `meson setup build/windows --native-file ... --cross-file meson/cross-clang-mingw64.ini`, then `ninja`.
  Builds `dlssnr_helper.exe` and `smoke.exe`.
- Layer load check: `vulkaninfo --summary` with `VK_ADD_IMPLICIT_LAYER_PATH` and `VKLayer_DLSS5=1` loads the layer
  and reports the RTX 3060 Ti (inert=1 reported for the NVIDIA device in the layer's log; not yet understood).

### Running the helper (scratch)
```
export HOME=/tmp/opencode/dlssnr-test/home XDG_CONFIG_HOME=.../xdg/config XDG_DATA_HOME=.../xdg/data \
       XDG_STATE_HOME=.../xdg/state DLSSNR_AUTO_DOWNLOAD=0 DLSSNR_UID=0 \
       DLSSNR_HELPER_EXE=/tmp/opencode/dlss5vk/build/windows/windows/dlssnr_helper.exe
./dlssnr-helper init
./dlssnr-helper import-binaries /tmp/opencode/nvngx-fetch/x
./dlssnr-helper start     # long-lived process; shm at /tmp/dlssnr-0/shm.bin
./dlssnr-helper stop
WINEPREFIX=<scratch prefix> wineserver -k   # after a run
```
`DLSSNR_AUTO_DOWNLOAD=0` means nothing is downloaded automatically; the DXVK and NVAPI DLLs were fetched by hand
and checked against the script's pins.

### Frame client (scratch, not in the repo)
- `/tmp/opencode/dlssnr-test/frame/one_frame.cpp`: pushes one RGBA8 frame through the repo's shm protocol
  (`common/shm_protocol.h`), waits for `seq_resp`, writes the answer to a raw file.
- `/tmp/opencode/dlssnr-test/frame/sweep.cpp`: same, with a style/intensity sweep. Each setting change needs a
  settle frame, because the helper only rebuilds a pass on a frame that arrives at least 100 ms after it first sees
  the change (a first sweep without settle frames silently used stale settings; the helper log now shows
  `pass 0 retuned; rebuilding it` for each setting).

### Input preparation
- Source: window screenshots in `~/Pictures/Screenshots/` (2560x1384 window capture; includes black
  letterbox and HUD).
- Crop: non-black bounding box (game area, about 2450x1316 or 2454x1321).
- Masks: FPS/timing panel (top-left), "PREVIEW" countdown and the bottom-right logo, blacked out in the face test.
- Resize to 1920 wide, height kept at the crop's aspect (1920x1038 batter shot, 1920x1034 face shot). Not forced to 16:9.
- Output format: RGBA8, `format=1` in the shm header.

## Results so far

1. **First run (no NVAPI):** `CreateFeature(18)` failed (`0xbad00001`), `GetFeatureRequirements` returned
   `0xbad00005`, helper logged `DLSSNR.Available=0`. Cause: `nvapi64.dll` and `dxgi.dll` missing.
2. **Second run (DXVK + DXVK-NVAPI supplied):** feature created in 442 ms; model answered the frame
   (`seq_ok=1`). Helper log: `STATUS: Feature=18 created=true path=vulkan-snippet size=1920x1038`.
   Helper also reports `nvngx.dll not loadable` (optional under Proton).
3. **Batter frame, style x intensity sweep** (valid run, with settle frames): style 0 and 1 are visibly different
   from the input, style 2 changes the image most. No setting is clearly "better" on this frame alone.
4. **Face close-up** (style 0 vs 1, intensity 1.0): style 0 is smoother and close to the input. Style 1 adds visible
   skin texture and sharper cap stitching. Face structure is preserved in both. Not yet judged for artefacts at
   full resolution.

Numbers: 5 helper starts (one no-NVAPI failure, one smoke-only, two sweeps, one face run), about 20 frames submitted to the model, no crashes after the NVAPI fix. No game runs, no fps
measurements. Wine smoke test (earlier) passed but did not reach the model, because the Linux layer is not
loaded under Wine.

## Comparison images

First successful run, input on top, model output below:

![full frame, input top, output bottom](../media/dlss5/first-run-full.png)

Same run, batter crop, input left, output right:

![batter crop, input left, output right](../media/dlss5/first-run-batter.png)

Face close-up: input, style 0, style 1 (intensity 1.0). The black box is a logo mask.

![face: input, style 0, style 1](../media/dlss5/face.png)

Style x intensity sweep (labels are in each tile):

![style and intensity sweep](../media/dlss5/sweep.png)

## Caveats
- The NR DLL is the **unsigned** 310.9.16 build. Reference is the signed 310.8.0 (not fetched). Results may differ.
- Single frames: optical-flow motion vectors are zero, so temporal behaviour is untested.
- Input is a screenshot, downscaled and compressed; the model cannot recover detail that was never in the input.
- Tone, structure, skin, and intensities above 1.0 are untested.
- Scratch files are in `/tmp/opencode/`, which is volatile and may vanish on reboot. The frame client sources, images and
  local DLSS5VKLayer changes are copied to `recomp-work/captures/dlss5-2026-12-01/` (outside the repo).
- Licences: NVIDIA's NR DLL and model are NVIDIA's; DXVK and DXVK-NVAPI have their own licences; DLSS5VKLayer is
  AGPL-3.0. Nothing from these is in the repo.

## Next steps

**First: live in-game test (not started; needs your OK, it starts a long-lived helper and a game run)**
- Check that the `/tmp/opencode` builds still exist and run, or rebuild them somewhere durable.
- Start the helper, run the game once with `VKLayer_DLSS5=1` on the pitch-meter screen, confirm from the logs that
  frames go through it, record fps against a baseline (this covers step 5), then stop the helper.
- Unproven so far: the layer has not processed a live frame, and compatibility with our present path is unknown.

Then:
1. **Better input:** a native-resolution frame from the renderer's dump (not a window screenshot), HUD off, at
   1920x1080 or higher. Needs a check of the existing dump path in `ps3recomp-play`.
2. **Choose a style:** style 0 (default) or 1 at intensity 1.0 is the current candidate. Test tone, structure, skin
   on the same frame first.
3. **Signed NR build:** fetch and test 310.8.0 (the signed reference) and compare outputs.
4. **Motion:** a short sequence of frames from gameplay, so the optical-flow motion vectors are real.
5. **Cost:** one measured pitch-meter run with the layer enabled, against the baseline (`measure_fast.sh`), needs
   your approval. Requires `vfs/PS3_GAME` to be symlinked to the mount (see the launcher warning and `SETUP.md`).
6. **Decision gate (see Gates below):** integrate into the present path only if the image and the frame cost both pass.

How it works: a Vulkan implicit layer intercepts `vkQueuePresentKHR` and forwards each final frame to the helper,
which runs the model with synthetic motion vectors from `VK_NV_optical_flow` (no engine motion vectors or jitter).

Gates: preview (done) -> measure cost -> integrate. Integration also needs present-path checks (`vk_queue_present`,
`PS3RECOMP_VK_PACE`, present thread), fail-open behaviour, and sleeve/face/crowd artefacts. Risks: the model adds
detail the PS3 assets do not have, the helper is long-lived, and the Linux route is experimental. Stop and report
before any system install or running the helper as a daemon.

## Open questions
- Is the NR DLL we have acceptable to use for personal testing, given it is an unsigned community copy?
- Which style should be the default for MLB 16 (faces, crowds, uniforms)?
