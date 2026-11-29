#!/usr/bin/env python3
"""MLB 16 launcher: Simple & Dev modes, paths, and shareable config (macOS, Windows, Linux).

Stdlib only (Python 3.9+, tkinter). Starts the recomp executable with the
environment that tools/play_windowed.sh / tools/play_macos.sh set, so a run
from here matches the measured setup. It does not mount discs, decrypt, or
touch game data.

    python mlb16_launcher.py                 GUI
    python mlb16_launcher.py --print-config  print the current config as JSON
    python mlb16_launcher.py --config f.json run headless with a saved config
    python mlb16_launcher.py --show-env      print the env the game would get

Config format (also what "Copy config" puts on the clipboard):
    {"format": "mlb16-launcher-1", "paths": {...}, "toggles": {...}}
Anything missing from a pasted config falls back to the defaults below.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

FORMAT = "mlb16-launcher-1"
IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"

# ---- paths -------------------------------------------------------------------
# Relative to this file: tools/launcher/ -> mlb16-recomp -> the work folder.
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_PATHS = {
    # folder with vfs/, shader cache and the build directories
    "work_dir": str(REPO.parent / "recomp-work"),
    # decrypted EBOOT made from YOUR copy of the game (never shipped)
    "eboot": str(REPO.parent / "EBOOT.elf"),
    # build directory inside work_dir that contains the executable
    "build_dir": "build-macos" if IS_MACOS else "build-soa",
    # executable name without extension; ".exe" is added on Windows
    "exe_name": "MyGameRecomp",
}

# ---- toggles -----------------------------------------------------------------
# (key, default, group, label, env var, kind). kind: bool -> "1"/"0";
# choice -> the value as given. Defaults match tools/play_windowed.sh.
TOGGLES = [
    # Window and presentation
    ("vsync", True, "Window", "VSync (recommended on macOS / Wayland)", None, "bool"),
    ("present_mode", "fifo", "Window", "Vulkan present mode (fifo / mailbox)", "PS3RECOMP_VK_PRESENT_MODE", "choice:fifo,mailbox"),
    ("present_new_only", True, "Window", "Present only new frames", "PS3RECOMP_VK_PRESENT_NEW_ONLY", "bool"),
    ("present_pace", True, "Window", "Even out present cadence (pacer)", "PS3RECOMP_VK_PACE", "bool"),
    ("dummy_black", True, "Window", "Black dummy for unbound textures", "VK_DUMMY_BLACK", "bool"),
    ("fullscreen", False, "Window", "Fullscreen", "PS3RECOMP_VK_FULLSCREEN", "bool"),
    # Performance (measured wins)
    ("wcb", "2", "Performance", "Readback WCB (0 off / 2 ondemand / 3 async)", "PS3RECOMP_RSX_WCB", "choice:0,2,3"),
    ("cube_rt", True, "Performance", "GPU cube render targets", "PS3RECOMP_RSX_CUBE_RT", "bool"),
    ("tex_pin", True, "Performance", "Texture pin (never evict this frame)", "PS3RECOMP_RSX_TEX_PIN", "bool"),
    ("tex_dirty", True, "Performance", "Texture dirty tracking (no hashing)", "PS3RECOMP_TEX_DIRTY", "bool"),
    ("tick_in_drain", False, "Performance", "Complete flips inside drain", "PS3RECOMP_TICK_IN_DRAIN", "bool"),
    ("flip_on_done", True, "Performance", "Complete flips when presented (even frame pacing)", "PS3RECOMP_FLIP_ON_DONE", "bool"),
    ("vk_pipeline_cache", True, "Performance", "Keep compiled pipelines between sessions", "PS3RECOMP_VK_PIPELINE_CACHE", "bool"),
    ("walker_wake", True, "Performance", "Walker wake fix", "PS3RECOMP_WALKER_WAKE", "bool"),
    ("remap_flat", True, "Performance", "Flat remap (walker)", "PS3RECOMP_REMAP_FLAT", "bool"),
    ("remap_fast", True, "Performance", "Remap recent-reference memo", "PS3RECOMP_REMAP_FAST", "bool"),
    ("pipe_memo", True, "Performance", "Pipeline answer memo", "PS3RECOMP_PIPE_MEMO", "bool"),
    ("eng_prog_memo", True, "Performance", "Engine program memo", "PS3RECOMP_ENG_PROG_MEMO", "bool"),
    ("vk_draw_state", True, "Performance", "Vulkan draw state cache", "PS3RECOMP_VK_DRAW_STATE", "bool"),
    ("vk_vtx_pre", True, "Performance", "Vulkan vertex prepass", "PS3RECOMP_VK_VTX_PRE", "bool"),
    ("vk_pass_keep", True, "Performance", "Keep render pass open", "PS3RECOMP_VK_PASS_KEEP", "bool"),
    ("wcb_prefetch", True, "Performance", "WCB prefetch", "PS3RECOMP_RSX_WCB_PREFETCH", "bool"),
    ("wcb_stream", True, "Performance", "WCB stream", "PS3RECOMP_RSX_WCB_STREAM", "bool"),
    ("eng_texcache", True, "Performance", "4096 texture cache (outfield/stadium cuts)", "PS3RECOMP_ENG_TEXCACHE", "bool"),
    ("eng_target_bloom", True, "Performance", "Target address bloom filter", "PS3RECOMP_ENG_TARGET_BLOOM", "bool"),
    ("eng_texmemo_local", True, "Performance", "Local VRAM texture bind memo", "PS3RECOMP_ENG_TEXMEMO_LOCAL", "bool"),
    ("vk_view_memo", True, "Performance", "O(1) Vulkan surface view memo", "PS3RECOMP_VK_VIEW_MEMO", "bool"),
    ("vk_batch_creates", True, "Performance", "Batch Vulkan create/cube copies into draw batch", "PS3RECOMP_VK_BATCH_CREATES", "bool"),
    ("eng_depth_gpu", True, "Performance", "Keep clear-only shadow zetas on GPU (fixes wide-cam 16fps)", "PS3RECOMP_ENG_DEPTH_GPU", "bool"),
    ("eng_shadow_const", True, "Performance", "Shared 1x1 constant shadow depth texture", "PS3RECOMP_ENG_SHADOW_CONST", "bool"),
    ("native_fill", True, "Performance", "Native memset/texture-fill/adler32 (removes intro video start/end hitches; needs tools/native_fill patch)", "PS3RECOMP_NATIVE_FILL", "bool"),
    ("pipe_async", False, "Performance", "Async pipeline skip (OFF: causes dark lighting)", "PS3RECOMP_PIPE_ASYNC", "bool"),
    ("pin", False, "Performance", "Thread affinity pinning (physical core / CCX isolation)", "PS3RECOMP_PIN", "bool"),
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
    ("eng_aniso", "16", "Visual", "Anisotropic filtering (0 off / 1 guest / 4 / 8 / 16x)", "PS3RECOMP_ENG_ANISO", "choice:0,1,4,8,16"),
    ("vk_sharp", "65", "Visual", "FidelityFX CAS sharpening % (0 off .. 100)", "PS3RECOMP_VK_SHARP", "choice:0,35,50,65,80,100"),
    ("no_subpix_cull", "2", "Visual", "Face/eye pin-hole fix (0=720p, 1=2x grid, 2=full/zero holes)", "PS3RECOMP_C690_NO_SUBPIXEL_CULL", "choice:0,1,2"),
    ("crowd_fix", True, "Visual", "Crowd sub-draw state fix", "PS3RECOMP_CROWD_FIX", "bool"),
    ("swz_rt", True, "Visual", "Swizzled render targets (tiled wipes)", "PS3RECOMP_ENG_SWZ_RT", "bool"),
    ("depth_bias", True, "Visual", "Guest polygon offset (shadow acne)", "PS3RECOMP_VK_DEPTH_BIAS", "bool"),
    ("fp_txd", True, "Visual", "TXD/DDX/DDY shader translate (jerseys)", "PS3RECOMP_FP_TXD", "bool"),
    ("dof_patch", True, "Visual", "Depth of field patch", "PS3RECOMP_DOF_PATCH", "bool"),
    # Diagnostics (cost frame time when on)
    ("hitch_diag", "0", "Diagnostics", "Hitch flight recorder ms (0 off / 50 / 100)", "PS3RECOMP_HITCH_DIAG", "choice:0,50,100"),
    ("frame_dump", False, "Diagnostics", "Dump frame.ppm every 30 frames (8.3 MB/s at 1080p)", None, "bool"),
    ("c690_stats", False, "Diagnostics", "c690 stats (costs ~2 fps)", "PS3RECOMP_C690_STATS", "bool"),
    ("walker_prof", True, "Diagnostics", "Walker profile lines", "PS3RECOMP_WALKER_PROF", "bool"),
    ("present_stats", True, "Diagnostics", "Present stats", "PS3RECOMP_VK_PRESENT_STATS", "bool"),
    ("timeline", True, "Diagnostics", "Hitch timeline recorder", None, "fixed-timeline"),
    ("shader_cache", True, "Diagnostics", "Shader disk cache", "PS3RECOMP_SHADER_DISK_CACHE", "bool"),
    ("mangohud", True, "Diagnostics", "MangoHud / In-Game Overlay (FPS, Frametime, GPU)", None, "bool"),
]
TOGGLE_BY_KEY = {t[0]: t for t in TOGGLES}

# Fixed environment that every run gets (from play_windowed.sh).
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
        for k, v in (cfg.get("toggles") or {}).items():
            if k in TOGGLE_BY_KEY:
                base["toggles"][k] = v
    return base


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
        env["PS3RECOMP_VK_DUMP"] = str(Path(out_dir) / "frame.ppm")
        env["PS3RECOMP_VK_DUMP_EVERY"] = "30"
    else:
        env.pop("PS3RECOMP_VK_DUMP", None)
        env.pop("PS3RECOMP_VK_DUMP_EVERY", None)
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
    # Built-in Vulkan HUD and CSV logging (cross-platform Linux/Windows)
    if cfg["toggles"].get("mangohud", False):
        env["PS3RECOMP_HUD"] = "1"
        env["PS3RECOMP_HUD_CSV"] = out_dir
        env["PS3RECOMP_VK_PRESENT_STATS"] = "1"
        if env.get("PS3RECOMP_EXTERNAL_MANGOHUD") == "1":
            env["MANGOHUD"] = "1"
            env["MANGOHUD_CONFIG"] = (
                f"fps,frametime,frame_timing,fps_metrics=avg,0.01,0.001,"
                f"cpu_stats,gpu_stats,core_load,core_load_change,gpu_load_change,"
                f"output_folder={out_dir},autostart_log=1,log_duration=0,log_interval=0"
            )
    else:
        env["MANGOHUD"] = "0"
        env["PS3RECOMP_HUD"] = "0"
    # VSync: Metal uses PS3RECOMP_METAL_VSYNC; Vulkan uses fifo (vsync on) vs mailbox (off).
    vsync = bool(cfg["toggles"].get("vsync", True))
    if IS_MACOS:
        env["PS3RECOMP_METAL_VSYNC"] = "1" if vsync else "0"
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
        msl_cache.mkdir(parents=True, exist_ok=True)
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


def check_paths(cfg):
    """Return a list of problems (empty if ready)."""
    problems = []
    exe = exe_path(cfg)
    if not exe.exists():
        problems.append(f"executable not found: {exe} (build first)")
    eb = Path(cfg["paths"]["eboot"])
    if not eb.exists():
        problems.append(f"EBOOT not found: {eb} (decrypt from your own copy)")
    vfs = Path(cfg["paths"]["work_dir"]) / "vfs"
    if not vfs.exists():
        problems.append(f"vfs folder not found: {vfs}")
    # The game reads its disc through vfs/PS3_GAME. On Windows that is a junction
    # to the mounted ISO, so a dangling link means the ISO is not mounted.
    disc = vfs / "PS3_GAME" / "USRDIR"
    if not disc.exists():
        problems.append(f"disc not readable: {disc} (mount the MLB The Show 16 ISO, then retry)")
    install = vfs / "game" / "BCUS01089"
    if not install.exists():
        problems.append(f"installed update not found: {install} (copy BCUS01089 from RPCS3's dev_hdd0)")
    game_data = vfs / "game" / "BCUS01089_R"
    if game_data.exists():
        ext = game_data / "USRDIR" / "MLBPS3_EXT.WAD"
        gd = game_data / "USRDIR" / "MLBPS3_GD.WAD"
        if not ext.exists() or not gd.exists():
            problems.append(
                f"game data incomplete: {game_data} (missing MLBPS3_EXT.WAD or MLBPS3_GD.WAD). "
                "Delete BCUS01089_R to reinstall, or copy clean BCUS01089_R from RPCS3's dev_hdd0."
            )
        elif ext.stat().st_size < 4_000_000_000 or gd.stat().st_size < 4_000_000_000:
            problems.append(
                f"game data corrupted/truncated in {game_data} "
                f"(MLBPS3_EXT.WAD: {ext.stat().st_size} B, MLBPS3_GD.WAD: {gd.stat().st_size} B). "
                "Delete BCUS01089_R to reinstall, or copy clean BCUS01089_R from RPCS3's dev_hdd0."
            )
    return problems


def launch(cfg, hwnd=None):
    """Start the game with its output captured to out/game.log.

    The returned Popen has an attribute `log_path` so callers can point the user at it.
    """
    problems = check_paths(cfg)
    if problems:
        raise SystemExit("\n".join(problems))
    out = Path(cfg["paths"]["work_dir"]) / "launcher_out" / _stamp()
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(cfg, indent=2))
    env = build_env(cfg, out_dir=str(out))
    exe = str(exe_path(cfg))
    cmd = [exe, cfg["paths"]["eboot"]]
    if cfg["toggles"].get("mangohud", False):
        if not IS_WINDOWS and os.environ.get("PS3RECOMP_EXTERNAL_MANGOHUD") == "1":
            import shutil
            mangohud_bin = shutil.which("mangohud")
            if mangohud_bin:
                cmd = [mangohud_bin] + cmd
            else:
                print("[launcher] mangohud binary not in PATH; falling back to native HUD")
        else:
            print("[launcher] Native HUD in-game overlay enabled (PS3RECOMP_HUD=1)")
    log_path = out / "game.log"
    print(f"[launcher] output -> {out}")
    print("[launcher] " + " ".join(cmd))
    # Both streams go to one file, line-buffered, so a crash still leaves the last lines.
    log = open(log_path, "w", encoding="utf-8", errors="replace", buffering=1)
    log.write(f"[launcher] {' '.join(cmd)}\n")
    proc = subprocess.Popen(
        cmd, env=env, cwd=cfg["paths"]["work_dir"],
        stdout=log, stderr=subprocess.STDOUT,
    )
    proc.log_path = log_path
    proc.log_file = log  # closed by the caller after wait()
    return proc


def _stamp():
    import time
    return time.strftime("%Y%m%d_%H%M%S")


# ---- GUI ---------------------------------------------------------------------
def run_gui(cfg):
    if IS_WINDOWS:
        try:
            import ctypes
            user32 = ctypes.windll.user32
            h_desk = user32.OpenDesktopA(b"Default", 0, False, 0x10000000)
            if h_desk:
                user32.SetThreadDesktop(h_desk)
        except Exception:
            pass

    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("MLB 16 Launcher")

    vars_ = {}
    pvars = {}
    for key in ("work_dir", "eboot", "build_dir", "exe_name"):
        pvars[key] = tk.StringVar(value=cfg["paths"][key])
    for key, _d, _g, _label, _var, kind in TOGGLES:
        if kind == "bool" or kind.startswith("fixed"):
            vars_[key] = tk.BooleanVar(value=bool(cfg["toggles"][key]))
        else:
            vars_[key] = tk.StringVar(value=str(cfg["toggles"][key]))

    # Keep Vulkan present_mode synced when VSync is toggled (non-macOS).
    def on_vsync_change(*_args):
        if not IS_MACOS and "present_mode" in vars_:
            vars_["present_mode"].set("fifo" if vars_["vsync"].get() else "mailbox")
    vars_["vsync"].trace_add("write", on_vsync_change)

    # Header bar with Simple / Dev mode switch
    hdr = ttk.Frame(root, padding=(12, 10, 12, 4))
    hdr.pack(fill="x")
    ttk.Label(hdr, text="MLB The Show 16", font=("", 14, "bold")).pack(side="left")
    mode_var = tk.StringVar(value="simple")
    mode_box = ttk.Frame(hdr)
    mode_box.pack(side="right")
    ttk.Radiobutton(mode_box, text="Simple", value="simple", variable=mode_var).pack(side="left", padx=4)
    ttk.Radiobutton(mode_box, text="Dev", value="dev", variable=mode_var).pack(side="left", padx=4)

    body = ttk.Frame(root)
    body.pack(fill="both", expand=True)

    # ---- Simple Mode frame ---------------------------------------------------
    simple_frame = ttk.Frame(body, padding=12)

    spaths = ttk.LabelFrame(simple_frame, text="Game Paths", padding=10)
    spaths.pack(fill="x", pady=(0, 10))
    for i, (key, label) in enumerate([
        ("work_dir", "Work folder"),
        ("eboot", "Decrypted EBOOT"),
    ]):
        ttk.Label(spaths, text=label).grid(row=i, column=0, sticky="w", pady=4)
        ttk.Entry(spaths, textvariable=pvars[key], width=42).grid(row=i, column=1, sticky="ew", padx=6)
        def browse_s(k=key):
            p = filedialog.askdirectory() if k == "work_dir" else filedialog.askopenfilename()
            if p:
                pvars[k].set(p)
        ttk.Button(spaths, text="Browse", command=browse_s).grid(row=i, column=2)
    spaths.columnconfigure(1, weight=1)

    sset = ttk.LabelFrame(simple_frame, text="Graphics & Display", padding=10)
    sset.pack(fill="x", pady=(0, 10))

    RES_LABELS = {
        "100": "720p (100%)",
        "150": "1080p (150%)",
        "200": "1440p (200%)",
        "300": "4K (300%)",
    }
    RES_INV = {v: k for k, v in RES_LABELS.items()}
    res_display = tk.StringVar(value=RES_LABELS.get(vars_["res_scale"].get(), "1080p (150%)"))
    def on_res_display(*_a):
        code = RES_INV.get(res_display.get())
        if code and vars_["res_scale"].get() != code:
            vars_["res_scale"].set(code)
    def on_res_var(*_a):
        lbl = RES_LABELS.get(vars_["res_scale"].get())
        if lbl and res_display.get() != lbl:
            res_display.set(lbl)
    res_display.trace_add("write", on_res_display)
    vars_["res_scale"].trace_add("write", on_res_var)

    ttk.Label(sset, text="Resolution").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Combobox(sset, textvariable=res_display, values=list(RES_LABELS.values()),
                 state="readonly", width=16).grid(row=0, column=1, sticky="w", padx=8)

    ttk.Label(sset, text="Sharpening (CAS %)").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Combobox(sset, textvariable=vars_["vk_sharp"], values=["0", "35", "50", "65", "80", "100"],
                 state="readonly", width=16).grid(row=1, column=1, sticky="w", padx=8)

    ttk.Label(sset, text="Anisotropic Filtering").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Combobox(sset, textvariable=vars_["eng_aniso"], values=["0", "1", "4", "8", "16"],
                 state="readonly", width=16).grid(row=2, column=1, sticky="w", padx=8)

    checks = ttk.Frame(sset)
    checks.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 2))
    ttk.Checkbutton(checks, text="VSync", variable=vars_["vsync"]).pack(side="left", padx=(0, 14))
    ttk.Checkbutton(checks, text="Fullscreen", variable=vars_["fullscreen"]).pack(side="left", padx=(0, 14))
    ttk.Checkbutton(checks, text="FPS / Frametime HUD", variable=vars_["mangohud"]).pack(side="left")

    # ---- Dev Mode frame (full tabbed notebook) -------------------------------
    dev_frame = ttk.Frame(body)
    nb = ttk.Notebook(dev_frame)
    nb.pack(fill="both", expand=True, padx=8, pady=4)

    # Paths tab
    ptab = ttk.Frame(nb, padding=10)
    nb.add(ptab, text="Paths")
    for i, (key, label) in enumerate([
        ("work_dir", "Work folder (vfs/, build dirs)"),
        ("eboot", "EBOOT (your decrypted copy)"),
        ("build_dir", "Build dir (name inside work folder)"),
        ("exe_name", "Executable name"),
    ]):
        ttk.Label(ptab, text=label).grid(row=i, column=0, sticky="w", pady=4)
        ttk.Entry(ptab, textvariable=pvars[key], width=60).grid(row=i, column=1, sticky="ew", padx=6)
        if key in ("work_dir", "eboot"):
            def browse(k=key):
                p = filedialog.askdirectory() if k == "work_dir" else filedialog.askopenfilename()
                if p:
                    pvars[k].set(p)
            ttk.Button(ptab, text="Browse", command=browse).grid(row=i, column=2)
    ptab.columnconfigure(1, weight=1)

    # Toggle tabs by group
    groups = []
    for t in TOGGLES:
        if t[2] not in groups:
            groups.append(t[2])
    for group in groups:
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text=group)
        row = 0
        for key, _d, g, label, var, kind in TOGGLES:
            if g != group:
                continue
            if kind == "bool" or kind.startswith("fixed"):
                ttk.Checkbutton(tab, text=label, variable=vars_[key]).grid(row=row, column=0, sticky="w", pady=2)
            else:
                choices = kind.split(":", 1)[1].split(",")
                ttk.Label(tab, text=label).grid(row=row, column=0, sticky="w", pady=2)
                ttk.Combobox(tab, textvariable=vars_[key], values=choices, state="readonly", width=10).grid(
                    row=row, column=1, sticky="w")
            row += 1

    def collect():
        new = {"format": FORMAT, "paths": {k: v.get() for k, v in pvars.items()}, "toggles": {}}
        for key, v in vars_.items():
            new["toggles"][key] = v.get()
        return merge_config(new)

    def do_copy():
        text = json.dumps(collect(), indent=2)
        root.clipboard_clear()
        root.clipboard_append(text)
        messagebox.showinfo("Copied", "Config copied to the clipboard.")

    def do_paste():
        try:
            data = json.loads(root.clipboard_get())
        except (tk.TclError, json.JSONDecodeError) as e:
            messagebox.showerror("Paste failed", f"Clipboard does not hold a config: {e}")
            return
        if data.get("format") != FORMAT:
            messagebox.showerror("Paste failed", f"Not a {FORMAT} config.")
            return
        c = merge_config(data)
        for k, v in c["paths"].items():
            pvars[k].set(v)
        for k, v in c["toggles"].items():
            if k in vars_:
                vars_[k].set(v)

    def do_save():
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if p:
            Path(p).write_text(json.dumps(collect(), indent=2))

    def do_load():
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not p:
            return
        c = merge_config(json.loads(Path(p).read_text()))
        for k, v in c["paths"].items():
            pvars[k].set(v)
        for k, v in c["toggles"].items():
            if k in vars_:
                vars_[k].set(v)

    def do_check():
        problems = check_paths(collect())
        messagebox.showinfo("Check", "\n".join(problems) if problems else "Ready to launch.")

    def do_launch():
        c = collect()
        problems = check_paths(c)
        if problems:
            messagebox.showerror("Not ready", "\n".join(problems))
            return
        proc = launch(c, hwnd=root.winfo_id())
        messagebox.showinfo("Started", f"Game started.\nLog: {proc.log_path}")

    # Bottom action bars (compact in Simple mode, full config tools in Dev mode)
    bar = ttk.Frame(root, padding=(12, 4, 12, 10))
    bar.pack(fill="x")
    dev_btns = []
    for text, cmd in [
        ("Copy config", do_copy), ("Paste config", do_paste),
        ("Save...", do_save), ("Load...", do_load),
    ]:
        b = ttk.Button(bar, text=text, command=cmd)
        dev_btns.append(b)
    btn_check = ttk.Button(bar, text="Check paths", command=do_check)
    btn_launch = ttk.Button(bar, text="Launch", command=do_launch)

    note_lbl = ttk.Label(
        root,
        text=("macOS uses Metal; Linux uses Vulkan; Windows supports D3D12 and Vulkan. "
              "Switch to Dev mode for all per-subsystem and profiling toggles."),
        foreground="#555",
        wraplength=720,
    )

    def apply_mode(*_args):
        simple_frame.pack_forget()
        dev_frame.pack_forget()
        note_lbl.pack_forget()
        for b in dev_btns:
            b.pack_forget()
        btn_check.pack_forget()
        btn_launch.pack_forget()

        if mode_var.get() == "dev":
            dev_frame.pack(fill="both", expand=True)
            for b in dev_btns:
                b.pack(side="left", padx=3)
            btn_check.pack(side="left", padx=3)
            btn_launch.pack(side="right", padx=3)
            note_lbl.pack(padx=12, pady=(0, 8))
            w, h = 780, 640
        else:
            simple_frame.pack(fill="both", expand=True)
            btn_check.pack(side="left", padx=3)
            btn_launch.pack(side="right", padx=3)
            w, h = 540, 390

        root.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - w) // 2)
        y = max(0, (root.winfo_screenheight() - h) // 2)
        root.geometry(f"{w}x{h}+{x}+{y}")

    mode_var.trace_add("write", apply_mode)
    apply_mode()
    root.mainloop()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="load a config JSON (paste output of Copy config)")
    ap.add_argument("--print-config", action="store_true", help="print the effective config and exit")
    ap.add_argument("--show-env", action="store_true", help="print the env the game would get and exit")
    ap.add_argument("--headless", action="store_true", help="launch without the GUI")
    args = ap.parse_args(argv)

    cfg = default_config()
    if args.config:
        cfg = merge_config(json.loads(Path(args.config).read_text()))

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
    run_gui(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
