/**
 * Smart Power Grid Self-Healing SCADA Dashboard — app.js
 *
 * 100% vanilla JS / ES2020 — zero external dependencies.
 * Fully compatible with Flask REST endpoints:
 *   GET  /api/grid
 *   POST /api/fault   { source_id, faulted }
 *   POST /api/heal    { algorithm }
 *   POST /api/reset
 *
 * Falls back gracefully to the FALLBACK_GRID offline dataset
 * when the Flask server is not reachable.
 */

"use strict";

// ══════════════════════════════════════════════════════════════════
//  CONSTANTS & SVG HELPERS
// ══════════════════════════════════════════════════════════════════

const SVG_NS = "http://www.w3.org/2000/svg";

/** Create an SVG element with given attributes in the SVG namespace. */
function svgEl(tag, attrs = {}, textContent = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  if (textContent !== null) el.textContent = textContent;
  return el;
}

// ══════════════════════════════════════════════════════════════════
//  OFFLINE FALLBACK DATASET — mirrors data/demo_grid.json exactly
// ══════════════════════════════════════════════════════════════════

const FALLBACK_GRID = {
  metadata: {
    grid_name: "Shoubra District Distribution Grid",
    zone_count: 12,
    source_count: 5
  },
  sources: {
    T1: { name: "Substation T1",  type: "transformer", capacity_mw: 15.0, status: "active",  x: 160, y: 100 },
    T2: { name: "Substation T2",  type: "transformer", capacity_mw: 15.0, status: "active",  x: 350, y: 100 },
    T3: { name: "Substation T3",  type: "transformer", capacity_mw: 14.0, status: "active",  x: 160, y: 250 },
    T4: { name: "Substation T4",  type: "transformer", capacity_mw: 16.0, status: "active",  x: 540, y: 100 },
    G1: { name: "Backup Gen G1",  type: "generator",   capacity_mw: 12.0, status: "standby", x: 420, y: 250 }
  },
  zones: {
    HOSPITAL:   { name: "General Hospital",        load_mw: 5.0, priority: "critical", initial_source: "T3", allowed_sources: ["T3","T4","G1"],           x: 760, y: 100 },
    WATER_PLANT:{ name: "Water Treatment Plant",   load_mw: 4.5, priority: "critical", initial_source: "T4", allowed_sources: ["T2","T4","G1"],           x: 760, y: 230 },
    TELECOM_HUB:{ name: "Telecom Exchange Hub",    load_mw: 3.5, priority: "critical", initial_source: "T2", allowed_sources: ["T1","T2","T4","G1"],      x: 760, y: 360 },
    Z1:         { name: "Shoubra North Z1",        load_mw: 3.5, priority: "normal",   initial_source: "T1", allowed_sources: ["T1","T2","T3","G1"],      x: 120, y: 370 },
    Z2:         { name: "Rod El-Farag Z2",         load_mw: 3.0, priority: "normal",   initial_source: "T1", allowed_sources: ["T1","T2","T4","G1"],      x: 270, y: 370 },
    Z3:         { name: "Industrial Park Z3",      load_mw: 4.0, priority: "normal",   initial_source: "T1", allowed_sources: ["T1","T2","T3"],            x: 420, y: 370 },
    Z4:         { name: "Commercial Plaza Z4",     load_mw: 3.5, priority: "normal",   initial_source: "T2", allowed_sources: ["T1","T2","T3","G1"],      x: 570, y: 370 },
    Z5:         { name: "Metro Station Z5",        load_mw: 3.0, priority: "normal",   initial_source: "T2", allowed_sources: ["T2","T3","T4","G1"],      x: 120, y: 480 },
    Z6:         { name: "University Campus Z6",    load_mw: 3.0, priority: "normal",   initial_source: "T3", allowed_sources: ["T1","T3","T4","G1"],      x: 270, y: 480 },
    Z7:         { name: "Residential East Z7",     load_mw: 2.5, priority: "normal",   initial_source: "T3", allowed_sources: ["T2","T3","T4"],            x: 420, y: 480 },
    Z8:         { name: "Civic Center Z8",         load_mw: 3.0, priority: "normal",   initial_source: "T4", allowed_sources: ["T1","T2","T4","G1"],      x: 570, y: 480 },
    Z9:         { name: "Market District Z9",      load_mw: 2.5, priority: "normal",   initial_source: "T4", allowed_sources: ["T2","T3","T4"],            x: 760, y: 480 }
  },
  binary_constraints: [
    { z1: "HOSPITAL",    z2: "WATER_PLANT",  type: "neq", reason: "N-1 Critical Redundancy" },
    { z1: "HOSPITAL",    z2: "TELECOM_HUB",  type: "neq", reason: "N-1 Critical Redundancy" },
    { z1: "WATER_PLANT", z2: "TELECOM_HUB",  type: "neq", reason: "N-1 Critical Redundancy" },
    { z1: "Z1",          z2: "Z4",           type: "neq", reason: "Feeder Bus Interlock"     },
    { z1: "Z3",          z2: "Z6",           type: "neq", reason: "Feeder Bus Interlock"     },
    { z1: "Z5",          z2: "Z8",           type: "neq", reason: "Feeder Bus Interlock"     },
    { z1: "Z7",          z2: "Z9",           type: "neq", reason: "Feeder Bus Interlock"     }
  ]
};

// ══════════════════════════════════════════════════════════════════
//  APPLICATION STATE
// ══════════════════════════════════════════════════════════════════

let gridState       = null;    // Full API response object (sources, zones, etc.)
let currentAssignment = {};    // { zoneId: sourceId }
let reroutedZones   = new Set();
let isOfflineDemo   = false;
let animationTimer  = null;
let pendingFinishAnimation = null;
let isHealing       = false;
let logEventCount   = 0;

// ══════════════════════════════════════════════════════════════════
//  DOM REFERENCES
// ══════════════════════════════════════════════════════════════════

const gridSvg        = document.getElementById("gridSvg");
const statusBanner   = document.getElementById("statusBanner");
const connectionMode = document.getElementById("connectionMode");
const consoleLog     = document.getElementById("consoleLog");
const speedSlider    = document.getElementById("speedSlider");
const speedLabel     = document.getElementById("speedLabel");
const healOverlay    = document.getElementById("healOverlay");
const btnSkipAnim    = document.getElementById("btnSkipAnim");
const svgTooltip     = document.getElementById("svgTooltip");
const logCount       = document.getElementById("logCount");
const clockDisplay   = document.getElementById("clockDisplay");
const systemDot      = document.getElementById("systemDot");
const btnToggleSound = document.getElementById("btnToggleSound");

// ══════════════════════════════════════════════════════════════════
//  SYNTHESIZED WEB AUDIO SCADA SOUND ENGINE (100% OFFLINE)
// ══════════════════════════════════════════════════════════════════

