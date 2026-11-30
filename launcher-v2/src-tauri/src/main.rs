#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use chrono::Local;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::HashMap;
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter, State};

const FORMAT: &str = "mlb16-launcher-1";

#[derive(Debug, Clone, Serialize, Deserialize)]
struct PathsConfig {
    work_dir: String,
    eboot: String,
    build_dir: String,
    exe_name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct LauncherConfig {
    format: String,
    paths: PathsConfig,
    toggles: Map<String, Value>,
}

#[derive(Debug, Clone, Serialize)]
struct PathCheck {
    label: String,
    ok: bool,
    detail: String,
}

#[derive(Debug, Clone, Serialize)]
struct GameStatus {
    running: bool,
    pid: Option<u32>,
    log_path: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
struct GameExitedPayload {
    code: i32,
    log_path: String,
}

#[derive(Debug, Clone, Serialize)]
struct InitState {
    platform: String,
    backend: String,
    config: LauncherConfig,
    defaults: LauncherConfig,
    checks: Vec<PathCheck>,
    game_status: GameStatus,
}

struct AppState {
    game: Arc<Mutex<GameStatus>>,
}

fn platform_name() -> &'static str {
    if cfg!(target_os = "macos") {
        "macos"
    } else if cfg!(target_os = "windows") {
        "windows"
    } else {
        "linux"
    }
}

fn backend_label() -> &'static str {
    if cfg!(target_os = "macos") {
        "Metal · Apple Silicon"
    } else if cfg!(target_os = "windows") {
        "Vulkan · Windows"
    } else {
        "Vulkan · Linux"
    }
}

