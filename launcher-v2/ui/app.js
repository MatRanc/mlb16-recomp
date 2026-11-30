/* MLB 16 v2 Launcher — Pure ES frontend talking to Tauri v2 Rust backend */

const { invoke } = window.__TAURI__.core;
const { listen } = window.__TAURI__.event;
const { open: openDialog, save: saveDialog } = window.__TAURI__.dialog;

const TOGGLES = [
  // Window
  { key: "vsync", group: "Window", label: "VSync (Metal display sync / Vulkan FIFO vs Mailbox)", env: "PS3RECOMP_VK_PRESENT_MODE", kind: "bool" },
  { key: "present_mode", group: "Window", label: "Vulkan present mode (fifo=VSync, mailbox=low-latency, immediate=tearing) [Vulkan]", env: "PS3RECOMP_VK_PRESENT_MODE", kind: "choice", choices: ["fifo", "mailbox", "immediate"] },
  { key: "present_new_only", group: "Window", label: "Present only new frames (prevents duplicate-frame FPS inflation)", env: "PS3RECOMP_VK_PRESENT_NEW_ONLY", kind: "bool" },
  { key: "present_pace", group: "Window", label: "Even out present cadence (pacer) [Vulkan]", env: "PS3RECOMP_VK_PACE", kind: "bool" },
  { key: "dummy_black", group: "Window", label: "Black dummy for unbound textures [Vulkan]", env: "VK_DUMMY_BLACK", kind: "bool" },
  { key: "fullscreen", group: "Window", label: "Fullscreen (borderless desktop) [Vulkan]", env: "PS3RECOMP_VK_FULLSCREEN", kind: "bool" },
  // Performance
  { key: "wcb", group: "Performance", label: "Readback WCB (0 off / 2 on-demand / 3 async)", env: "PS3RECOMP_RSX_WCB", kind: "choice", choices: ["0", "2", "3"] },
  { key: "cube_rt", group: "Performance", label: "GPU cube render targets", env: "PS3RECOMP_RSX_CUBE_RT", kind: "bool" },
  { key: "tex_pin", group: "Performance", label: "Texture pin (never evict this frame)", env: "PS3RECOMP_RSX_TEX_PIN", kind: "bool" },
  { key: "tex_dirty", group: "Performance", label: "Texture dirty tracking (no CPU hashing)", env: "PS3RECOMP_TEX_DIRTY", kind: "bool" },
  { key: "tick_in_drain", group: "Performance", label: "Complete flips inside drain", env: "PS3RECOMP_TICK_IN_DRAIN", kind: "bool" },
  { key: "flip_on_done", group: "Performance", label: "Complete flips when presented (even frame pacing)", env: "PS3RECOMP_FLIP_ON_DONE", kind: "bool" },
  { key: "vk_pipeline_cache", group: "Performance", label: "Keep compiled pipelines between sessions [Vulkan]", env: "PS3RECOMP_VK_PIPELINE_CACHE", kind: "bool" },
  { key: "shader_cache", group: "Performance", label: "Shader disk cache (reduces shader compile stutter) [Vulkan]", env: "PS3RECOMP_SHADER_DISK_CACHE", kind: "bool" },
  { key: "walker_wake", group: "Performance", label: "Walker wake fix", env: "PS3RECOMP_WALKER_WAKE", kind: "bool" },
  { key: "remap_flat", group: "Performance", label: "Flat remap (walker)", env: "PS3RECOMP_REMAP_FLAT", kind: "bool" },
  { key: "remap_fast", group: "Performance", label: "Remap recent-reference memo", env: "PS3RECOMP_REMAP_FAST", kind: "bool" },
  { key: "pipe_memo", group: "Performance", label: "Pipeline answer memo", env: "PS3RECOMP_PIPE_MEMO", kind: "bool" },
  { key: "eng_prog_memo", group: "Performance", label: "Engine program memo", env: "PS3RECOMP_ENG_PROG_MEMO", kind: "bool" },
  { key: "vk_draw_state", group: "Performance", label: "Vulkan draw state cache [Vulkan]", env: "PS3RECOMP_VK_DRAW_STATE", kind: "bool" },
  { key: "vk_pass_keep", group: "Performance", label: "Keep render pass open [Vulkan]", env: "PS3RECOMP_VK_PASS_KEEP", kind: "bool" },
  { key: "wcb_prefetch", group: "Performance", label: "WCB prefetch", env: "PS3RECOMP_RSX_WCB_PREFETCH", kind: "bool" },
  { key: "wcb_stream", group: "Performance", label: "WCB stream", env: "PS3RECOMP_RSX_WCB_STREAM", kind: "bool" },
  { key: "eng_texcache", group: "Performance", label: "4096 texture cache (outfield/stadium cuts)", env: "PS3RECOMP_ENG_TEXCACHE", kind: "bool" },
  { key: "eng_target_bloom", group: "Performance", label: "Target address bloom filter", env: "PS3RECOMP_ENG_TARGET_BLOOM", kind: "bool" },
  { key: "eng_texmemo_local", group: "Performance", label: "Local VRAM texture bind memo", env: "PS3RECOMP_ENG_TEXMEMO_LOCAL", kind: "bool" },
  { key: "vk_view_memo", group: "Performance", label: "O(1) Vulkan surface view memo [Vulkan]", env: "PS3RECOMP_VK_VIEW_MEMO", kind: "bool" },
  { key: "vk_batch_creates", group: "Performance", label: "Batch Vulkan create/cube copies into draw batch [Vulkan]", env: "PS3RECOMP_VK_BATCH_CREATES", kind: "bool" },
  { key: "eng_depth_gpu", group: "Performance", label: "Keep clear-only shadow depth targets on GPU (fixes wide-cam 16 fps drop)", env: "PS3RECOMP_ENG_DEPTH_GPU", kind: "bool" },
  { key: "eng_shadow_const", group: "Performance", label: "Shared 1x1 constant shadow depth texture", env: "PS3RECOMP_ENG_SHADOW_CONST", kind: "bool" },
  { key: "native_fill", group: "Performance", label: "Native memset/texture-fill/adler32 (cuts intro hitches; needs native_fill patch)", env: "PS3RECOMP_NATIVE_FILL", kind: "bool" },
  { key: "pipe_async", group: "Performance", label: "Async pipeline compile skip (keep OFF: breaks exposure/grading) [Vulkan]", env: "PS3RECOMP_PIPE_ASYNC", kind: "bool" },
  { key: "pin", group: "Performance", label: "Thread affinity pinning (physical core / CCX isolation; default OFF)", env: "PS3RECOMP_PIN", kind: "bool" },
  // SPU
  { key: "spu_mfc_cache", group: "SPU", label: "MFC lookup cache", env: "SPU_MFC_LOOKUP_CACHE", kind: "bool" },
  { key: "spu_ftz", group: "SPU", label: "SPU flush-to-zero twin", env: "PS3RECOMP_SPU_FTZ", kind: "bool" },
  { key: "c690_soa", group: "SPU", label: "Native c690 mesh kernels (SoA)", env: "PS3RECOMP_C690_SOA", kind: "bool" },
  { key: "spu_float_approx", group: "SPU", label: "SPU float approximation", env: "PS3RECOMP_SPU_FLOAT_APPROX", kind: "bool" },
  { key: "spurs_pm_fast", group: "SPU", label: "SPURS fast reschedule (64)", env: "SPURS_PM_FAST_RESCHED=64", kind: "bool" },
  { key: "spurs_native", group: "SPU", label: "Native c690 dispatch (6)", env: "SPURS_PM_NATIVE_DISPATCH=6", kind: "bool" },
  { key: "nop_skip", group: "SPU", label: "Skip NV4097 NO_OPERATION runs", env: "GCM_NOP_SKIP", kind: "bool" },
  { key: "ref_immediate", group: "SPU", label: "Immediate SET_REFERENCE publish", env: "GCM_REF_IMMEDIATE", kind: "bool" },
  // Library
  { key: "lwcond_real", group: "Library", label: "Real lwcond waits (no polling)", env: "PS3_LWCOND_REAL", kind: "bool" },
  { key: "audio_pace", group: "Library", label: "Audio pacing (5333 us blocks)", env: "PS3RECOMP_AUDIO_PACE", kind: "bool" },
  { key: "fs_write_check", group: "Library", label: "cellFsWrite error checks", env: "PS3RECOMP_FS_WRITE_CHECK", kind: "bool" },
  { key: "spurs_teardown", group: "Library", label: "SPURS teardown drain", env: "PS3RECOMP_SPURS_TEARDOWN", kind: "bool" },
  { key: "gcm_offset_sync", group: "Library", label: "GCM offset sync on map/unmap", env: "PS3RECOMP_GCM_OFFSET_SYNC", kind: "bool" },
  { key: "flip_tick_own", group: "Library", label: "Menu flip tick from own state", env: "PS3RECOMP_FLIP_TICK_OWN_STATE", kind: "bool" },
  { key: "prepare_flip_ret", group: "Library", label: "PrepareFlip returns buffer id", env: "PS3RECOMP_PREPARE_FLIP_RET", kind: "bool" },
  { key: "gcm_handler_thread", group: "Library", label: "GCM handler thread", env: "GCM_HANDLER_THREAD", kind: "bool" },
  { key: "gcm_flipcb_ontick", group: "Library", label: "GCM flip callback on tick", env: "GCM_FLIPCB_ONTICK", kind: "bool" },
  // Visual
  { key: "res_scale", group: "Visual", label: "Internal resolution % (100=720p, 150=1080p, 200=1440p, 300=4K)", env: "PS3RECOMP_RES_SCALE", kind: "choice", choices: ["100", "150", "200", "300"] },
  { key: "eng_aniso", group: "Visual", label: "Anisotropic filtering (0 off / 1 guest [Vulkan] / 4 / 8 / 16x)", env: "PS3RECOMP_ENG_ANISO", kind: "choice", choices: ["0", "1", "4", "8", "16"] },
  { key: "vk_sharp", group: "Visual", label: "FidelityFX CAS sharpening % (0 off .. 100)", env: "PS3RECOMP_VK_SHARP", kind: "choice", choices: ["0", "35", "50", "65", "80", "100"] },
  { key: "no_subpix_cull", group: "Visual", label: "Face/eye pin-hole fix (0=720p, 1=2x grid, 2=full/zero holes)", env: "PS3RECOMP_C690_NO_SUBPIXEL_CULL", kind: "choice", choices: ["0", "1", "2"] },
  { key: "crowd_fix", group: "Visual", label: "Crowd sub-draw state fix", env: "PS3RECOMP_CROWD_FIX", kind: "bool" },
  { key: "swz_rt", group: "Visual", label: "Swizzled render targets (tiled wipes)", env: "PS3RECOMP_ENG_SWZ_RT", kind: "bool" },
  { key: "depth_bias", group: "Visual", label: "Guest polygon offset (shadow acne) [Vulkan]", env: "PS3RECOMP_VK_DEPTH_BIAS", kind: "bool" },
  { key: "fp_txd", group: "Visual", label: "TXD/DDX/DDY shader translate (jerseys)", env: "PS3RECOMP_FP_TXD", kind: "bool" },
  { key: "dof_patch", group: "Visual", label: "Depth of field patch", env: "PS3RECOMP_DOF_PATCH", kind: "bool" },
  // Diagnostics
  { key: "mangohud", group: "Diagnostics", label: "Built-in performance HUD (FPS, frametime graph, CSV log)", env: "PS3RECOMP_HUD", kind: "bool" },
  { key: "hitch_diag", group: "Diagnostics", label: "Hitch flight recorder ms (0 off / 50 / 100)", env: "PS3RECOMP_HITCH_DIAG", kind: "choice", choices: ["0", "50", "100"] },
  { key: "frame_dump", group: "Diagnostics", label: "Dump frame.ppm (every 30 frames Vulkan / 120 Metal; costs I/O)", env: "PS3RECOMP_VK_DUMP", kind: "bool" },
  { key: "c690_stats", group: "Diagnostics", label: "c690 stats (costs ~2 fps)", env: "PS3RECOMP_C690_STATS", kind: "bool" },
  { key: "walker_prof", group: "Diagnostics", label: "Walker profile lines", env: "PS3RECOMP_WALKER_PROF", kind: "bool" },
  { key: "present_stats", group: "Diagnostics", label: "Present stats [Vulkan]", env: "PS3RECOMP_VK_PRESENT_STATS", kind: "bool" },
  { key: "timeline", group: "Diagnostics", label: "Hitch timeline recorder", env: "PS3RECOMP_TIMELINE", kind: "bool" },
];