const ScadaAudio = (() => {
  const STORAGE_KEY = "scada_sfx_muted";
  const TRACE_STEP_COOLDOWN_MS = 70;

  let ctx = null;
  let muted = false;
  let toggleBtn = null;
  let lastTraceStepMs = 0;
  let unlockBound = false;

  function loadMutePref() {
    try {
      return localStorage.getItem(STORAGE_KEY) === "true";
    } catch (_) {
      return false;
    }
  }

  function saveMutePref(val) {
    try {
      localStorage.setItem(STORAGE_KEY, String(val));
    } catch (_) {
      // Ignore storage errors in restricted environments
    }
  }

  function syncButton() {
    if (!toggleBtn) return;
    toggleBtn.classList.toggle("muted", muted);
    toggleBtn.setAttribute("aria-pressed", String(!muted));
    const label = toggleBtn.querySelector(".sound-label");
    if (label) {
      label.textContent = muted ? "SFX MUTED" : "SFX ON";
    }
  }

  function removeUnlockListeners() {
    if (!unlockBound) return;
    window.removeEventListener("pointerdown", handleFirstGesture);
    window.removeEventListener("keydown", handleFirstGesture);
    unlockBound = false;
  }

  function ensureContext() {
    if (typeof window === "undefined") return null;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;

    try {
      if (!ctx) {
        ctx = new AudioCtx();
      }
      if (ctx.state === "suspended") {
        ctx.resume()
          .then(() => {
            if (ctx && ctx.state === "running") removeUnlockListeners();
          })
          .catch(() => {});
      } else if (ctx.state === "running") {
        removeUnlockListeners();
      }
    } catch (_) {
      return null;
    }
    return ctx;
  }

  function handleFirstGesture() {
    const audioCtx = ensureContext();
    if (audioCtx && audioCtx.state === "running") {
      removeUnlockListeners();
    }
  }

  /**
   * Schedule a single synthesized tone with smooth attack/release envelope
   * and optional low-pass filtering + frequency glide.
   */
  function scheduleTone(audioCtx, {
    type = "triangle",
    freqStart,
    freqEnd = null,
    delay = 0,
    duration = 0.14,
    attack = 0.008,
    gainPeak = 0.14,
    filterFreq = null,
    filterQ = 1.0
  }) {
    const t0 = audioCtx.currentTime + delay;
    const tEnd = t0 + Math.max(0.02, duration);
    const tAttack = Math.min(t0 + attack, tEnd - 0.008);

    const osc = audioCtx.createOscillator();
    osc.type = type;
    osc.frequency.setValueAtTime(freqStart, t0);
    if (freqEnd !== null && freqEnd > 0) {
      osc.frequency.exponentialRampToValueAtTime(freqEnd, tEnd);
    }

    const gain = audioCtx.createGain();
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.linearRampToValueAtTime(gainPeak, tAttack);
    gain.gain.exponentialRampToValueAtTime(0.0001, Math.max(tAttack + 0.005, tEnd - 0.004));
    gain.gain.linearRampToValueAtTime(0, tEnd);

    if (filterFreq) {
      const filter = audioCtx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(filterFreq, t0);
      filter.Q.setValueAtTime(filterQ, t0);
      osc.connect(filter);
      filter.connect(gain);
    } else {
      osc.connect(gain);
    }

    gain.connect(audioCtx.destination);
    osc.start(t0);
    osc.stop(tEnd + 0.01);
  }

  function play(name) {
    if (muted) return;
    const audioCtx = ensureContext();
    if (!audioCtx || audioCtx.state === "suspended") return;

    try {
      switch (name) {
        case "inject_fault":
          scheduleTone(audioCtx, {
            type: "sawtooth", freqStart: 660, delay: 0, duration: 0.14,
            attack: 0.006, gainPeak: 0.15, filterFreq: 1400, filterQ: 1.2
          });
          scheduleTone(audioCtx, {
            type: "sawtooth", freqStart: 440, delay: 0.16, duration: 0.20,
            attack: 0.006, gainPeak: 0.14, filterFreq: 1200, filterQ: 1.2
          });
          break;

        case "clear_fault":
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 440, delay: 0, duration: 0.09,
            attack: 0.005, gainPeak: 0.14, filterFreq: 2400
          });
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 587.33, delay: 0.10, duration: 0.14,
            attack: 0.005, gainPeak: 0.16, filterFreq: 2600
          });
          break;

        case "heal_start":
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 520, freqEnd: 780, delay: 0, duration: 0.11,
            attack: 0.005, gainPeak: 0.14, filterFreq: 2400
          });
          break;

        case "trace_step": {
          const nowMs = performance.now();
          if (nowMs - lastTraceStepMs < TRACE_STEP_COOLDOWN_MS) return;
          lastTraceStepMs = nowMs;
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 1100, freqEnd: 420, delay: 0, duration: 0.032,
            attack: 0.003, gainPeak: 0.12, filterFreq: 2200
          });
          break;
        }

        case "heal_success":
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 523.25, delay: 0, duration: 0.22,
            attack: 0.008, gainPeak: 0.13, filterFreq: 2600
          });
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 659.25, delay: 0.075, duration: 0.24,
            attack: 0.008, gainPeak: 0.13, filterFreq: 2600
          });
          scheduleTone(audioCtx, {
            type: "triangle", freqStart: 783.99, delay: 0.15, duration: 0.36,
            attack: 0.008, gainPeak: 0.13, filterFreq: 2600
          });
          break;

        case "heal_fail":
          scheduleTone(audioCtx, {
            type: "sawtooth", freqStart: 220, delay: 0, duration: 0.16,
            attack: 0.008, gainPeak: 0.16, filterFreq: 680, filterQ: 1.1
          });
          scheduleTone(audioCtx, {
            type: "sawtooth", freqStart: 185, delay: 0.20, duration: 0.24,
            attack: 0.008, gainPeak: 0.15, filterFreq: 620, filterQ: 1.1
          });
          break;

        case "grid_reset":
          scheduleTone(audioCtx, {
            type: "sine", freqStart: 600, freqEnd: 400, delay: 0, duration: 0.18,
            attack: 0.012, gainPeak: 0.13
          });
          break;

        default:
          break;
      }
    } catch (_) {
      // Never allow audio failures to interrupt SCADA operations
    }
  }

  function toggle() {
    muted = !muted;
    saveMutePref(muted);
    syncButton();
    if (!muted) {
      ensureContext();
    }
    return muted;
  }

  function init(buttonEl) {
    toggleBtn = buttonEl || null;
    muted = loadMutePref();
    syncButton();

    if (toggleBtn) {
      toggleBtn.addEventListener("click", toggle);
    }

    if (!unlockBound && typeof window !== "undefined") {
      window.addEventListener("pointerdown", handleFirstGesture, { passive: true });
      window.addEventListener("keydown", handleFirstGesture, { passive: true });
      unlockBound = true;
    }
  }

  return { init, play, toggle };
})();

// ══════════════════════════════════════════════════════════════════
//  CLOCK
// ══════════════════════════════════════════════════════════════════

