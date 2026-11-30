#!/usr/bin/env python3
"""MLB 16 launcher: Simple & Dev modes, paths, and shareable config (macOS, Windows, Linux).

Stdlib only (Python 3.9+, tkinter). Starts the recomp executable with the
environment that tools/play_windowed.sh / tools/play_macos.sh set, so a run
from here matches the measured setup. It does not mount discs, decrypt, or
touch game data.

    python mlb16_launcher.py                    GUI
    python mlb16_launcher.py --print-config     print the effective config as JSON
    python mlb16_launcher.py --config f.json    load a saved config JSON
    python mlb16_launcher.py --show-env         print the env the game would get
    python mlb16_launcher.py --headless         launch without the GUI
    python mlb16_launcher.py --install-shortcut create Desktop / App Menu shortcut

Config format (also what "Copy" puts on the clipboard):
    {"format": "mlb16-launcher-1", "paths": {...}, "toggles": {...}}
Anything missing from a pasted config falls back to the defaults below.
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

FORMAT = "mlb16-launcher-1"
IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
IS_LINUX = not IS_WINDOWS and not IS_MACOS

# ---- paths -------------------------------------------------------------------
# Relative to this file: tools/launcher/ -> mlb16-recomp -> the work folder.
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def _default_build_dir():
    if IS_MACOS:
        return "build-macos"
    work = REPO.parent / "recomp-work"
    exe = "MyGameRecomp.exe" if IS_WINDOWS else "MyGameRecomp"
    if IS_WINDOWS and not (work / "build-soa" / exe).exists() and (work / "build-depth" / exe).exists():
        return "build-depth"
    return "build-soa"


DEFAULT_PATHS = {
    # folder with vfs/, shader cache and the build directories
    "work_dir": str(REPO.parent / "recomp-work"),
    # decrypted EBOOT made from YOUR copy of the game (never shipped)
    "eboot": str(REPO.parent / "EBOOT.elf"),
    # build directory inside work_dir that contains the executable
    "build_dir": _default_build_dir(),
    # executable name without extension; ".exe" is added on Windows
    "exe_name": "MyGameRecomp",
}

# ---- toggles -----------------------------------------------------------------
# (key, default, group, label, env var, kind).
# kind: bool -> "1"/"0"; choice:a,b -> value as given; fixed:VAR=VAL -> VAL/"0".
# Defaults match tools/ab/game_env.sh and tools/play_macos.sh.
TOGGLES = [
    # Window and presentation
    ("vsync", True, "Window", "VSync (Metal display sync / Vulkan FIFO vs Mailbox)", None, "bool"),
    ("present_mode", "fifo", "Window", "Vulkan present mode (fifo=VSync, mailbox=low-latency, immediate=tearing) [Vulkan]", "PS3RECOMP_VK_PRESENT_MODE", "choice:fifo,mailbox,immediate"),
    ("present_new_only", True, "Window", "Present only new frames (prevents duplicate-frame FPS inflation)", "PS3RECOMP_VK_PRESENT_NEW_ONLY", "bool"),
    ("present_pace", True, "Window", "Even out present cadence (pacer) [Vulkan]", "PS3RECOMP_VK_PACE", "bool"),
    ("dummy_black", True, "Window", "Black dummy for unbound textures [Vulkan]", "VK_DUMMY_BLACK", "bool"),
    ("fullscreen", False, "Window", "Fullscreen (borderless desktop) [Vulkan]", "PS3RECOMP_VK_FULLSCREEN", "bool"),
    # Performance (measured wins)
    ("wcb", "2", "Performance", "Readback WCB (0 off / 2 on-demand / 3 async)", "PS3RECOMP_RSX_WCB", "choice:0,2,3"),
    ("cube_rt", True, "Performance", "GPU cube render targets", "PS3RECOMP_RSX_CUBE_RT", "bool"),
    ("tex_pin", True, "Performance", "Texture pin (never evict this frame)", "PS3RECOMP_RSX_TEX_PIN", "bool"),
    ("tex_dirty", True, "Performance", "Texture dirty tracking (no CPU hashing)", "PS3RECOMP_TEX_DIRTY", "bool"),
    ("tick_in_drain", False, "Performance", "Complete flips inside drain", "PS3RECOMP_TICK_IN_DRAIN", "bool"),
    ("flip_on_done", True, "Performance", "Complete flips when presented (even frame pacing)", "PS3RECOMP_FLIP_ON_DONE", "bool"),
    ("vk_pipeline_cache", True, "Performance", "Keep compiled pipelines between sessions [Vulkan]", "PS3RECOMP_VK_PIPELINE_CACHE", "bool"),
    ("shader_cache", True, "Performance", "Shader disk cache (reduces shader compile stutter) [Vulkan]", "PS3RECOMP_SHADER_DISK_CACHE", "bool"),
    ("walker_wake", True, "Performance", "Walker wake fix", "PS3RECOMP_WALKER_WAKE", "bool"),
    ("remap_flat", True, "Performance", "Flat remap (walker)", "PS3RECOMP_REMAP_FLAT", "bool"),
    ("remap_fast", True, "Performance", "Remap recent-reference memo", "PS3RECOMP_REMAP_FAST", "bool"),
    ("pipe_memo", True, "Performance", "Pipeline answer memo", "PS3RECOMP_PIPE_MEMO", "bool"),
    ("eng_prog_memo", True, "Performance", "Engine program memo", "PS3RECOMP_ENG_PROG_MEMO", "bool"),
    ("vk_draw_state", True, "Performance", "Vulkan draw state cache [Vulkan]", "PS3RECOMP_VK_DRAW_STATE", "bool"),
    ("vk_pass_keep", True, "Performance", "Keep render pass open [Vulkan]", "PS3RECOMP_VK_PASS_KEEP", "bool"),
    ("wcb_prefetch", True, "Performance", "WCB prefetch", "PS3RECOMP_RSX_WCB_PREFETCH", "bool"),
    ("wcb_stream", True, "Performance", "WCB stream", "PS3RECOMP_RSX_WCB_STREAM", "bool"),
    ("eng_texcache", True, "Performance", "4096 texture cache (outfield/stadium cuts)", "PS3RECOMP_ENG_TEXCACHE", "bool"),
    ("eng_target_bloom", True, "Performance", "Target address bloom filter", "PS3RECOMP_ENG_TARGET_BLOOM", "bool"),
    ("eng_texmemo_local", True, "Performance", "Local VRAM texture bind memo", "PS3RECOMP_ENG_TEXMEMO_LOCAL", "bool"),
    ("vk_view_memo", True, "Performance", "O(1) Vulkan surface view memo [Vulkan]", "PS3RECOMP_VK_VIEW_MEMO", "bool"),
    ("vk_batch_creates", True, "Performance", "Batch Vulkan create/cube copies into draw batch [Vulkan]", "PS3RECOMP_VK_BATCH_CREATES", "bool"),
    ("eng_depth_gpu", True, "Performance", "Keep clear-only shadow depth targets on GPU (fixes wide-cam 16 fps drop)", "PS3RECOMP_ENG_DEPTH_GPU", "bool"),
    ("eng_shadow_const", True, "Performance", "Shared 1x1 constant shadow depth texture", "PS3RECOMP_ENG_SHADOW_CONST", "bool"),
    ("native_fill", True, "Performance", "Native memset/texture-fill/adler32 (cuts intro hitches; needs native_fill patch)", "PS3RECOMP_NATIVE_FILL", "bool"),
    ("pipe_async", False, "Performance", "Async pipeline compile skip (keep OFF: breaks exposure/grading) [Vulkan]", "PS3RECOMP_PIPE_ASYNC", "bool"),
    ("pin", False, "Performance", "Thread affinity pinning (physical core / CCX isolation; default OFF)", "PS3RECOMP_PIN", "bool"),
    # SPU
    ("spu_mfc_cache", True, "SPU", "MFC lookup cache", "SPU_MFC_LOOKUP_CACHE", "bool"),
    ("spu_ftz", True, "SPU", "SPU flush-to-zero twin", "PS3RECOMP_SPU_FTZ", "bool"),
    ("c690_soa", True, "SPU", "Native c690 mesh kernels (SoA)", "PS3RECOMP_C690_SOA", "bool"),
    ("spu_float_approx", True, "SPU", "SPU float approximation", "PS3RECOMP_SPU_FLOAT_APPROX", "bool"),
    ("spurs_pm_fast", True, "SPU", "SPURS fast reschedule (64)", None, "fixed:SPURS_PM_FAST_RESCHED=64"),
    ("spurs_native", True, "SPU", "Native c690 dispatch (6)", None, "fixed:SPURS_PM_NATIVE_DISPATCH=6"),
    ("nop_skip", True, "SPU", "Skip NV4097 NO_OPERATION runs", "GCM_NOP_SKIP", "bool"),
    ("ref_immediate", True, "SPU", "Immediate SET_REFERENCE publish", "GCM_REF_IMMEDIATE", "bool"),
    # Library fixes
    ("lwcond_real", True, "Library", "Real lwcond waits (no polling)", "PS3_LWCOND_REAL", "bool"),
    ("audio_pace", True, "Library", "Audio pacing (5333 us blocks)", "PS3RECOMP_AUDIO_PACE", "bool"),
    ("fs_write_check", True, "Library", "cellFsWrite error checks", "PS3RECOMP_FS_WRITE_CHECK", "bool"),
    ("spurs_teardown", True, "Library", "SPURS teardown drain", "PS3RECOMP_SPURS_TEARDOWN", "bool"),
    ("gcm_offset_sync", True, "Library", "GCM offset sync on map/unmap", "PS3RECOMP_GCM_OFFSET_SYNC", "bool"),
    ("flip_tick_own", True, "Library", "Menu flip tick from own state", "PS3RECOMP_FLIP_TICK_OWN_STATE", "bool"),
    ("prepare_flip_ret", True, "Library", "PrepareFlip returns buffer id", "PS3RECOMP_PREPARE_FLIP_RET", "bool"),
    ("gcm_handler_thread", True, "Library", "GCM handler thread", "GCM_HANDLER_THREAD", "bool"),
    ("gcm_flipcb_ontick", True, "Library", "GCM flip callback on tick", "GCM_FLIPCB_ONTICK", "bool"),
    # Visual fixes & enhancements
    ("res_scale", "150", "Visual", "Internal resolution % (100=720p, 150=1080p, 200=1440p, 300=4K)", "PS3RECOMP_RES_SCALE", "choice:100,150,200,300"),
    ("eng_aniso", "16", "Visual", "Anisotropic filtering (0 off / 1 guest [Vulkan] / 4 / 8 / 16x)", "PS3RECOMP_ENG_ANISO", "choice:0,1,4,8,16"),
    ("vk_sharp", "65", "Visual", "FidelityFX CAS sharpening % (0 off .. 100)", "PS3RECOMP_VK_SHARP", "choice:0,35,50,65,80,100"),
    ("no_subpix_cull", "2", "Visual", "Face/eye pin-hole fix (0=720p, 1=2x grid, 2=full/zero holes)", "PS3RECOMP_C690_NO_SUBPIXEL_CULL", "choice:0,1,2"),
    ("crowd_fix", True, "Visual", "Crowd sub-draw state fix", "PS3RECOMP_CROWD_FIX", "bool"),
    ("swz_rt", True, "Visual", "Swizzled render targets (tiled wipes)", "PS3RECOMP_ENG_SWZ_RT", "bool"),
    ("depth_bias", True, "Visual", "Guest polygon offset (shadow acne) [Vulkan]", "PS3RECOMP_VK_DEPTH_BIAS", "bool"),
    ("fp_txd", True, "Visual", "TXD/DDX/DDY shader translate (jerseys)", "PS3RECOMP_FP_TXD", "bool"),
    ("dof_patch", True, "Visual", "Depth of field patch", "PS3RECOMP_DOF_PATCH", "bool"),
    # Diagnostics (frame_dump & c690_stats cost noticeable frame time when on)
    ("mangohud", True, "Diagnostics", "Built-in performance HUD (FPS, frametime graph, CSV log)", None, "bool"),
    ("hitch_diag", "0", "Diagnostics", "Hitch flight recorder ms (0 off / 50 / 100)", "PS3RECOMP_HITCH_DIAG", "choice:0,50,100"),
    ("frame_dump", False, "Diagnostics", "Dump frame.ppm (every 30 frames Vulkan / 120 Metal; costs I/O)", None, "bool"),
    ("c690_stats", False, "Diagnostics", "c690 stats (costs ~2 fps)", "PS3RECOMP_C690_STATS", "bool"),
    ("walker_prof", True, "Diagnostics", "Walker profile lines", "PS3RECOMP_WALKER_PROF", "bool"),
    ("present_stats", True, "Diagnostics", "Present stats [Vulkan]", "PS3RECOMP_VK_PRESENT_STATS", "bool"),
    ("timeline", True, "Diagnostics", "Hitch timeline recorder", None, "fixed-timeline"),
]
TOGGLE_BY_KEY = {t[0]: t for t in TOGGLES}

# Fixed environment that every run gets (from tools/ab/game_env.sh).
FIXED_ENV = {
    "PS3_TITLE": "BCUS01089",
    "PS3RECOMP_PUMP_MS": "8",
    "PS3RECOMP_VK_DUMP_ASYNC": "1",
    "PS3RECOMP_SHADER_CACHE_STABLE_KEY": "1",
    "VK_DRAW_BATCH": "1",
    "VK_FRAME_PIPELINE": "1",
    "SPURS_READY_LEVEL": "1",
    "SPURS_NO_IDLE_PROBE": "1",
    "PS3RECOMP_VK_GUEST_PROGRAMS": "1",
    "PS3RECOMP_VK_WINDOW": "1",
    "__GL_SYNC_TO_VBLANK": "0",
}


def default_config():
    return {
        "format": FORMAT,
        "paths": dict(DEFAULT_PATHS),
        "toggles": {k: d for (k, d, *_rest) in TOGGLES},
    }


def merge_config(cfg):
    """Fill missing keys from defaults; ignore unknown keys."""
    base = default_config()
    if isinstance(cfg, dict):
        for k, v in (cfg.get("paths") or {}).items():
            if k in base["paths"]:
                base["paths"][k] = str(v)
        raw_toggles = cfg.get("toggles") or {}
        for k, v in raw_toggles.items():
            if k in TOGGLE_BY_KEY:
                base["toggles"][k] = v
        # If an imported config set vsync without present_mode, keep them coherent.
        if "vsync" in raw_toggles and "present_mode" not in raw_toggles:
            base["toggles"]["present_mode"] = "fifo" if raw_toggles["vsync"] else "mailbox"
    return base


def _env_tag_for_toggle(key):
    """Human-readable env var hint shown in Dev mode."""
    _, _d, _g, _label, var, kind = TOGGLE_BY_KEY[key]
    if var:
        return var
    if kind.startswith("fixed:"):
        return kind[len("fixed:"):]
    if key == "vsync":
        return "PS3RECOMP_METAL_VSYNC" if IS_MACOS else "PS3RECOMP_VK_PRESENT_MODE"
    if key == "mangohud":
        return "PS3RECOMP_HUD" + (" + METAL_FPS" if IS_MACOS else "")
    if key == "frame_dump":
        return "PS3RECOMP_METAL_FRAME_DUMP" if IS_MACOS else "PS3RECOMP_VK_DUMP"
    if key == "timeline":
        return "PS3RECOMP_TIMELINE"
    return ""


def toggle_env(key, value):
    """Environment entries for one toggle."""
    t = TOGGLE_BY_KEY[key]
    _, _default, _group, _label, var, kind = t
    if kind == "bool":
        return {var: "1" if value else "0"} if var else {}
    if kind.startswith("choice:"):
        return {var: str(value)} if var else {}
    if kind.startswith("fixed:"):
        name, _, val = kind[len("fixed:"):].partition("=")
        return {name: val} if value else {name: "0"}
    if kind == "fixed-timeline":
        return {}  # handled in build_env (needs the output dir)
    return {}


def build_env(cfg, out_dir=None):
    """Full environment for the game, matching the measured play setup."""
    env = dict(os.environ)
    env.update(FIXED_ENV)
    if out_dir is None:
        out_dir = str(Path(cfg["paths"]["work_dir"]) / "launcher_out")
    env["PS3_VFS_ROOT"] = str(Path(cfg["paths"]["work_dir"]) / "vfs")
    env["PS3_GAMEDATA_ROOT"] = cfg["paths"]["work_dir"]
    if cfg["toggles"].get("frame_dump", False):
        dump_path = str(Path(out_dir) / "frame.ppm")
        if IS_MACOS:
            env["PS3RECOMP_METAL_FRAME_DUMP"] = dump_path
        else:
            env["PS3RECOMP_VK_DUMP"] = dump_path
            env["PS3RECOMP_VK_DUMP_EVERY"] = "30"
    else:
        env.pop("PS3RECOMP_VK_DUMP", None)
        env.pop("PS3RECOMP_VK_DUMP_EVERY", None)
        env.pop("PS3RECOMP_METAL_FRAME_DUMP", None)
    env.pop("PAD_FILE", None)
    for key, value in cfg["toggles"].items():
        if key not in TOGGLE_BY_KEY:
            continue
        env.update(toggle_env(key, value))
    # Timeline recorder: on means write hitches next to the outputs.
    if cfg["toggles"].get("timeline", True):
        env["PS3RECOMP_TIMELINE"] = str(Path(out_dir) / "hitches.pstl")
        env["PS3RECOMP_TIMELINE_HITCH_US"] = "250000"
        env["PS3RECOMP_TIMELINE_RING_MB"] = "16"
        env["PS3RECOMP_TIMELINE_FLUSH_MB"] = "2"
    # Built-in RSX HUD and CSV logging (Vulkan & Metal)
    if cfg["toggles"].get("mangohud", False):
        env["PS3RECOMP_HUD"] = "1"
        env["PS3RECOMP_HUD_CSV"] = out_dir
        env["PS3RECOMP_VK_PRESENT_STATS"] = "1"
        if IS_LINUX and env.get("PS3RECOMP_EXTERNAL_MANGOHUD") == "1":
            env["MANGOHUD"] = "1"
            env["MANGOHUD_CONFIG"] = (
                f"fps,frametime,frame_timing,fps_metrics=avg,0.01,0.001,"
                f"cpu_stats,gpu_stats,core_load,core_load_change,gpu_load_change,"
                f"output_folder={out_dir},autostart_log=1,log_duration=0,log_interval=0"
            )
    else:
        env["MANGOHUD"] = "0"
        env["PS3RECOMP_HUD"] = "0"
    # VSync & Vulkan present mode:
    # Metal uses PS3RECOMP_METAL_VSYNC; Vulkan honors present_mode (fifo/mailbox/immediate).
    vsync = bool(cfg["toggles"].get("vsync", True))
    if IS_MACOS:
        env["PS3RECOMP_METAL_VSYNC"] = "1" if vsync else "0"
        env.pop("PS3RECOMP_VK_PRESENT_MODE", None)
    else:
        pm = str(cfg["toggles"].get("present_mode", "")).strip().lower()
        if pm in ("fifo", "mailbox", "immediate"):
            env["PS3RECOMP_VK_PRESENT_MODE"] = pm
        else:
            env["PS3RECOMP_VK_PRESENT_MODE"] = "fifo" if vsync else "mailbox"
    # WCB: 0 means off (variable unset), 2 or 3 turn on readback plus stats.
    wcb = str(cfg["toggles"].get("wcb", "2"))
    if wcb in ("2", "3"):
        env["PS3RECOMP_RSX_WCB"] = wcb
        env["PS3RECOMP_RSX_WCB_STATS"] = "60"
    else:
        env.pop("PS3RECOMP_RSX_WCB", None)
        env.pop("PS3RECOMP_RSX_WCB_STATS", None)
    if IS_MACOS:
        env.pop("SDL_VIDEODRIVER", None)
        msl_cache = Path(cfg["paths"]["work_dir"]) / "msl_cache"
        try:
            msl_cache.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        env.setdefault("PS3RECOMP_MSL_CACHE", str(msl_cache))
        env["PS3_ANISO"] = str(cfg["toggles"].get("eng_aniso", "16"))
        sharp_pct = int(cfg["toggles"].get("vk_sharp", "65") or 0)
        env["PS3_SHARPEN"] = f"{max(0, min(100, sharp_pct)) / 100.0:.2f}"
        env["PS3RECOMP_METAL_FPS"] = "1" if cfg["toggles"].get("mangohud", False) else "0"
        dev_flash = Path.home() / "Library/Application Support/rpcs3/dev_flash"
        if dev_flash.is_dir():
            env.setdefault("PS3_DEV_FLASH", str(dev_flash))
    return env


def exe_path(cfg):
    base = cfg["paths"]["exe_name"]
    if base.lower().endswith(".exe"):
        base = base[:-4]
    name = base + (".exe" if IS_WINDOWS else "")
    return Path(cfg["paths"]["work_dir"]) / cfg["paths"]["build_dir"] / name


def _guide_name():
    if IS_MACOS:
        return "docs/MACOS.md"
    if IS_WINDOWS:
        return "docs/WINDOWS.md"
    return "SETUP.md"


def inspect_paths(cfg):
    """Return structured readiness checks: list of (label, ok, detail)."""
    checks = []
    guide = _guide_name()
    exe = exe_path(cfg)
    if exe.exists():
        checks.append(("Executable", True, str(exe)))
    else:
        hint = (
            f"Executable not found: {exe} — build first (see {guide}; "
            "or update Build dir in Dev mode -> Paths)"
        )
        checks.append(("Executable", False, hint))

    if IS_WINDOWS and exe.exists():
        sdl_dll = exe.parent / "SDL2.dll"
        if sdl_dll.exists():
            checks.append(("SDL2.dll", True, str(sdl_dll)))
        else:
            checks.append((
                "SDL2.dll",
                False,
                f"SDL2.dll not found next to {exe} — copy from %VULKAN_SDK%\\Bin\\SDL2.dll (see docs/WINDOWS.md)",
            ))

    eb = Path(cfg["paths"]["eboot"])
    if eb.exists():
        checks.append(("Decrypted EBOOT", True, str(eb)))
    else:
        checks.append((
            "Decrypted EBOOT",
            False,
            f"EBOOT not found: {eb} — decrypt v01.10 EBOOT.BIN from your own copy (see {guide})",
        ))

    vfs = Path(cfg["paths"]["work_dir"]) / "vfs"
    if vfs.exists():
        checks.append(("VFS folder", True, str(vfs)))
    else:
        checks.append(("VFS folder", False, f"VFS folder not found: {vfs} (see {guide})"))

    disc = vfs / "PS3_GAME" / "USRDIR"
    if disc.exists():
        checks.append(("Game disc (ISO)", True, str(vfs / "PS3_GAME")))
    else:
        if IS_MACOS:
            disc_hint = (
                f"Disc not readable: {disc} — mount the ISO (diskutil image attach --readOnly ...) "
                "and symlink vfs/PS3_GAME to /Volumes/PS3VOLUME/PS3_GAME (see docs/MACOS.md)"
            )
        elif IS_WINDOWS:
            disc_hint = (
                f"Disc not readable: {disc} — mount the ISO and create the vfs\\PS3_GAME junction "
                "(see docs/WINDOWS.md)"
            )
        else:
            disc_hint = (
                f"Disc not readable: {disc} — mount the ISO (udisksctl loop-setup -r -f ...) "
                "and symlink vfs/PS3_GAME (see SETUP.md)"
            )
        checks.append(("Game disc (ISO)", False, disc_hint))

    install = vfs / "game" / "BCUS01089"
    if install.exists():
        checks.append(("v01.10 Update", True, str(install)))
    else:
        checks.append((
            "v01.10 Update",
            False,
            f"Installed update not found: {install} — copy from RPCS3's dev_hdd0/game/BCUS01089",
        ))

    game_data = vfs / "game" / "BCUS01089_R"
    if game_data.exists():
        ext = game_data / "USRDIR" / "MLBPS3_EXT.WAD"
        gd = game_data / "USRDIR" / "MLBPS3_GD.WAD"
        if not ext.exists() or not gd.exists():
            checks.append((
                "Game Data WADs",
                False,
                f"Game data incomplete: {game_data} (missing MLBPS3_EXT.WAD or MLBPS3_GD.WAD) — "
                "delete BCUS01089_R to reinstall, or copy clean dev_hdd0/game/BCUS01089_R from RPCS3",
            ))
        elif ext.stat().st_size < 4_000_000_000 or gd.stat().st_size < 4_000_000_000:
            checks.append((
                "Game Data WADs",
                False,
                f"Game data corrupted/truncated in {game_data} "
                f"(MLBPS3_EXT.WAD: {ext.stat().st_size} B, MLBPS3_GD.WAD: {gd.stat().st_size} B) — "
                "delete BCUS01089_R to reinstall, or copy clean dev_hdd0/game/BCUS01089_R from RPCS3",
            ))
        else:
            checks.append(("Game Data WADs", True, str(game_data)))
    else:
        checks.append(("Game Data WADs", True, "Will install on first boot (or copy dev_hdd0/game/BCUS01089_R)"))

    return checks


def check_paths(cfg):
    """Return a list of problems (empty if ready)."""
    return [detail for _label, ok, detail in inspect_paths(cfg) if not ok]


def _saved_config_path(cfg):
    return Path(cfg["paths"]["work_dir"]) / "launcher_config.json"


def load_saved_config():
    """Load auto-saved GUI preferences if present, else default_config()."""
    base = default_config()
    p = _saved_config_path(base)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("format") == FORMAT:
                return merge_config(data)
        except (OSError, json.JSONDecodeError):
            pass
    return base


def save_auto_config(cfg):
    """Best-effort auto-save of GUI preferences next to work_dir."""
    p = _saved_config_path(cfg)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def open_path_in_os(path):
    """Open a file or folder in the OS file manager / default viewer."""
    target = str(path)
    if IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]
    elif IS_MACOS:
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def install_shortcut():
    """Create a native one-click Desktop/App Menu shortcut for this launcher.

    Returns (created_path_str, human_message). Raises RuntimeError on failure.
    """
    script = str(Path(__file__).resolve())
    repo_dir = str(REPO.resolve())

    if IS_WINDOWS:
        py_exe = Path(sys.executable)
        pyw = py_exe.with_name("pythonw.exe")
        target = str(pyw if pyw.exists() else py_exe)
        ps_script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "$desk = [Environment]::GetFolderPath('Desktop'); "
            "$lnk = $ws.CreateShortcut((Join-Path $desk 'MLB 16 Launcher.lnk')); "
            f"$lnk.TargetPath = '{target.replace(chr(39), chr(39)*2)}'; "
            f"$lnk.Arguments = '\"{script.replace(chr(39), chr(39)*2)}\"'; "
            f"$lnk.WorkingDirectory = '{repo_dir.replace(chr(39), chr(39)*2)}'; "
            "$lnk.Description = 'MLB The Show 16 Native Recomp Launcher'; "
            "$lnk.Save(); "
            "Write-Output $lnk.FullName"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True, text=True, check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "PowerShell failed to create shortcut")
        out_path = res.stdout.strip() or "Desktop\\MLB 16 Launcher.lnk"
        return out_path, f"Desktop shortcut created: {out_path}"

    if IS_MACOS:
        app_dir = Path.home() / "Applications" / "MLB 16 Launcher.app"
        contents = app_dir / "Contents"
        macos_dir = contents / "MacOS"
        macos_dir.mkdir(parents=True, exist_ok=True)
        plist = contents / "Info.plist"
        plist.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n'
            '  <key>CFBundleName</key><string>MLB 16 Launcher</string>\n'
            '  <key>CFBundleDisplayName</key><string>MLB 16 Launcher</string>\n'
            '  <key>CFBundleIdentifier</key><string>com.mlb16recomp.launcher</string>\n'
            '  <key>CFBundleVersion</key><string>1.0</string>\n'
            '  <key>CFBundlePackageType</key><string>APPL</string>\n'
            '  <key>CFBundleExecutable</key><string>MLB16Launcher</string>\n'
            '  <key>LSUIElement</key><false/>\n'
            '</dict>\n</plist>\n',
            encoding="utf-8",
        )
        bin_path = macos_dir / "MLB16Launcher"
        py_bin = sys.executable
        bin_path.write_text(
            "#!/bin/sh\n"
            f'cd "{repo_dir}" || exit 1\n'
            f'exec "{py_bin}" "{script}" "$@"\n',
            encoding="utf-8",
        )
        os.chmod(bin_path, 0o755)
        return str(app_dir), f"App created in ~/Applications (available in Spotlight & Dock): {app_dir}"

    # Linux FreeDesktop .desktop entry
    apps_dir = Path.home() / ".local" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    desktop_file = apps_dir / "mlb16-launcher.desktop"
    py_bin = sys.executable
    desktop_file.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=MLB 16 Launcher\n"
        "Comment=Launch MLB The Show 16 Native Recomp\n"
        f'Exec="{py_bin}" "{script}"\n'
        f"Path={repo_dir}\n"
        "Terminal=false\n"
        "Categories=Game;\n"
        "StartupNotify=true\n",
        encoding="utf-8",
    )
    os.chmod(desktop_file, 0o755)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps_dir)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return str(desktop_file), f"App menu shortcut created: {desktop_file}"


def launch(cfg, hwnd=None):
    """Start the game with its output captured to out/game.log.

    The returned Popen has attributes `log_path`, `log_file`, and `out_dir`.
    """
    problems = check_paths(cfg)
    if problems:
        raise SystemExit("\n".join(problems))
    out = Path(cfg["paths"]["work_dir"]) / "launcher_out" / _stamp()
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    env = build_env(cfg, out_dir=str(out))
    exe = str(exe_path(cfg))
    cmd = [exe, cfg["paths"]["eboot"]]
    if cfg["toggles"].get("mangohud", False):
        if IS_LINUX and os.environ.get("PS3RECOMP_EXTERNAL_MANGOHUD") == "1":
            mangohud_bin = shutil.which("mangohud")
            if mangohud_bin:
                cmd = [mangohud_bin] + cmd
            else:
                print("[launcher] mangohud binary not in PATH; falling back to native HUD")
        elif IS_MACOS:
            print("[launcher] Native HUD in-game overlay enabled (PS3RECOMP_HUD=1, PS3RECOMP_METAL_FPS=1)")
        else:
            print("[launcher] Native HUD in-game overlay enabled (PS3RECOMP_HUD=1)")
    log_path = out / "game.log"
    print(f"[launcher] output -> {out}")
    print("[launcher] " + " ".join(cmd))
    # Both streams go to one file, line-buffered, so a crash still leaves the last lines.
    log = open(log_path, "w", encoding="utf-8", errors="replace", buffering=1)
    log.write(f"[launcher] {' '.join(cmd)}\n")
    popen_kwargs = {
        "env": env,
        "cwd": cfg["paths"]["work_dir"],
        "stdout": log,
        "stderr": subprocess.STDOUT,
    }
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.Popen(cmd, **popen_kwargs)
    proc.log_path = log_path
    proc.log_file = log  # closed by the caller after wait()/poll()
    proc.out_dir = out
    return proc


def _stamp():
    return time.strftime("%Y%m%d_%H%M%S")


# ---- GUI ("Stadium Night" Dark Theme) ----------------------------------------
PALETTE = {
    "BG_APP": "#0D1117",
    "BG_HEADER": "#111824",
    "BG_CARD": "#161E2B",
    "BG_INPUT": "#0F1520",
    "BG_HOVER": "#1F2A3C",
    "BG_MODIFIED": "#1A2538",
    "BORDER": "#263244",
    "BORDER_FOCUS": "#3B82F6",
    "TEXT_PRIMARY": "#F1F5F9",
    "TEXT_SECONDARY": "#94A3B8",
    "TEXT_MUTED": "#64748B",
    "ACCENT": "#3B82F6",
    "ACCENT_HOVER": "#2563EB",
    "CTA_BG": "#16A34A",
    "CTA_HOVER": "#15803D",
    "CTA_ACTIVE": "#166534",
    "SUCCESS": "#22C55E",
    "SUCCESS_BG": "#11281D",
    "WARNING": "#F59E0B",
    "WARNING_BG": "#2B2111",
    "DANGER": "#EF4444",
    "DANGER_BG": "#2A1519",
}


def run_gui(cfg, persist_autosave=True):
    if IS_WINDOWS:
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
            user32 = ctypes.windll.user32
            h_desk = user32.OpenDesktopA(b"Default", 0, False, 0x10000000)
            if h_desk:
                user32.SetThreadDesktop(h_desk)
        except Exception:
            pass

    try:
        import tkinter as tk
        from tkinter import filedialog, font as tkfont, messagebox, ttk
    except ModuleNotFoundError:
        if IS_MACOS:
            hint = "Install Tk support with: brew install python-tk (or use Python from python.org)"
        elif IS_WINDOWS:
            hint = "Re-run the Python installer and check 'tcl/tk and IDLE'."
        else:
            hint = "Install tkinter: sudo dnf install python3-tkinter  |  sudo apt install python3-tk"
        print(f"[launcher] Error: Python tkinter is not installed.\n{hint}", file=sys.stderr)
        sys.exit(1)

    C = PALETTE
    root = tk.Tk(className="MLB 16")
    root.title("MLB 16")
    root.configure(bg=C["BG_APP"])

    # Windows 10/11 dark title bar
    if IS_WINDOWS:
        try:
            import ctypes
            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    # Resolve best cross-platform UI & mono fonts
    avail_fonts = set(tkfont.families(root))
    def pick_font(candidates, fallback):
        for f in candidates:
            if f in avail_fonts:
                return f
        return fallback

    UI_FONT = pick_font(["Inter", "Segoe UI", "SF Pro Text", "Cantarell", "Ubuntu", "DejaVu Sans"], "TkDefaultFont")
    MONO_FONT = pick_font(["JetBrains Mono", "Cascadia Mono", "SF Mono", "DejaVu Sans Mono", "Consolas"], "TkFixedFont")

    FONT_TITLE = (UI_FONT, 14, "bold")
    FONT_CARD = (UI_FONT, 10, "bold")
    FONT_BODY = (UI_FONT, 10)
    FONT_SMALL = (UI_FONT, 9)
    FONT_BADGE = (UI_FONT, 9, "bold")
    FONT_MONO = (MONO_FONT, 8)
    FONT_CTA = (UI_FONT, 10, "bold")

    # Configure ttk clam theme so custom dark styling renders cleanly on every OS
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.option_add("*Font", FONT_BODY)
    root.option_add("*TCombobox*Listbox*Background", C["BG_INPUT"])
    root.option_add("*TCombobox*Listbox*Foreground", C["TEXT_PRIMARY"])
    root.option_add("*TCombobox*Listbox*selectBackground", C["ACCENT"])
    root.option_add("*TCombobox*Listbox*selectForeground", C["TEXT_PRIMARY"])

    style.configure(".", background=C["BG_APP"], foreground=C["TEXT_PRIMARY"], font=FONT_BODY)
    style.configure("App.TFrame", background=C["BG_APP"])
    style.configure("Header.TFrame", background=C["BG_HEADER"])
    style.configure("Card.TFrame", background=C["BG_CARD"])
    style.configure("Mod.TFrame", background=C["BG_MODIFIED"])

    style.configure("App.TLabel", background=C["BG_APP"], foreground=C["TEXT_PRIMARY"])
    style.configure("Card.TLabel", background=C["BG_CARD"], foreground=C["TEXT_PRIMARY"])
    style.configure("CardMuted.TLabel", background=C["BG_CARD"], foreground=C["TEXT_SECONDARY"], font=FONT_SMALL)
    style.configure("Mod.TLabel", background=C["BG_MODIFIED"], foreground=C["TEXT_PRIMARY"])
    style.configure("Header.TLabel", background=C["BG_HEADER"], foreground=C["TEXT_PRIMARY"])
    style.configure("Muted.TLabel", background=C["BG_APP"], foreground=C["TEXT_MUTED"], font=FONT_SMALL)

    style.configure(
        "Dark.TEntry",
        fieldbackground=C["BG_INPUT"],
        foreground=C["TEXT_PRIMARY"],
        insertcolor=C["TEXT_PRIMARY"],
        bordercolor=C["BORDER"],
        lightcolor=C["BORDER"],
        darkcolor=C["BORDER"],
        padding=(8, 5),
    )
    style.map("Dark.TEntry", bordercolor=[("focus", C["BORDER_FOCUS"])])

    style.configure(
        "Dark.TCombobox",
        fieldbackground=C["BG_INPUT"],
        background=C["BG_HOVER"],
        foreground=C["TEXT_PRIMARY"],
        arrowcolor=C["TEXT_SECONDARY"],
        bordercolor=C["BORDER"],
        lightcolor=C["BORDER"],
        darkcolor=C["BORDER"],
        padding=(8, 4),
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", C["BG_INPUT"]), ("disabled", C["BG_APP"])],
        foreground=[("readonly", C["TEXT_PRIMARY"]), ("disabled", C["TEXT_MUTED"])],
        bordercolor=[("focus", C["BORDER_FOCUS"])],
        selectbackground=[("readonly", C["BG_INPUT"])],
        selectforeground=[("readonly", C["TEXT_PRIMARY"])],
    )

    style.configure(
        "Card.TCheckbutton",
        background=C["BG_CARD"],
        foreground=C["TEXT_PRIMARY"],
        indicatorcolor=C["BG_INPUT"],
        indicatorrelief="flat",
        padding=(2, 3),
    )
    style.map(
        "Card.TCheckbutton",
        background=[("active", C["BG_CARD"])],
        foreground=[("disabled", C["TEXT_MUTED"])],
        indicatorcolor=[("selected", C["ACCENT"]), ("active", C["BG_HOVER"])],
    )
    style.configure(
        "Mod.TCheckbutton",
        background=C["BG_MODIFIED"],
        foreground=C["TEXT_PRIMARY"],
        indicatorcolor=C["BG_INPUT"],
        indicatorrelief="flat",
        padding=(2, 3),
    )
    style.map(
        "Mod.TCheckbutton",
        background=[("active", C["BG_MODIFIED"])],
        indicatorcolor=[("selected", C["ACCENT"]), ("active", C["BG_HOVER"])],
    )

    style.configure(
        "Secondary.TButton",
        background=C["BG_HOVER"],
        foreground=C["TEXT_PRIMARY"],
        bordercolor=C["BORDER"],
        lightcolor=C["BORDER"],
        darkcolor=C["BORDER"],
        focuscolor=C["BORDER_FOCUS"],
        padding=(10, 5),
        font=FONT_SMALL,
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#2A384F"), ("pressed", "#1A2434"), ("disabled", C["BG_CARD"])],
        foreground=[("disabled", C["TEXT_MUTED"])],
    )

    style.configure(
        "Ghost.TButton",
        background=C["BG_HEADER"],
        foreground=C["TEXT_SECONDARY"],
        bordercolor=C["BORDER"],
        lightcolor=C["BORDER"],
        darkcolor=C["BORDER"],
        padding=(9, 5),
        font=FONT_SMALL,
    )
    style.map(
        "Ghost.TButton",
        background=[("active", C["BG_HOVER"]), ("pressed", C["BG_INPUT"])],
        foreground=[("active", C["TEXT_PRIMARY"])],
    )

    style.configure(
        "Primary.TButton",
        background=C["CTA_BG"],
        foreground="#FFFFFF",
        bordercolor=C["CTA_BG"],
        lightcolor=C["CTA_BG"],
        darkcolor=C["CTA_ACTIVE"],
        padding=(18, 7),
        font=FONT_CTA,
    )
    style.map(
        "Primary.TButton",
        background=[("active", C["CTA_HOVER"]), ("pressed", C["CTA_ACTIVE"]), ("disabled", C["WARNING_BG"])],
        foreground=[("disabled", C["WARNING"])],
        bordercolor=[("disabled", C["WARNING"])],
    )

    style.configure("Dark.TNotebook", background=C["BG_APP"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure(
        "Dark.TNotebook.Tab",
        background=C["BG_HEADER"],
        foreground=C["TEXT_SECONDARY"],
        bordercolor=C["BORDER"],
        lightcolor=C["BORDER"],
        darkcolor=C["BORDER"],
        padding=(11, 6),
        font=FONT_SMALL,
    )
    style.map(
        "Dark.TNotebook.Tab",
        background=[("selected", C["BG_CARD"]), ("active", C["BG_HOVER"])],
        foreground=[("selected", C["TEXT_PRIMARY"]), ("active", C["TEXT_PRIMARY"])],
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        background=C["BG_HOVER"],
        troughcolor=C["BG_INPUT"],
        bordercolor=C["BG_INPUT"],
        arrowcolor=C["TEXT_MUTED"],
        gripcount=0,
    )
    style.map("Dark.Vertical.TScrollbar", background=[("active", C["TEXT_MUTED"])])

    # ---- State variables -----------------------------------------------------
    defaults = default_config()
    vars_ = {}
    pvars = {}
    for key in ("work_dir", "eboot", "build_dir", "exe_name"):
        pvars[key] = tk.StringVar(value=cfg["paths"][key])
    for key, _d, _g, _label, _var, kind in TOGGLES:
        if kind == "bool" or kind.startswith("fixed"):
            vars_[key] = tk.BooleanVar(value=bool(cfg["toggles"][key]))
        else:
            vars_[key] = tk.StringVar(value=str(cfg["toggles"][key]))

    # Bidirectional VSync <-> Vulkan present_mode sync (re-entrancy guarded)
    _syncing_vsync = [False]
    def on_vsync_change(*_args):
        if IS_MACOS or _syncing_vsync[0]:
            return
        _syncing_vsync[0] = True
        try:
            vars_["present_mode"].set("fifo" if vars_["vsync"].get() else "mailbox")
        finally:
            _syncing_vsync[0] = False

    def on_present_mode_change(*_args):
        if IS_MACOS or _syncing_vsync[0]:
            return
        _syncing_vsync[0] = True
        try:
            vars_["vsync"].set(vars_["present_mode"].get() == "fifo")
        finally:
            _syncing_vsync[0] = False

    vars_["vsync"].trace_add("write", on_vsync_change)
    vars_["present_mode"].trace_add("write", on_present_mode_change)

    def collect():
        new = {"format": FORMAT, "paths": {k: v.get() for k, v in pvars.items()}, "toggles": {}}
        for key, v in vars_.items():
            new["toggles"][key] = v.get()
        return merge_config(new)

    def modified_keys():
        out = set()
        for key, _d, _g, _l, _var, _kind in TOGGLES:
            if vars_[key].get() != defaults["toggles"][key]:
                out.add(key)
        return out

    # ---- Custom Checkmark Toggle (replaces clam's confusing 'X' indicator) ---
    class CheckToggle(tk.Frame):
        def __init__(self, parent, text, variable, bg=C["BG_CARD"], disabled=False, wraplength=0):
            super().__init__(parent, bg=bg, cursor="" if disabled else "hand2")
            self._var = variable
            self._bg = bg
            self._disabled = disabled
            self._box_border = tk.Frame(self, bg=C["BORDER"], padx=1, pady=1)
            self._box_border.pack(side="left", anchor="n", pady=(2, 0))
            self._box = tk.Label(
                self._box_border, text="", width=2, height=1,
                font=(UI_FONT, 8, "bold"), anchor="center", padx=0, pady=0,
            )
            self._box.pack()
            lbl_kwargs = {
                "text": text, "bg": bg,
                "fg": C["TEXT_MUTED"] if disabled else C["TEXT_PRIMARY"],
                "font": FONT_BODY, "anchor": "w", "justify": "left",
            }
            if wraplength:
                lbl_kwargs["wraplength"] = wraplength
            self._lbl = tk.Label(self, **lbl_kwargs)
            self._lbl.pack(side="left", padx=(8, 0), anchor="w")

            if not disabled:
                for w in (self, self._box_border, self._box, self._lbl):
                    w.bind("<Button-1>", self._toggle)
            self._trace_id = self._var.trace_add("write", lambda *_a: self._refresh())
            self.bind("<Destroy>", self._cleanup)
            self._refresh()

        def _cleanup(self, _e=None):
            if self._trace_id is not None:
                try:
                    self._var.trace_remove("write", self._trace_id)
                except Exception:
                    pass
                self._trace_id = None

        def _toggle(self, _e=None):
            if not self._disabled:
                self._var.set(not bool(self._var.get()))

        def _refresh(self):
            checked = bool(self._var.get())
            try:
                if self._disabled:
                    self._box_border.configure(bg=C["BORDER"])
                    self._box.configure(bg=C["BG_APP"], fg=C["TEXT_MUTED"], text="✓" if checked else "")
                elif checked:
                    self._box_border.configure(bg=C["ACCENT"])
                    self._box.configure(bg=C["ACCENT"], fg="#FFFFFF", text="✓")
                else:
                    self._box_border.configure(bg="#3B495E")
                    self._box.configure(bg=C["BG_INPUT"], fg=C["BG_INPUT"], text="")
            except tk.TclError:
                pass

        def set_bg(self, bg):
            self._bg = bg
            try:
                self.configure(bg=bg)
                self._lbl.configure(bg=bg)
            except tk.TclError:
                pass

    # ---- ScrollableFrame helper ----------------------------------------------
    class ScrollableFrame(tk.Frame):
        def __init__(self, parent, bg=C["BG_CARD"]):
            super().__init__(parent, bg=bg)
            self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
            self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                    style="Dark.Vertical.TScrollbar")
            self.inner = tk.Frame(self.canvas, bg=bg)
            self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.canvas.configure(yscrollcommand=self.sb.set)

            self.canvas.pack(side="left", fill="both", expand=True)
            self.sb.pack(side="right", fill="y")

            self.inner.bind("<Configure>", self._on_inner_configure)
            self.canvas.bind("<Configure>", self._on_canvas_configure)
            self.canvas.bind("<Enter>", self._bind_wheel)
            self.canvas.bind("<Leave>", self._unbind_wheel)
            self.inner.bind("<Enter>", self._bind_wheel)
            self.inner.bind("<Leave>", self._unbind_wheel)

        def _on_inner_configure(self, _e=None):
            self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()))
            if self.inner.winfo_reqheight() <= self.canvas.winfo_height():
                self.canvas.yview_moveto(0.0)

        def _on_canvas_configure(self, event):
            self.canvas.itemconfigure(self._win_id, width=event.width)
            if self.inner.winfo_reqheight() <= event.height:
                self.canvas.yview_moveto(0.0)

        def reset_scroll(self):
            self.canvas.yview_moveto(0.0)

        def _on_wheel(self, event):
            # Ignore wheel events when a combobox dropdown is active or content fits
            if event.widget and event.widget.winfo_class() in ("TCombobox", "Listbox"):
                return
            if self.inner.winfo_reqheight() <= self.canvas.winfo_height():
                self.canvas.yview_moveto(0.0)
                return
            if getattr(event, "num", None) == 4:
                self.canvas.yview_scroll(-3, "units")
            elif getattr(event, "num", None) == 5:
                self.canvas.yview_scroll(3, "units")
            elif event.delta:
                step = -1 if event.delta > 0 else 1
                self.canvas.yview_scroll(step * 3, "units")

        def _bind_wheel(self, _e=None):
            root.bind_all("<MouseWheel>", self._on_wheel)
            root.bind_all("<Button-4>", self._on_wheel)
            root.bind_all("<Button-5>", self._on_wheel)

        def _unbind_wheel(self, _e=None):
            root.unbind_all("<MouseWheel>")
            root.unbind_all("<Button-4>")
            root.unbind_all("<Button-5>")

    # ---- Card helper ---------------------------------------------------------
    def make_card(parent, title, subtitle=None):
        outer = tk.Frame(parent, bg=C["BORDER"], padx=1, pady=1)
        card = tk.Frame(outer, bg=C["BG_CARD"], padx=14, pady=12)
        card.pack(fill="both", expand=True)
        hdr_row = tk.Frame(card, bg=C["BG_CARD"])
        hdr_row.pack(fill="x", pady=(0, 8))
        tk.Label(hdr_row, text=title, bg=C["BG_CARD"], fg=C["TEXT_PRIMARY"], font=FONT_CARD).pack(side="left")
        if subtitle:
            tk.Label(hdr_row, text=subtitle, bg=C["BG_CARD"], fg=C["TEXT_MUTED"], font=FONT_SMALL).pack(side="right")
        content = tk.Frame(card, bg=C["BG_CARD"])
        content.pack(fill="both", expand=True)
        return outer, content

    # ---- Header Bar ----------------------------------------------------------
    hdr_outer = tk.Frame(root, bg=C["BORDER"])
    hdr_outer.pack(fill="x")
    hdr = tk.Frame(hdr_outer, bg=C["BG_HEADER"], padx=14, pady=10)
    hdr.pack(fill="x", pady=(0, 1))

    title_col = tk.Frame(hdr, bg=C["BG_HEADER"])
    title_col.pack(side="left")
    tk.Label(title_col, text="MLB The Show 16", bg=C["BG_HEADER"], fg=C["TEXT_PRIMARY"], font=FONT_TITLE).pack(side="left")
    backend_tag = "Metal · Apple Silicon" if IS_MACOS else ("Vulkan · Windows" if IS_WINDOWS else "Vulkan · Linux")
    tk.Label(
        title_col,
        text=f"  {backend_tag}  ·  BCUS01089",
        bg=C["BG_HEADER"], fg=C["TEXT_MUTED"], font=FONT_SMALL,
    ).pack(side="left", pady=(2, 0))

    right_hdr = tk.Frame(hdr, bg=C["BG_HEADER"])
    right_hdr.pack(side="right")

    # Segmented Simple | Dev switch
    mode_var = tk.StringVar(value="simple")
    seg_border = tk.Frame(right_hdr, bg=C["BORDER"], padx=1, pady=1)
    seg_border.pack(side="right", padx=(10, 0))
    seg_track = tk.Frame(seg_border, bg=C["BG_INPUT"], padx=2, pady=2)
    seg_track.pack()

    seg_btns = {}
    for val, lbl in (("simple", "Simple"), ("dev", "Dev")):
        b = tk.Label(
            seg_track, text=lbl, padx=12, pady=3, font=FONT_BADGE, cursor="hand2",
            bg=C["BG_INPUT"], fg=C["TEXT_SECONDARY"],
        )
        b.pack(side="left")
        b.bind("<Button-1>", lambda _e, v=val: mode_var.set(v))
        seg_btns[val] = b

    def update_seg_style():
        cur = mode_var.get()
        for v, b in seg_btns.items():
            if v == cur:
                b.configure(bg=C["ACCENT"], fg="#FFFFFF")
            else:
                b.configure(bg=C["BG_INPUT"], fg=C["TEXT_SECONDARY"])

    # Live Readiness Pill
    drawer_open = [False]
    readiness_pill = tk.Label(
        right_hdr, text="● Checking…", padx=10, pady=4, font=FONT_BADGE,
        cursor="hand2", bg=C["BG_INPUT"], fg=C["TEXT_SECONDARY"],
    )
    readiness_pill.pack(side="right")

    # ---- Collapsible Readiness Drawer ----------------------------------------
    drawer_outer = tk.Frame(root, bg=C["BORDER"])
    drawer_body = tk.Frame(drawer_outer, bg=C["BG_CARD"], padx=14, pady=10)
    drawer_body.pack(fill="x", pady=(0, 1))
    drawer_list = tk.Frame(drawer_body, bg=C["BG_CARD"])
    drawer_list.pack(fill="x")
    drawer_foot = tk.Frame(drawer_body, bg=C["BG_CARD"])
    drawer_foot.pack(fill="x", pady=(6, 0))
    ttk.Button(drawer_foot, text="Re-check paths", style="Secondary.TButton",
               command=lambda: refresh_readiness(force_toast=True)).pack(side="left")
    ttk.Button(drawer_foot, text="Hide", style="Ghost.TButton",
               command=lambda: set_drawer(False)).pack(side="right")

    def set_drawer(show):
        drawer_open[0] = bool(show)
        if drawer_open[0]:
            drawer_outer.pack(fill="x", after=hdr_outer)
        else:
            drawer_outer.pack_forget()

    readiness_pill.bind("<Button-1>", lambda _e: set_drawer(not drawer_open[0]))

    # ---- Bottom Action Bar (packed before body so it is never overlapped) ----
    bar_outer = tk.Frame(root, bg=C["BORDER"])
    bar_outer.pack(fill="x", side="bottom")
    bar = tk.Frame(bar_outer, bg=C["BG_HEADER"], padx=14, pady=10)
    bar.pack(fill="x", pady=(1, 0))
    bar.columnconfigure(1, weight=1)

    # Flat bordered button helper (avoids Tk 9.0 ttk.Button clipping in bottom bars)
    def make_bar_btn(parent, text):
        cb_ref = [None]
        wrap = tk.Frame(parent, bg=C["BORDER"], padx=1, pady=1)
        lbl = tk.Label(
            wrap, text=text, bg=C["BG_HOVER"], fg=C["TEXT_PRIMARY"],
            font=FONT_SMALL, padx=11, pady=5, cursor="hand2",
        )
        lbl.pack()
        lbl.bind("<Enter>", lambda _e: lbl.configure(bg="#2A384F"))
        lbl.bind("<Leave>", lambda _e: lbl.configure(bg=C["BG_HOVER"]))
        lbl.bind("<Button-1>", lambda _e: cb_ref[0]() if cb_ref[0] else None)
        return wrap, cb_ref

    left_actions = tk.Frame(bar, bg=C["BG_HEADER"])
    left_actions.grid(row=0, column=0, sticky="w")

    shortcut_lbl = "Create App" if IS_MACOS else "Create Shortcut"
    btn_shortcut_w, btn_shortcut_cb = make_bar_btn(left_actions, shortcut_lbl)
    btn_shortcut_w.pack(side="left", padx=(0, 6))
    btn_logs_w, btn_logs_cb = make_bar_btn(left_actions, "Open Logs")
    btn_logs_w.pack(side="left", padx=(0, 6))
    btn_reset_w, btn_reset_cb = make_bar_btn(left_actions, "Reset Defaults")
    btn_reset_w.pack(side="left")

    status_var = tk.StringVar(value="")
    status_lbl = tk.Label(
        bar, textvariable=status_var, bg=C["BG_HEADER"], fg=C["TEXT_SECONDARY"],
        font=FONT_SMALL, anchor="center",
    )
    status_lbl.grid(row=0, column=1, sticky="ew", padx=10)

    btn_launch = ttk.Button(bar, text="▶  Launch Game", style="Primary.TButton")
    btn_launch.grid(row=0, column=2, sticky="e")

    # ---- Body container (Simple vs Dev) --------------------------------------
    body = tk.Frame(root, bg=C["BG_APP"])
    body.pack(fill="both", expand=True)

    # ---- SIMPLE MODE ---------------------------------------------------------
    simple_frame = tk.Frame(body, bg=C["BG_APP"], padx=16, pady=14)

    # Game Paths Card (Simple)
    spaths_outer, spaths = make_card(simple_frame, "Game Paths", "Auto-detected next to repo")
    spaths_outer.pack(fill="x", pady=(0, 12))
    simple_path_dots = {}
    for i, (key, label) in enumerate([
        ("work_dir", "Work folder"),
        ("eboot", "Decrypted EBOOT"),
    ]):
        dot = tk.Label(spaths, text="●", bg=C["BG_CARD"], fg=C["TEXT_MUTED"], font=FONT_SMALL)
        dot.grid(row=i, column=0, sticky="w", padx=(0, 6), pady=5)
        simple_path_dots[key] = dot
        tk.Label(spaths, text=label, bg=C["BG_CARD"], fg=C["TEXT_SECONDARY"], font=FONT_BODY).grid(
            row=i, column=1, sticky="w", padx=(0, 10), pady=5
        )
        ttk.Entry(spaths, textvariable=pvars[key], style="Dark.TEntry").grid(
            row=i, column=2, sticky="ew", padx=(0, 8), pady=5
        )
        def browse_s(k=key):
            p = filedialog.askdirectory() if k == "work_dir" else filedialog.askopenfilename()
            if p:
                pvars[k].set(p)
        ttk.Button(spaths, text="Browse…", style="Secondary.TButton", command=browse_s).grid(
            row=i, column=3, pady=5
        )
    spaths.columnconfigure(2, weight=1)

    # Display & Visuals Card (Simple)
    sset_outer, sset = make_card(simple_frame, "Display & Visuals", "Measured defaults active")
    sset_outer.pack(fill="x", pady=(0, 10))

    # Friendly dropdown mappings synced bidirectionally with underlying vars_
    def make_mapped_combo(parent, var_key, label_map, row, col, label_text):
        inv_map = {v: k for k, v in label_map.items()}
        disp = tk.StringVar(value=label_map.get(vars_[var_key].get(), next(iter(label_map.values()))))
        syncing = [False]
        def _from_disp(*_a):
            if syncing[0]:
                return
            code = inv_map.get(disp.get())
            if code is not None and vars_[var_key].get() != code:
                syncing[0] = True
                try:
                    vars_[var_key].set(code)
                finally:
                    syncing[0] = False
        def _from_var(*_a):
            if syncing[0]:
                return
            lbl = label_map.get(vars_[var_key].get())
            if lbl is not None and disp.get() != lbl:
                syncing[0] = True
                try:
                    disp.set(lbl)
                finally:
                    syncing[0] = False
        disp.trace_add("write", _from_disp)
        vars_[var_key].trace_add("write", _from_var)
        tk.Label(parent, text=label_text, bg=C["BG_CARD"], fg=C["TEXT_SECONDARY"], font=FONT_BODY).grid(
            row=row, column=col, sticky="w", pady=5, padx=(0, 10)
        )
        cb = ttk.Combobox(
            parent, textvariable=disp, values=list(label_map.values()),
            state="readonly", width=18, style="Dark.TCombobox",
        )
        cb.grid(row=row, column=col + 1, sticky="w", pady=5, padx=(0, 18))
        return cb

    RES_LABELS = {
        "100": "720p (100%)",
        "150": "1080p (150%)",
        "200": "1440p (200%)",
        "300": "4K (300%)",
    }
    SHARP_LABELS = {
        "0": "Off (0%)",
        "35": "Subtle (35%)",
        "50": "Medium (50%)",
        "65": "Balanced (65%)",
        "80": "Crisp (80%)",
        "100": "Max (100%)",
    }
    if IS_MACOS:
        ANISO_LABELS = {"0": "Off (0)", "4": "4x", "8": "8x", "16": "16x"}
    else:
        ANISO_LABELS = {"0": "Off (0)", "1": "Guest (1)", "4": "4x", "8": "8x", "16": "16x"}

    make_mapped_combo(sset, "res_scale", RES_LABELS, 0, 0, "Resolution")
    make_mapped_combo(sset, "eng_aniso", ANISO_LABELS, 1, 0, "Anisotropic Filtering")
    make_mapped_combo(sset, "vk_sharp", SHARP_LABELS, 2, 0, "Sharpening (CAS)")

    # Quick toggles row
    sep = tk.Frame(sset, bg=C["BORDER"], height=1)
    sep.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(10, 10))
    checks = tk.Frame(sset, bg=C["BG_CARD"])
    checks.grid(row=4, column=0, columnspan=4, sticky="w")
    CheckToggle(checks, text="VSync", variable=vars_["vsync"], bg=C["BG_CARD"]).pack(
        side="left", padx=(0, 18)
    )
    if IS_MACOS:
        CheckToggle(
            checks, text="Fullscreen (Ctrl+Cmd+F)", variable=vars_["fullscreen"],
            bg=C["BG_CARD"], disabled=True,
        ).pack(side="left", padx=(0, 18))
    else:
        CheckToggle(checks, text="Fullscreen", variable=vars_["fullscreen"], bg=C["BG_CARD"]).pack(
            side="left", padx=(0, 18)
        )
    CheckToggle(checks, text="FPS / Frametime HUD", variable=vars_["mangohud"], bg=C["BG_CARD"]).pack(
        side="left"
    )

    simple_note = tk.Label(
        simple_frame,
        text="Linux and Windows use Vulkan; macOS (Apple Silicon) uses Metal. Switch to Dev mode for advanced engine and profiling toggles.",
        bg=C["BG_APP"], fg=C["TEXT_MUTED"], font=FONT_SMALL, justify="left", anchor="w", wraplength=580,
    )
    simple_note.pack(fill="x", pady=(4, 0))

    # ---- DEV MODE ------------------------------------------------------------
    dev_frame = tk.Frame(body, bg=C["BG_APP"], padx=12, pady=8)

    # Dev Utility Toolbar: Search + Modified filter + Config Copy/Paste/Load/Save
    dev_toolbar = tk.Frame(dev_frame, bg=C["BG_APP"])
    dev_toolbar.pack(fill="x", pady=(0, 8))

    search_var = tk.StringVar(value="")
    search_box = tk.Frame(dev_toolbar, bg=C["BG_APP"])
    search_box.pack(side="left", fill="x", expand=True)
    search_entry = ttk.Entry(search_box, textvariable=search_var, style="Dark.TEntry", width=32)
    search_entry.pack(side="left", fill="x", expand=True)
    tk.Label(search_box, text="", bg=C["BG_APP"], width=1).pack(side="left")

    search_clear_btn = ttk.Button(
        search_box, text="×", style="Ghost.TButton", width=2,
        command=lambda: search_var.set(""),
    )
    search_clear_btn.pack(side="left", padx=(0, 6))

    mod_only = [False]
    mod_btn = ttk.Button(dev_toolbar, text="Modified (0)", style="Secondary.TButton")
    mod_btn.pack(side="left", padx=(0, 8))

    # Dev config action buttons
    cfg_bar = tk.Frame(dev_toolbar, bg=C["BG_APP"])
    cfg_bar.pack(side="right")

    # Search / Modified unified results view (shown when search_var or mod_only is active)
    filter_container = tk.Frame(dev_frame, bg=C["BORDER"], padx=1, pady=1)
    filter_scroll = ScrollableFrame(filter_container, bg=C["BG_CARD"])
    filter_scroll.pack(fill="both", expand=True)

    # Notebook with ScrollableFrame inside every tab
    nb = ttk.Notebook(dev_frame, style="Dark.TNotebook")
    nb.pack(fill="both", expand=True)

    # Paths tab
    ptab_scroll = ScrollableFrame(nb, bg=C["BG_CARD"])
    nb.add(ptab_scroll, text="Paths")
    ptab = tk.Frame(ptab_scroll.inner, bg=C["BG_CARD"], padx=14, pady=12)
    ptab.pack(fill="both", expand=True)
    for i, (key, label) in enumerate([
        ("work_dir", "Work folder (vfs/, build dirs)"),
        ("eboot", "Decrypted EBOOT (your copy)"),
        ("build_dir", "Build dir (inside work folder)"),
        ("exe_name", "Executable name"),
    ]):
        tk.Label(ptab, text=label, bg=C["BG_CARD"], fg=C["TEXT_SECONDARY"], font=FONT_BODY).grid(
            row=i, column=0, sticky="w", pady=6, padx=(0, 12)
        )
        ttk.Entry(ptab, textvariable=pvars[key], style="Dark.TEntry", width=52).grid(
            row=i, column=1, sticky="ew", padx=(0, 8), pady=6
        )
        if key in ("work_dir", "eboot"):
            def browse_d(k=key):
                p = filedialog.askdirectory() if k == "work_dir" else filedialog.askopenfilename()
                if p:
                    pvars[k].set(p)
            ttk.Button(ptab, text="Browse…", style="Secondary.TButton", command=browse_d).grid(
                row=i, column=2, pady=6
            )
    ptab.columnconfigure(1, weight=1)

    resolved_exe_lbl = tk.Label(
        ptab, text="", bg=C["BG_INPUT"], fg=C["TEXT_SECONDARY"], font=FONT_MONO,
        anchor="w", padx=10, pady=8, justify="left",
    )
    resolved_exe_lbl.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(12, 0))

    # Build a toggle row widget (used in both Notebook tabs and unified Search/Filter view)
    toggle_row_widgets = {}  # key -> list of (row_frame, main_widget, env_label, mod_dot)

    def build_toggle_row(parent, key, show_group=False):
        _, _d, group, label, _var, kind = TOGGLES[TOGGLE_INDEX[key]]
        is_mod = vars_[key].get() != defaults["toggles"][key]
        row_bg = C["BG_MODIFIED"] if is_mod else C["BG_CARD"]

        row_f = tk.Frame(parent, bg=row_bg, padx=10, pady=5)
        row_f.pack(fill="x", pady=(0, 1))

        dot = tk.Label(
            row_f, text="●" if is_mod else " ", width=2,
            bg=row_bg, fg=C["ACCENT"], font=FONT_SMALL,
        )
        dot.pack(side="left", anchor="n", pady=(2, 0))

        # Pack right_f BEFORE left_f so right-hand controls & env tags never clip,
        # and create Combobox directly inside right_f so stacking order never hides it.
        right_f = tk.Frame(row_f, bg=row_bg)
        right_f.pack(side="right", padx=(10, 0))

        display_label = f"[{group}]  {label}" if show_group else label
        env_tag = _env_tag_for_toggle(key)

        if not (kind == "bool" or kind.startswith("fixed")):
            choices = kind.split(":", 1)[1].split(",")
            ctrl_w = ttk.Combobox(
                right_f, textvariable=vars_[key], values=choices,
                state="readonly", width=11, style="Dark.TCombobox",
            )
            ctrl_w.pack(side="right", padx=(10, 0))

        env_lbl = tk.Label(right_f, text=env_tag, bg=row_bg, fg=C["TEXT_MUTED"], font=FONT_MONO)
        env_lbl.pack(side="right")

        left_f = tk.Frame(row_f, bg=row_bg)
        left_f.pack(side="left", fill="x", expand=True)

        if kind == "bool" or kind.startswith("fixed"):
            main_w = CheckToggle(left_f, text=display_label, variable=vars_[key], bg=row_bg, wraplength=480)
            main_w.pack(side="left", anchor="w")
        else:
            main_w = tk.Label(
                left_f, text=display_label, bg=row_bg, fg=C["TEXT_PRIMARY"],
                font=FONT_BODY, anchor="w", justify="left", wraplength=460,
            )
            main_w.pack(side="left", anchor="w")

        return (row_f, left_f, right_f, dot, main_w, env_lbl, kind)

    TOGGLE_INDEX = {t[0]: idx for idx, t in enumerate(TOGGLES)}
    groups = []
    for t in TOGGLES:
        if t[2] not in groups:
            groups.append(t[2])

    tab_scrolls = [ptab_scroll]
    for group in groups:
        group_keys = [t[0] for t in TOGGLES if t[2] == group]
        tab_scroll = ScrollableFrame(nb, bg=C["BG_CARD"])
        tab_scrolls.append(tab_scroll)
        nb.add(tab_scroll, text=f"{group} ({len(group_keys)})")
        pad_f = tk.Frame(tab_scroll.inner, bg=C["BG_CARD"], padx=6, pady=8)
        pad_f.pack(fill="x", anchor="n")
        for key in group_keys:
            w_tuple = build_toggle_row(pad_f, key, show_group=False)
            toggle_row_widgets.setdefault(key, []).append(w_tuple)

    def _on_tab_change(_e=None):
        idx = nb.index(nb.select())
        if 0 <= idx < len(tab_scrolls):
            tab_scrolls[idx].reset_scroll()
    nb.bind("<<NotebookTabChanged>>", _on_tab_change)

    dev_note = tk.Label(
        dev_frame,
        text="Linux and Windows use Vulkan; macOS (Apple Silicon) uses Metal. Options marked [Vulkan] are ignored on macOS.",
        bg=C["BG_APP"], fg=C["TEXT_MUTED"], font=FONT_SMALL, anchor="w",
    )
    dev_note.pack(fill="x", pady=(6, 0))

    def refresh_modified_styles():
        mods = modified_keys()
        mod_btn.configure(text=f"Modified ({len(mods)})")
        for key, widgets in toggle_row_widgets.items():
            is_mod = key in mods
            row_bg = C["BG_MODIFIED"] if is_mod else C["BG_CARD"]
            for (row_f, left_f, right_f, dot, main_w, env_lbl, kind) in widgets:
                try:
                    row_f.configure(bg=row_bg)
                    left_f.configure(bg=row_bg)
                    right_f.configure(bg=row_bg)
                    dot.configure(bg=row_bg, text="●" if is_mod else " ")
                    env_lbl.configure(bg=row_bg)
                    if kind == "bool" or kind.startswith("fixed"):
                        main_w.set_bg(row_bg)
                    else:
                        main_w.configure(bg=row_bg)
                except tk.TclError:
                    pass

    def rebuild_filter_view(*_args):
        q = search_var.get().strip().lower()
        active = bool(q) or mod_only[0]
        if not active:
            filter_container.pack_forget()
            nb.pack(fill="both", expand=True, before=dev_note)
            return

        nb.pack_forget()
        filter_container.pack(fill="both", expand=True, before=dev_note)
        for child in filter_scroll.inner.winfo_children():
            child.destroy()

        mods = modified_keys()
        matches = []
        for key, _d, group, label, _var, _kind in TOGGLES:
            if mod_only[0] and key not in mods:
                continue
            env_tag = _env_tag_for_toggle(key).lower()
            if q and (q not in label.lower() and q not in key.lower() and q not in env_tag and q not in group.lower()):
                continue
            matches.append(key)

        pad_f = tk.Frame(filter_scroll.inner, bg=C["BG_CARD"], padx=6, pady=8)
        pad_f.pack(fill="x", anchor="n")
        filter_scroll.reset_scroll()
        if not matches:
            tk.Label(
                pad_f, text="No matching toggles.", bg=C["BG_CARD"], fg=C["TEXT_MUTED"],
                font=FONT_BODY, pady=24,
            ).pack()
            return
        for key in matches:
            build_toggle_row(pad_f, key, show_group=True)

    def toggle_mod_only():
        mod_only[0] = not mod_only[0]
        rebuild_filter_view()

    mod_btn.configure(command=toggle_mod_only)
    search_var.trace_add("write", rebuild_filter_view)

    # ---- Inline Status State -------------------------------------------------
    toast_after_id = [None]
    active_proc = [None]
    last_log_path = [None]

    def set_status(text, color=C["TEXT_SECONDARY"], auto_clear_ms=0, clickable_path=None):
        if toast_after_id[0] is not None:
            try:
                root.after_cancel(toast_after_id[0])
            except Exception:
                pass
            toast_after_id[0] = None
        status_var.set(text)
        status_lbl.configure(fg=color, cursor="hand2" if clickable_path else "")
        last_log_path[0] = clickable_path
        if auto_clear_ms > 0:
            def _clear():
                if active_proc[0] is None:
                    status_var.set("")
                    status_lbl.configure(cursor="")
                    last_log_path[0] = None
            toast_after_id[0] = root.after(auto_clear_ms, _clear)

    def on_status_click(_e=None):
        if last_log_path[0]:
            try:
                open_path_in_os(last_log_path[0])
            except Exception as exc:
                set_status(f"Could not open log: {exc}", C["DANGER"], 4000)

    status_lbl.bind("<Button-1>", on_status_click)

    # ---- Config & Utility Actions --------------------------------------------
    def do_copy():
        try:
            text = json.dumps(collect(), indent=2)
            root.clipboard_clear()
            root.clipboard_append(text)
            set_status("✓ Config copied to clipboard", C["SUCCESS"], 3500)
        except tk.TclError as e:
            set_status(f"✗ Copy failed: {e}", C["DANGER"], 4000)

    def do_paste():
        try:
            data = json.loads(root.clipboard_get())
        except (tk.TclError, json.JSONDecodeError) as e:
            set_status(f"✗ Clipboard does not hold valid JSON: {e}", C["DANGER"], 4500)
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            set_status(f"✗ Clipboard JSON is not a {FORMAT} config", C["DANGER"], 4500)
            return
        apply_cfg_to_vars(merge_config(data))
        set_status("✓ Config pasted from clipboard", C["SUCCESS"], 3500)

    def do_save():
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not p:
            return
        try:
            Path(p).write_text(json.dumps(collect(), indent=2) + "\n", encoding="utf-8")
            set_status(f"✓ Saved {Path(p).name}", C["SUCCESS"], 3500)
        except OSError as e:
            set_status(f"✗ Save failed: {e}", C["DANGER"], 4500)

    def do_load():
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not p:
            return
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            set_status(f"✗ Load failed: {e}", C["DANGER"], 4500)
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            set_status(f"✗ Not a {FORMAT} config file", C["DANGER"], 4500)
            return
        apply_cfg_to_vars(merge_config(data))
        set_status(f"✓ Loaded {Path(p).name}", C["SUCCESS"], 3500)

    def apply_cfg_to_vars(c):
        for k, v in c["paths"].items():
            if k in pvars:
                pvars[k].set(v)
        _syncing_vsync[0] = True
        try:
            for k, v in c["toggles"].items():
                if k in vars_:
                    vars_[k].set(v)
        finally:
            _syncing_vsync[0] = False
        refresh_modified_styles()
        if mod_only[0] or search_var.get().strip():
            rebuild_filter_view()
        schedule_readiness()
        schedule_autosave()

    def do_reset():
        mods = modified_keys()
        if mods and not messagebox.askyesno(
            "Reset to Defaults",
            f"Reset {len(mods)} modified setting(s) back to the measured defaults?",
        ):
            return
        c = collect()
        c["toggles"] = dict(defaults["toggles"])
        apply_cfg_to_vars(c)
        set_status("✓ Defaults restored", C["SUCCESS"], 3500)

    def do_open_logs():
        out_root = Path(pvars["work_dir"].get()) / "launcher_out"
        try:
            out_root.mkdir(parents=True, exist_ok=True)
            open_path_in_os(out_root)
            set_status(f"Opened {out_root.name}/", C["TEXT_SECONDARY"], 2500)
        except Exception as e:
            set_status(f"✗ Could not open logs: {e}", C["DANGER"], 4500)

    def do_install_shortcut():
        try:
            _path, msg = install_shortcut()
            set_status(f"✓ {msg}", C["SUCCESS"], 6000)
        except Exception as e:
            set_status(f"✗ Shortcut failed: {e}", C["DANGER"], 5000)

    for text, cmd in (("Copy", do_copy), ("Paste", do_paste), ("Load…", do_load), ("Save…", do_save)):
        ttk.Button(cfg_bar, text=text, style="Secondary.TButton", command=cmd).pack(side="left", padx=(4, 0))

    btn_shortcut_cb[0] = do_install_shortcut
    btn_logs_cb[0] = do_open_logs
    btn_reset_cb[0] = do_reset

    # ---- Live Readiness & Auto-Save ------------------------------------------
    readiness_after = [None]
    autosave_after = [None]

    def refresh_readiness(force_toast=False):
        c = collect()
        checks = inspect_paths(c)
        bad = [item for item in checks if not item[1]]

        # Update Simple mode inline dots
        simple_path_dots["work_dir"].configure(
            fg=C["SUCCESS"] if Path(c["paths"]["work_dir"]).exists() else C["DANGER"]
        )
        simple_path_dots["eboot"].configure(
            fg=C["SUCCESS"] if Path(c["paths"]["eboot"]).exists() else C["DANGER"]
        )

        # Update Dev mode resolved executable preview
        ex = exe_path(c)
        ex_ok = ex.exists()
        resolved_exe_lbl.configure(
            text=f"{'✓' if ex_ok else '✗'}  Resolved executable: {ex}",
            fg=C["SUCCESS"] if ex_ok else C["DANGER"],
        )

        # Update Readiness Pill
        if not bad:
            readiness_pill.configure(text="● Ready ▾", bg=C["SUCCESS_BG"], fg=C["SUCCESS"])
        else:
            n = len(bad)
            readiness_pill.configure(
                text=f"● {n} {'Issue' if n == 1 else 'Issues'} ▾",
                bg=C["DANGER_BG"], fg=C["DANGER"],
            )

        # Rebuild Readiness Drawer rows
        for child in drawer_list.winfo_children():
            child.destroy()
        for lbl, ok, detail in checks:
            r = tk.Frame(drawer_list, bg=C["BG_CARD"])
            r.pack(fill="x", pady=2)
            tk.Label(
                r, text="✓" if ok else "✗", width=2, bg=C["BG_CARD"],
                fg=C["SUCCESS"] if ok else C["DANGER"], font=FONT_BADGE,
            ).pack(side="left", anchor="n")
            tk.Label(
                r, text=lbl, width=16, anchor="w", bg=C["BG_CARD"],
                fg=C["TEXT_PRIMARY"], font=FONT_BADGE,
            ).pack(side="left", anchor="n")
            tk.Label(
                r, text=detail, bg=C["BG_CARD"],
                fg=C["TEXT_SECONDARY"] if ok else C["DANGER"],
                font=FONT_SMALL, anchor="w", justify="left", wraplength=540,
            ).pack(side="left", fill="x", expand=True)

        if force_toast:
            if not bad:
                set_status("✓ All checks passed — ready to launch", C["SUCCESS"], 3500)
            else:
                set_status(f"✗ {len(bad)} path issue(s) found", C["DANGER"], 4000)

    def schedule_readiness(*_args):
        if readiness_after[0] is not None:
            try:
                root.after_cancel(readiness_after[0])
            except Exception:
                pass
        readiness_after[0] = root.after(250, refresh_readiness)

    def schedule_autosave(*_args):
        if not persist_autosave:
            return
        if autosave_after[0] is not None:
            try:
                root.after_cancel(autosave_after[0])
            except Exception:
                pass
        autosave_after[0] = root.after(400, lambda: save_auto_config(collect()))

    for v in pvars.values():
        v.trace_add("write", schedule_readiness)
        v.trace_add("write", schedule_autosave)
    for v in vars_.values():
        v.trace_add("write", lambda *_a: (refresh_modified_styles(), schedule_autosave()))

    # ---- Non-Blocking Launch Lifecycle ---------------------------------------
    def poll_game():
        proc = active_proc[0]
        if proc is None:
            return
        rc = proc.poll()
        if rc is None:
            root.after(500, poll_game)
            return
        try:
            proc.log_file.close()
        except Exception:
            pass
        active_proc[0] = None
        btn_launch.configure(state="normal", text="▶  Launch Game")
        if rc == 0:
            set_status("✓ Game exited cleanly (click to open game.log)", C["SUCCESS"], 0, proc.log_path)
        else:
            set_status(f"✗ Game exited with code {rc} (click to open game.log)", C["DANGER"], 0, proc.log_path)

    def do_launch(_e=None):
        if active_proc[0] is not None:
            return
        c = collect()
        if persist_autosave:
            save_auto_config(c)
        problems = check_paths(c)
        if problems:
            refresh_readiness()
            set_drawer(True)
            set_status(f"✗ Fix {len(problems)} path issue(s) before launching", C["DANGER"], 5000)
            return
        try:
            proc = launch(c, hwnd=root.winfo_id())
        except Exception as e:
            set_status(f"✗ Launch failed: {e}", C["DANGER"], 6000)
            return
        active_proc[0] = proc
        btn_launch.configure(state="disabled", text="●  Running…")
        set_status(f"● Running (PID {proc.pid}) — click to view game.log", C["WARNING"], 0, proc.log_path)
        root.after(500, poll_game)

    btn_launch.configure(command=do_launch)

    # ---- Mode Switching & In-Place Window Sizing -----------------------------
    first_layout = [True]

    def apply_mode(*_args):
        update_seg_style()
        simple_frame.pack_forget()
        dev_frame.pack_forget()

        if mode_var.get() == "dev":
            dev_frame.pack(fill="both", expand=True)
            w, h = 880, 680
            root.minsize(740, 540)
        else:
            simple_frame.pack(fill="both", expand=True)
            w, h = 640, 490
            root.minsize(560, 440)

        root.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        if first_layout[0]:
            first_layout[0] = False
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
        else:
            x = min(max(0, root.winfo_x()), max(0, sw - w))
            y = min(max(0, root.winfo_y()), max(0, sh - h))
        root.geometry(f"{w}x{h}+{x}+{y}")

    mode_var.trace_add("write", apply_mode)

    # Keyboard shortcuts
    mod_key = "Command" if IS_MACOS else "Control"
    root.bind(f"<{mod_key}-Return>", do_launch)
    def focus_search(_e=None):
        if mode_var.get() != "dev":
            mode_var.set("dev")
        search_entry.focus_set()
        search_entry.select_range(0, "end")
    root.bind(f"<{mod_key}-f>", focus_search)
    def on_escape(_e=None):
        if drawer_open[0]:
            set_drawer(False)
        elif search_var.get():
            search_var.set("")
        elif mod_only[0]:
            mod_only[0] = False
            rebuild_filter_view()
    root.bind("<Escape>", on_escape)

    def on_close():
        if persist_autosave:
            save_auto_config(collect())
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    # Initial render
    refresh_modified_styles()
    refresh_readiness()
    apply_mode()
    root.mainloop()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="load a config JSON (paste output of Copy)")
    ap.add_argument("--print-config", action="store_true", help="print the effective config and exit")
    ap.add_argument("--show-env", action="store_true", help="print the env the game would get and exit")
    ap.add_argument("--headless", action="store_true", help="launch without the GUI")
    ap.add_argument("--install-shortcut", action="store_true", help="create a Desktop / App Menu shortcut and exit")
    args = ap.parse_args(argv)

    if args.install_shortcut:
        try:
            _path, msg = install_shortcut()
            print(f"[launcher] {msg}")
            return 0
        except Exception as e:
            print(f"[launcher] Error: {e}", file=sys.stderr)
            return 1

    # Keep CLI modes deterministic (default_config unless --config passed);
    # GUI mode restores auto-saved user preferences unless --config was passed.
    if args.config:
        cfg = merge_config(json.loads(Path(args.config).read_text(encoding="utf-8")))
        persist = False
    elif args.print_config or args.show_env or args.headless:
        cfg = default_config()
        persist = False
    else:
        cfg = load_saved_config()
        persist = True

    if args.print_config:
        print(json.dumps(cfg, indent=2))
        return 0
    if args.show_env:
        env = build_env(cfg, out_dir="<out>")
        for k in sorted(env):
            if k.startswith(("PS3", "SPU", "GCM", "VK_", "SPURS", "__GL", "MANGOHUD")):
                print(f"{k}={env[k]}")
        return 0
    if args.headless:
        proc = launch(cfg)
        try:
            rc = proc.wait()
        finally:
            proc.log_file.close()
        print(f"[launcher] game exited rc={rc}; log: {proc.log_path}")
        return rc
    run_gui(cfg, persist_autosave=persist)
    return 0


if __name__ == "__main__":
    sys.exit(main())