const GROUPS = ["All", "Window", "Performance", "SPU", "Library", "Visual", "Diagnostics"];

let state = {
  platform: "linux",
  backend: "Vulkan · Linux",
  mode: "simple",
  view: "play",
  activeCat: "All",
  modOnly: false,
  search: "",
  config: null,
  defaults: null,
  checks: [],
  gameStatus: { running: false, pid: null, log_path: null },
};

let saveTimer = null;
let checkTimer = null;
let toastTimer = null;

function $(id) { return document.getElementById(id); }

function showToast(msg, kind = "") {
  const el = $("toast");
  el.textContent = msg;
  el.className = `toast ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    invoke("save_config", { config: state.config }).catch(() => {});
  }, 350);
}

function scheduleCheck() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => {
    state.checks = await invoke("check_paths", { config: state.config });
    renderReadiness();
  }, 250);
}

function modifiedKeys() {
  const out = new Set();
  for (const t of TOGGLES) {
    if (state.config.toggles[t.key] !== state.defaults.toggles[t.key]) {
      out.add(t.key);
    }
  }
  return out;
}

function setToggle(key, val) {
  state.config.toggles[key] = val;
  if (state.platform !== "macos") {
    if (key === "vsync") {
      state.config.toggles.present_mode = val ? "fifo" : "mailbox";
    } else if (key === "present_mode") {
      state.config.toggles.vsync = val === "fifo";
    }
  }
  renderSimpleSettings();
  renderDevList();
  renderSpecStrip();
  scheduleSave();
}

function switchView(view) {
  state.view = view;
  document.querySelectorAll(".nav-tab").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === `view-${view}`));
}

function switchMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.mode === mode));
  document.querySelectorAll(".dev-only").forEach(el => el.classList.toggle("hidden", mode !== "dev"));
  $("settings-simple").classList.toggle("hidden", mode === "dev");
  $("settings-dev").classList.toggle("hidden", mode !== "dev");
  if (mode === "dev") renderDevList();
}

function renderSpecStrip() {
  const t = state.config.toggles;
  const resMap = { "100": "720p", "150": "1080p", "200": "1440p", "300": "4K" };
  const parts = [
    resMap[t.res_scale] || `${t.res_scale}%`,
    t.eng_aniso === "0" ? "AF Off" : (t.eng_aniso === "1" ? "AF Guest" : `${t.eng_aniso}× AF`),
    t.vk_sharp === "0" ? "CAS Off" : `CAS ${t.vk_sharp}%`,
    t.vsync ? "VSync" : (state.platform === "macos" ? "Uncapped" : (t.present_mode || "Mailbox")),
  ];
  $("specStrip").innerHTML = parts.map(p => `<span>${p}</span>`).join('<span class="sep">·</span>');
}

function renderReadiness() {
  const bad = state.checks.filter(c => !c.ok);
  const pill = $("readinessPill");
  pill.className = `status-pill ${bad.length ? "bad" : "ok"}`;
  pill.querySelector(".pill-text").textContent = bad.length
    ? `${bad.length} ${bad.length === 1 ? "Issue" : "Issues"}`
    : "Ready";

  const playStatus = $("playStatus");
  const playText = $("playStatusText");
  if (state.gameStatus.running) {
    playStatus.className = "play-status running";
    playText.textContent = `Running (PID ${state.gameStatus.pid})`;
  } else if (bad.length) {
    playStatus.className = "play-status bad";
    playText.textContent = `Setup needed (${bad.length} ${bad.length === 1 ? "issue" : "issues"})`;
  } else {
    playStatus.className = "play-status";
    playText.textContent = "Ready to play";
  }

  $("checksList").innerHTML = state.checks.map(c => `
    <div class="check-card ${c.ok ? "ok" : "bad"}">
      <div class="check-ico">${c.ok ? "✓" : "✗"}</div>
      <div>
        <div class="check-lbl">${c.label}</div>
        <div class="check-detail">${c.detail}</div>
      </div>
    </div>
  `).join("");
}

function renderGameStatus() {
  const btn = $("btnPlay");
  const viewLog = $("btnViewLog");
  if (state.gameStatus.running) {
    btn.disabled = true;
    btn.querySelector("span").textContent = "Running…";
    viewLog.classList.remove("hidden");
  } else {
    btn.disabled = false;
    btn.querySelector("span").textContent = "Play";
    viewLog.classList.toggle("hidden", !state.gameStatus.log_path);
  }
  renderReadiness();
}

function renderPaths() {
  for (const key of ["work_dir", "eboot", "build_dir", "exe_name"]) {
    const el = $(`path-${key}`);
    if (el && el.value !== state.config.paths[key]) {
      el.value = state.config.paths[key];
    }
  }
}

function renderSimpleSettings() {
  const t = state.config.toggles;
  $("simple-res_scale").value = String(t.res_scale);
  $("simple-eng_aniso").value = String(t.eng_aniso);
  $("simple-vk_sharp").value = String(t.vk_sharp);
  $("simple-vsync").checked = Boolean(t.vsync);
  $("simple-fullscreen").checked = Boolean(t.fullscreen);
  $("simple-mangohud").checked = Boolean(t.mangohud);
}

function renderCatPills() {
  $("catPills").innerHTML = GROUPS.map(g => {
    const count = g === "All" ? TOGGLES.length : TOGGLES.filter(t => t.group === g).length;
    return `<button class="cat-pill ${state.activeCat === g ? "active" : ""}" data-cat="${g}">${g} (${count})</button>`;
  }).join("");
  $("catPills").querySelectorAll(".cat-pill").forEach(b => {
    b.addEventListener("click", () => {
      state.activeCat = b.dataset.cat;
      renderCatPills();
      renderDevList();
    });
  });
}

function renderDevList() {
  const mods = modifiedKeys();
  const modBtn = $("btnModFilter");
  modBtn.textContent = `Modified (${mods.size})`;
  modBtn.classList.toggle("active", state.modOnly);

  const q = state.search.trim().toLowerCase();
  const items = TOGGLES.filter(t => {
    if (state.modOnly && !mods.has(t.key)) return false;
    if (!q && state.activeCat !== "All" && t.group !== state.activeCat) return false;
    if (q) {
      const hay = `${t.label} ${t.key} ${t.env} ${t.group}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const list = $("devList");
  if (!items.length) {
    list.innerHTML = `<div style="padding:28px;text-align:center;color:var(--text-muted)">No matching toggles.</div>`;
    return;
  }

  list.innerHTML = items.map(t => {
    const val = state.config.toggles[t.key];
    const isMod = mods.has(t.key);
    const groupTag = (q || state.activeCat === "All" || state.modOnly)
      ? `<span class="dev-group-tag">${t.group}</span>` : "";
    let ctrl = "";
    if (t.kind === "bool") {
      ctrl = `<label class="switch"><input type="checkbox" data-key="${t.key}" ${val ? "checked" : ""} /><span class="slider"></span></label>`;
    } else {
      const opts = t.choices.map(c => `<option value="${c}" ${String(val) === c ? "selected" : ""}>${c}</option>`).join("");
      ctrl = `<select class="select compact" data-key="${t.key}">${opts}</select>`;
    }
    return `
      <div class="dev-row ${isMod ? "modified" : ""}">
        <div class="dev-left">
          <span class="mod-dot"></span>
          <div class="dev-text">
            <div class="dev-label">${groupTag}${t.label}</div>
            <div class="env-tag" title="${t.env}">${t.env}</div>
          </div>
        </div>
        <div class="dev-right">
          ${ctrl}
        </div>
      </div>
    `;
  }).join("");

  list.querySelectorAll("input[data-key]").forEach(inp => {
    inp.addEventListener("change", () => setToggle(inp.dataset.key, inp.checked));
  });
  list.querySelectorAll("select[data-key]").forEach(sel => {
    sel.addEventListener("change", () => setToggle(sel.dataset.key, sel.value));
  });
}