function tickClock() {
  const now = new Date();
  const hh  = String(now.getHours()).padStart(2, "0");
  const mm  = String(now.getMinutes()).padStart(2, "0");
  const ss  = String(now.getSeconds()).padStart(2, "0");
  clockDisplay.textContent = `${hh}:${mm}:${ss}`;
}
setInterval(tickClock, 1000);
tickClock();

// ══════════════════════════════════════════════════════════════════
//  LOGGING
// ══════════════════════════════════════════════════════════════════

function logMessage(text, type = "info") {
  logEventCount++;
  const now  = new Date();
  const ts   = `${String(now.getHours()).padStart(2,"0")}:${String(now.getMinutes()).padStart(2,"0")}:${String(now.getSeconds()).padStart(2,"0")}`;

  const div  = document.createElement("div");
  div.className = `log-entry ${type}`;

  const timeSpan = document.createElement("span");
  timeSpan.className = "log-time";
  timeSpan.textContent = ts;

  const textNode = document.createTextNode(text);

  div.appendChild(timeSpan);
  div.appendChild(textNode);
  consoleLog.appendChild(div);
  consoleLog.scrollTop = consoleLog.scrollHeight;

  // Keep console from growing unbounded
  while (consoleLog.children.length > 200) {
    consoleLog.removeChild(consoleLog.firstChild);
  }

  logCount.textContent = `${logEventCount} event${logEventCount !== 1 ? "s" : ""}`;
}

// ══════════════════════════════════════════════════════════════════
//  ALGORITHM SELECTOR
// ══════════════════════════════════════════════════════════════════

function getSelectedAlgorithm() {
  const checked = document.querySelector('input[name="algorithm"]:checked');
  return checked ? checked.value : "forward_checking";
}

// ══════════════════════════════════════════════════════════════════
//  GRID STATE HELPERS
// ══════════════════════════════════════════════════════════════════

/** Compute per-source used load based on current zone assignment. */
function computeLoads() {
  const loads = {};
  for (const [sId, sObj] of Object.entries(gridState.sources)) {
    loads[sId] = { used_mw: 0, capacity_mw: sObj.capacity_mw, status: sObj.status };
  }
  for (const [zId, sId] of Object.entries(currentAssignment)) {
    if (sId && loads[sId] && loads[sId].status !== "faulted") {
      loads[sId].used_mw += gridState.zones[zId]?.load_mw ?? 0;
    }
  }
  for (const info of Object.values(loads)) {
    if (info.status === "standby" && info.used_mw > 0) {
      info.status = "active";
    }
  }
  return loads;
}

/** Sync the Inject/Clear Fault (T3) button label with gridState. */
function updateInjectT3Button() {
  const btn = document.getElementById("btnInjectT3");
  if (!btn) return;
  const isFlt = gridState?.sources?.T3?.status === "faulted";
  btn.innerHTML = `<span class="btn-icon">${isFlt ? "✓" : "✕"}</span> ${isFlt ? "Clear Fault (T3)" : "Inject Fault (T3)"}`;
}

/** Recompute reroutedZones strictly against each zone's initial_source. */
function recomputeReroutedZones(assignment) {
  reroutedZones.clear();
  if (!gridState || !assignment) return;
  for (const [zId, sId] of Object.entries(assignment)) {
    if (gridState.zones[zId] && sId !== gridState.zones[zId].initial_source) {
      reroutedZones.add(zId);
    }
  }
}

/** Count zones whose assigned source is missing or faulted. */
function countUnpoweredZones() {
  let n = 0;
  for (const [zId, sId] of Object.entries(currentAssignment)) {
    if (!sId || !gridState.sources[sId] || gridState.sources[sId].status === "faulted") n++;
  }
  return n;
}

/** Determine if a source is currently supplying any zone. */
function isSourceInUse(sId) {
  return Object.values(currentAssignment).includes(sId);
}

// ══════════════════════════════════════════════════════════════════
//  STATUS BANNER & SYSTEM DOT
// ══════════════════════════════════════════════════════════════════

function updateStatusBanner() {
  const blackoutCount = countUnpoweredZones();
  if (blackoutCount > 0) {
    statusBanner.className = "status-banner fault";
    statusBanner.textContent = `FAULT DETECTED — ${blackoutCount} ZONE${blackoutCount > 1 ? "S" : ""} IN BLACKOUT`;
    systemDot.style.background = "var(--accent-red)";
    systemDot.style.boxShadow  = "0 0 7px var(--accent-red)";
  } else if (reroutedZones.size > 0) {
    statusBanner.className = "status-banner healed";
    statusBanner.textContent = `SELF-HEALED — ${reroutedZones.size} FEEDER${reroutedZones.size > 1 ? "S" : ""} REROUTED`;
    systemDot.style.background = "var(--accent-gold)";
    systemDot.style.boxShadow  = "0 0 7px var(--accent-gold)";
  } else {
    statusBanner.className = "status-banner healthy";
    statusBanner.textContent = "SYSTEM NOMINAL — 0 CONFLICTS";
    systemDot.style.background = "";
    systemDot.style.boxShadow  = "";
  }
}

// ══════════════════════════════════════════════════════════════════
//  DATA LOADING
// ══════════════════════════════════════════════════════════════════

