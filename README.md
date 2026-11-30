# MLB The Show 16: native desktop port

*MLB The Show 16* (PS3, BCUS01089, update v01.10) running natively on Linux, Windows, and macOS (Apple Silicon) through static recompilation with
[ps3recomp](https://github.com/sp00nznet/ps3recomp). The game's PowerPC and SPU code is translated to C++ ahead of
time and compiled for your machine, instead of being emulated by RPCS3. The goal is native performance, higher resolutions, and eventually online play through the
[revival server](https://github.com/MatRanc/mlb16-revival-server).

**This repo contains no game code or data.** Everything game-derived (the decrypted EBOOT, the lifted C++, the
build, shader caches) is produced on your own machine from your own copy of the game and never
committed.

<p align="center">
  <img src="docs/media/mlb16_macos_m1.png" width="85%" alt="MLB The Show 16 running natively at 1080p on Apple M1 (Metal)" />
</p>

## Status (2026-11)

**Playable end-to-end:** boots cleanly, menus work, and full exhibition games load and play across all three desktop platforms.

- **Platforms:**
  - **Linux** — Vulkan ([SETUP.md](SETUP.md))
  - **Windows** — Vulkan + `clang-cl` ([docs/WINDOWS.md](docs/WINDOWS.md))
  - **macOS (Apple Silicon)** — Metal + ARM64 NEON ([docs/MACOS.md](docs/MACOS.md))

### Performance

| Hardware | Settings | Menus & Intro | In-Game / Stadium | Notes |
|---|---|---|---|---|
| **Apple M1 (16 GB, macOS Metal)** | 1080p + 16× AF + FidelityFX CAS (`RES_SCALE=150`) | **60 fps** (`avg 16.67 ms`, `p95 16.67 ms`) | **25–32 fps** (real guest flips, `avg 31–40 ms`) | 100% native ARM64 NEON SPU/SoA/vertex paths (`0` fallbacks), 16 KB `TEX_DIRTY`, async WCB readback, deferred GPU cube RTs, `MTLBinaryArchive` pipeline disk cache |
| **Ryzen 5 2600X + RTX 3060 Ti (Linux Vulkan)** | 1080p + 16× AF + FidelityFX CAS (`RES_SCALE=150`, up to 4K) | **60 fps** (`p10–p90 16.5–16.8 ms`) | **40–45 fps** (bunt/wide-stadium `~40–43 fps`, pitch meter `~45 fps`, `p50 ~24–25 ms`) | Zero freezes (was 0.3–4.7 s; see [docs/notes/bunt-stutters.md](docs/notes/bunt-stutters.md)); 1080p costs ~1 fps vs 720p (`+42%` over baseline). RPCS3 on same PC: 46–48 fps at meter |

### Known Visual Issues

- Distant thin lines (stands, top of the outfield wall) alias/shimmer without DOF blur (AA planned; Metal supports `PS3_AA=fxaa`).
- Sleeve skin poke-through in some close-ups, and a pants texture-filtering bug.
- Tiled pattern entering a mound visit, and a rare black flash.
- *(Fixed: eye/ear/head pin-holes via `PS3RECOMP_C690_NO_SUBPIXEL_CULL=2`; 1080p DOF alignment via GPU `depth_as_color`.)*

### Roadmap / TODO

- **>60 fps unlock:** Investigate unlocking the frame rate above 60 fps (for high-refresh displays and headroom on Apple Silicon / desktop GPUs) while verifying that ball physics and pitch/swing timing stay intact.
- **Visual polish:** Anti-aliasing for distant thin lines, sleeve/pants shader fixes, and mound-visit tiled transition.
- **Online play:** Integration with [mlb16-revival-server](https://github.com/MatRanc/mlb16-revival-server).

> [!NOTE]
> **First-time boot & shader compilation:** After the *Sony Computer Entertainment* logo, the screen will remain **black for a few minutes** while the game performs its initial ~10 GB PS3 HDD install and translates first-run shaders before reaching the main menus. Entering gameplay and new stadiums for the first time will also pause or run slowly until their shaders compile. Shader and pipeline caches (`shader_cache` / `msl_cache`) are saved on disk so later sessions start warm. Set `PS3RECOMP_HITCH_DIAG=50` for zero-overhead-when-smooth per-hitch profiling.

The day-by-day log is [docs/progress.md](docs/progress.md); the current plan is [docs/plan.md](docs/plan.md); older profiling snapshots live in [docs/archive/](docs/archive/).

## Play

Build it first from your own disc: [SETUP.md](SETUP.md) walks through prerequisites, the ISO mount, EBOOT
decryption, the PPU/SPU lift, the patches and the CMake/Ninja build.

**One-click GUI launcher (Windows, macOS, Linux)** — double-click from the repo root (no terminal needed):
- **Windows:** `run_launcher.bat`
- **macOS:** `Launch MLB 16.command` *(first time on a GitHub ZIP download: Right-click -> Open)*
- **Linux:** `launch_mlb16.sh`

Once open, click **Create Shortcut** (or **Create App** on macOS) to add **MLB 16 Launcher** to your Desktop / App Menu / Spotlight.

Or launch from a terminal on Linux:

```sh
# The ISO mount does not survive a reboot; repeat after restarting.
udisksctl loop-setup -r -f "/path/to/MLB The Show 16 (USA).iso"

tools/play_windowed.sh          # built-in HUD (fps, frame time, graph) + frametime CSV
tools/play_windowed.sh nohud    # no HUD
```

Close the window or press Ctrl-C to quit. If the intro video loops, the disc is not mounted.

## What's where

| Path | What |
|---|---|
| [SETUP.md](SETUP.md) | Build from your own disc, step by step |
| `tools/play_windowed.sh` | Play launcher (Linux) |
| `tools/ab/game_env.sh` | **Every game setting**, each with why it is on and what it measured. Used by play and all tests |
| `tools/ab/common.sh` | Paths and which build to run (`MLB16_BUILD`, default `build-soa`) |
| `tools/ab/` | Automated tests: `measure_fast.sh`, `ab_live.sh` (A/B), `ball_in_play.sh` (`pitch_play.py`), `bunt_play.sh` (`bunt_play.py`), menu driver `nav3.py` |
| `tools/launcher/` | Cross-platform GUI launcher (Simple & Dev modes) — also clickable via `run_launcher.bat`, `Launch MLB 16.command`, and `launch_mlb16.sh` |
| `tools/replay/`, `tools/hitch_table.py` | Offline frame replay and frame-time analysis |
| [docs/automated-testing.md](docs/automated-testing.md) | How to measure: pitch meter, quick check, mound visit |
| [docs/notes/](docs/notes/) | One note per investigation (what was tried, numbers, verdict) |

The runtime itself (graphics, SPU, system libraries) lives in the ps3recomp fork
[MatRanc/ps3recomp](https://github.com/MatRanc/ps3recomp):

| Branch | Role |
|---|---|
| `mlb16-windows-linux-stable` | Stable, the default branch: what the play build uses |
| `exp/item4-c690` | Development: new work lands here, then is promoted to stable |
| `archive/*` tags | Old experiments, kept for reference |

## Contributing

Fixes and measurements are welcome, from a one-line HLE fix to a renderer change.

1. **Runtime changes** go to [MatRanc/ps3recomp](https://github.com/MatRanc/ps3recomp) as a PR against
   `exp/item4-c690`. Keep each PR to one change, say which platform you built and ran it on, and include what you
   measured. Generic fixes can also go upstream to sp00nznet/ps3recomp.
2. **Settings** live only in `tools/ab/game_env.sh`. A new default needs a one-line reason and its measurement next
   to it, so the next person knows why it is on.
3. **Measure before and after**, in one launch: `tools/ab/ab_live.sh` alternates two settings while the game sits
   at the pitch meter. `tools/ab/measure_fast.sh` gives one number for a build. Both use the same settings as
   play, so the numbers mean the same thing. See [docs/automated-testing.md](docs/automated-testing.md).
4. **Check visuals by playing**, not just the numbers: the HUD's frametime graph shows stutter, and some changes
   (like skipping draws) only show up as wrong colours later in a match.
5. **Write it down:** a short note in `docs/notes/` (what, why, numbers, verdict) and a line in
   `docs/progress.md`. A failed experiment is worth a note too: it saves the next person the same week.
6. **Never commit game data**: no EBOOT, lifted code, screenshots or caches. `.gitignore` covers the usual ones.

## Related

- [mlb16-revival-server](https://github.com/MatRanc/mlb16-revival-server): the online server and launcher for RPCS3
- [mlb-show-rpcs3-fixes](https://github.com/MatRanc/mlb-show-rpcs3-fixes): crowd fix and RPCS3 notes
- Other ps3recomp ports that got to playable: [inFAMOUS 2](https://github.com/ThiagoFraga761/infamous2-pc),
  [God of War II HD](https://github.com/andrebrumdev/gow2-recomp)

## Credits

- [ps3recomp](https://github.com/sp00nznet/ps3recomp) by Ned Heller ([@sp00nznet](https://github.com/sp00nznet))
  and its contributors: the lifters, runtime and system libraries this port runs on. The WWS job manager support
  MLB 16 needs came from [@sagemono](https://github.com/sagemono)'s LittleBigPlanet work.
- [RPCS3](https://rpcs3.net): ps3recomp's behavioral reference, and how this game was first understood.
- [inFAMOUS 2 PC](https://github.com/ThiagoFraga761/infamous2-pc) and
  [God of War II HD](https://github.com/andrebrumdev/gow2-recomp): ports whose write-ups showed what it takes.
- [Ghidra](https://ghidra-sre.org) with [Ps3GhidraScripts](https://github.com/clienthax/Ps3GhidraScripts) and
  [GhidraMCP](https://github.com/LaurieWired/GhidraMCP): reading the game's code.
- [SDL2](https://www.libsdl.org), [Vulkan](https://www.vulkan.org), [glslang](https://github.com/KhronosGroup/glslang)
  and [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools) (input, windowing, rendering, shaders), and
  [Capstone](https://www.capstone-engine.org).

## License

MIT (see [LICENSE](LICENSE)), the same as ps3recomp, so fixes can go upstream. MLB The Show is © Sony Interactive
Entertainment.