/// Locate the workspace parent containing `recomp-work` / `EBOOT.elf`.
fn detect_workspace_root() -> PathBuf {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        let mut p = exe.as_path();
        for _ in 0..6 {
            if let Some(parent) = p.parent() {
                candidates.push(parent.to_path_buf());
                p = parent;
            }
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        let mut p = cwd.as_path();
        for _ in 0..5 {
            candidates.push(p.to_path_buf());
            if let Some(parent) = p.parent() {
                p = parent;
            } else {
                break;
            }
        }
    }
    for c in &candidates {
        if c.join("recomp-work").is_dir() || c.join("EBOOT.elf").is_file() {
            return c.clone();
        }
        if let Some(parent) = c.parent() {
            if parent.join("recomp-work").is_dir() || parent.join("EBOOT.elf").is_file() {
                return parent.to_path_buf();
            }
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

fn default_build_dir(work_dir: &Path) -> String {
    if cfg!(target_os = "macos") {
        return "build-macos".to_string();
    }
    if cfg!(target_os = "windows") {
        if !work_dir.join("build-soa").join("MyGameRecomp.exe").exists()
            && work_dir.join("build-depth").join("MyGameRecomp.exe").exists()
        {
            return "build-depth".to_string();
        }
    }
    "build-soa".to_string()
}

fn default_toggles() -> Map<String, Value> {
    let mut m = Map::new();
    let pairs: &[(&str, Value)] = &[
        // Window
        ("vsync", Value::Bool(true)),
        ("present_mode", Value::String("fifo".into())),
        ("present_new_only", Value::Bool(true)),
        ("present_pace", Value::Bool(true)),
        ("dummy_black", Value::Bool(true)),
        ("fullscreen", Value::Bool(false)),
        // Performance
        ("wcb", Value::String("2".into())),
        ("cube_rt", Value::Bool(true)),
        ("tex_pin", Value::Bool(true)),
        ("tex_dirty", Value::Bool(true)),
        ("tick_in_drain", Value::Bool(false)),
        ("flip_on_done", Value::Bool(true)),
        ("vk_pipeline_cache", Value::Bool(true)),
        ("shader_cache", Value::Bool(true)),
        ("walker_wake", Value::Bool(true)),
        ("remap_flat", Value::Bool(true)),
        ("remap_fast", Value::Bool(true)),
        ("pipe_memo", Value::Bool(true)),
        ("eng_prog_memo", Value::Bool(true)),
        ("vk_draw_state", Value::Bool(true)),
        ("vk_pass_keep", Value::Bool(true)),
        ("wcb_prefetch", Value::Bool(true)),
        ("wcb_stream", Value::Bool(true)),
        ("eng_texcache", Value::Bool(true)),
        ("eng_target_bloom", Value::Bool(true)),
        ("eng_texmemo_local", Value::Bool(true)),
        ("vk_view_memo", Value::Bool(true)),
        ("vk_batch_creates", Value::Bool(true)),
        ("eng_depth_gpu", Value::Bool(true)),
        ("eng_shadow_const", Value::Bool(true)),
        ("native_fill", Value::Bool(true)),
        ("pipe_async", Value::Bool(false)),
        ("pin", Value::Bool(false)),
        // SPU
        ("spu_mfc_cache", Value::Bool(true)),
        ("spu_ftz", Value::Bool(true)),
        ("c690_soa", Value::Bool(true)),
        ("spu_float_approx", Value::Bool(true)),
        ("spurs_pm_fast", Value::Bool(true)),
        ("spurs_native", Value::Bool(true)),
        ("nop_skip", Value::Bool(true)),
        ("ref_immediate", Value::Bool(true)),
        // Library
        ("lwcond_real", Value::Bool(true)),
        ("audio_pace", Value::Bool(true)),
        ("fs_write_check", Value::Bool(true)),
        ("spurs_teardown", Value::Bool(true)),
        ("gcm_offset_sync", Value::Bool(true)),
        ("flip_tick_own", Value::Bool(true)),
        ("prepare_flip_ret", Value::Bool(true)),
        ("gcm_handler_thread", Value::Bool(true)),
        ("gcm_flipcb_ontick", Value::Bool(true)),
        // Visual
        ("res_scale", Value::String("150".into())),
        ("eng_aniso", Value::String("16".into())),
        ("vk_sharp", Value::String("65".into())),
        ("no_subpix_cull", Value::String("2".into())),
        ("crowd_fix", Value::Bool(true)),
        ("swz_rt", Value::Bool(true)),
        ("depth_bias", Value::Bool(true)),
        ("fp_txd", Value::Bool(true)),
        ("dof_patch", Value::Bool(true)),
        // Diagnostics
        ("mangohud", Value::Bool(true)),
        ("hitch_diag", Value::String("0".into())),
        ("frame_dump", Value::Bool(false)),
        ("c690_stats", Value::Bool(false)),
        ("walker_prof", Value::Bool(true)),
        ("present_stats", Value::Bool(true)),
        ("timeline", Value::Bool(true)),
    ];
    for (k, v) in pairs {
        m.insert((*k).to_string(), v.clone());
    }
    m
}

fn default_config() -> LauncherConfig {
    let root = detect_workspace_root();
    let work_dir = root.join("recomp-work");
    let build_dir = default_build_dir(&work_dir);
    LauncherConfig {
        format: FORMAT.to_string(),
        paths: PathsConfig {
            work_dir: work_dir.to_string_lossy().to_string(),
            eboot: root.join("EBOOT.elf").to_string_lossy().to_string(),
            build_dir,
            exe_name: "MyGameRecomp".to_string(),
        },
        toggles: default_toggles(),
    }
}

fn merge_config(raw: Value) -> LauncherConfig {
    let mut base = default_config();
    if let Some(obj) = raw.as_object() {
        if let Some(p) = obj.get("paths").and_then(|v| v.as_object()) {
            if let Some(s) = p.get("work_dir").and_then(|v| v.as_str()) {
                base.paths.work_dir = s.to_string();
            }
            if let Some(s) = p.get("eboot").and_then(|v| v.as_str()) {
                base.paths.eboot = s.to_string();
            }
            if let Some(s) = p.get("build_dir").and_then(|v| v.as_str()) {
                base.paths.build_dir = s.to_string();
            }
            if let Some(s) = p.get("exe_name").and_then(|v| v.as_str()) {
                base.paths.exe_name = s.to_string();
            }
        }
        if let Some(t) = obj.get("toggles").and_then(|v| v.as_object()) {
            for (k, v) in t {
                if base.toggles.contains_key(k) {
                    base.toggles.insert(k.clone(), v.clone());
                }
            }
            if t.contains_key("vsync") && !t.contains_key("present_mode") {
                let vsync = t.get("vsync").and_then(|v| v.as_bool()).unwrap_or(true);
                base.toggles.insert(
                    "present_mode".into(),
                    Value::String(if vsync { "fifo" } else { "mailbox" }.into()),
                );
            }
        }
    }
    base
}

fn saved_config_path(cfg: &LauncherConfig) -> PathBuf {
    PathBuf::from(&cfg.paths.work_dir).join("launcher_config.json")
}

fn load_saved_config() -> LauncherConfig {
    let base = default_config();
    let p = saved_config_path(&base);
    if let Ok(text) = fs::read_to_string(&p) {
        if let Ok(val) = serde_json::from_str::<Value>(&text) {
            if val.get("format").and_then(|v| v.as_str()) == Some(FORMAT) {
                return merge_config(val);
            }
        }
    }
    base
}

fn resolve_exe_path(cfg: &LauncherConfig) -> PathBuf {
    let mut name = cfg.paths.exe_name.clone();
    if name.to_lowercase().ends_with(".exe") {
        name.truncate(name.len() - 4);
    }
    if cfg!(target_os = "windows") {
        name.push_str(".exe");
    }
    PathBuf::from(&cfg.paths.work_dir)
        .join(&cfg.paths.build_dir)
        .join(name)
}

fn inspect_paths_internal(cfg: &LauncherConfig) -> Vec<PathCheck> {
    let mut checks = Vec::new();
    let guide = if cfg!(target_os = "macos") {
        "docs/MACOS.md"
    } else if cfg!(target_os = "windows") {
        "docs/WINDOWS.md"
    } else {
        "SETUP.md"
    };

    let exe = resolve_exe_path(cfg);
    if exe.exists() {
        checks.push(PathCheck {
            label: "Executable".into(),
            ok: true,
            detail: exe.to_string_lossy().to_string(),
        });
    } else {
        checks.push(PathCheck {
            label: "Executable".into(),
            ok: false,
            detail: format!(
                "Executable not found: {} — build first (see {}; or set Build dir in Dev mode)",
                exe.display(),
                guide
            ),
        });
    }

    if cfg!(target_os = "windows") && exe.exists() {
        let sdl = exe.parent().unwrap_or(Path::new(".")).join("SDL2.dll");
        checks.push(PathCheck {
            label: "SDL2.dll".into(),
            ok: sdl.exists(),
            detail: if sdl.exists() {
                sdl.to_string_lossy().to_string()
            } else {
                format!(
                    "SDL2.dll not found next to {} — copy from %VULKAN_SDK%\\Bin\\SDL2.dll",
                    exe.display()
                )
            },
        });
    }

    let eb = PathBuf::from(&cfg.paths.eboot);
    checks.push(PathCheck {
        label: "Decrypted EBOOT".into(),
        ok: eb.exists(),
        detail: if eb.exists() {
            eb.to_string_lossy().to_string()
        } else {
            format!("EBOOT not found: {} — decrypt v01.10 EBOOT.BIN from your copy", eb.display())
        },
    });

    let vfs = PathBuf::from(&cfg.paths.work_dir).join("vfs");
    checks.push(PathCheck {
        label: "VFS folder".into(),
        ok: vfs.exists(),
        detail: if vfs.exists() {
            vfs.to_string_lossy().to_string()
        } else {
            format!("VFS folder not found: {} (see {})", vfs.display(), guide)
        },
    });

    let disc = vfs.join("PS3_GAME").join("USRDIR");
    checks.push(PathCheck {
        label: "Game disc (ISO)".into(),
        ok: disc.exists(),
        detail: if disc.exists() {
            vfs.join("PS3_GAME").to_string_lossy().to_string()
        } else if cfg!(target_os = "macos") {
            format!("Disc not readable: {} — mount ISO and symlink vfs/PS3_GAME (see docs/MACOS.md)", disc.display())
        } else if cfg!(target_os = "windows") {
            format!("Disc not readable: {} — mount ISO and create vfs\\PS3_GAME junction (see docs/WINDOWS.md)", disc.display())
        } else {
            format!("Disc not readable: {} — mount ISO (udisksctl loop-setup) and symlink vfs/PS3_GAME", disc.display())
        },
    });

    let update = vfs.join("game").join("BCUS01089");
    checks.push(PathCheck {
        label: "v01.10 Update".into(),
        ok: update.exists(),
        detail: if update.exists() {
            update.to_string_lossy().to_string()
        } else {
            format!("Installed update not found: {} — copy from RPCS3 dev_hdd0/game/BCUS01089", update.display())
        },
    });

    let game_data = vfs.join("game").join("BCUS01089_R");
    if game_data.exists() {
        let ext = game_data.join("USRDIR").join("MLBPS3_EXT.WAD");
        let gd = game_data.join("USRDIR").join("MLBPS3_GD.WAD");
        let ext_len = fs::metadata(&ext).map(|m| m.len()).unwrap_or(0);
        let gd_len = fs::metadata(&gd).map(|m| m.len()).unwrap_or(0);
        if !ext.exists() || !gd.exists() {
            checks.push(PathCheck {
                label: "Game Data WADs".into(),
                ok: false,
                detail: format!("Missing MLBPS3_EXT.WAD or MLBPS3_GD.WAD in {}", game_data.display()),
            });
        } else if ext_len < 4_000_000_000 || gd_len < 4_000_000_000 {
            checks.push(PathCheck {
                label: "Game Data WADs".into(),
                ok: false,
                detail: format!("Game data truncated in {} (copy clean BCUS01089_R from RPCS3)", game_data.display()),
            });
        } else {
            checks.push(PathCheck {
                label: "Game Data WADs".into(),
                ok: true,
                detail: game_data.to_string_lossy().to_string(),
            });
        }
    } else {
        checks.push(PathCheck {
            label: "Game Data WADs".into(),
            ok: true,
            detail: "Will install on first boot (or copy dev_hdd0/game/BCUS01089_R)".into(),
        });
    }

    checks
}

fn get_bool(t: &Map<String, Value>, k: &str, def: bool) -> bool {
    t.get(k).and_then(|v| v.as_bool()).unwrap_or(def)
}

fn get_str(t: &Map<String, Value>, k: &str, def: &str) -> String {
    t.get(k)
        .and_then(|v| v.as_str())
        .map(|s| s.to_string())
        .unwrap_or_else(|| def.to_string())
}

fn build_game_env(cfg: &LauncherConfig, out_dir: &Path) -> HashMap<String, String> {
    let mut env: HashMap<String, String> = std::env::vars().collect();
    let fixed: &[(&str, &str)] = &[
        ("PS3_TITLE", "BCUS01089"),
        ("PS3RECOMP_PUMP_MS", "8"),
        ("PS3RECOMP_VK_DUMP_ASYNC", "1"),
        ("PS3RECOMP_SHADER_CACHE_STABLE_KEY", "1"),
        ("VK_DRAW_BATCH", "1"),
        ("VK_FRAME_PIPELINE", "1"),
        ("SPURS_READY_LEVEL", "1"),
        ("SPURS_NO_IDLE_PROBE", "1"),
        ("PS3RECOMP_VK_GUEST_PROGRAMS", "1"),
        ("PS3RECOMP_VK_WINDOW", "1"),
        ("__GL_SYNC_TO_VBLANK", "0"),
    ];
    for (k, v) in fixed {
        env.insert((*k).into(), (*v).into());
    }

    let work = PathBuf::from(&cfg.paths.work_dir);
    env.insert("PS3_VFS_ROOT".into(), work.join("vfs").to_string_lossy().into_owned());
    env.insert("PS3_GAMEDATA_ROOT".into(), cfg.paths.work_dir.clone());
    env.remove("PAD_FILE");

    let t = &cfg.toggles;
    let bool_vars: &[(&str, &str)] = &[
        ("present_new_only", "PS3RECOMP_VK_PRESENT_NEW_ONLY"),
        ("present_pace", "PS3RECOMP_VK_PACE"),
        ("dummy_black", "VK_DUMMY_BLACK"),
        ("fullscreen", "PS3RECOMP_VK_FULLSCREEN"),
        ("cube_rt", "PS3RECOMP_RSX_CUBE_RT"),
        ("tex_pin", "PS3RECOMP_RSX_TEX_PIN"),
        ("tex_dirty", "PS3RECOMP_TEX_DIRTY"),
        ("tick_in_drain", "PS3RECOMP_TICK_IN_DRAIN"),
        ("flip_on_done", "PS3RECOMP_FLIP_ON_DONE"),
        ("vk_pipeline_cache", "PS3RECOMP_VK_PIPELINE_CACHE"),
        ("shader_cache", "PS3RECOMP_SHADER_DISK_CACHE"),
        ("walker_wake", "PS3RECOMP_WALKER_WAKE"),
        ("remap_flat", "PS3RECOMP_REMAP_FLAT"),
        ("remap_fast", "PS3RECOMP_REMAP_FAST"),
        ("pipe_memo", "PS3RECOMP_PIPE_MEMO"),
        ("eng_prog_memo", "PS3RECOMP_ENG_PROG_MEMO"),
        ("vk_draw_state", "PS3RECOMP_VK_DRAW_STATE"),
        ("vk_pass_keep", "PS3RECOMP_VK_PASS_KEEP"),
        ("wcb_prefetch", "PS3RECOMP_RSX_WCB_PREFETCH"),
        ("wcb_stream", "PS3RECOMP_RSX_WCB_STREAM"),
        ("eng_texcache", "PS3RECOMP_ENG_TEXCACHE"),
        ("eng_target_bloom", "PS3RECOMP_ENG_TARGET_BLOOM"),
        ("eng_texmemo_local", "PS3RECOMP_ENG_TEXMEMO_LOCAL"),
        ("vk_view_memo", "PS3RECOMP_VK_VIEW_MEMO"),
        ("vk_batch_creates", "PS3RECOMP_VK_BATCH_CREATES"),
        ("eng_depth_gpu", "PS3RECOMP_ENG_DEPTH_GPU"),
        ("eng_shadow_const", "PS3RECOMP_ENG_SHADOW_CONST"),
        ("native_fill", "PS3RECOMP_NATIVE_FILL"),
        ("pipe_async", "PS3RECOMP_PIPE_ASYNC"),
        ("pin", "PS3RECOMP_PIN"),
        ("spu_mfc_cache", "SPU_MFC_LOOKUP_CACHE"),
        ("spu_ftz", "PS3RECOMP_SPU_FTZ"),
        ("c690_soa", "PS3RECOMP_C690_SOA"),
        ("spu_float_approx", "PS3RECOMP_SPU_FLOAT_APPROX"),
        ("nop_skip", "GCM_NOP_SKIP"),
        ("ref_immediate", "GCM_REF_IMMEDIATE"),
        ("lwcond_real", "PS3_LWCOND_REAL"),
        ("audio_pace", "PS3RECOMP_AUDIO_PACE"),
        ("fs_write_check", "PS3RECOMP_FS_WRITE_CHECK"),
        ("spurs_teardown", "PS3RECOMP_SPURS_TEARDOWN"),
        ("gcm_offset_sync", "PS3RECOMP_GCM_OFFSET_SYNC"),
        ("flip_tick_own", "PS3RECOMP_FLIP_TICK_OWN_STATE"),
        ("prepare_flip_ret", "PS3RECOMP_PREPARE_FLIP_RET"),
        ("gcm_handler_thread", "GCM_HANDLER_THREAD"),
        ("gcm_flipcb_ontick", "GCM_FLIPCB_ONTICK"),
        ("crowd_fix", "PS3RECOMP_CROWD_FIX"),
        ("swz_rt", "PS3RECOMP_ENG_SWZ_RT"),
        ("depth_bias", "PS3RECOMP_VK_DEPTH_BIAS"),
        ("fp_txd", "PS3RECOMP_FP_TXD"),
        ("dof_patch", "PS3RECOMP_DOF_PATCH"),
        ("c690_stats", "PS3RECOMP_C690_STATS"),
        ("walker_prof", "PS3RECOMP_WALKER_PROF"),
        ("present_stats", "PS3RECOMP_VK_PRESENT_STATS"),
    ];
    for (k, var) in bool_vars {
        env.insert((*var).into(), if get_bool(t, k, false) { "1" } else { "0" }.into());
    }

    env.insert(
        "SPURS_PM_FAST_RESCHED".into(),
        if get_bool(t, "spurs_pm_fast", true) { "64" } else { "0" }.into(),
    );
    env.insert(
        "SPURS_PM_NATIVE_DISPATCH".into(),
        if get_bool(t, "spurs_native", true) { "6" } else { "0" }.into(),
    );

    let choice_vars: &[(&str, &str, &str)] = &[
        ("res_scale", "PS3RECOMP_RES_SCALE", "150"),
        ("eng_aniso", "PS3RECOMP_ENG_ANISO", "16"),
        ("vk_sharp", "PS3RECOMP_VK_SHARP", "65"),
        ("no_subpix_cull", "PS3RECOMP_C690_NO_SUBPIXEL_CULL", "2"),
        ("hitch_diag", "PS3RECOMP_HITCH_DIAG", "0"),
    ];
    for (k, var, def) in choice_vars {
        env.insert((*var).into(), get_str(t, k, def));
    }

    if get_bool(t, "frame_dump", false) {
        let dump_path = out_dir.join("frame.ppm").to_string_lossy().into_owned();
        if cfg!(target_os = "macos") {
            env.insert("PS3RECOMP_METAL_FRAME_DUMP".into(), dump_path);
        } else {
            env.insert("PS3RECOMP_VK_DUMP".into(), dump_path);
            env.insert("PS3RECOMP_VK_DUMP_EVERY".into(), "30".into());
        }
    } else {
        env.remove("PS3RECOMP_VK_DUMP");
        env.remove("PS3RECOMP_VK_DUMP_EVERY");
        env.remove("PS3RECOMP_METAL_FRAME_DUMP");
    }

    if get_bool(t, "timeline", true) {
        env.insert("PS3RECOMP_TIMELINE".into(), out_dir.join("hitches.pstl").to_string_lossy().into_owned());
        env.insert("PS3RECOMP_TIMELINE_HITCH_US".into(), "250000".into());
        env.insert("PS3RECOMP_TIMELINE_RING_MB".into(), "16".into());
        env.insert("PS3RECOMP_TIMELINE_FLUSH_MB".into(), "2".into());
    }

    if get_bool(t, "mangohud", true) {
        env.insert("PS3RECOMP_HUD".into(), "1".into());
        env.insert("PS3RECOMP_HUD_CSV".into(), out_dir.to_string_lossy().into_owned());
        env.insert("PS3RECOMP_VK_PRESENT_STATS".into(), "1".into());
    } else {
        env.insert("MANGOHUD".into(), "0".into());
        env.insert("PS3RECOMP_HUD".into(), "0".into());
    }

    let vsync = get_bool(t, "vsync", true);
    if cfg!(target_os = "macos") {
        env.insert("PS3RECOMP_METAL_VSYNC".into(), if vsync { "1" } else { "0" }.into());
        env.remove("PS3RECOMP_VK_PRESENT_MODE");
    } else {
        let pm = get_str(t, "present_mode", if vsync { "fifo" } else { "mailbox" });
        let pm_norm = match pm.as_str() {
            "fifo" | "mailbox" | "immediate" => pm,
            _ => if vsync { "fifo" } else { "mailbox" }.to_string(),
        };
        env.insert("PS3RECOMP_VK_PRESENT_MODE".into(), pm_norm);
    }

    let wcb = get_str(t, "wcb", "2");
    if wcb == "2" || wcb == "3" {
        env.insert("PS3RECOMP_RSX_WCB".into(), wcb);
        env.insert("PS3RECOMP_RSX_WCB_STATS".into(), "60".into());
    } else {
        env.remove("PS3RECOMP_RSX_WCB");
        env.remove("PS3RECOMP_RSX_WCB_STATS");
    }

    if cfg!(target_os = "macos") {
        env.remove("SDL_VIDEODRIVER");
        let msl_cache = work.join("msl_cache");
        let _ = fs::create_dir_all(&msl_cache);
        env.entry("PS3RECOMP_MSL_CACHE".into())
            .or_insert_with(|| msl_cache.to_string_lossy().into_owned());
        env.insert("PS3_ANISO".into(), get_str(t, "eng_aniso", "16"));
        let sharp_pct: i32 = get_str(t, "vk_sharp", "65").parse().unwrap_or(65).clamp(0, 100);
        env.insert("PS3_SHARPEN".into(), format!("{:.2}", sharp_pct as f32 / 100.0));
        env.insert("PS3RECOMP_METAL_FPS".into(), if get_bool(t, "mangohud", true) { "1" } else { "0" }.into());
        if let Ok(home) = std::env::var("HOME") {
            let dev_flash = PathBuf::from(home).join("Library/Application Support/rpcs3/dev_flash");
            if dev_flash.is_dir() {
                env.entry("PS3_DEV_FLASH".into())
                    .or_insert_with(|| dev_flash.to_string_lossy().into_owned());
            }
        }
    }

    env
}

#[tauri::command]
fn get_init_state(state: State<AppState>) -> InitState {
    let defaults = default_config();
    let config = load_saved_config();
    let checks = inspect_paths_internal(&config);
    let game_status = state.game.lock().unwrap().clone();
    InitState {
        platform: platform_name().to_string(),
        backend: backend_label().to_string(),
        config,
        defaults,
        checks,
        game_status,
    }
}

#[tauri::command]
fn check_paths(config: LauncherConfig) -> Vec<PathCheck> {
    inspect_paths_internal(&config)
}

#[tauri::command]
fn save_config(config: LauncherConfig) -> Result<(), String> {
    let p = saved_config_path(&config);
    if let Some(parent) = p.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let json = serde_json::to_string_pretty(&config).map_err(|e| e.to_string())?;
    fs::write(&p, format!("{json}\n")).map_err(|e| e.to_string())
}

#[tauri::command]
fn export_config_file(path: String, config: LauncherConfig) -> Result<(), String> {
    let json = serde_json::to_string_pretty(&config).map_err(|e| e.to_string())?;
    fs::write(&path, format!("{json}\n")).map_err(|e| e.to_string())
}

#[tauri::command]
fn import_config_file(path: String) -> Result<LauncherConfig, String> {
    let text = fs::read_to_string(&path).map_err(|e| e.to_string())?;
    let val: Value = serde_json::from_str(&text).map_err(|e| e.to_string())?;
    if val.get("format").and_then(|v| v.as_str()) != Some(FORMAT) {
        return Err(format!("Not a {FORMAT} config file"));
    }
    Ok(merge_config(val))
}

#[tauri::command]
fn open_path(path: String) -> Result<(), String> {
    let status = if cfg!(target_os = "windows") {
        Command::new("cmd").args(["/C", "start", "", &path]).spawn()
    } else if cfg!(target_os = "macos") {
        Command::new("open").arg(&path).spawn()
    } else {
        Command::new("xdg-open").arg(&path).spawn()
    };
    status.map(|_| ()).map_err(|e| e.to_string())
}

#[tauri::command]
fn open_logs(work_dir: String) -> Result<String, String> {
    let out_root = PathBuf::from(&work_dir).join("launcher_out");
    fs::create_dir_all(&out_root).map_err(|e| e.to_string())?;
    let p = out_root.to_string_lossy().to_string();
    open_path(p.clone())?;
    Ok(p)
}

#[tauri::command]
fn launch_game(app: AppHandle, state: State<AppState>, config: LauncherConfig) -> Result<GameStatus, String> {
    {
        let g = state.game.lock().unwrap();
        if g.running {
            return Err("Game is already running".into());
        }
    }
    let checks = inspect_paths_internal(&config);
    let bad: Vec<String> = checks.into_iter().filter(|c| !c.ok).map(|c| c.detail).collect();
    if !bad.is_empty() {
        return Err(bad.join("\n"));
    }
    let _ = save_config(config.clone());

    let stamp = Local::now().format("%Y%m%d_%H%M%S").to_string();
    let out_dir = PathBuf::from(&config.paths.work_dir)
        .join("launcher_out")
        .join(stamp);
    fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;

    let cfg_json = serde_json::to_string_pretty(&config).map_err(|e| e.to_string())?;
    let _ = fs::write(out_dir.join("config.json"), format!("{cfg_json}\n"));

    let log_path = out_dir.join("game.log");
    let log_file = File::create(&log_path).map_err(|e| e.to_string())?;
    let log_err = log_file.try_clone().map_err(|e| e.to_string())?;

    let exe = resolve_exe_path(&config);
    let env = build_game_env(&config, &out_dir);

    let mut cmd = Command::new(&exe);
    cmd.arg(&config.paths.eboot)
        .current_dir(&config.paths.work_dir)
        .envs(env)
        .stdout(Stdio::from(log_file))
        .stderr(Stdio::from(log_err));

    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = cmd.spawn().map_err(|e| format!("Failed to start {}: {e}", exe.display()))?;
    let pid = child.id();
    let log_str = log_path.to_string_lossy().to_string();

    let status = GameStatus {
        running: true,
        pid: Some(pid),
        log_path: Some(log_str.clone()),
    };
    *state.game.lock().unwrap() = status.clone();

    let game_arc = Arc::clone(&state.game);
    std::thread::spawn(move || {
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        {
            let mut g = game_arc.lock().unwrap();
            g.running = false;
            g.pid = None;
        }
        let _ = app.emit(
            "game-exited",
            GameExitedPayload {
                code,
                log_path: log_str,
            },
        );
    });

    Ok(status)
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(AppState {
            game: Arc::new(Mutex::new(GameStatus {
                running: false,
                pid: None,
                log_path: None,
            })),
        })
        .invoke_handler(tauri::generate_handler![
            get_init_state,
            check_paths,
            save_config,
            export_config_file,
            import_config_file,
            open_path,
            open_logs,
            launch_game,
        ])
        .run(tauri::generate_context!())
        .expect("error while running MLB 16 v2 launcher");
}