async function initDashboard() {
  try {
    const res = await fetch("/api/grid", { signal: AbortSignal.timeout(4000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    isOfflineDemo = false;
    connectionMode.textContent = "LIVE FLASK API";
    connectionMode.style.color = "var(--accent-green)";
    applyGridData(data);
    logMessage("[API] Connected to Flask SCADA backend.", "ok");
  } catch (err) {
    isOfflineDemo = true;
    connectionMode.textContent = "OFFLINE PREVIEW";
    connectionMode.style.color = "var(--accent-gold)";
    applyGridData(deepClone(FALLBACK_GRID));
    logMessage("[WARN] Backend not detected — running offline UI preview.", "warn");
  }
}

function applyGridData(data) {
  gridState = data;

  // Update title
  if (data.metadata?.grid_name) {
    document.getElementById("gridTitle").textContent =
      data.metadata.grid_name.toUpperCase();
  }

  // Update meta pills
  const zoneCount   = Object.keys(data.zones   || {}).length;
  const sourceCount = Object.keys(data.sources  || {}).length;
  document.getElementById("metaZones").textContent   = `${zoneCount} zones`;
  document.getElementById("metaSources").textContent = `${sourceCount} sources`;

  // Build current assignment
  if (data.current_assignment && Object.keys(data.current_assignment).length > 0) {
    currentAssignment = { ...data.current_assignment };
  } else {
    currentAssignment = {};
    for (const [zId, zObj] of Object.entries(data.zones || {})) {
      currentAssignment[zId] = zObj.initial_source;
    }
  }

  reroutedZones.clear();
  updateInjectT3Button();
  updateStatusBanner();
  renderGrid();
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

// ══════════════════════════════════════════════════════════════════
//  SVG ROUTING ENGINE
// ══════════════════════════════════════════════════════════════════

/** Node card dimensions (px, in SVG coordinate space) */
const SRC_W = 118;
const SRC_H = 62;
const ZN_W  = 110;
const ZN_H  = 50;

/**
 * Horizontal "bus channel" Y values used to route feeder paths.
 * Lines exit the bottom of a source, travel down to a bus level,
 * run horizontally, then drop into the top of their zone.
 * Keeping wires on these lanes prevents diagonal cuts through boxes.
 *
 * Row 1 sources  → y ≈ 100  → bus at y = 170
 * Row 2 sources  → y ≈ 250  → bus at y = 310
 * Row 1 zones    → y ≈ 370  → entry stub at y = 345
 * Row 2 zones    → y ≈ 480  → entry stub at y = 457
 */
const BUS_ROW1 = 170;   // channel between source row and zone row-1
const BUS_ROW2 = 310;   // channel for mid-row sources (T3, G1)
const BUS_MID  = 426;   // channel between zone row-1 and zone row-2

/**
 * Compute staggered port offsets along the bottom edge of a source
 * or top edge of a zone so parallel wires fan out and don't stack.
 *
 * @param {string} nodeId   - The source or zone ID
 * @param {object} nodeObj  - Source or zone data with x, (SRC_W or ZN_W)
 * @param {string[]} peers  - All IDs sharing this node as a port anchor
 * @param {number} nodeW    - Card width constant
 * @returns {number} x offset for this node's wire attachment point
 */
function portX(nodeId, nodeObj, peers, nodeW) {
  const count = peers.length;
  if (count <= 1) return nodeObj.x; // centred
  const idx    = peers.indexOf(nodeId);
  const spread = Math.min(nodeW * 0.65, 10 * count); // max 65% of card
  const step   = spread / (count - 1);
  return nodeObj.x - spread / 2 + idx * step;
}

/**
 * Build the SVG cubic-Bezier path `d` string for a feeder wire.
 * Routes: source-bottom → vertical stub → horizontal bus lane
 *         → vertical run → zone-top stub
 * This guarantees the path never crosses inside a node box.
 *
 * @param {number} sx   - Source attach X
 * @param {number} sy   - Source bottom Y (absolute)
 * @param {number} zx   - Zone attach X
 * @param {number} zy   - Zone top Y (absolute)
 * @param {number} busY - Horizontal bus Y coordinate to route through
 * @returns {string} SVG path `d` attribute
 */
function feederPath(sx, sy, zx, zy, busY) {
  // Control-point pull: how far control points are from their anchor
  const pullSrc  = Math.min(40, Math.abs(busY - sy)  * 0.55);
  const pullZone = Math.min(40, Math.abs(zy  - busY) * 0.55);

  // Waypoint: where we cross the bus
  const wx = (sx + zx) / 2;

  return [
    `M ${sx} ${sy}`,                                        // start (source bottom)
    `C ${sx} ${sy + pullSrc},`,                             // cp1 (pull down)
    `  ${wx} ${busY - pullSrc},`,                           // cp2 (pull up into bus)
    `  ${wx} ${busY}`,                                      // mid-point on bus
    `C ${wx} ${busY + pullZone},`,                          // cp3 (pull down from bus)
    `  ${zx} ${zy - pullZone},`,                            // cp4 (pull up to zone)
    `  ${zx} ${zy}`                                         // end (zone top)
  ].join(" ");
}

/**
 * Choose the best bus-channel Y for a source→zone connection,
 * avoiding the vertical region occupied by nodes in between.
 *
 * Sources sit at y≈100 (T1,T2,T4) or y≈250 (T3,G1).
 * Zones sit at y≈370 (Z1-Z4, HOSPITAL, WATER_PLANT, TELECOM_HUB)
 *           or y≈480 (Z5-Z9).
 */
function chooseBusY(srcY, zoneY) {
  if (srcY <= 130 && zoneY <= 400)  return BUS_ROW1;  // row-1 source → zone row-1
  if (srcY <= 130 && zoneY > 400)   return BUS_ROW1;  // row-1 source → zone row-2
  if (srcY > 130  && zoneY <= 400)  return BUS_ROW2;  // mid source  → zone row-1
  return BUS_ROW2;                                     // mid source  → zone row-2
}

// ── Hover highlight state ──────────────────────────────────────────
let hoveredNodeId = null; // source or zone ID currently hovered

/**
 * Given a hovered node (source or zone), compute which feeder path IDs
 * are "connected" and should be highlighted, dimming all others.
 */
function getConnectedFeederIds(nodeId) {
  const ids = new Set();
  for (const [zId, sId] of Object.entries(currentAssignment)) {
    if (sId === nodeId || zId === nodeId) {
      ids.add(`feeder-${zId}`);
    }
  }
  return ids;
}

function applyHoverHighlight(nodeId) {
  hoveredNodeId = nodeId;
  const connected = getConnectedFeederIds(nodeId);
  // Dim all feeders, then restore connected ones
  gridSvg.querySelectorAll(".feeder-path").forEach(el => {
    const id = el.getAttribute("data-feeder-id");
    if (connected.has(id)) {
      el.classList.remove("feeder-dim");
      el.classList.add("feeder-highlight");
    } else {
      el.classList.remove("feeder-highlight");
      el.classList.add("feeder-dim");
    }
  });
  // Dim constraint links
  gridSvg.querySelectorAll(".constraint-link").forEach(el => {
    el.classList.add("feeder-dim");
  });
}

function clearHoverHighlight() {
  hoveredNodeId = null;
  gridSvg.querySelectorAll(".feeder-path, .constraint-link").forEach(el => {
    el.classList.remove("feeder-dim", "feeder-highlight");
  });
}

// ══════════════════════════════════════════════════════════════════
//  SVG RENDERING  (4-layer architecture)
//    Layer 0 — constraint-group  (bottom: dashed neq links)
//    Layer 1 — feeder-group      (middle: routed bezier paths)
//    Layer 2 — source-group      (top: transformer/generator cards)
//    Layer 3 — zone-group        (top: zone cards)
// ══════════════════════════════════════════════════════════════════

function renderGrid() {
  if (!gridState) return;

  // ── Clear dynamic layers, keep <defs> and SVG background rects ──
  Array.from(gridSvg.children).forEach(c => {
    if (c.tagName !== "defs" && !c.classList.contains("svg-bg")) c.remove();
  });

  const loads = computeLoads();

  // Pre-compute which zones connect to each source (for port offsetting)
  const srcZones = {}; // { sId: [zId, ...] } ordered by zone x for consistent spread
  for (const [zId, sId] of Object.entries(currentAssignment)) {
    if (sId && gridState.sources[sId]) {
      if (!srcZones[sId]) srcZones[sId] = [];
      srcZones[sId].push(zId);
    }
  }
  // Sort each source's zone list by x so ports spread left→right
  for (const sId of Object.keys(srcZones)) {
    srcZones[sId].sort((a, b) => (gridState.zones[a]?.x ?? 0) - (gridState.zones[b]?.x ?? 0));
  }

  // Per-zone: which zones share the same source (for zone-side port offsetting)
  const zonesBySource = srcZones; // alias for clarity

  // ── LAYER 0: Constraint dashed arcs (bottom, low opacity) ───────
  const constraintGroup = svgEl("g", {
    class: "constraint-group",
    opacity: "0.55"
  });

  for (const c of (gridState.binary_constraints || [])) {
    const z1 = gridState.zones[c.z1];
    const z2 = gridState.zones[c.z2];
    if (!z1 || !z2) continue;

    // Route constraint arc as a gentle quadratic curve above/below both nodes
    // so it doesn't slice through them
    const cx1 = z1.x, cy1 = z1.y;
    const cx2 = z2.x, cy2 = z2.y;
    const mx  = (cx1 + cx2) / 2;
    const my  = (cy1 + cy2) / 2;

    // Perpendicular offset: bow the arc 28px away from the midpoint
    const dx = cx2 - cx1, dy = cy2 - cy1;
    const len = Math.sqrt(dx * dx + dy * dy) || 1;
    const bowOffset = 28;
    // Perpendicular direction (always bow toward the nearest canvas edge)
    const perpX = (-dy / len) * bowOffset;
    const perpY = ( dx / len) * bowOffset;

    const qx = mx + perpX;
    const qy = my + perpY;

    const pathD = `M ${cx1} ${cy1} Q ${qx} ${qy} ${cx2} ${cy2}`;
    const path  = svgEl("path", {
      d: pathD,
      class: "constraint-link",
      "data-c1": c.z1,
      "data-c2": c.z2
    });
    const title = svgEl("title");
    title.textContent = `${c.z1} ≠ ${c.z2} — ${c.reason}`;
    path.appendChild(title);
    constraintGroup.appendChild(path);
  }
  gridSvg.appendChild(constraintGroup);

  // ── LAYER 1: Feeder bezier paths (middle layer) ──────────────────
  const feederGroup = svgEl("g", { class: "feeder-group" });

  for (const [zId, zObj] of Object.entries(gridState.zones)) {
    const srcId  = currentAssignment[zId];
    const srcObj = gridState.sources[srcId];
    if (!srcObj) continue;

    const isFaulted  = srcObj.status === "faulted";
    const isRerouted = reroutedZones.has(zId) && !isFaulted;

    let pathClass = "feeder-path feeder-active";
    if (isFaulted)    pathClass = "feeder-path feeder-blackout";
    else if (isRerouted) pathClass = "feeder-path feeder-rerouted";

    // ── Staggered port X on source bottom edge ──
    const srcPeers = zonesBySource[srcId] ?? [zId];
    const attachSrcX = portX(zId, srcObj, srcPeers, SRC_W);
    const attachSrcY = srcObj.y + Math.round(SRC_H / 2);   // bottom of source card

    // ── Staggered port X on zone top edge ──
    // Zones only ever have one active feeder, but we still offset by
    // their rank among peers so wires fan out at the source end
    const peerIdx  = srcPeers.indexOf(zId);
    const attachZX = zObj.x + (srcPeers.length > 1
      ? (peerIdx / (srcPeers.length - 1) - 0.5) * ZN_W * 0.5
      : 0);
    const attachZY = zObj.y - Math.round(ZN_H / 2);        // top of zone card

    // ── Bus channel selection ──
    const busY = chooseBusY(srcObj.y, zObj.y);

    // ── Build the path ──
    const d = feederPath(attachSrcX, attachSrcY, attachZX, attachZY, busY);

    const path = svgEl("path", {
      d,
      class: pathClass,
      "data-feeder-id": `feeder-${zId}`,
      "data-zone":      zId,
      "data-source":    srcId
    });

    const titleEl = svgEl("title");
    titleEl.textContent = isFaulted
      ? `${zId} → ${srcId} [BLACKOUT]`
      : `${zId} → ${srcId}  ${zObj.load_mw} MW`;
    path.appendChild(titleEl);
    feederGroup.appendChild(path);
  }
  gridSvg.appendChild(feederGroup);

  // ── LAYER 2: Source node cards ───────────────────────────────────
  const sourceGroup = svgEl("g", { class: "source-group" });

  for (const [sId, sObj] of Object.entries(gridState.sources)) {
    const g = svgEl("g", {
      class:     "source-node",
      transform: `translate(${sObj.x - Math.round(SRC_W / 2)}, ${sObj.y - Math.round(SRC_H / 2)})`,
      "data-source-id": sId
    });

    g.addEventListener("click",      () => toggleFault(sId));
    g.addEventListener("mouseenter", (e) => {
      applyHoverHighlight(sId);
      showTooltipSource(e, sId, sObj, loads[sId]);
    });
    g.addEventListener("mousemove",  moveTooltip);
    g.addEventListener("mouseleave", () => {
      clearHoverHighlight();
      hideTooltip();
    });

    const effectiveStatus = loads[sId]?.status ?? sObj.status;
    const isFaulted = effectiveStatus === "faulted";
    const isStandby = effectiveStatus === "standby";
    const isGen     = sObj.type === "generator";

    const strokeColor = isFaulted ? "#f04040" : isGen ? "#f5a623" : "#38bdf8";
    const fillColor   = isFaulted ? "#2b0f10" : isGen ? "#1a1200" : "#0a1322";

    // Pulsing ring for faulted sources
    if (isFaulted) {
      g.appendChild(svgEl("circle", {
        cx: Math.round(SRC_W / 2), cy: Math.round(SRC_H / 2), r: 36,
        fill: "none", stroke: "#f04040", "stroke-width": 2.5,
        opacity: 0.4, class: "fault-ring"
      }));
    }

    // Standby shimmer for generator
    if (isStandby) {
      g.appendChild(svgEl("circle", {
        cx: Math.round(SRC_W / 2), cy: Math.round(SRC_H / 2), r: 34,
        fill: "none", stroke: "#f5a623", "stroke-width": 1.5,
        opacity: 0.3, class: "standby-ring"
      }));
    }

    // Card body
    g.appendChild(svgEl("rect", {
      width: SRC_W, height: SRC_H, rx: 7,
      fill: fillColor, stroke: strokeColor, "stroke-width": 1.8,
      class: "node-bg"
    }));

    // Icon glyph
    g.appendChild(svgEl("text", {
      x: 10, y: 16, fill: strokeColor, "font-size": 11,
      "font-family": "Segoe UI, sans-serif"
    }, isGen ? "⚡" : "⬡"));

    // ID + status tag
    const statusTag = isFaulted ? "FAULT" : isStandby ? "STBY" : isGen ? "GEN" : "TX";
    g.appendChild(svgEl("text", {
      x: Math.round(SRC_W / 2), y: 20,
      "text-anchor": "middle",
      fill: isFaulted ? "#fca5a5" : "#f1f8ff",
      "font-size": 13, "font-weight": "bold",
      "font-family": "Consolas, monospace"
    }, sId));

    g.appendChild(svgEl("text", {
      x: SRC_W - 8, y: 16,
      "text-anchor": "end",
      fill: strokeColor,
      "font-size": 9, "font-weight": "bold",
      "font-family": "Consolas, monospace"
    }, statusTag));

    // Load readout
    const usedMw = loads[sId]?.used_mw ?? 0;
    const capMw  = sObj.capacity_mw;
    const pct    = Math.min(100, Math.round((usedMw / capMw) * 100));

    g.appendChild(svgEl("text", {
      x: Math.round(SRC_W / 2), y: 36,
      "text-anchor": "middle",
      fill: "#7a92b8",
      "font-size": 9.5, "font-family": "Consolas, monospace"
    }, `${usedMw.toFixed(1)} / ${capMw.toFixed(0)} MW  (${pct}%)`));

    // Load bar
    g.appendChild(svgEl("rect", { x: 10, y: 44, width: SRC_W - 20, height: 7, rx: 3, fill: "#0d1a2e" }));
    const barColor = pct > 90 ? "#f04040" : pct > 70 ? "#f5a623" : "#10e890";
    const barW     = ((SRC_W - 20) * pct) / 100;
    if (barW > 0) {
      g.appendChild(svgEl("rect", { x: 10, y: 44, width: barW, height: 7, rx: 3, fill: barColor }));
    }

    // Accessibility title
    const title = svgEl("title");
    title.textContent = `${sObj.name} — ${statusTag} — ${usedMw.toFixed(1)}/${capMw} MW`;
    g.insertBefore(title, g.firstChild);

    sourceGroup.appendChild(g);
  }
  gridSvg.appendChild(sourceGroup);

  // ── LAYER 3: Zone node cards ─────────────────────────────────────
  const zoneGroup = svgEl("g", { class: "zone-group" });

  for (const [zId, zObj] of Object.entries(gridState.zones)) {
    const srcId   = currentAssignment[zId];
    const srcObj  = gridState.sources[srcId];
    const isBlackout = !srcObj || srcObj.status === "faulted";
    const isCritical = zObj.priority === "critical";
    const isRerouted = reroutedZones.has(zId) && !isBlackout;

    const g = svgEl("g", {
      transform: `translate(${zObj.x - Math.round(ZN_W / 2)}, ${zObj.y - Math.round(ZN_H / 2)})`,
      "data-zone-id": zId
    });

    g.addEventListener("mouseenter", (e) => {
      applyHoverHighlight(zId);
      showTooltipZone(e, zId, zObj);
    });
    g.addEventListener("mousemove",  moveTooltip);
    g.addEventListener("mouseleave", () => {
      clearHoverHighlight();
      hideTooltip();
    });

    let borderColor, fillColor;
    if (isBlackout) {
      borderColor = "#f04040"; fillColor = "#1f0a0a";
    } else if (isCritical) {
      borderColor = isRerouted ? "#f5a623" : "#b06cff"; fillColor = "#120820";
    } else if (isRerouted) {
      borderColor = "#f5a623"; fillColor = "#130e00";
    } else {
      borderColor = "#243460"; fillColor = "#0a1322";
    }

    // Card body
    g.appendChild(svgEl("rect", {
      width: ZN_W, height: ZN_H, rx: 6,
      fill: fillColor, stroke: borderColor,
      "stroke-width": (isCritical || isBlackout) ? 2 : 1.5
    }));

    // Critical star
    if (isCritical) {
      g.appendChild(svgEl("text", {
        x: 7, y: 15,
        fill: isBlackout ? "#f04040" : "#b06cff",
        "font-size": 11
      }, "★"));
    }

    // Zone ID label
    g.appendChild(svgEl("text", {
      x: Math.round(ZN_W / 2), y: 17,
      "text-anchor": "middle",
      fill: isBlackout ? "#fca5a5" : "#dde4f0",
      "font-size": 11, "font-weight": "bold",
      "font-family": "Segoe UI, sans-serif"
    }, zId));

    // Status / load sub-label
    const subText  = isBlackout ? "⚠ BLACKOUT" : `${zObj.load_mw} MW → ${srcId}`;
    const subColor = isBlackout ? "#f04040" : isRerouted ? "#f5a623" : "#6b7fa3";
    g.appendChild(svgEl("text", {
      x: Math.round(ZN_W / 2), y: 33,
      "text-anchor": "middle",
      fill: subColor, "font-size": 9.5,
      "font-family": "Consolas, monospace"
    }, subText));

    // Zone name (small)
    g.appendChild(svgEl("text", {
      x: Math.round(ZN_W / 2), y: 45,
      "text-anchor": "middle",
      fill: "#3d5070", "font-size": 8.5,
      "font-family": "Segoe UI, sans-serif"
    }, zObj.name));

    // Accessibility title
    const title = svgEl("title");
    title.textContent = `${zObj.name} [${zId}] — ${zObj.load_mw} MW — ${zObj.priority.toUpperCase()} — Source: ${srcId ?? "NONE"}`;
    g.insertBefore(title, g.firstChild);

    zoneGroup.appendChild(g);
  }
  gridSvg.appendChild(zoneGroup);
}

// ══════════════════════════════════════════════════════════════════
//  HOVER TOOLTIPS
// ══════════════════════════════════════════════════════════════════

function showTooltipSource(e, sId, sObj, loadInfo) {
  const usedMw = loadInfo?.used_mw ?? 0;
  const pct    = Math.min(100, Math.round((usedMw / sObj.capacity_mw) * 100));
  const status = (loadInfo?.status ?? sObj.status).toUpperCase();

  svgTooltip.innerHTML = `
    <div class="tt-title">${sObj.name} [${sId}]</div>
    <div class="tt-row"><span>Status</span><span>${status}</span></div>
    <div class="tt-row"><span>Capacity</span><span>${sObj.capacity_mw} MW</span></div>
    <div class="tt-row"><span>Load</span><span>${usedMw.toFixed(1)} MW (${pct}%)</span></div>
    <div class="tt-row"><span>Type</span><span>${sObj.type}</span></div>
    <div class="tt-sep"></div>
    <div class="tt-row" style="color:#6b7fa3;font-size:9px"><span>Click to toggle fault</span></div>
  `;
  svgTooltip.className = "svg-tooltip visible";
  moveTooltip(e);
}

function showTooltipZone(e, zId, zObj) {
  const srcId  = currentAssignment[zId] ?? "NONE";
  const srcObj = gridState.sources[srcId];
  const status = (!srcObj || srcObj.status === "faulted") ? "BLACKOUT" : "POWERED";
  const allowed = zObj.allowed_sources?.join(", ") ?? "—";

  svgTooltip.innerHTML = `
    <div class="tt-title">${zObj.name} [${zId}]</div>
    <div class="tt-row"><span>Status</span><span>${status}</span></div>
    <div class="tt-row"><span>Load</span><span>${zObj.load_mw} MW</span></div>
    <div class="tt-row"><span>Priority</span><span>${zObj.priority.toUpperCase()}</span></div>
    <div class="tt-row"><span>Source</span><span>${srcId}</span></div>
    <div class="tt-sep"></div>
    <div class="tt-row"><span>Allowed sources</span></div>
    <div class="tt-row" style="font-size:9px;color:#dde4f0">${allowed}</div>
  `;
  svgTooltip.className = "svg-tooltip visible";
  moveTooltip(e);
}

function moveTooltip(e) {
  const margin = 14;
  const tw     = svgTooltip.offsetWidth  || 220;
  const th     = svgTooltip.offsetHeight || 120;
  let   left   = e.clientX + margin;
  let   top    = e.clientY + margin;

  if (left + tw > window.innerWidth  - 10) left = e.clientX - tw - margin;
  if (top  + th > window.innerHeight - 10) top  = e.clientY - th - margin;

  svgTooltip.style.left = `${left}px`;
  svgTooltip.style.top  = `${top}px`;
}

function hideTooltip() {
  svgTooltip.className = "svg-tooltip";
}

// ══════════════════════════════════════════════════════════════════
//  FAULT INJECTION / RESTORATION
// ══════════════════════════════════════════════════════════════════

async function toggleFault(sourceId) {
  if (!gridState) return;
  if (isHealing)  return; // block during animation

  const currentlyFaulted = gridState.sources[sourceId].status === "faulted";
  const nextFaultState   = !currentlyFaulted;

  if (!isOfflineDemo) {
    try {
      const res = await fetch("/api/fault", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ source_id: sourceId, faulted: nextFaultState })
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      applyGridData(data);
    } catch (err) {
      logMessage(`[ERR] Fault toggle failed for ${sourceId}: ${err.message}`, "warn");
      return;
    }
  } else {
    // Offline mode: mutate local state
    gridState.sources[sourceId].status = nextFaultState ? "faulted" : "active";
    reroutedZones.clear();
    updateInjectT3Button();
    updateStatusBanner();
    renderGrid();
  }

  if (nextFaultState) {
    ScadaAudio.play("inject_fault");
    logMessage(`[FAULT] ${sourceId} tripped offline! Dependent zones in BLACKOUT.`, "warn");
  } else {
    ScadaAudio.play("clear_fault");
    logMessage(`[RESTORE] ${sourceId} brought back online.`, "ok");
  }
}

// ══════════════════════════════════════════════════════════════════
//  SELF-HEAL
// ══════════════════════════════════════════════════════════════════

async function runSelfHeal() {
  if (!gridState)  return;
  if (isHealing)   return;

  if (animationTimer) {
    clearInterval(animationTimer);
    animationTimer = null;
  }

  const algorithm = getSelectedAlgorithm();
  ScadaAudio.play("heal_start");
  logMessage(`[SOLVER] Starting ${algorithm.toUpperCase()} self-heal…`, "info");

  // Show overlay & disable buttons
  setHealingState(true, true);

  let resultData = null;

  if (!isOfflineDemo) {
    try {
      const res = await fetch("/api/heal", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ algorithm })
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      resultData = await res.json();
    } catch (err) {
      logMessage(`[ERR] Solver request failed: ${err.message}`, "warn");
      setHealingState(false, false);
      if (btnSkipAnim) btnSkipAnim.hidden = true;
      return;
    }
  } else {
    resultData = simulateOfflineSolve(algorithm);
    // Brief artificial delay so overlay is visible
    await new Promise(r => setTimeout(r, 300));
  }

  // Update KPI cards
  animateKpi("kpiTime",      `${Number(resultData.solve_time_ms).toFixed(2)} ms`);
  animateKpi("kpiConflicts", String(resultData.conflicts_remaining ?? 0));
  animateKpi("kpiSteps",     String(resultData.steps ?? 0));
  animateKpi("kpiSwitches",  String(resultData.switch_changes ?? 0));

  if (resultData.comparison) {
    renderComparisonChart(resultData.comparison);
  }

  if (!resultData.solved) {
    setHealingState(false, false);
    if (btnSkipAnim) btnSkipAnim.hidden = true;
    statusBanner.className  = "status-banner fault";
    statusBanner.textContent = "INSUFFICIENT CAPACITY — UNSOLVABLE";
    ScadaAudio.play("heal_fail");
    logMessage("[FAIL] No conflict-free assignment within remaining grid capacity.", "warn");
    return;
  }

  // ── Animate steps_trace sequentially ──
  const trace = resultData.steps_trace || [];
  const delay = Math.max(50, parseInt(speedSlider.value, 10));

  const completeAnimation = () => {
    if (animationTimer) {
      clearInterval(animationTimer);
      animationTimer = null;
    }
    pendingFinishAnimation = null;
    if (btnSkipAnim) btnSkipAnim.hidden = true;

    // Apply canonical final assignment and recompute reroutedZones strictly vs initial_source
    currentAssignment = { ...resultData.assignment };
    recomputeReroutedZones(resultData.assignment);
    setHealingState(false, false);
    updateStatusBanner();
    renderGrid();
    ScadaAudio.play("heal_success");
    logMessage(
      `[DONE] ${algorithm.toUpperCase()} complete in ${resultData.solve_time_ms} ms` +
      ` — ${resultData.switch_changes ?? 0} switch flips, ${resultData.conflicts_remaining ?? 0} conflicts.`,
      "ok"
    );
  };

  if (trace.length === 0) {
    completeAnimation();
    return;
  }

  // Hide spinner overlay while keeping controls locked during trace playback
  setHealingState(true, false);
  if (btnSkipAnim) btnSkipAnim.hidden = false;
  pendingFinishAnimation = completeAnimation;

  let idx = 0;
  animationTimer = setInterval(() => {
    if (idx >= trace.length) {
      completeAnimation();
      return;
    }

    const step = trace[idx];
    // step fields: step, zone, from_source, to_source, conflicts, message
    if (step.zone && gridState.zones[step.zone]) {
      if (step.to_source && currentAssignment[step.zone] !== step.to_source) {
        reroutedZones.add(step.zone);
      }
      if (step.to_source) {
        currentAssignment[step.zone] = step.to_source;
      }
    }

    const conflicts = step.conflicts != null ? ` [${step.conflicts} conflicts]` : "";
    ScadaAudio.play("trace_step");
    logMessage(step.message || `[Step ${step.step}] ${step.zone}: ${step.from_source} → ${step.to_source}${conflicts}`, "step");
    renderGrid();
    idx++;
  }, delay);
}

/** Flash a KPI value with a colour transition. */
function animateKpi(id, value) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = value;
  el.classList.add("updated");
  setTimeout(() => el.classList.remove("updated"), 600);
}

function setHealingState(active, showOverlay = active) {
  isHealing = active;
  healOverlay.classList.toggle("active", Boolean(showOverlay));
  document.getElementById("btnSelfHeal").disabled = active;
  document.getElementById("btnReset").disabled    = active;
  document.getElementById("btnInjectT3").disabled = active;
}

// ══════════════════════════════════════════════════════════════════
//  OFFLINE SOLVER SIMULATION
// ══════════════════════════════════════════════════════════════════

function simulateOfflineSolve(algorithm) {
  const newAssign = { ...currentAssignment };
  const trace     = [];
  let   switches  = 0;

  for (const [zId, zObj] of Object.entries(gridState.zones)) {
    const curSrc = newAssign[zId];
    if (!curSrc || (gridState.sources[curSrc]?.status === "faulted")) {
      const valid = zObj.allowed_sources.find(
        s => gridState.sources[s] && gridState.sources[s].status !== "faulted"
      );
      if (valid) {
        const stepNum = trace.length + 1;
        newAssign[zId] = valid;
        switches++;
        trace.push({
          step:        stepNum,
          zone:        zId,
          from_source: curSrc ?? "NONE",
          to_source:   valid,
          conflicts:   0,
          message:     `[Step ${stepNum}] Rerouted ${zId} (${zObj.name}): ${curSrc ?? "NONE"} → ${valid}`
        });
      }
    }
  }

  const benchmarks = {
    backtracking:    { solve_time_ms: 1.42, steps: 536, solved: true },
    forward_checking:{ solve_time_ms: 0.89, steps: 204, solved: true },
    smart_csp:       { solve_time_ms: 0.31, steps:  14, solved: true },
    min_conflicts:   { solve_time_ms: 0.24, steps:   9, solved: true }
  };

  const bench = benchmarks[algorithm] ?? benchmarks.forward_checking;

  return {
    algorithm,
    solved:               true,
    assignment:           newAssign,
    conflicts_remaining:  0,
    steps:                bench.steps,
    switch_changes:       switches,
    solve_time_ms:        bench.solve_time_ms,
    steps_trace:          trace,
    comparison:           benchmarks
  };
}

// ══════════════════════════════════════════════════════════════════
//  COMPARISON CHART
// ══════════════════════════════════════════════════════════════════

/** Human-readable algorithm display names. */
const ALGO_NAMES = {
  backtracking:    "Backtracking",
  forward_checking:"Forward Check",
  smart_csp:       "MRV+DH+LCV",
  min_conflicts:   "Min-Conflicts"
};

function renderComparisonChart(comparison) {
  const chartBox = document.getElementById("comparisonChart");
  chartBox.innerHTML = "";
  chartBox.style.justifyContent = "flex-start";

  const entries = Object.entries(comparison);
  if (entries.length === 0) {
    chartBox.innerHTML = `<p class="empty-msg">No comparison data available.</p>`;
    return;
  }

  const times       = entries.map(([, v]) => v.solve_time_ms ?? 0);
  const maxTime     = Math.max(...times, 0.01);
  const solvedTimes = entries
    .filter(([, v]) => v.solved === true)
    .map(([, v]) => v.solve_time_ms ?? 0);
  const minSolvedTime = solvedTimes.length > 0 ? Math.min(...solvedTimes) : null;

  for (const [algoName, stats] of entries) {
    const timeMsRaw = stats.solve_time_ms ?? 0;
    const pct       = Math.max(5, Math.round((timeMsRaw / maxTime) * 100));
    const isSolved  = stats.solved === true;
    const isWinner  = isSolved && minSolvedTime !== null && timeMsRaw === minSolvedTime;
    const label     = ALGO_NAMES[algoName] ?? algoName;

    const row = document.createElement("div");
    row.className = "bar-row";

    const meta = document.createElement("div");
    meta.className = "bar-meta";

    const algoSpan = document.createElement("span");
    algoSpan.className = "bar-algo";
    algoSpan.textContent = label;
    if (isWinner) {
      const winBadge = document.createElement("span");
      winBadge.className = "winner-label";
      winBadge.textContent = "★ BEST";
      algoSpan.appendChild(winBadge);
    }

    const statSpan = document.createElement("span");
    statSpan.className = `bar-stat${isWinner ? " winner-stat" : ""}`;
    statSpan.textContent = isSolved
      ? `${timeMsRaw.toFixed(2)}ms · ${stats.steps ?? 0} steps`
      : `${timeMsRaw.toFixed(2)}ms · FAIL`;

    meta.appendChild(algoSpan);
    meta.appendChild(statSpan);

    const track = document.createElement("div");
    track.className = "bar-track";

    const fill = document.createElement("div");
    fill.className = `bar-fill${isWinner ? " winner" : ""}`;
    fill.style.width = "0%";
    // Animate bar fill in with a small delay
    track.appendChild(fill);
    row.appendChild(meta);
    row.appendChild(track);
    chartBox.appendChild(row);

    // Trigger reflow so transition fires
    requestAnimationFrame(() => {
      requestAnimationFrame(() => { fill.style.width = `${pct}%`; });
    });
  }
}

// ══════════════════════════════════════════════════════════════════
//  GRID RESET
// ══════════════════════════════════════════════════════════════════

async function resetGrid() {
  ScadaAudio.play("grid_reset");
  if (animationTimer) {
    clearInterval(animationTimer);
    animationTimer = null;
  }
  pendingFinishAnimation = null;
  if (btnSkipAnim) btnSkipAnim.hidden = true;
  setHealingState(false, false);

  if (!isOfflineDemo) {
    try {
      await fetch("/api/reset", { method: "POST" });
      await initDashboard();
    } catch (err) {
      logMessage("[ERR] Reset failed — retrying with local fallback.", "warn");
      applyGridData(deepClone(FALLBACK_GRID));
    }
  } else {
    applyGridData(deepClone(FALLBACK_GRID));
  }

  // Clear KPI cards
  for (const id of ["kpiTime","kpiConflicts","kpiSteps","kpiSwitches"]) {
    const el = document.getElementById(id);
    if (el) el.textContent = "—";
  }
  // Clear comparison chart
  document.getElementById("comparisonChart").innerHTML =
    `<p class="empty-msg">Run Self-Heal to benchmark<br>all 4 solvers on the active fault.</p>`;

  logMessage("[RESET] All substations restored to initial nominal state.", "sys");
}

// ══════════════════════════════════════════════════════════════════
//  EVENT LISTENERS
// ══════════════════════════════════════════════════════════════════

document.getElementById("btnInjectT3").addEventListener("click", async () => {
  if (!gridState || !gridState.sources["T3"]) return;
  await toggleFault("T3");
  updateInjectT3Button();
});

document.getElementById("btnSelfHeal").addEventListener("click", runSelfHeal);

if (btnSkipAnim) {
  btnSkipAnim.addEventListener("click", () => {
    if (pendingFinishAnimation) pendingFinishAnimation();
  });
}

document.getElementById("btnReset").addEventListener("click", () => {
  resetGrid();
});

document.getElementById("btnClearLog").addEventListener("click", () => {
  consoleLog.innerHTML = "";
  logEventCount = 0;
  logCount.textContent = "0 events";
});

speedSlider.addEventListener("input", () => {
  speedLabel.textContent = `${speedSlider.value} ms`;
});

// ══════════════════════════════════════════════════════════════════
//  BOOT
// ══════════════════════════════════════════════════════════════════

ScadaAudio.init(btnToggleSound);
initDashboard();