async function init() {
  const data = await invoke("get_init_state");
  state.platform = data.platform;
  state.backend = data.backend;
  state.config = data.config;
  state.defaults = data.defaults;
  state.checks = data.checks;
  state.gameStatus = data.game_status;

  $("backendLabel").textContent = state.backend;

  // Populate AF options (omit Guest=1 on macOS Metal)
  const anisoOpts = state.platform === "macos"
    ? [["0", "Off (0)"], ["4", "4x"], ["8", "8x"], ["16", "16x"]]
    : [["0", "Off (0)"], ["1", "Guest (1)"], ["4", "4x"], ["8", "8x"], ["16", "16x"]];
  $("simple-eng_aniso").innerHTML = anisoOpts.map(([v, l]) => `<option value="${v}">${l}</option>`).join("");

  if (state.platform === "macos") {
    $("simple-fullscreen").disabled = true;
    $("simple-fullscreen-hint").textContent = "Use the window green button (Ctrl+Cmd+F) on macOS.";
  }

  // Nav & mode events
  document.querySelectorAll(".nav-tab").forEach(b => b.addEventListener("click", () => switchView(b.dataset.view)));
  document.querySelectorAll(".seg-btn").forEach(b => b.addEventListener("click", () => switchMode(b.dataset.mode)));
  $("readinessPill").addEventListener("click", () => switchView("setup"));

  // Simple settings bindings
  $("simple-res_scale").addEventListener("change", e => setToggle("res_scale", e.target.value));
  $("simple-eng_aniso").addEventListener("change", e => setToggle("eng_aniso", e.target.value));
  $("simple-vk_sharp").addEventListener("change", e => setToggle("vk_sharp", e.target.value));
  $("simple-vsync").addEventListener("change", e => setToggle("vsync", e.target.checked));
  $("simple-fullscreen").addEventListener("change", e => setToggle("fullscreen", e.target.checked));
  $("simple-mangohud").addEventListener("change", e => setToggle("mangohud", e.target.checked));

  // Path inputs & native browse dialogs
  for (const key of ["work_dir", "eboot", "build_dir", "exe_name"]) {
    $(`path-${key}`).addEventListener("input", e => {
      state.config.paths[key] = e.target.value;
      scheduleCheck();
      scheduleSave();
    });
  }
  document.querySelectorAll("[data-browse]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const k = btn.dataset.browse;
      const picked = await openDialog({ directory: k === "work_dir", multiple: false });
      if (picked && typeof picked === "string") {
        state.config.paths[k] = picked;
        renderPaths();
        scheduleCheck();
        scheduleSave();
      }
    });
  });

  $("btnRecheck").addEventListener("click", async () => {
    state.checks = await invoke("check_paths", { config: state.config });
    renderReadiness();
    const bad = state.checks.filter(c => !c.ok).length;
    showToast(bad ? `${bad} setup issue(s) found` : "All checks passed", bad ? "bad" : "ok");
  });

  // Dev toolbar
  $("devSearch").addEventListener("input", e => {
    state.search = e.target.value;
    $("devSearchClear").classList.toggle("hidden", !state.search);
    renderDevList();
  });
  $("devSearchClear").addEventListener("click", () => {
    state.search = "";
    $("devSearch").value = "";
    $("devSearchClear").classList.add("hidden");
    renderDevList();
  });
  $("btnModFilter").addEventListener("click", () => {
    state.modOnly = !state.modOnly;
    renderDevList();
  });

  // Config Copy / Paste / Load / Save / Reset
  $("btnCopyCfg").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(state.config, null, 2));
      showToast("Config copied to clipboard", "ok");
    } catch (e) {
      showToast(`Copy failed: ${e}`, "bad");
    }
  });
  $("btnPasteCfg").addEventListener("click", async () => {
    try {
      const raw = JSON.parse(await navigator.clipboard.readText());
      if (raw.format !== "mlb16-launcher-1") throw new Error("Not a mlb16-launcher-1 config");
      Object.assign(state.config.paths, raw.paths || {});
      for (const t of TOGGLES) {
        if (raw.toggles && t.key in raw.toggles) state.config.toggles[t.key] = raw.toggles[t.key];
      }
      renderPaths(); renderSimpleSettings(); renderDevList(); renderSpecStrip();
      scheduleCheck(); scheduleSave();
      showToast("Config pasted from clipboard", "ok");
    } catch (e) {
      showToast(`Paste failed: ${e.message || e}`, "bad");
    }
  });
  $("btnLoadCfg").addEventListener("click", async () => {
    const p = await openDialog({ filters: [{ name: "JSON", extensions: ["json"] }] });
    if (!p || typeof p !== "string") return;
    try {
      state.config = await invoke("import_config_file", { path: p });
      renderPaths(); renderSimpleSettings(); renderDevList(); renderSpecStrip();
      scheduleCheck(); scheduleSave();
      showToast("Config loaded", "ok");
    } catch (e) {
      showToast(`Load failed: ${e}`, "bad");
    }
  });
  $("btnSaveCfg").addEventListener("click", async () => {
    const p = await saveDialog({ defaultPath: "mlb16-config.json", filters: [{ name: "JSON", extensions: ["json"] }] });
    if (!p) return;
    try {
      await invoke("export_config_file", { path: p, config: state.config });
      showToast("Config saved", "ok");
    } catch (e) {
      showToast(`Save failed: ${e}`, "bad");
    }
  });
  $("btnResetDefaults").addEventListener("click", () => {
    state.config.toggles = { ...state.defaults.toggles };
    renderSimpleSettings(); renderDevList(); renderSpecStrip();
    scheduleSave();
    showToast("Defaults restored", "ok");
  });

  // Play & Logs
  $("btnPlay").addEventListener("click", async () => {
    const bad = state.checks.filter(c => !c.ok);
    if (bad.length) {
      switchView("setup");
      showToast(`Fix ${bad.length} setup issue(s) first`, "bad");
      return;
    }
    try {
      state.gameStatus = await invoke("launch_game", { config: state.config });
      renderGameStatus();
      showToast(`Game started (PID ${state.gameStatus.pid})`, "ok");
    } catch (e) {
      showToast(`Launch failed: ${e}`, "bad");
    }
  });
  $("btnOpenLogs").addEventListener("click", async () => {
    try {
      await invoke("open_logs", { workDir: state.config.paths.work_dir });
    } catch (e) {
      showToast(`Could not open logs: ${e}`, "bad");
    }
  });
  $("btnViewLog").addEventListener("click", async () => {
    if (state.gameStatus.log_path) {
      invoke("open_path", { path: state.gameStatus.log_path }).catch(e => showToast(String(e), "bad"));
    }
  });

  // Game exit event from Rust backend
  await listen("game-exited", event => {
    const { code, log_path } = event.payload;
    state.gameStatus = { running: false, pid: null, log_path };
    renderGameStatus();
    showToast(code === 0 ? "Game exited cleanly" : `Game exited (code ${code})`, code === 0 ? "ok" : "bad");
  });

  // Keyboard shortcuts
  window.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
      e.preventDefault();
      switchView("settings");
      switchMode("dev");
      $("devSearch").focus();
    } else if (e.key === "Escape" && state.search) {
      state.search = "";
      $("devSearch").value = "";
      $("devSearchClear").classList.add("hidden");
      renderDevList();
    }
  });

  // Initial render
  renderPaths();
  renderSimpleSettings();
  renderSpecStrip();
  renderCatPills();
  renderGameStatus();
  switchMode("simple");
  switchView("play");
}

init().catch(err => {
  console.error(err);
  showToast(`Init error: ${err}`, "bad");
});
