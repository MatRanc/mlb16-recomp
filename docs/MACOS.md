# Building & running MLB The Show 16 on macOS (Apple Silicon + Metal)

This guide covers building and running `mlb16-recomp` natively on **Apple Silicon (arm64)** using `ps3recomp`'s **Metal** RSX backend with HLSL → SPIR-V → MSL guest shader translation and ARM64 NEON SPU/vertex optimizations.

## 1. Prerequisites

- Apple Silicon Mac (M1 or later), Xcode Command Line Tools (`xcode-select --install`), Homebrew
- Install build and shader translation dependencies:

```sh
brew install cmake ninja sdl2 glslang spirv-cross spirv-tools pkg-config
```

- Disk space: ~35 GB free (23 GB ISO if stored locally + ~10 GB first-boot HDD install + ~2 GB lifted/build trees).
- RAM: use `-j3` on 16 GB Macs (`-j4` on 24–32 GB Macs) when compiling the lifted PPU translation units.

## 2. Clone & Python environment

```sh
mkdir -p ~/Documents/ps3/mlb16 && cd ~/Documents/ps3/mlb16
git clone https://github.com/MatRanc/mlb16-recomp.git
git clone https://github.com/MatRanc/ps3recomp.git

python3 -m venv ps3recomp/.venv
ps3recomp/.venv/bin/pip install -r ps3recomp/requirements.txt
```

## 3. Decrypt v01.10 EBOOT & prepare VFS

Install the v01.10 update (`UP9000-BCUS01089_00-MLB16THESHOWBDPA-A0110-V0100-PE.pkg`) in RPCS3, then decrypt `EBOOT.BIN` from the CLI (or via RPCS3's `Utilities -> Decrypt PS3 Binaries`):

```sh
cp "$HOME/Library/Application Support/rpcs3/dev_hdd0/game/BCUS01089/USRDIR/EBOOT.BIN" ./EBOOT.BIN
/Applications/RPCS3.app/Contents/MacOS/rpcs3 --headless --decrypt "$PWD/EBOOT.BIN"
rm -f ./EBOOT.BIN
```

Mount your own MLB The Show 16 ISO read-only and set up the VFS:

```sh
diskutil image attach --readOnly "/path/to/MLB The Show 16 (USA).iso"
mkdir -p recomp-work/vfs/game
ln -sfn "/Volumes/PS3VOLUME/PS3_GAME" recomp-work/vfs/PS3_GAME
cp -cR "$HOME/Library/Application Support/rpcs3/dev_hdd0/game/BCUS01089" recomp-work/vfs/game/
ln -sfn "$PWD/ps3recomp/runtime" recomp-work/runtime
```

*(Note: the ISO mount does not survive a reboot; re-run `diskutil image attach --readOnly` after restarting.)*

## 4. Lift & patch

```sh
cd mlb16-recomp
tools/probe.sh ../ps3recomp ../EBOOT.elf ../recomp-work
tools/lift_spu.sh ../ps3recomp ../EBOOT.elf ../recomp-work
PYTHON=../ps3recomp/.venv/bin/python tools/apply_patches.sh \
  --work ../recomp-work --ps3recomp ../ps3recomp --wws-native --soa --ftz --approx
```

## 5. Configure & build (arm64 + Metal)

```sh
cmake -B ../recomp-work/build-macos -S ../ps3recomp/templates/project -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DCMAKE_PREFIX_PATH=/opt/homebrew \
  -DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG -mcpu=native" \
  -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG -mcpu=native" \
  -DPS3RECOMP_DIR="$PWD/../ps3recomp" \
  -DRECOMP_DIR="$PWD/../recomp-work/recompiled" \
  -DSPU_DIR="$PWD/../recomp-work/spu_lifted" \
  -DPS3RECOMP_SPU_FAST_FLOAT=OFF \
  -DPS3RECOMP_SPU_FAST_LS=ON \
  -DPS3RECOMP_SPU_WRCH_INLINE=ON \
  -DPS3RECOMP_FFMPEG_RUNTIME=OFF \
  -DPS3RECOMP_SPU_AVX2=OFF \
  -DPS3RECOMP_PPU_X86_64_V3=OFF \
  -DPS3RECOMP_VMX_FAST_ACCESSORS=ON \
  -DPS3RECOMP_RSX_VULKAN=OFF \
  -DPS3RECOMP_BUILD_TESTS=OFF

ninja -C ../recomp-work/build-macos -j3 MyGameRecomp
```

## 6. Play

Double-click **`Launch MLB 16.command`** in the root of `mlb16-recomp/` to open the GUI launcher *(if downloaded as a ZIP, macOS may require a one-time Right-click -> **Open**; click **Create App** inside the launcher to install `~/Applications/MLB 16 Launcher.app` for Spotlight & Dock with zero Terminal window)*.

Or launch from a terminal:

```sh
tools/play_macos.sh          # built-in Metal HUD (top-left FPS + frametime graph)
tools/play_macos.sh nohud    # no HUD
```

> [!NOTE]
> **First-time boot:** After the *Sony Computer Entertainment* logo, the screen will remain black for a few minutes while the game completes its ~10 GB PS3 HDD data install into `recomp-work/vfs/game/BCUS01089_R` and translates initial guest shaders to MSL (`recomp-work/msl_cache`). Entering gameplay and new stadiums for the first time will also pause or run slowly until their shaders are cached on disk. Subsequent sessions start warm.
