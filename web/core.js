/* CTRL-Studio — Nucleo de Logica Compartida (transporte HTTP/SSE, AbortController, mapa 119 LEDs) */
(function (global) {
  "use strict";

  const controllers = new Map();
  let eventSource = null;

  function abortPrevious(key) {
    if (!key) return null;
    const prev = controllers.get(key);
    if (prev) prev.abort();
    const next = new AbortController();
    controllers.set(key, next);
    return next.signal;
  }

  async function apiFetch(path, options, abortKey) {
    const opts = Object.assign({ headers: {} }, options || {});
    const signal = abortPrevious(abortKey);
    if (signal) opts.signal = signal;
    if (opts.body && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }

    const res = await fetch(path, opts);
    const text = await res.text();
    let payload = {};
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (_err) {
        payload = { raw: text };
      }
    }
    if (!res.ok) {
      const msg = payload.error || `HTTP ${res.status} ${res.statusText}`;
      const err = new Error(msg);
      err.status = res.status;
      err.payload = payload;
      throw err;
    }
    return payload;
  }

  function hexToRgba(hex, alpha) {
    const clean = String(hex || "#000000").replace("#", "");
    const a = typeof alpha === "number" ? alpha : 255;
    if (clean.length !== 6) return [0, 0, 0, a];
    return [
      parseInt(clean.slice(0, 2), 16) || 0,
      parseInt(clean.slice(2, 4), 16) || 0,
      parseInt(clean.slice(4, 6), 16) || 0,
      a,
    ];
  }

  function rgbToHex(r, g, b) {
    const clamp = (n) => Math.max(0, Math.min(255, Number(n) || 0)).toString(16).padStart(2, "0");
    return `#${clamp(r)}${clamp(g)}${clamp(b)}`;
  }

  const ANIM_LED_REGIONS = {
    all: Array.from({ length: 119 }, (_v, i) => i),
    keys: Array.from({ length: 87 }, (_v, i) => i),
    underglow: Array.from({ length: 32 }, (_v, i) => 87 + i),
    underglow_front: Array.from({ length: 13 }, (_v, i) => 87 + i),
    underglow_left: [100, 101, 102],
    underglow_back: Array.from({ length: 13 }, (_v, i) => 103 + i),
    underglow_right: [116, 117, 118],
    f_row: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
    wasd: [35, 51, 52, 53],
    arrows: [75, 84, 85, 86],
    indicators: [14, 50],
  };

  function parseOrderedLedIndices(rawText) {
    const tokens = String(rawText || "")
      .split(/[\s,;]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    const out = [];
    for (const tok of tokens) {
      const n = Number(tok);
      if (Number.isInteger(n) && n >= 0 && n <= 118 && !out.includes(n)) {
        out.push(n);
      }
    }
    return out;
  }

  function formatRuleAnimationText(spec) {
    if (!spec || typeof spec !== "object" || !spec.effect) return "";
    const p = spec.params && typeof spec.params === "object" ? spec.params : spec;
    const ms = p.period_ms !== undefined
      ? Math.round(Number(p.period_ms))
      : p.on_ms !== undefined || p.off_ms !== undefined
        ? Math.round(Number(p.on_ms || 0) + Number(p.off_ms || 0))
        : 0;
    return ` · ${spec.effect}${ms > 0 ? ` ${ms}ms` : ""}`;
  }

  function createRuleAnimationController(cfg) {
    const defColorB = cfg.defaultColorB || "#ff9500";
    const defSpeed = Number(cfg.defaultSpeedMs || 1000);

    function syncEnabled() {
      const eff = cfg.effectSelect ? String(cfg.effectSelect.value || "").trim().toLowerCase() : "";
      const isStatic = !eff || eff === "static" || eff === "none";
      if (cfg.useColorBCheck) {
        cfg.useColorBCheck.disabled = isStatic || eff === "color_shift";
        if (eff === "color_shift") cfg.useColorBCheck.checked = true;
      }
      if (cfg.colorBInput) cfg.colorBInput.disabled = isStatic;
      if (cfg.speedInput) cfg.speedInput.disabled = isStatic;
      if (cfg.repeatInput) cfg.repeatInput.disabled = isStatic;
    }

    function reset() {
      if (cfg.effectSelect) cfg.effectSelect.value = "";
      if (cfg.useColorBCheck) cfg.useColorBCheck.checked = false;
      if (cfg.colorBInput) cfg.colorBInput.value = defColorB;
      if (cfg.speedInput) cfg.speedInput.value = String(defSpeed);
      if (cfg.repeatInput) cfg.repeatInput.value = "0";
      syncEnabled();
    }

    function apply(spec) {
      if (!spec || typeof spec !== "object" || !spec.effect) {
        reset();
        return;
      }
      const eff = String(spec.effect || "").trim().toLowerCase();
      if (!eff || eff === "static" || eff === "none") {
        reset();
        return;
      }
      const p = spec.params && typeof spec.params === "object" ? spec.params : spec;
      if (cfg.effectSelect) cfg.effectSelect.value = eff;

      let colB = p.color_b || spec.color_b || p.color_off || spec.color_off || null;
      if (!colB && Array.isArray(p.colors) && p.colors.length >= 2) colB = p.colors[1];
      const hasColB = Array.isArray(colB) && colB.length >= 3 && (Number(colB[3] ?? 255) > 0 || eff === "color_shift");
      if (cfg.useColorBCheck) cfg.useColorBCheck.checked = Boolean(hasColB || eff === "color_shift");
      if (cfg.colorBInput) {
        cfg.colorBInput.value = Array.isArray(colB) && colB.length >= 3
          ? rgbToHex(colB[0], colB[1], colB[2])
          : defColorB;
      }

      let speedMs = defSpeed;
      const periodVal = p.period_ms !== undefined && p.period_ms !== null ? p.period_ms : spec.period_ms;
      const onVal = p.on_ms !== undefined && p.on_ms !== null ? p.on_ms : spec.on_ms;
      const offVal = p.off_ms !== undefined && p.off_ms !== null ? p.off_ms : spec.off_ms;
      const speedVal = p.speed !== undefined && p.speed !== null ? p.speed : spec.speed;
      if (periodVal !== undefined && periodVal !== null) {
        speedMs = Math.max(40, Math.round(Number(periodVal) || defSpeed));
      } else if (onVal !== undefined || offVal !== undefined) {
        speedMs = Math.max(40, Math.round((Number(onVal ?? 400) + Number(offVal ?? 400)) || defSpeed));
      } else if (speedVal !== undefined && speedVal !== null) {
        const sp = Number(speedVal) || 1;
        speedMs = Math.max(40, Math.round((eff === "on_off" ? 1000 : 1200) / sp));
      }
      if (cfg.speedInput) cfg.speedInput.value = String(speedMs);

      const rep = Number(p.repeat_count ?? spec.repeat_count ?? 0) || 0;
      if (cfg.repeatInput) cfg.repeatInput.value = String(Math.max(0, Math.round(rep)));
      syncEnabled();
    }

    function read() {
      const eff = cfg.effectSelect ? String(cfg.effectSelect.value || "").trim().toLowerCase() : "";
      if (!eff || eff === "static" || eff === "none") return null;
      const speedMs = Math.max(40, Math.min(60000, Math.round(Number(cfg.speedInput ? cfg.speedInput.value : defSpeed) || defSpeed)));
      const repeatCount = Math.max(0, Math.min(1000, Math.round(Number(cfg.repeatInput ? cfg.repeatInput.value : 0) || 0)));
      const useB = Boolean(cfg.useColorBCheck && cfg.useColorBCheck.checked);
      const colB = hexToRgba(cfg.colorBInput ? cfg.colorBInput.value : defColorB, 255);

      if (eff === "fade_in_out") {
        const out = { effect: "fade_in_out", period_ms: speedMs, min_alpha: 0, curve: "sine", repeat_count: repeatCount };
        if (useB) out.color_b = colB;
        return out;
      }
      if (eff === "on_off") {
        const halfMs = Math.max(20, Math.round(speedMs / 2));
        const out = { effect: "on_off", on_ms: halfMs, off_ms: halfMs, edge_ms: 20, repeat_count: repeatCount };
        if (useB) out.color_off = colB;
        return out;
      }
      if (eff === "color_shift") {
        return { effect: "color_shift", submode: "sync_palette", period_ms: speedMs, color_b: colB, repeat_count: repeatCount };
      }
      return { effect: eff, period_ms: speedMs, repeat_count: repeatCount };
    }

    if (cfg.effectSelect) cfg.effectSelect.addEventListener("change", syncEnabled);
    if (cfg.colorBInput && cfg.useColorBCheck) {
      cfg.colorBInput.addEventListener("input", () => {
        cfg.useColorBCheck.checked = true;
      });
    }
    syncEnabled();
    return { reset, apply, read, syncEnabled };
  }

  function formatPixelCss(px) {
    if (!px || px.length < 4) return "#f1f1ee";
    const [r, g, b, a] = px;
    if (a === 0) return "#f8f8f6";
    const factor = a / 255;
    const rr = Math.round(r * factor + 20 * (1 - factor));
    const gg = Math.round(g * factor + 20 * (1 - factor));
    const bb = Math.round(b * factor + 20 * (1 - factor));
    return `rgb(${rr}, ${gg}, ${bb})`;
  }

  function isLightFill(px) {
    if (!px || px.length < 4 || px[3] === 0) return true;
    const factor = px[3] / 255;
    const r = px[0] * factor + 20 * (1 - factor);
    const g = px[1] * factor + 20 * (1 - factor);
    const b = px[2] * factor + 20 * (1 - factor);
    const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
    return luminance >= 0.55;
  }

  function renderKeyboardGrid(container, layout, pixels, onSelect) {
    if (!container || !layout || !Array.isArray(layout.leds)) return;
    container.innerHTML = "";
    const width = (layout.canvas_units && layout.canvas_units.width) || 20.5;
    const height = (layout.canvas_units && layout.canvas_units.height) || 8.5;

    for (const item of layout.leds) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = "led-cell" + (item.kind === "underglow" ? " is-underglow" : "");
      el.dataset.led = String(item.led);
      el.dataset.region = item.region || "";
      el.textContent = item.label;
      el.title = `LED #${item.led} · ${item.label} (${item.region})`;
      el.style.left = `${(item.x / width) * 100}%`;
      el.style.top = `${(item.y / height) * 100}%`;
      el.style.width = `${(item.w / width) * 100}%`;
      el.style.height = `${(item.h / height) * 100}%`;
      if (typeof onSelect === "function") {
        el.addEventListener("click", (ev) => onSelect(item.led, item, ev));
      }
      container.appendChild(el);
    }
    updateKeyboardPixels(container, pixels);
  }

  function updateKeyboardPixels(container, pixels) {
    if (!container || !Array.isArray(pixels)) return;
    const cells = container.querySelectorAll(".led-cell");
    for (const cell of cells) {
      const idx = Number(cell.dataset.led);
      const px = pixels[idx] || [0, 0, 0, 0];
      cell.style.setProperty("--led-bg", formatPixelCss(px));
      cell.style.setProperty("--led-fg", isLightFill(px) ? "#111111" : "#ffffff");
      cell.classList.toggle("is-boost", px[3] > 0 && Math.max(px[0], px[1], px[2]) > 191);
      cell.dataset.rgba = px.join(",");
    }
  }

  function highlightSelectionSet(container, selectedSet) {
    if (!container) return;
    const cells = container.querySelectorAll(".led-cell");
    for (const cell of cells) {
      cell.classList.toggle("is-selected", selectedSet.has(Number(cell.dataset.led)));
    }
  }

  function highlightSelectedLed(container, ledIndex) {
    highlightSelectionSet(container, new Set([ledIndex]));
  }

  function createLogRow(entry) {
    const tr = document.createElement("tr");
    tr.className = "log-row";
    const ts = String(entry.timestamp_utc || "").replace("T", " ").slice(0, 19);
    const tdTime = document.createElement("td");
    tdTime.className = "mono muted";
    tdTime.textContent = ts || "--";

    const tdLvl = document.createElement("td");
    tdLvl.className = "mono";
    tdLvl.textContent = `[${entry.level || "INFO"}]`;

    const tdSrc = document.createElement("td");
    tdSrc.className = "mono";
    tdSrc.textContent = entry.source || "BRIDGE";

    const tdMsg = document.createElement("td");
    tdMsg.textContent = entry.message || "";

    tr.append(tdTime, tdLvl, tdSrc, tdMsg);
    return tr;
  }

  function renderLogs(tbody, logs) {
    if (!tbody) return;
    tbody.innerHTML = "";
    if (!Array.isArray(logs) || logs.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.className = "muted";
      td.textContent = "Sin eventos registrados.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }
    const recentFirst = [...logs].reverse();
    for (const entry of recentFirst) {
      tbody.appendChild(createLogRow(entry));
    }
  }

  function prependLog(tbody, entry, maxRows) {
    if (!tbody || !entry) return;
    const emptyNotice = tbody.querySelector("td[colspan]");
    if (emptyNotice) tbody.innerHTML = "";
    tbody.prepend(createLogRow(entry));
    const limit = maxRows || 120;
    while (tbody.children.length > limit) {
      tbody.removeChild(tbody.lastElementChild);
    }
  }

  function renderModulesTable(tbody, modules) {
    if (!tbody || !Array.isArray(modules)) return;
    tbody.innerHTML = "";
    for (const mod of modules) {
      const tr = document.createElement("tr");

      const tdTitle = document.createElement("td");
      const titleStrong = document.createElement("strong");
      titleStrong.textContent = mod.title;
      const desc = document.createElement("div");
      desc.className = "muted";
      desc.textContent = mod.role;
      tdTitle.append(titleStrong, desc);

      const tdStage = document.createElement("td");
      tdStage.className = "mono";
      tdStage.textContent = mod.stage;

      const tdStatus = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = "badge-status " + (mod.available ? "is-solid" : "is-muted");
      badge.textContent = mod.status_label;
      tdStatus.appendChild(badge);

      const tdAction = document.createElement("td");
      tdAction.className = "mono";
      if (mod.available) {
        const link = document.createElement("a");
        link.className = "btn";
        link.href = `/${mod.file}`;
        link.textContent = mod.id === "hub" ? "ACTUAL" : "ABRIR";
        tdAction.appendChild(link);
      } else {
        const span = document.createElement("span");
        span.className = "muted";
        span.textContent = `/${mod.file}`;
        tdAction.appendChild(span);
      }

      tr.append(tdTitle, tdStage, tdStatus, tdAction);
      tbody.appendChild(tr);
    }
  }

  function connectEvents(handlers) {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    const source = new EventSource("/api/events");
    eventSource = source;

    const parseData = (ev) => {
      try {
        return JSON.parse(ev.data);
      } catch (_err) {
        return null;
      }
    };

    source.addEventListener("hello", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onHello) handlers.onHello(data);
    });
    source.addEventListener("status", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onStatus) handlers.onStatus(data);
    });
    source.addEventListener("overlay_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onOverlayUpdated) handlers.onOverlayUpdated(data);
    });
    source.addEventListener("overlay_stopped", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onOverlayStopped) handlers.onOverlayStopped(data);
    });
    source.addEventListener("window_changed", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onWindowChanged) handlers.onWindowChanged(data);
    });
    source.addEventListener("profiles_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onProfilesUpdated) handlers.onProfilesUpdated(data);
    });
    source.addEventListener("layers_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onLayersUpdated) handlers.onLayersUpdated(data);
    });
    source.addEventListener("alert_triggered", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onAlertTriggered) handlers.onAlertTriggered(data);
    });
    source.addEventListener("alert_cleared", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onAlertCleared) handlers.onAlertCleared(data);
    });
    source.addEventListener("alerts_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onAlertsUpdated) handlers.onAlertsUpdated(data);
    });
    source.addEventListener("whatsapp_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onWhatsappUpdated) handlers.onWhatsappUpdated(data);
    });
    source.addEventListener("whatsapp_notification", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onWhatsappNotification) handlers.onWhatsappNotification(data);
    });
    source.addEventListener("usb_reconnected", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onUsbReconnected) handlers.onUsbReconnected(data);
    });
    source.addEventListener("animations_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onAnimationsUpdated) handlers.onAnimationsUpdated(data);
    });
    source.addEventListener("animation_frame", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onAnimationFrame) handlers.onAnimationFrame(data);
    });
    source.addEventListener("system_updated", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onSystemUpdated) handlers.onSystemUpdated(data);
    });
    source.addEventListener("log", (ev) => {
      const data = parseData(ev);
      if (data && handlers.onLog) handlers.onLog(data);
    });
    source.onopen = () => {
      if (handlers.onConnectionChange) handlers.onConnectionChange(true);
    };
    source.onerror = () => {
      if (handlers.onConnectionChange) handlers.onConnectionChange(false);
    };
    return source;
  }

  function readCommonElements() {
    return {
      deviceStatus: document.getElementById("deviceStatus"),
      sseStatus: document.getElementById("sseStatus"),
      banner: document.getElementById("errorBanner"),
      statLeds: document.getElementById("statLeds"),
      statLedsSub: document.getElementById("statLedsSub"),
      statMaxPwm: document.getElementById("statMaxPwm"),
      statMaxPwmSub: document.getElementById("statMaxPwmSub"),
      statFw: document.getElementById("statFw"),
      statFwSub: document.getElementById("statFwSub"),
      statPower: document.getElementById("statPower"),
      statPowerSub: document.getElementById("statPowerSub"),
      kbdGrid: document.getElementById("kbdGrid"),
      btnApply: document.getElementById("btnApply"),
      btnStop: document.getElementById("btnStop"),
      btnRefresh: document.getElementById("btnRefresh"),
      btnReconnectUsb: document.getElementById("btnReconnectUsb"),
      actionNotice: document.getElementById("actionNotice"),
      inspectorLed: document.getElementById("inspectorLed"),
      inspectorKey: document.getElementById("inspectorKey"),
      inspectorRgba: document.getElementById("inspectorRgba"),
      inspectorRegion: document.getElementById("inspectorRegion"),
      modulesBody: document.getElementById("modulesBody"),
      logBody: document.getElementById("logBody"),
    };
  }

  function createSharedController(els, callbacks) {
    const cb = callbacks || {};
    const shared = {
      layout: null,
      pixels: new Array(119).fill(null).map(() => [0, 0, 0, 0]),
      selectedLed: 0,
      activeLayer: 0,
      mappedByLed: {},
      status: null,
    };
    let staticSyncInFlight = false;
    let staticSyncPending = false;
    let animSyncGen = 0;
    let lastAnimHasWork = false;

    async function syncStaticOverlayL0(markIdle) {
      if (markIdle) lastAnimHasWork = false;
      if (Number(shared.activeLayer || 0) !== 0) return;
      if (staticSyncInFlight) {
        staticSyncPending = true;
        return;
      }
      staticSyncInFlight = true;
      const startGen = animSyncGen;
      try {
        const ov = await apiFetch("/api/overlay?layer=0", null, "animStopOverlay");
        if (
          ov &&
          Array.isArray(ov.pixels) &&
          Number(shared.activeLayer || 0) === 0 &&
          animSyncGen === startGen &&
          !lastAnimHasWork
        ) {
          shared.pixels = ov.pixels.map((p) => p.slice());
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onStaticOverlaySynced) cb.onStaticOverlaySynced(shared.pixels);
        }
      } catch (_err) {
        // ignore abort/disconnect
      } finally {
        staticSyncInFlight = false;
        if (staticSyncPending) {
          staticSyncPending = false;
          if (!lastAnimHasWork && Number(shared.activeLayer || 0) === 0) {
            syncStaticOverlayL0();
          }
        }
      }
    }

    function showBanner(msg) {
      if (!els.banner) return;
      if (!msg) {
        els.banner.classList.remove("is-visible");
        els.banner.textContent = "";
      } else {
        els.banner.textContent = msg;
        els.banner.classList.add("is-visible");
      }
    }

    function updateInspector(ledIdx) {
      shared.selectedLed = ledIdx;
      const item =
        shared.layout && shared.layout.leds
          ? shared.layout.leds.find((x) => x.led === ledIdx)
          : null;
      const px = shared.pixels[ledIdx] || [0, 0, 0, 0];
      if (els.inspectorLed) els.inspectorLed.textContent = `LED #${String(ledIdx).padStart(3, "0")}`;
      if (els.inspectorKey) {
        if (item) {
          const mk = shared.mappedByLed && shared.mappedByLed[ledIdx];
          els.inspectorKey.textContent = mk
            ? `${item.label} -> [L${shared.activeLayer}: ${mk.keycode_name} ${mk.keycode_hex}]`
            : `${item.label} (${item.kind.toUpperCase()})`;
        } else {
          els.inspectorKey.textContent = "--";
        }
      }
      if (els.inspectorRgba) {
        els.inspectorRgba.textContent = `RGBA(${px[0]}, ${px[1]}, ${px[2]}, ${px[3]})`;
      }
      if (els.inspectorRegion) {
        els.inspectorRegion.textContent = item ? item.region.toUpperCase() : "--";
      }
    }

    function applyStatus(status) {
      if (!status) return;
      shared.status = status;

      if (els.deviceStatus) {
        els.deviceStatus.textContent = status.status_badge || "[DESCONECTADO]";
        els.deviceStatus.className = "badge-status " + (status.connected ? "is-solid" : "is-muted");
      }

      const hw = status.hardware || {};
      if (els.statLeds) els.statLeds.textContent = String(hw.led_count || 119);
      if (els.statLedsSub) {
        els.statLedsSub.textContent = `${hw.key_count || 87} teclas + ${hw.underglow_count || 32} perimetro`;
      }

      const light = status.lighting || {};
      if (els.statMaxPwm) els.statMaxPwm.textContent = `${light.max_pwm || 191} PWM`;
      if (els.statMaxPwmSub) {
        els.statMaxPwmSub.textContent = `Modo ${light.brightness_mode || "ESTANDAR"} | Tope HSV ${light.hsv_max_pwm || 191}`;
      }

      if (els.statFw) {
        els.statFw.textContent = status.connected && status.qmk ? `QMK ${status.qmk.version}` : "OFFLINE";
      }
      if (els.statFwSub) {
        const usb = status.usb || {};
        const recSuffix = usb.reconnect_count > 0 ? ` | Rec USB: ${usb.reconnect_count}` : "";
        if (status.connected && status.xap && status.keyboard) {
          const ovTxt = status.keyboard.rgb_overlay_supported
            ? status.keyboard.active_layer_overlay_enabled
              ? "Overlay ACTIVO"
              : "Overlay listo"
            : "Sin RGBOverlay";
          els.statFwSub.textContent = `XAP ${status.xap.version} | ${ovTxt}${recSuffix}`;
        } else if (status.bootloader_present) {
          els.statFwSub.textContent = `TinyUF2 montado (PID 0x0008)${recSuffix}`;
        } else {
          els.statFwSub.textContent = `Conectar teclado Drop CTRL v2${recSuffix}`;
        }
      }

      if (els.statPower) {
        els.statPower.textContent = `${Number(light.estimated_power_pct || 0).toFixed(1)}%`;
      }
      if (els.statPowerSub) {
        els.statPowerSub.textContent = `Presupuesto USB max ${light.max_power_budget_pct || 75}%`;
      }

      const canControl = Boolean(
        status.connected && status.keyboard && status.keyboard.rgb_overlay_supported
      );
      if (els.btnApply) els.btnApply.disabled = !canControl;
      if (els.btnStop) els.btnStop.disabled = !canControl;
      if (els.modulesBody && status.modules) renderModulesTable(els.modulesBody, status.modules);

      if (!status.connected) {
        showBanner(
          status.bootloader_present
            ? "[BOOTLOADER] Teclado detectado en modo TinyUF2 (PID=0x0008); el control XAP permanece en espera."
            : "[DESCONECTADO] No se detecta Drop CTRL v2 en interfaz XAP (VID=0x359B PID=0x0009)."
        );
      } else if (!status.keyboard.rgb_overlay_supported) {
        showBanner("[FIRMWARE] Se requiere Drop CTRL v2 firmware 1.1.0 para soportar RGBOverlay.");
      } else {
        showBanner("");
      }
      if (cb.onStatus) cb.onStatus(status, canControl);
    }

    async function loadBase() {
      try {
        const [layout, status, overlay, logData] = await Promise.all([
          apiFetch("/api/layout", null, "layout"),
          apiFetch("/api/status?refresh=1", null, "status"),
          apiFetch("/api/overlay", null, "overlay"),
          apiFetch("/api/logs", null, "logs"),
        ]);
        shared.layout = layout;
        shared.activeLayer = Number(overlay.active_layer !== undefined ? overlay.active_layer : overlay.layer || 0);
        shared.pixels = overlay.pixels || shared.pixels;
        shared.mappedByLed = {};
        if (Array.isArray(overlay.mapped_keys)) {
          for (const mk of overlay.mapped_keys) shared.mappedByLed[mk.led] = mk;
        }
        renderKeyboardGrid(els.kbdGrid, layout, shared.pixels, (ledIdx, item, ev) => {
          if (cb.onLedClick) {
            cb.onLedClick(ledIdx, item, ev);
          } else {
            highlightSelectedLed(els.kbdGrid, ledIdx);
            updateInspector(ledIdx);
          }
        });
        if (!cb.onLedClick) highlightSelectedLed(els.kbdGrid, shared.selectedLed);
        updateInspector(shared.selectedLed);
        applyStatus(status);
        renderLogs(els.logBody, logData.logs || []);
        if (cb.onLoaded) await cb.onLoaded(shared);
      } catch (err) {
        if (err.name === "AbortError") return;
        showBanner(`[PUENTE CAIDO] No hay respuesta en loopback (${err.message}).`);
      }
    }

    async function stopOverlay() {
      if (els.actionNotice) els.actionNotice.textContent = "[RESTAURANDO RAM...]";
      try {
        const res = await apiFetch(
          "/api/overlay/stop",
          { method: "POST", body: { layer: Number(shared.activeLayer || 0) } },
          "stop"
        );
        if (Array.isArray(res.pixels)) {
          shared.pixels = res.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onPixelsReplaced) cb.onPixelsReplaced(shared.pixels);
        }
        if (els.actionNotice) els.actionNotice.textContent = `[DETENIDO] ${res.action}`;
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    async function reconnectUsb() {
      if (els.actionNotice) els.actionNotice.textContent = "[RECONECTANDO USB HID...]";
      try {
        const res = await apiFetch("/api/reconnect", { method: "POST", body: {} }, "reconnect");
        applyStatus(res);
        await loadBase();
        if (els.actionNotice) {
          els.actionNotice.textContent = res.connected
            ? `[USB RECONECTADO] #${(res.usb && res.usb.reconnect_count) || 1} (${(res.usb && res.usb.last_reconnect_tx_packets) || 0} tramas RAM)`
            : `[SIN HARDWARE] ${res.status_badge || "[DESCONECTADO]"}`;
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    if (els.btnStop) els.btnStop.addEventListener("click", stopOverlay);
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadBase);
    if (els.btnReconnectUsb) els.btnReconnectUsb.addEventListener("click", reconnectUsb);

    connectEvents({
      onConnectionChange: (ok) => {
        if (els.sseStatus) {
          els.sseStatus.textContent = ok ? "[SSE ACTIVO]" : "[SSE RECONECTANDO]";
          els.sseStatus.className = "badge-status " + (ok ? "is-solid" : "is-muted");
        }
      },
      onHello: (hello) => {
        if (hello.status) applyStatus(hello.status);
        if (hello.logs) renderLogs(els.logBody, hello.logs);
      },
      onStatus: applyStatus,
      onOverlayUpdated: (data) => {
        const sameLayer = data.layer === undefined || Number(data.layer) === Number(shared.activeLayer);
        if (sameLayer && Array.isArray(data.pixels)) {
          shared.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onOverlayUpdated) cb.onOverlayUpdated(data);
        }
      },
      onOverlayStopped: (data) => {
        const sameLayer = data.layer === undefined || Number(data.layer) === Number(shared.activeLayer);
        if (sameLayer && Array.isArray(data.pixels)) {
          shared.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onOverlayStopped) cb.onOverlayStopped(data);
        }
      },
      onLayersUpdated: (data) => {
        if (cb.onLayersUpdated) cb.onLayersUpdated(data);
      },
      onWindowChanged: (data) => {
        if (cb.onWindowChanged) cb.onWindowChanged(data);
      },
      onProfilesUpdated: (data) => {
        if (cb.onProfilesUpdated) cb.onProfilesUpdated(data);
      },
      onAlertTriggered: (data) => {
        if (cb.onAlertTriggered) cb.onAlertTriggered(data);
      },
      onAlertCleared: (data) => {
        if (cb.onAlertCleared) cb.onAlertCleared(data);
      },
      onAlertsUpdated: (data) => {
        if (cb.onAlertsUpdated) cb.onAlertsUpdated(data);
      },
      onWhatsappUpdated: (data) => {
        if (cb.onWhatsappUpdated) cb.onWhatsappUpdated(data);
      },
      onWhatsappNotification: (data) => {
        if (cb.onWhatsappNotification) cb.onWhatsappNotification(data);
      },
      onUsbReconnected: (data) => {
        if (els.actionNotice && data) {
          els.actionNotice.textContent = `[USB RECONECTADO] #${data.reconnect_count || 1} (${data.tx_packets || 0} tramas RAM restauradas)`;
        }
        if (cb.onUsbReconnected) cb.onUsbReconnected(data);
      },
      onAnimationsUpdated: (data) => {
        const hasWork = Boolean(data && data.engine && data.engine.has_work);
        lastAnimHasWork = hasWork;
        if (hasWork) {
          animSyncGen += 1;
          staticSyncPending = false;
        } else if (Number(shared.activeLayer || 0) === 0) {
          syncStaticOverlayL0();
        }
        if (cb.onAnimationsUpdated) cb.onAnimationsUpdated(data);
      },
      onAnimationFrame: (data) => {
        if (data && Array.isArray(data.pixels) && Number(shared.activeLayer || 0) === 0) {
          const eng = data.engine || {};
          const frameActive = Boolean(eng.has_work || Number(eng.active_track_count || 0) > 0);
          lastAnimHasWork = frameActive;
          if (frameActive) {
            animSyncGen += 1;
            staticSyncPending = false;
          }
          shared.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
        }
        if (cb.onAnimationFrame) cb.onAnimationFrame(data);
      },
      onSystemUpdated: (data) => {
        if (cb.onSystemUpdated) cb.onSystemUpdated(data);
      },
      onLog: (entry) => prependLog(els.logBody, entry, 120),
    });

    return { shared, showBanner, updateInspector, loadBase, stopOverlay, reconnectUsb, syncStaticOverlayL0 };
  }

  function initHubPage() {
    const els = Object.assign(readCommonElements(), {
      presetSelect: document.getElementById("presetSelect"),
      zoneSelect: document.getElementById("zoneSelect"),
      colorPicker: document.getElementById("colorPicker"),
      brightnessSelect: document.getElementById("brightnessSelect"),
      autostartCheck: document.getElementById("autostartCheck"),
      trayEnabledCheck: document.getElementById("trayEnabledCheck"),
      btnHideTray: document.getElementById("btnHideTray"),
      btnShutdownBridge: document.getElementById("btnShutdownBridge"),
      trayStatusBadge: document.getElementById("trayStatusBadge"),
      systemNotice: document.getElementById("systemNotice"),
      startupLightingEnabled: document.getElementById("startupLightingEnabled"),
      startupLightingPreset: document.getElementById("startupLightingPreset"),
      startupLightingNeutralizeMatrix: document.getElementById("startupLightingNeutralizeMatrix"),
      startupLightingState: document.getElementById("startupLightingState"),
      startupLightingApply: document.getElementById("startupLightingApply"),
    });

    let lastSystem = null;
    let startupPresetsLoaded = false;

    const startupLabels = {
      pending: "[ARRANQUE PENDIENTE]",
      ready: "[ARRANQUE LISTO]",
      degraded: "[ARRANQUE DEGRADADO]",
      error: "[ARRANQUE ERROR]",
    };

    function syncStartupPresetOption(cfg) {
      if (!els.startupLightingPreset || !cfg || !cfg.preset) return;
      const options = Array.from(els.startupLightingPreset.options || []);
      if (!options.some((opt) => opt.value === cfg.preset)) {
        const opt = document.createElement("option");
        opt.value = cfg.preset;
        opt.textContent = `[PERSONALIZADO] ${cfg.preset}`;
        els.startupLightingPreset.appendChild(opt);
      }
      els.startupLightingPreset.value = cfg.preset;
    }

    function renderStartupLighting(cfg) {
      if (!cfg) return;
      if (els.startupLightingEnabled) {
        els.startupLightingEnabled.checked = Boolean(cfg.enabled);
      }
      if (els.startupLightingNeutralizeMatrix) {
        els.startupLightingNeutralizeMatrix.checked = Boolean(cfg.neutralize_rgb_matrix);
      }
      if (els.startupLightingState) {
        const base = startupLabels[cfg.state] || "[ARRANQUE DESCONOCIDO]";
        const label = cfg.state === "ready" && !cfg.applied ? "[ARRANQUE DESACTIVADO]" : base;
        els.startupLightingState.textContent = cfg.last_error ? `${label} · ${cfg.last_error}` : label;
        els.startupLightingState.className =
          cfg.state === "ready" || cfg.state === "degraded"
            ? "badge-status is-solid"
            : "badge-status is-muted";
      }
      syncStartupPresetOption(cfg);
    }

    async function loadStartupLightingPresets() {
      try {
        const presets = await apiFetch("/api/presets", null, "startupPresets");
        if (!els.startupLightingPreset || !presets) return;
        els.startupLightingPreset.innerHTML = "";
        for (const p of presets.builtin || []) {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = `[BASE] ${p.title}`;
          els.startupLightingPreset.appendChild(opt);
        }
        for (const p of presets.saved || []) {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = `[GUARDADO] ${p.title}`;
          els.startupLightingPreset.appendChild(opt);
        }
        startupPresetsLoaded = true;
        const cfg = lastSystem && lastSystem.startup_lighting;
        if (cfg) syncStartupPresetOption(cfg);
      } catch (_err) {
        /* silenciar abortos; renderStartupLighting conserva el preset comprometido */
      }
    }

    function startupLightingBody() {
      return {
        startup_lighting: {
          enabled: Boolean(els.startupLightingEnabled && els.startupLightingEnabled.checked),
          preset: String(els.startupLightingPreset ? els.startupLightingPreset.value : ""),
          neutralize_rgb_matrix: Boolean(
            els.startupLightingNeutralizeMatrix && els.startupLightingNeutralizeMatrix.checked
          ),
        },
      };
    }

    function applyStartupLighting() {
      return updateSystem(startupLightingBody(), "[CONFIGURACION DE ARRANQUE APLICADA]");
    }

    function renderSystem(sys) {
      if (!sys) return;
      lastSystem = sys;
      if (els.autostartCheck) {
        els.autostartCheck.checked = Boolean(sys.autostart_installed);
        els.autostartCheck.disabled = sys.autostart_supported === false;
      }
      if (els.trayEnabledCheck) {
        els.trayEnabledCheck.checked = Boolean(sys.tray_enabled);
        els.trayEnabledCheck.disabled = sys.tray_supported === false || Boolean(sys.tray_disabled_by_cli);
      }
      if (els.btnHideTray) {
        els.btnHideTray.disabled = !sys.tray_visible;
      }
      if (els.trayStatusBadge) {
        if (sys.tray_disabled_by_cli) {
          els.trayStatusBadge.textContent = "[TRAY --NO-TRAY]";
          els.trayStatusBadge.className = "badge-status is-muted";
        } else if (sys.tray_visible) {
          els.trayStatusBadge.textContent = "[TRAY ACTIVO]";
          els.trayStatusBadge.className = "badge-status is-solid";
        } else {
          els.trayStatusBadge.textContent = "[TRAY OCULTO]";
          els.trayStatusBadge.className = "badge-status is-muted";
        }
      }
      renderStartupLighting(sys.startup_lighting);
    }

    const ctrl = createSharedController(els, {
      onStatus: (status) => {
        if (status && status.system) renderSystem(status.system);
      },
      onSystemUpdated: renderSystem,
    });

    async function updateSystem(body, labelOk) {
      if (els.systemNotice) els.systemNotice.textContent = "[APLICANDO CONFIGURACION DE SISTEMA...]";
      try {
        const res = await apiFetch("/api/system", { method: "POST", body }, "system");
        renderSystem(res);
        if (els.systemNotice) els.systemNotice.textContent = labelOk;
      } catch (err) {
        if (err.name === "AbortError") return;
        const detail = err.payload && err.payload.detail ? `: ${err.payload.detail}` : "";
        if (els.systemNotice) els.systemNotice.textContent = `[ERROR SISTEMA] ${err.message}${detail}`;
        await loadSystem();
      }
    }

    async function loadSystem() {
      try {
        const sys = await apiFetch("/api/system?refresh=1", {}, "system_get");
        renderSystem(sys);
        if (!startupPresetsLoaded) {
          await loadStartupLightingPresets();
        }
      } catch (_err) {
        /* silenciar abortos */
      }
    }

    for (const el of [
      els.startupLightingEnabled,
      els.startupLightingPreset,
      els.startupLightingNeutralizeMatrix,
    ]) {
      if (el) el.addEventListener("change", applyStartupLighting);
    }
    if (els.startupLightingApply) {
      els.startupLightingApply.addEventListener("click", applyStartupLighting);
    }

    if (els.autostartCheck) {
      els.autostartCheck.addEventListener("change", () => {
        const on = els.autostartCheck.checked;
        updateSystem(
          { autostart: on },
          on
            ? "[AUTOARRANQUE ACTIVO] CTRL-Studio iniciara oculto en System Tray con Windows."
            : "[AUTOARRANQUE DESACTIVADO] Eliminado el inicio automatico con Windows."
        );
      });
    }
    if (els.trayEnabledCheck) {
      els.trayEnabledCheck.addEventListener("change", () => {
        const on = els.trayEnabledCheck.checked;
        updateSystem(
          { tray_enabled: on },
          on
            ? "[TRAY ACTIVO] Icono visible en la bandeja del sistema."
            : "[TRAY OCULTO] Icono ocultado; servidor y automatizacion siguen activos."
        );
      });
    }
    if (els.btnHideTray) {
      els.btnHideTray.addEventListener("click", () => {
        updateSystem(
          { hide_tray: true },
          "[TRAY OCULTO] Icono ocultado; puedes reactivarlo aqui cuando quieras."
        );
      });
    }
    if (els.btnShutdownBridge) {
      els.btnShutdownBridge.addEventListener("click", async () => {
        if (els.btnShutdownBridge) els.btnShutdownBridge.disabled = true;
        if (els.systemNotice) els.systemNotice.textContent = "[DETENIENDO SERVIDOR CTRL-STUDIO...]";
        try {
          await apiFetch("/api/shutdown", { method: "POST", body: {} }, "shutdown");
          if (els.trayStatusBadge) {
            els.trayStatusBadge.textContent = "[SERVIDOR DETENIDO]";
            els.trayStatusBadge.className = "badge-status is-muted";
          }
          if (els.systemNotice) {
            els.systemNotice.textContent = "[APAGADO] Puente detenido. Ejecuta INICIAR_CTRL_STUDIO.bat para volver a abrir.";
          }
        } catch (err) {
          if (err.name === "AbortError") return;
          if (els.btnShutdownBridge) els.btnShutdownBridge.disabled = false;
          if (els.systemNotice) els.systemNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    async function handleApply() {
      const preset = els.presetSelect ? els.presetSelect.value : "diagnostic";
      const zone = els.zoneSelect ? els.zoneSelect.value : "all";
      const color = els.colorPicker ? els.colorPicker.value : "#00dcff";
      const brightness_mode = els.brightnessSelect ? els.brightnessSelect.value : "ESTANDAR";
      if (els.actionNotice) els.actionNotice.textContent = "[ENVIANDO A RAM...]";
      try {
        const res = await apiFetch(
          "/api/overlay/apply",
          {
            method: "POST",
            body: {
              layer: 0,
              preset,
              zone,
              color,
              brightness_mode,
              clear_others: preset === "zone",
            },
          },
          "apply"
        );
        if (Array.isArray(res.pixels)) {
          ctrl.shared.pixels = res.pixels;
          updateKeyboardPixels(els.kbdGrid, ctrl.shared.pixels);
          ctrl.updateInspector(ctrl.shared.selectedLed);
        }
        if (els.actionNotice) {
          els.actionNotice.textContent = `[RAM OK] ${res.tx_packets} tramas · est. ${res.estimated_power_pct}%`;
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    if (els.btnApply) els.btnApply.addEventListener("click", handleApply);
    if (els.presetSelect && els.zoneSelect) {
      const syncZoneState = () => {
        const isZone = els.presetSelect.value === "zone";
        els.zoneSelect.disabled = !isZone;
        if (els.colorPicker) els.colorPicker.disabled = !isZone;
      };
      els.presetSelect.addEventListener("change", syncZoneState);
      syncZoneState();
    }
    ctrl.loadBase();
    loadSystem();
  }

  function initLightingPage() {
    const els = Object.assign(readCommonElements(), {
      editorCardTitle: document.getElementById("editorCardTitle"),
      layerStrip: document.getElementById("layerStrip"),
      btnScanLayers: document.getElementById("btnScanLayers"),
      btnToggleLayerEnable: document.getElementById("btnToggleLayerEnable"),
      btnClearLayer: document.getElementById("btnClearLayer"),
      addLayerTarget: document.getElementById("addLayerTarget"),
      addLayerMode: document.getElementById("addLayerMode"),
      addCompLayerWrap: document.getElementById("addCompLayerWrap"),
      addCompLayerName: document.getElementById("addCompLayerName"),
      addLayerColor: document.getElementById("addLayerColor"),
      btnAddLayer: document.getElementById("btnAddLayer"),
      mappedKeysSummary: document.getElementById("mappedKeysSummary"),
      mappedKeysTags: document.getElementById("mappedKeysTags"),
      btnSelectMappedKeys: document.getElementById("btnSelectMappedKeys"),
      toolMode: document.getElementById("toolMode"),
      colorPicker: document.getElementById("colorPicker"),
      rInput: document.getElementById("rInput"),
      gInput: document.getElementById("gInput"),
      bInput: document.getElementById("bInput"),
      alphaRange: document.getElementById("alphaRange"),
      alphaVal: document.getElementById("alphaVal"),
      brightnessSelect: document.getElementById("brightnessSelect"),
      autoLiveCheck: document.getElementById("autoLiveCheck"),
      selectionCount: document.getElementById("selectionCount"),
      paletteRow: document.getElementById("paletteRow"),
      presetSelect: document.getElementById("presetSelect"),
      btnLoadPreset: document.getElementById("btnLoadPreset"),
      presetNameInput: document.getElementById("presetNameInput"),
      btnSavePreset: document.getElementById("btnSavePreset"),
      btnExportJson: document.getElementById("btnExportJson"),
      importJsonInput: document.getElementById("importJsonInput"),
      btnImportJson: document.getElementById("btnImportJson"),
      btnPaintSelected: document.getElementById("btnPaintSelected"),
      btnClearSelected: document.getElementById("btnClearSelected"),
      matrixEnable: document.getElementById("matrixEnable"),
      matrixMode: document.getElementById("matrixMode"),
      matrixHue: document.getElementById("matrixHue"),
      matrixSat: document.getElementById("matrixSat"),
      matrixVal: document.getElementById("matrixVal"),
      matrixSpeed: document.getElementById("matrixSpeed"),
      btnMatrixApply: document.getElementById("btnMatrixApply"),
      rgbLayerIdx: document.getElementById("rgbLayerIdx"),
      rgbLayerEnable: document.getElementById("rgbLayerEnable"),
      rgbLayerMode: document.getElementById("rgbLayerMode"),
      rgbLayerHue: document.getElementById("rgbLayerHue"),
      rgbLayerSat: document.getElementById("rgbLayerSat"),
      rgbLayerVal: document.getElementById("rgbLayerVal"),
      btnRgbLayerApply: document.getElementById("btnRgbLayerApply"),
      compositorLayersBody: document.getElementById("compositorLayersBody"),
      btnEepromPrep: document.getElementById("btnEepromPrep"),
      eepromConfirmBox: document.getElementById("eepromConfirmBox"),
      btnEepromConfirm: document.getElementById("btnEepromConfirm"),
      btnEepromCancel: document.getElementById("btnEepromCancel"),
      animVolumeVal: document.getElementById("animVolumeVal"),
      animEngineStat: document.getElementById("animEngineStat"),
      animEngineBadge: document.getElementById("animEngineBadge"),
      animSimWarning: document.getElementById("animSimWarning"),
      btnAnimExitSim: document.getElementById("btnAnimExitSim"),
      quickVolBadge: document.getElementById("quickVolBadge"),
      quickVolStyleSelect: document.getElementById("quickVolStyleSelect"),
      quickVolDisplaySelect: document.getElementById("quickVolDisplaySelect"),
      quickVolTargetSelect: document.getElementById("quickVolTargetSelect"),
      quickVolColorLowInput: document.getElementById("quickVolColorLowInput"),
      quickVolColorMidInput: document.getElementById("quickVolColorMidInput"),
      quickVolColorHighInput: document.getElementById("quickVolColorHighInput"),
      quickVolAlsoFnCheck: document.getElementById("quickVolAlsoFnCheck"),
      btnQuickVolApply: document.getElementById("btnQuickVolApply"),
      btnQuickVolDisable: document.getElementById("btnQuickVolDisable"),
      animAdvancedDetails: document.getElementById("animAdvancedDetails"),
      animAlsoFnLayerCheck: document.getElementById("animAlsoFnLayerCheck"),
      animTouchReactiveCheck: document.getElementById("animTouchReactiveCheck"),
      btnSimTouch: document.getElementById("btnSimTouch"),
      btnTestVol25: document.getElementById("btnTestVol25"),
      btnTestVol85: document.getElementById("btnTestVol85"),
      btnTestVolMute: document.getElementById("btnTestVolMute"),
      btnTestVolLive: document.getElementById("btnTestVolLive"),
      btnStopAllAnimations: document.getElementById("btnStopAllAnimations"),
      btnAnimPresetVolume: document.getElementById("btnAnimPresetVolume"),
      btnAnimUseSelection: document.getElementById("btnAnimUseSelection"),
      btnAnimClearOrder: document.getElementById("btnAnimClearOrder"),
      animTrackIdInput: document.getElementById("animTrackIdInput"),
      animTrackNameInput: document.getElementById("animTrackNameInput"),
      animScopeSelect: document.getElementById("animScopeSelect"),
      animScopeIdSelect: document.getElementById("animScopeIdSelect"),
      animTargetModeSelect: document.getElementById("animTargetModeSelect"),
      animRegionWrap: document.getElementById("animRegionWrap"),
      animRegionSelect: document.getElementById("animRegionSelect"),
      animEffectSelect: document.getElementById("animEffectSelect"),
      animBlendSelect: document.getElementById("animBlendSelect"),
      animPriorityInput: document.getElementById("animPriorityInput"),
      animLedOrderWrap: document.getElementById("animLedOrderWrap"),
      animLedOrderText: document.getElementById("animLedOrderText"),
      animLedOrderPreview: document.getElementById("animLedOrderPreview"),
      animEnabledCheck: document.getElementById("animEnabledCheck"),
      animGroupFade: document.getElementById("animGroupFade"),
      animFadeColorInput: document.getElementById("animFadeColorInput"),
      animFadeUseColorBCheck: document.getElementById("animFadeUseColorBCheck"),
      animFadeColorBInput: document.getElementById("animFadeColorBInput"),
      animFadePeriodInput: document.getElementById("animFadePeriodInput"),
      animFadeMinAlphaInput: document.getElementById("animFadeMinAlphaInput"),
      animFadeCurveSelect: document.getElementById("animFadeCurveSelect"),
      animFadeRepeatInput: document.getElementById("animFadeRepeatInput"),
      animFadeInMsInput: document.getElementById("animFadeInMsInput"),
      animFadeHoldMsInput: document.getElementById("animFadeHoldMsInput"),
      animFadeOutMsInput: document.getElementById("animFadeOutMsInput"),
      animFadeOnceCheck: document.getElementById("animFadeOnceCheck"),
      animGroupOnOff: document.getElementById("animGroupOnOff"),
      animOnOffColorOnInput: document.getElementById("animOnOffColorOnInput"),
      animOnOffUseColorOffCheck: document.getElementById("animOnOffUseColorOffCheck"),
      animOnOffColorOffInput: document.getElementById("animOnOffColorOffInput"),
      animOnOffOnMsInput: document.getElementById("animOnOffOnMsInput"),
      animOnOffOffMsInput: document.getElementById("animOnOffOffMsInput"),
      animOnOffEdgeMsInput: document.getElementById("animOnOffEdgeMsInput"),
      animOnOffRepeatInput: document.getElementById("animOnOffRepeatInput"),
      animGroupColorShift: document.getElementById("animGroupColorShift"),
      animShiftSubmodeSelect: document.getElementById("animShiftSubmodeSelect"),
      animShiftColor1Input: document.getElementById("animShiftColor1Input"),
      animShiftColor2Input: document.getElementById("animShiftColor2Input"),
      animShiftUseColor3Check: document.getElementById("animShiftUseColor3Check"),
      animShiftColor3Input: document.getElementById("animShiftColor3Input"),
      animShiftPeriodInput: document.getElementById("animShiftPeriodInput"),
      animShiftAxisSelect: document.getElementById("animShiftAxisSelect"),
      animShiftCyclesInput: document.getElementById("animShiftCyclesInput"),
      animShiftAlphaInput: document.getElementById("animShiftAlphaInput"),
      animShiftRepeatInput: document.getElementById("animShiftRepeatInput"),
      animShiftReverseCheck: document.getElementById("animShiftReverseCheck"),
      animGroupTouch: document.getElementById("animGroupTouch"),
      animTouchSubmodeSelect: document.getElementById("animTouchSubmodeSelect"),
      animTouchColorInput: document.getElementById("animTouchColorInput"),
      animTouchUseColorBCheck: document.getElementById("animTouchUseColorBCheck"),
      animTouchColorBInput: document.getElementById("animTouchColorBInput"),
      animTouchAttackMsInput: document.getElementById("animTouchAttackMsInput"),
      animTouchHoldMsInput: document.getElementById("animTouchHoldMsInput"),
      animTouchFadeOutMsInput: document.getElementById("animTouchFadeOutMsInput"),
      animTouchSpeedInput: document.getElementById("animTouchSpeedInput"),
      animTouchWidthInput: document.getElementById("animTouchWidthInput"),
      animTouchCurveSelect: document.getElementById("animTouchCurveSelect"),
      animGroupVolume: document.getElementById("animGroupVolume"),
      animVolSubmodeSelect: document.getElementById("animVolSubmodeSelect"),
      animVolDisplayModeSelect: document.getElementById("animVolDisplayModeSelect"),
      animVolColorLowInput: document.getElementById("animVolColorLowInput"),
      animVolColorMidInput: document.getElementById("animVolColorMidInput"),
      animVolColorHighInput: document.getElementById("animVolColorHighInput"),
      animVolMuteColorInput: document.getElementById("animVolMuteColorInput"),
      animVolFadeInMsInput: document.getElementById("animVolFadeInMsInput"),
      animVolHoldMsInput: document.getElementById("animVolHoldMsInput"),
      animVolFadeOutMsInput: document.getElementById("animVolFadeOutMsInput"),
      btnSaveAnimationTrack: document.getElementById("btnSaveAnimationTrack"),
      btnResetAnimationForm: document.getElementById("btnResetAnimationForm"),
      animActionNotice: document.getElementById("animActionNotice"),
      animTracksBody: document.getElementById("animTracksBody"),
    });

    const selected = new Set([0]);
    let anchorLed = 0;
    let activeLayer = 0;
    let layersSnapshot = null;
    let mappedLedSet = new Set();
    let draftPixels = new Array(119).fill(null).map(() => [0, 0, 0, 0]);
    let debounceTimer = null;
    let editingTrackId = null;
    let animSnapshot = null;
    let lastQuickVolSig = "";
    let draftDirty = false;

    function syncSelectionCount() {
      if (els.selectionCount) els.selectionCount.textContent = `${selected.size} LED(s)`;
      if (els.btnAnimUseSelection) {
        els.btnAnimUseSelection.textContent = `SELECCION ACTUAL (${selected.size})`;
      }
      highlightSelectionSet(els.kbdGrid, selected);
      updateAnimOrderPreview();
    }

    function ledDisplayLabel(idx) {
      const leds = ctrl.shared.layout && Array.isArray(ctrl.shared.layout.leds)
        ? ctrl.shared.layout.leds
        : [];
      const found = leds.find((item) => Number(item.led) === Number(idx));
      return found && found.label ? `${found.label}(#${idx})` : `LED#${idx}`;
    }

    function updateAnimOrderPreview() {
      if (!els.animLedOrderPreview) return;
      const mode = els.animTargetModeSelect ? els.animTargetModeSelect.value : "region";
      const regionVal = els.animRegionSelect ? els.animRegionSelect.value : "";
      const ordered = parseOrderedLedIndices(els.animLedOrderText ? els.animLedOrderText.value : "");
      if (ordered.length) {
        const preview = ordered.slice(0, 14).map(ledDisplayLabel).join(" -> ");
        const tail = ordered.length > 14 ? ` -> ... (+${ordered.length - 14})` : "";
        els.animLedOrderPreview.textContent = `Orden capturado (${ordered.length} LEDs): ${preview}${tail}`;
        return;
      }
      if (mode === "custom_order") {
        if (regionVal && ANIM_LED_REGIONS[regionVal]) {
          const regLeds = ANIM_LED_REGIONS[regionVal];
          const preview = regLeds.slice(0, 14).map(ledDisplayLabel).join(" -> ");
          const tail = regLeds.length > 14 ? ` -> ... (+${regLeds.length - 14})` : "";
          els.animLedOrderPreview.textContent = `Orden por region ${regionVal} (${regLeds.length} LEDs): ${preview}${tail}`;
        } else {
          els.animLedOrderPreview.textContent = "Orden personalizado: indica indices o elige una region valida.";
        }
        return;
      }
      if (mode === "single_key") {
        const cur = ctrl.shared.selectedLed ?? anchorLed ?? 0;
        els.animLedOrderPreview.textContent = `Orden vacio: usara tecla actual (${ledDisplayLabel(cur)}) al guardar.`;
        return;
      }
      els.animLedOrderPreview.textContent = `Orden capturado: vacio (usara seleccion del lienzo: ${selected.size} LED(s)).`;
    }

    function syncAnimScopeIds(preferredId) {
      if (!els.animScopeSelect || !els.animScopeIdSelect) return;
      const scope = els.animScopeSelect.value || "compositor_layer";
      const hasExplicit = preferredId !== undefined && preferredId !== null && String(preferredId).trim() !== "";
      const desired = hasExplicit
        ? String(preferredId)
        : String(els.animScopeIdSelect.value || "");
      let options = [];
      if (scope === "compositor_layer") {
        options = [
          { value: "base", label: "base (L0)" },
          { value: "app_profile", label: "app_profile" },
          { value: "alert", label: "alert" },
          { value: "whatsapp", label: "whatsapp" },
          { value: "osd", label: "osd" },
        ];
        const compLayers = layersSnapshot && Array.isArray(layersSnapshot.compositor_layers)
          ? layersSnapshot.compositor_layers
          : [];
        for (const layer of compLayers) {
          if (layer && layer.name && !options.some((o) => o.value === layer.name)) {
            options.push({ value: layer.name, label: `${layer.name} (custom)` });
          }
        }
      } else if (scope === "hardware_layer") {
        for (let i = 1; i <= 7; i += 1) {
          options.push({ value: String(i), label: i === 1 ? "L1 (Fn)" : `L${i}` });
        }
      } else if (scope === "alert_rule") {
        options = [{ value: "alert", label: "alert (reglas)" }];
      } else if (scope === "whatsapp_rule") {
        options = [{ value: "whatsapp", label: "whatsapp" }];
      } else if (scope === "window_rule") {
        options = [{ value: "app_profile", label: "app_profile (ventanas)" }];
      }
      if (hasExplicit && !options.some((o) => o.value === desired)) {
        options.push({ value: desired, label: desired });
      }
      els.animScopeIdSelect.innerHTML = "";
      for (const opt of options) {
        const el = document.createElement("option");
        el.value = opt.value;
        el.textContent = opt.label;
        els.animScopeIdSelect.appendChild(el);
      }
      if (desired && options.some((o) => o.value === desired)) {
        els.animScopeIdSelect.value = desired;
      } else if (options.length) {
        els.animScopeIdSelect.value = options[0].value;
      }
    }

    function syncAnimTargetVisibility() {
      const mode = els.animTargetModeSelect ? els.animTargetModeSelect.value : "region";
      const showRegion = mode === "region" || mode === "custom_order";
      const showOrder = mode === "single_key" || mode === "multi_key" || mode === "custom_order";
      if (els.animRegionWrap) els.animRegionWrap.classList.toggle("is-hidden", !showRegion);
      if (els.animLedOrderWrap) els.animLedOrderWrap.classList.toggle("is-hidden", !showOrder);
      if (els.animLedOrderPreview) els.animLedOrderPreview.classList.toggle("is-hidden", !showOrder);
      updateAnimOrderPreview();
    }

    function syncAnimEffectVisibility() {
      const eff = els.animEffectSelect ? els.animEffectSelect.value : "fade_in_out";
      if (els.animGroupFade) els.animGroupFade.classList.toggle("is-hidden", eff !== "fade_in_out");
      if (els.animGroupOnOff) els.animGroupOnOff.classList.toggle("is-hidden", eff !== "on_off");
      if (els.animGroupColorShift) els.animGroupColorShift.classList.toggle("is-hidden", eff !== "color_shift");
      if (els.animGroupTouch) els.animGroupTouch.classList.toggle("is-hidden", eff !== "touch_reactive");
      if (els.animGroupVolume) els.animGroupVolume.classList.toggle("is-hidden", eff !== "volume_meter");
    }

    function clampInt(val, min, max, fallback) {
      if (val === null || val === undefined || String(val).trim() === "") return fallback;
      const n = Number(val);
      if (!Number.isFinite(n)) return fallback;
      return Math.max(min, Math.min(max, Math.round(n)));
    }

    function resetAnimForm() {
      editingTrackId = null;
      if (els.animTrackIdInput) {
        els.animTrackIdInput.value = "";
        els.animTrackIdInput.disabled = false;
      }
      if (els.animTrackNameInput) els.animTrackNameInput.value = "Pista RAM";
      if (els.animScopeSelect) els.animScopeSelect.value = "compositor_layer";
      syncAnimScopeIds("base");
      if (els.animTargetModeSelect) els.animTargetModeSelect.value = "region";
      if (els.animRegionSelect) els.animRegionSelect.value = "underglow";
      if (els.animEffectSelect) els.animEffectSelect.value = "fade_in_out";
      if (els.animBlendSelect) els.animBlendSelect.value = "alpha";
      if (els.animPriorityInput) els.animPriorityInput.value = "200";
      if (els.animEnabledCheck) els.animEnabledCheck.checked = true;
      if (els.animAlsoFnLayerCheck) els.animAlsoFnLayerCheck.checked = false;
      if (els.animLedOrderText) els.animLedOrderText.value = "";
      if (els.animFadeColorInput) els.animFadeColorInput.value = "#00dcff";
      if (els.animFadeUseColorBCheck) els.animFadeUseColorBCheck.checked = false;
      if (els.animFadeColorBInput) els.animFadeColorBInput.value = "#ff3cb4";
      if (els.animFadePeriodInput) els.animFadePeriodInput.value = "2200";
      if (els.animFadeMinAlphaInput) els.animFadeMinAlphaInput.value = "24";
      if (els.animFadeCurveSelect) els.animFadeCurveSelect.value = "sine";
      if (els.animFadeRepeatInput) els.animFadeRepeatInput.value = "0";
      if (els.animFadeInMsInput) els.animFadeInMsInput.value = "";
      if (els.animFadeHoldMsInput) els.animFadeHoldMsInput.value = "";
      if (els.animFadeOutMsInput) els.animFadeOutMsInput.value = "";
      if (els.animFadeOnceCheck) els.animFadeOnceCheck.checked = false;
      if (els.animOnOffColorOnInput) els.animOnOffColorOnInput.value = "#ff3b30";
      if (els.animOnOffUseColorOffCheck) els.animOnOffUseColorOffCheck.checked = false;
      if (els.animOnOffColorOffInput) els.animOnOffColorOffInput.value = "#101828";
      if (els.animOnOffOnMsInput) els.animOnOffOnMsInput.value = "400";
      if (els.animOnOffOffMsInput) els.animOnOffOffMsInput.value = "400";
      if (els.animOnOffEdgeMsInput) els.animOnOffEdgeMsInput.value = "40";
      if (els.animOnOffRepeatInput) els.animOnOffRepeatInput.value = "0";
      if (els.animShiftSubmodeSelect) els.animShiftSubmodeSelect.value = "sync_palette";
      if (els.animShiftColor1Input) els.animShiftColor1Input.value = "#00dcff";
      if (els.animShiftColor2Input) els.animShiftColor2Input.value = "#ff3cb4";
      if (els.animShiftUseColor3Check) els.animShiftUseColor3Check.checked = false;
      if (els.animShiftColor3Input) els.animShiftColor3Input.value = "#ffd000";
      if (els.animShiftPeriodInput) els.animShiftPeriodInput.value = "3200";
      if (els.animShiftAxisSelect) els.animShiftAxisSelect.value = "x";
      if (els.animShiftCyclesInput) els.animShiftCyclesInput.value = "1.5";
      if (els.animShiftAlphaInput) els.animShiftAlphaInput.value = "255";
      if (els.animShiftRepeatInput) els.animShiftRepeatInput.value = "0";
      if (els.animShiftReverseCheck) els.animShiftReverseCheck.checked = false;
      if (els.animTouchSubmodeSelect) els.animTouchSubmodeSelect.value = "ripple";
      if (els.animTouchColorInput) els.animTouchColorInput.value = "#00f0ff";
      if (els.animTouchUseColorBCheck) els.animTouchUseColorBCheck.checked = false;
      if (els.animTouchColorBInput) els.animTouchColorBInput.value = "#ff50b4";
      if (els.animTouchAttackMsInput) els.animTouchAttackMsInput.value = "20";
      if (els.animTouchHoldMsInput) els.animTouchHoldMsInput.value = "60";
      if (els.animTouchFadeOutMsInput) els.animTouchFadeOutMsInput.value = "520";
      if (els.animTouchSpeedInput) els.animTouchSpeedInput.value = "150";
      if (els.animTouchWidthInput) els.animTouchWidthInput.value = "36";
      if (els.animTouchCurveSelect) els.animTouchCurveSelect.value = "ease_in_out";
      if (els.animVolSubmodeSelect) els.animVolSubmodeSelect.value = "bar_and_color_shift";
      if (els.animVolDisplayModeSelect) els.animVolDisplayModeSelect.value = "osd";
      if (els.animVolColorLowInput) els.animVolColorLowInput.value = "#00dc8c";
      if (els.animVolColorMidInput) els.animVolColorMidInput.value = "#ffc800";
      if (els.animVolColorHighInput) els.animVolColorHighInput.value = "#ff2d2d";
      if (els.animVolMuteColorInput) els.animVolMuteColorInput.value = "#ff2828";
      if (els.animVolFadeInMsInput) els.animVolFadeInMsInput.value = "140";
      if (els.animVolHoldMsInput) els.animVolHoldMsInput.value = "1800";
      if (els.animVolFadeOutMsInput) els.animVolFadeOutMsInput.value = "900";
      if (els.btnSaveAnimationTrack) els.btnSaveAnimationTrack.textContent = "GUARDAR / ACTIVAR PISTA EN RAM";
      syncAnimTargetVisibility();
      syncAnimEffectVisibility();
      updateAnimOrderPreview();
    }

    function loadAnimTrackIntoForm(track) {
      if (!track) return;
      editingTrackId = String(track.id || "");
      if (els.animTrackIdInput) {
        els.animTrackIdInput.value = editingTrackId;
        els.animTrackIdInput.disabled = true;
      }
      if (els.animTrackNameInput) els.animTrackNameInput.value = track.name || editingTrackId;
      if (els.animScopeSelect) els.animScopeSelect.value = track.scope || "compositor_layer";
      syncAnimScopeIds(track.scope_id || "base");
      if (els.animTargetModeSelect) els.animTargetModeSelect.value = track.target_mode || "region";
      if (els.animRegionSelect && track.region) els.animRegionSelect.value = track.region;
      if (els.animEffectSelect) els.animEffectSelect.value = track.effect || "fade_in_out";
      if (els.animBlendSelect) els.animBlendSelect.value = track.blend_mode || "alpha";
      if (els.animPriorityInput) els.animPriorityInput.value = String(track.priority ?? 200);
      if (els.animEnabledCheck) els.animEnabledCheck.checked = track.enabled !== false;
      if (els.animAlsoFnLayerCheck) els.animAlsoFnLayerCheck.checked = Boolean(track.also_fn_layer);
      if (els.animLedOrderText) {
        els.animLedOrderText.value = Array.isArray(track.leds) ? track.leds.join(", ") : "";
      }

      const p = track.params || {};
      const eff = track.effect || "fade_in_out";
      if (eff === "fade_in_out") {
        if (els.animFadeColorInput && Array.isArray(p.color)) {
          els.animFadeColorInput.value = rgbToHex(p.color[0], p.color[1], p.color[2]);
        }
        const hasB = Array.isArray(p.color_b);
        if (els.animFadeUseColorBCheck) els.animFadeUseColorBCheck.checked = hasB;
        if (els.animFadeColorBInput && hasB) {
          els.animFadeColorBInput.value = rgbToHex(p.color_b[0], p.color_b[1], p.color_b[2]);
        }
        if (els.animFadePeriodInput) els.animFadePeriodInput.value = String(Math.round(Number(p.period_ms ?? 2200)));
        if (els.animFadeMinAlphaInput) els.animFadeMinAlphaInput.value = String(clampInt(p.min_alpha ?? 0, 0, 255, 0));
        if (els.animFadeCurveSelect) els.animFadeCurveSelect.value = p.curve || "sine";
        if (els.animFadeRepeatInput) els.animFadeRepeatInput.value = String(clampInt(p.repeat_count ?? 0, 0, 1000, 0));
        if (els.animFadeInMsInput) els.animFadeInMsInput.value = p.fade_in_ms != null ? String(Math.round(p.fade_in_ms)) : "";
        if (els.animFadeHoldMsInput) els.animFadeHoldMsInput.value = p.hold_ms != null ? String(Math.round(p.hold_ms)) : "";
        if (els.animFadeOutMsInput) els.animFadeOutMsInput.value = p.fade_out_ms != null ? String(Math.round(p.fade_out_ms)) : "";
        if (els.animFadeOnceCheck) els.animFadeOnceCheck.checked = Boolean(p.once);
      } else if (eff === "on_off") {
        if (els.animOnOffColorOnInput && Array.isArray(p.color_on)) {
          els.animOnOffColorOnInput.value = rgbToHex(p.color_on[0], p.color_on[1], p.color_on[2]);
        }
        const hasOff = Array.isArray(p.color_off) && Number(p.color_off[3] ?? 0) > 0;
        if (els.animOnOffUseColorOffCheck) els.animOnOffUseColorOffCheck.checked = hasOff;
        if (els.animOnOffColorOffInput && Array.isArray(p.color_off)) {
          els.animOnOffColorOffInput.value = rgbToHex(p.color_off[0], p.color_off[1], p.color_off[2]);
        }
        if (els.animOnOffOnMsInput) els.animOnOffOnMsInput.value = String(Math.round(Number(p.on_ms ?? 400)));
        if (els.animOnOffOffMsInput) els.animOnOffOffMsInput.value = String(Math.round(Number(p.off_ms ?? 400)));
        if (els.animOnOffEdgeMsInput) els.animOnOffEdgeMsInput.value = String(Math.round(Number(p.edge_ms ?? 40)));
        if (els.animOnOffRepeatInput) els.animOnOffRepeatInput.value = String(clampInt(p.repeat_count ?? 0, 0, 1000, 0));
      } else if (eff === "color_shift") {
        if (els.animShiftSubmodeSelect) els.animShiftSubmodeSelect.value = p.submode || (p.spectrum ? "spectrum" : "sync_palette");
        const cols = Array.isArray(p.colors) ? p.colors : [];
        if (els.animShiftColor1Input && cols[0]) els.animShiftColor1Input.value = rgbToHex(cols[0][0], cols[0][1], cols[0][2]);
        if (els.animShiftColor2Input && cols[1]) els.animShiftColor2Input.value = rgbToHex(cols[1][0], cols[1][1], cols[1][2]);
        if (els.animShiftUseColor3Check) els.animShiftUseColor3Check.checked = cols.length >= 3;
        if (els.animShiftColor3Input && cols[2]) els.animShiftColor3Input.value = rgbToHex(cols[2][0], cols[2][1], cols[2][2]);
        if (els.animShiftPeriodInput) els.animShiftPeriodInput.value = String(Math.round(Number(p.period_ms ?? 3200)));
        if (els.animShiftAxisSelect) els.animShiftAxisSelect.value = p.axis || "x";
        if (els.animShiftCyclesInput) els.animShiftCyclesInput.value = String(p.wave_cycles ?? 1.5);
        if (els.animShiftAlphaInput) els.animShiftAlphaInput.value = String(clampInt(p.alpha ?? 255, 0, 255, 255));
        if (els.animShiftRepeatInput) els.animShiftRepeatInput.value = String(clampInt(p.repeat_count ?? 0, 0, 1000, 0));
        if (els.animShiftReverseCheck) els.animShiftReverseCheck.checked = Boolean(p.reverse);
      } else if (eff === "touch_reactive") {
        if (els.animTouchSubmodeSelect) els.animTouchSubmodeSelect.value = p.submode || "ripple";
        if (els.animTouchColorInput && Array.isArray(p.color)) {
          els.animTouchColorInput.value = rgbToHex(p.color[0], p.color[1], p.color[2]);
        }
        const hasTB = Array.isArray(p.color_b);
        if (els.animTouchUseColorBCheck) els.animTouchUseColorBCheck.checked = hasTB;
        if (els.animTouchColorBInput && hasTB) {
          els.animTouchColorBInput.value = rgbToHex(p.color_b[0], p.color_b[1], p.color_b[2]);
        }
        if (els.animTouchAttackMsInput) els.animTouchAttackMsInput.value = String(Math.round(Number(p.attack_ms ?? 20)));
        if (els.animTouchHoldMsInput) els.animTouchHoldMsInput.value = String(Math.round(Number(p.hold_ms ?? 60)));
        if (els.animTouchFadeOutMsInput) els.animTouchFadeOutMsInput.value = String(Math.round(Number(p.fade_out_ms ?? 520)));
        if (els.animTouchSpeedInput) els.animTouchSpeedInput.value = String(Math.round(Number(p.ripple_speed_px_s ?? 150)));
        if (els.animTouchWidthInput) els.animTouchWidthInput.value = String(Math.round(Number(p.ripple_width_px ?? 36)));
        if (els.animTouchCurveSelect) els.animTouchCurveSelect.value = p.curve || "ease_in_out";
      } else if (eff === "volume_meter") {
        if (els.animVolSubmodeSelect) els.animVolSubmodeSelect.value = p.submode || "bar_and_color_shift";
        if (els.animVolDisplayModeSelect) els.animVolDisplayModeSelect.value = p.display_mode || "osd";
        const vcols = Array.isArray(p.colors) ? p.colors : [];
        if (els.animVolColorLowInput && vcols[0]) els.animVolColorLowInput.value = rgbToHex(vcols[0][0], vcols[0][1], vcols[0][2]);
        if (els.animVolColorMidInput && vcols[1]) els.animVolColorMidInput.value = rgbToHex(vcols[1][0], vcols[1][1], vcols[1][2]);
        if (els.animVolColorHighInput && vcols[2]) els.animVolColorHighInput.value = rgbToHex(vcols[2][0], vcols[2][1], vcols[2][2]);
        if (els.animVolMuteColorInput && Array.isArray(p.mute_color)) {
          els.animVolMuteColorInput.value = rgbToHex(p.mute_color[0], p.mute_color[1], p.mute_color[2]);
        }
        if (els.animVolFadeInMsInput) els.animVolFadeInMsInput.value = String(Math.round(Number(p.fade_in_ms ?? 140)));
        if (els.animVolHoldMsInput) els.animVolHoldMsInput.value = String(Math.round(Number(p.hold_ms ?? 1800)));
        if (els.animVolFadeOutMsInput) els.animVolFadeOutMsInput.value = String(Math.round(Number(p.fade_out_ms ?? 900)));
      }

      if (els.btnSaveAnimationTrack) els.btnSaveAnimationTrack.textContent = `ACTUALIZAR PISTA '${editingTrackId}'`;
      if (els.animAdvancedDetails) els.animAdvancedDetails.open = true;
      syncAnimTargetVisibility();
      syncAnimEffectVisibility();
      updateAnimOrderPreview();
      if (els.animActionNotice) els.animActionNotice.textContent = `[EDITANDO] Pista '${editingTrackId}' cargada en formulario.`;
    }

    function readAnimTrackFromForm() {
      const name = (els.animTrackNameInput ? els.animTrackNameInput.value.trim() : "") || "Pista RAM";
      const customId = els.animTrackIdInput ? els.animTrackIdInput.value.trim() : "";
      const id = editingTrackId || customId || "";
      const scope = els.animScopeSelect ? els.animScopeSelect.value : "compositor_layer";
      const scopeId = els.animScopeIdSelect ? els.animScopeIdSelect.value : "base";
      const targetMode = els.animTargetModeSelect ? els.animTargetModeSelect.value : "region";
      const regionVal = els.animRegionSelect ? els.animRegionSelect.value : "underglow";
      const effect = els.animEffectSelect ? els.animEffectSelect.value : "fade_in_out";
      const blendMode = els.animBlendSelect ? els.animBlendSelect.value : "alpha";
      const priority = clampInt(els.animPriorityInput ? els.animPriorityInput.value : 200, -1000, 10000, 200);
      const enabled = els.animEnabledCheck ? els.animEnabledCheck.checked : true;
      const alsoFnLayer = Boolean(els.animAlsoFnLayerCheck && els.animAlsoFnLayerCheck.checked);

      let leds = parseOrderedLedIndices(els.animLedOrderText ? els.animLedOrderText.value : "");
      let region = "";
      if (targetMode === "single_key") {
        if (!leds.length) leds = [ctrl.shared.selectedLed ?? anchorLed ?? 0];
        leds = [leds[0]];
      } else if (targetMode === "multi_key") {
        if (!leds.length) leds = Array.from(selected);
        if (!leds.length) {
          throw new Error("Selecciona teclas en el lienzo o indica indices LED.");
        }
      } else if (targetMode === "custom_order") {
        if (!leds.length && regionVal && ANIM_LED_REGIONS[regionVal]) {
          region = regionVal;
        } else if (!leds.length) {
          leds = Array.from(selected);
        }
        if (!leds.length && !region) {
          throw new Error("Indica indices LED en orden o elige una region valida.");
        }
      } else if (targetMode === "all_keys") {
        leds = [];
        region = "keys";
      } else if (targetMode === "chassis_all") {
        leds = [];
        region = "underglow";
      } else {
        leds = [];
        region = regionVal || "underglow";
      }

      let params = {};
      if (effect === "fade_in_out") {
        params = {
          color: hexToRgba(els.animFadeColorInput ? els.animFadeColorInput.value : "#00dcff", 255),
          period_ms: clampInt(els.animFadePeriodInput ? els.animFadePeriodInput.value : 2200, 10, 60000, 2200),
          min_alpha: clampInt(els.animFadeMinAlphaInput ? els.animFadeMinAlphaInput.value : 24, 0, 255, 24),
          curve: els.animFadeCurveSelect ? els.animFadeCurveSelect.value : "sine",
          repeat_count: clampInt(els.animFadeRepeatInput ? els.animFadeRepeatInput.value : 0, 0, 1000, 0),
          once: Boolean(els.animFadeOnceCheck && els.animFadeOnceCheck.checked),
        };
        if (els.animFadeUseColorBCheck && els.animFadeUseColorBCheck.checked && els.animFadeColorBInput) {
          params.color_b = hexToRgba(els.animFadeColorBInput.value, 255);
        }
        if (els.animFadeInMsInput && els.animFadeInMsInput.value.trim() !== "") {
          params.fade_in_ms = clampInt(els.animFadeInMsInput.value, 0, 60000, 0);
        }
        if (els.animFadeHoldMsInput && els.animFadeHoldMsInput.value.trim() !== "") {
          params.hold_ms = clampInt(els.animFadeHoldMsInput.value, 0, 60000, 0);
        }
        if (els.animFadeOutMsInput && els.animFadeOutMsInput.value.trim() !== "") {
          params.fade_out_ms = clampInt(els.animFadeOutMsInput.value, 0, 60000, 0);
        }
      } else if (effect === "on_off") {
        params = {
          color_on: hexToRgba(els.animOnOffColorOnInput ? els.animOnOffColorOnInput.value : "#ff3b30", 255),
          color_off: els.animOnOffUseColorOffCheck && els.animOnOffUseColorOffCheck.checked && els.animOnOffColorOffInput
            ? hexToRgba(els.animOnOffColorOffInput.value, 255)
            : [0, 0, 0, 0],
          on_ms: clampInt(els.animOnOffOnMsInput ? els.animOnOffOnMsInput.value : 400, 10, 60000, 400),
          off_ms: clampInt(els.animOnOffOffMsInput ? els.animOnOffOffMsInput.value : 400, 10, 60000, 400),
          edge_ms: clampInt(els.animOnOffEdgeMsInput ? els.animOnOffEdgeMsInput.value : 40, 0, 10000, 40),
          repeat_count: clampInt(els.animOnOffRepeatInput ? els.animOnOffRepeatInput.value : 0, 0, 1000, 0),
        };
      } else if (effect === "color_shift") {
        const submode = els.animShiftSubmodeSelect ? els.animShiftSubmodeSelect.value : "sync_palette";
        const cols = [
          hexToRgba(els.animShiftColor1Input ? els.animShiftColor1Input.value : "#00dcff", 255),
          hexToRgba(els.animShiftColor2Input ? els.animShiftColor2Input.value : "#ff3cb4", 255),
        ];
        if (els.animShiftUseColor3Check && els.animShiftUseColor3Check.checked && els.animShiftColor3Input) {
          cols.push(hexToRgba(els.animShiftColor3Input.value, 255));
        }
        const cycRaw = Number(els.animShiftCyclesInput ? els.animShiftCyclesInput.value : 1.5);
        params = {
          submode,
          colors: cols,
          period_ms: clampInt(els.animShiftPeriodInput ? els.animShiftPeriodInput.value : 3200, 20, 60000, 3200),
          axis: els.animShiftAxisSelect ? els.animShiftAxisSelect.value : "x",
          wave_cycles: Number.isFinite(cycRaw) && cycRaw > 0 ? cycRaw : 1.5,
          alpha: clampInt(els.animShiftAlphaInput ? els.animShiftAlphaInput.value : 255, 0, 255, 255),
          repeat_count: clampInt(els.animShiftRepeatInput ? els.animShiftRepeatInput.value : 0, 0, 1000, 0),
          reverse: Boolean(els.animShiftReverseCheck && els.animShiftReverseCheck.checked),
          spectrum: submode === "spectrum",
        };
      } else if (effect === "touch_reactive") {
        params = {
          submode: els.animTouchSubmodeSelect ? els.animTouchSubmodeSelect.value : "ripple",
          color: hexToRgba(els.animTouchColorInput ? els.animTouchColorInput.value : "#00f0ff", 255),
          attack_ms: clampInt(els.animTouchAttackMsInput ? els.animTouchAttackMsInput.value : 20, 0, 10000, 20),
          hold_ms: clampInt(els.animTouchHoldMsInput ? els.animTouchHoldMsInput.value : 60, 0, 10000, 60),
          fade_out_ms: clampInt(els.animTouchFadeOutMsInput ? els.animTouchFadeOutMsInput.value : 520, 10, 30000, 520),
          ripple_speed_px_s: clampInt(els.animTouchSpeedInput ? els.animTouchSpeedInput.value : 150, 1, 2000, 150),
          ripple_width_px: clampInt(els.animTouchWidthInput ? els.animTouchWidthInput.value : 36, 1, 500, 36),
          curve: els.animTouchCurveSelect ? els.animTouchCurveSelect.value : "ease_in_out",
        };
        if (els.animTouchUseColorBCheck && els.animTouchUseColorBCheck.checked && els.animTouchColorBInput) {
          params.color_b = hexToRgba(els.animTouchColorBInput.value, 255);
        }
      } else if (effect === "volume_meter") {
        params = {
          submode: els.animVolSubmodeSelect ? els.animVolSubmodeSelect.value : "bar_and_color_shift",
          display_mode: els.animVolDisplayModeSelect ? els.animVolDisplayModeSelect.value : "osd",
          colors: [
            hexToRgba(els.animVolColorLowInput ? els.animVolColorLowInput.value : "#00dc8c", 255),
            hexToRgba(els.animVolColorMidInput ? els.animVolColorMidInput.value : "#ffc800", 255),
            hexToRgba(els.animVolColorHighInput ? els.animVolColorHighInput.value : "#ff2d2d", 255),
          ],
          mute_color: hexToRgba(els.animVolMuteColorInput ? els.animVolMuteColorInput.value : "#ff2828", 255),
          fade_in_ms: clampInt(els.animVolFadeInMsInput ? els.animVolFadeInMsInput.value : 140, 0, 10000, 140),
          hold_ms: clampInt(els.animVolHoldMsInput ? els.animVolHoldMsInput.value : 1800, 0, 60000, 1800),
          fade_out_ms: clampInt(els.animVolFadeOutMsInput ? els.animVolFadeOutMsInput.value : 900, 0, 30000, 900),
        };
      }

      return {
        id,
        name,
        scope,
        scope_id: scopeId,
        target_mode: targetMode,
        leds,
        region,
        effect,
        params,
        blend_mode: blendMode,
        priority,
        enabled,
        also_fn_layer: alsoFnLayer,
      };
    }

    function syncQuickVolumePanel(snap) {
      const tracks = Array.isArray(snap && snap.tracks) ? snap.tracks : [];
      const volTrack =
        tracks.find((t) => t && t.id === "volume_f1_f12_osd") ||
        tracks.find((t) => t && t.effect === "volume_meter" && t.enabled) ||
        tracks.find((t) => t && t.effect === "volume_meter") ||
        null;

      if (els.quickVolBadge) {
        if (volTrack && volTrack.enabled) {
          const hasFn = Boolean(
            volTrack.also_fn_layer || (volTrack.scope === "hardware_layer" && String(volTrack.scope_id) === "1")
          );
          els.quickVolBadge.textContent = hasFn ? "[ACTIVA · L0 + Fn (L1)]" : "[ACTIVA]";
          els.quickVolBadge.className = "badge-status is-solid";
        } else if (volTrack && !volTrack.enabled) {
          els.quickVolBadge.textContent = "[PAUSADA]";
          els.quickVolBadge.className = "badge-status is-muted";
        } else {
          els.quickVolBadge.textContent = "[APAGADA]";
          els.quickVolBadge.className = "badge-status is-muted";
        }
      }

      const sig = volTrack
        ? JSON.stringify({
            id: volTrack.id,
            enabled: volTrack.enabled,
            scope: volTrack.scope,
            scope_id: volTrack.scope_id,
            target_mode: volTrack.target_mode,
            region: volTrack.region,
            leds: volTrack.leds,
            also_fn_layer: volTrack.also_fn_layer,
            p: volTrack.params,
          })
        : "none";
      if (sig === lastQuickVolSig) return;
      lastQuickVolSig = sig;
      if (!volTrack) return;

      const p = volTrack.params && typeof volTrack.params === "object" ? volTrack.params : {};
      if (els.quickVolStyleSelect && p.submode) {
        const allowedStyles = ["bar_and_color_shift", "bar_gradient", "uniform_color_shift"];
        if (allowedStyles.includes(p.submode)) els.quickVolStyleSelect.value = p.submode;
      }
      if (els.quickVolDisplaySelect && p.display_mode) {
        if (["osd", "always"].includes(p.display_mode)) els.quickVolDisplaySelect.value = p.display_mode;
      }
      if (els.quickVolTargetSelect) {
        const leds = Array.isArray(volTrack.leds) ? volTrack.leds : [];
        const isFRow =
          (volTrack.target_mode === "region" && volTrack.region === "f_row") ||
          (leds.length === ANIM_LED_REGIONS.f_row.length &&
            leds.every((v, idx) => Number(v) === ANIM_LED_REGIONS.f_row[idx]));
        els.quickVolTargetSelect.value = isFRow ? "f_row" : "selection";
      }
      if (els.quickVolAlsoFnCheck) {
        els.quickVolAlsoFnCheck.checked = Boolean(
          volTrack.also_fn_layer || (volTrack.scope === "hardware_layer" && String(volTrack.scope_id) === "1")
        );
      }
      const vcols = Array.isArray(p.colors) ? p.colors : [];
      if (els.quickVolColorLowInput && vcols[0]) {
        els.quickVolColorLowInput.value = rgbToHex(vcols[0][0], vcols[0][1], vcols[0][2]);
      }
      if (els.quickVolColorMidInput && vcols[1]) {
        els.quickVolColorMidInput.value = rgbToHex(vcols[1][0], vcols[1][1], vcols[1][2]);
      }
      if (els.quickVolColorHighInput && vcols[2]) {
        els.quickVolColorHighInput.value = rgbToHex(vcols[2][0], vcols[2][1], vcols[2][2]);
      }
    }

    function updateAnimHeaderStats(engine, audio, touchOn) {
      const isSim = Boolean(audio && audio.simulated);
      if (els.animVolumeVal && audio) {
        const pct = Math.round(Number(audio.level || 0) * 100);
        const flags = [];
        if (audio.muted) flags.push("MUTE");
        if (isSim) flags.push("SIMULADO");
        else if (!audio.available) flags.push("SIN AUDIO");
        const prefix = isSim ? "VOLUMEN TEST" : "VOLUMEN WIN";
        els.animVolumeVal.textContent = `${prefix}: ${pct}%${flags.length ? ` [${flags.join("/")}]` : ""}`;
      }
      if (els.animSimWarning) {
        els.animSimWarning.classList.toggle("is-hidden", !isSim);
      }
      if (els.animEngineStat && engine) {
        const fps = Number(engine.fps || 0).toFixed(1);
        const tx = Number(engine.tx_packets !== undefined ? engine.tx_packets : engine.last_tx_packets || 0);
        els.animEngineStat.textContent = `FPS: ${fps} · TX: ${tx}`;
      }
      if (els.animEngineBadge) {
        const activeTracks = Number(engine && engine.active_track_count ? engine.active_track_count : 0);
        const isActive = Boolean((engine && (engine.has_work || activeTracks > 0)) || touchOn);
        els.animEngineBadge.textContent = isActive
          ? `[MOTOR ACTIVO · ${activeTracks} PISTA(S)]`
          : "[EN REPOSO]";
        els.animEngineBadge.className = "badge-status " + (isActive ? "is-solid" : "is-muted");
      }
    }

    function renderAnimTracksTable(tracks) {
      if (!els.animTracksBody) return;
      els.animTracksBody.innerHTML = "";
      const list = Array.isArray(tracks) ? tracks : [];
      if (!list.length) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 6;
        td.className = "muted";
        td.textContent = "Sin pistas registradas en RAM.";
        tr.appendChild(td);
        els.animTracksBody.appendChild(tr);
        return;
      }

      for (const track of list) {
        const tr = document.createElement("tr");

        const tdName = document.createElement("td");
        const strong = document.createElement("strong");
        strong.textContent = track.name || track.id;
        const idMeta = document.createElement("div");
        idMeta.className = "mono muted";
        idMeta.textContent = `${track.id}${track.ephemeral ? " [EFIMERA]" : ""}`;
        tdName.append(strong, idMeta);

        const tdScope = document.createElement("td");
        tdScope.className = "mono";
        const fnSuffix = track.also_fn_layer && track.scope === "compositor_layer" ? " + Fn (L1)" : "";
        tdScope.textContent = `${track.scope}:${track.scope_id}${fnSuffix} · ${track.blend_mode} · P${track.priority}`;

        const tdEffect = document.createElement("td");
        tdEffect.className = "mono";
        const p = track.params || {};
        const sub = p.submode ? ` (${p.submode})` : "";
        tdEffect.textContent = `${track.effect}${sub}`;

        const tdTarget = document.createElement("td");
        tdTarget.className = "mono";
        const ledList = Array.isArray(track.leds) ? track.leds : [];
        if (ledList.length) {
          const preview = ledList.slice(0, 6).join(",");
          tdTarget.textContent = `${track.target_mode} [${ledList.length}]: ${preview}${ledList.length > 6 ? "..." : ""}`;
        } else {
          tdTarget.textContent = `${track.target_mode}${track.region ? ` (${track.region})` : ""}`;
        }

        const tdState = document.createElement("td");
        const badge = document.createElement("span");
        badge.className = "badge-status " + (track.enabled ? "is-solid" : "is-muted");
        badge.textContent = track.enabled ? "[ACTIVA]" : "[PAUSA]";
        tdState.appendChild(badge);

        const tdAct = document.createElement("td");
        if (track.ephemeral) {
          const span = document.createElement("span");
          span.className = "badge-status is-muted";
          span.textContent = "[REG. EFIMERA]";
          tdAct.appendChild(span);
        } else {
          const row = document.createElement("div");
          row.className = "anim-actions-inline";

          const btnTog = document.createElement("button");
          btnTog.type = "button";
          btnTog.className = "btn btn-sm " + (track.enabled ? "btn-primary" : "");
          btnTog.textContent = track.enabled ? "[ON]" : "[OFF]";
          btnTog.addEventListener("click", () => runAnimationAction({ action: "toggle_track", id: track.id, enabled: !track.enabled }, "animTog"));

          const btnEdit = document.createElement("button");
          btnEdit.type = "button";
          btnEdit.className = "btn btn-sm";
          btnEdit.textContent = "EDITAR";
          btnEdit.addEventListener("click", () => loadAnimTrackIntoForm(track));

          const btnDel = document.createElement("button");
          btnDel.type = "button";
          btnDel.className = "btn btn-sm";
          btnDel.textContent = "ELIMINAR";
          btnDel.addEventListener("click", async () => {
            if (editingTrackId === track.id) resetAnimForm();
            await runAnimationAction({ action: "delete_track", id: track.id }, "animDel");
          });

          row.append(btnTog, btnEdit, btnDel);
          tdAct.appendChild(row);
        }

        tr.append(tdName, tdScope, tdEffect, tdTarget, tdState, tdAct);
        els.animTracksBody.appendChild(tr);
      }
    }

    function renderAnimationsSnapshot(snap) {
      if (!snap) return;
      animSnapshot = snap;
      if (editingTrackId && Array.isArray(snap.tracks)) {
        if (!snap.tracks.some((t) => t && t.id === editingTrackId)) {
          editingTrackId = null;
          if (els.animTrackIdInput) els.animTrackIdInput.disabled = false;
          if (els.btnSaveAnimationTrack) {
            els.btnSaveAnimationTrack.textContent = "GUARDAR / ACTIVAR PISTA EN RAM";
          }
        }
      }
      if (els.animTouchReactiveCheck && document.activeElement !== els.animTouchReactiveCheck) {
        els.animTouchReactiveCheck.checked = Boolean(snap.touch_reactive_enabled);
      }
      updateAnimHeaderStats(snap.engine, snap.audio, snap.touch_reactive_enabled);
      renderAnimTracksTable(snap.tracks);
      syncQuickVolumePanel(snap);
    }

    async function fetchAnimations() {
      try {
        const data = await apiFetch("/api/animations", null, "animationsGet");
        renderAnimationsSnapshot(data);
        return data;
      } catch (err) {
        if (err.name !== "AbortError" && els.animActionNotice) {
          els.animActionNotice.textContent = `[ERROR ANIM] ${err.message}`;
        }
        return null;
      }
    }

    async function runAnimationAction(body, abortKey) {
      try {
        const res = await apiFetch(
          "/api/animations",
          { method: "POST", body },
          abortKey || "animAct"
        );
        renderAnimationsSnapshot(res);
        if (res && res.engine && !res.engine.has_work && ctrl && ctrl.syncStaticOverlayL0) {
          ctrl.syncStaticOverlayL0(true);
        }
        if (els.animActionNotice) {
          els.animActionNotice.textContent = `[RAM ANIM OK] ${body.action} · ${res.engine ? res.engine.active_track_count : 0} pista(s) activa(s).`;
        }
        return res;
      } catch (err) {
        if (err.name !== "AbortError" && els.animActionNotice) {
          els.animActionNotice.textContent = `[ERROR ANIM] ${err.message}`;
        }
        return null;
      }
    }

    function currentBrushRgba(transparent) {
      if (transparent) return [0, 0, 0, 0];
      const r = Math.max(0, Math.min(255, Number(els.rInput ? els.rInput.value : 0) || 0));
      const g = Math.max(0, Math.min(255, Number(els.gInput ? els.gInput.value : 220) || 0));
      const b = Math.max(0, Math.min(255, Number(els.bInput ? els.bInput.value : 255) || 0));
      const a = Math.max(0, Math.min(255, Number(els.alphaRange ? els.alphaRange.value : 255) || 0));
      return [r, g, b, a];
    }

    function setBrushFromRgba(px) {
      if (!px) return;
      if (els.rInput) els.rInput.value = String(px[0]);
      if (els.gInput) els.gInput.value = String(px[1]);
      if (els.bInput) els.bInput.value = String(px[2]);
      if (els.colorPicker) els.colorPicker.value = rgbToHex(px[0], px[1], px[2]);
      if (els.alphaRange) els.alphaRange.value = String(px[3]);
      if (els.alphaVal) els.alphaVal.textContent = String(px[3]);
    }

    function applyLayerMappedHighlights(mappedList) {
      mappedLedSet = new Set();
      ctrl.shared.mappedByLed = {};
      if (Array.isArray(mappedList)) {
        for (const item of mappedList) {
          mappedLedSet.add(Number(item.led));
          ctrl.shared.mappedByLed[item.led] = item;
        }
      }
      if (els.kbdGrid) {
        const cells = els.kbdGrid.querySelectorAll(".led-cell");
        for (const cell of cells) {
          const idx = Number(cell.dataset.led);
          cell.classList.toggle("is-layer-mapped", mappedLedSet.has(idx));
        }
      }
      if (els.mappedKeysTags) {
        els.mappedKeysTags.innerHTML = "";
        const items = Array.isArray(mappedList) ? mappedList : [];
        for (const item of items) {
          const tag = document.createElement("button");
          tag.type = "button";
          tag.className = "keymap-tag";
          tag.textContent = `${item.label} -> ${item.keycode_name}`;
          tag.title = `LED #${item.led} | Keycode ${item.keycode_hex}`;
          tag.addEventListener("click", () => {
            selected.clear();
            selected.add(Number(item.led));
            anchorLed = Number(item.led);
            syncSelectionCount();
            ctrl.updateInspector(Number(item.led));
          });
          els.mappedKeysTags.appendChild(tag);
        }
      }
    }

    function findActiveLayerInfo() {
      if (!layersSnapshot || !Array.isArray(layersSnapshot.hardware_layers)) return null;
      return layersSnapshot.hardware_layers.find((x) => Number(x.layer) === Number(activeLayer)) || null;
    }

    function syncActiveLayerUi() {
      const info = findActiveLayerInfo();
      const layerTitle = info ? info.name : `CAPA ${activeLayer}`;
      if (els.editorCardTitle) {
        els.editorCardTitle.textContent = `EDITOR VISUAL 119 LEDs (${layerTitle} · SOLO RAM)`;
      }
      if (els.btnToggleLayerEnable) {
        const isEn = Boolean(info && info.overlay_enable);
        els.btnToggleLayerEnable.textContent = isEn
          ? `DESHABILITAR CAPA L${activeLayer}`
          : `HABILITAR CAPA L${activeLayer}`;
      }
      if (info) {
        applyLayerMappedHighlights(info.mapped_keys || []);
        if (els.mappedKeysSummary) {
          const cnt = info.mapped_keys_count;
          const cntText = cnt === null || cnt === undefined
            ? "keymap no escaneado"
            : `${cnt} tecla(s) mapeadas en QMK`;
          els.mappedKeysSummary.textContent = `${info.name} | Overlay RAM=${info.overlay_enable ? "ACTIVA" : "OFF"} (${info.lit_count}/119 LEDs) | ${cntText}`;
        }
        const rl = info.rgb_layer;
        if (rl) {
          if (els.rgbLayerIdx) els.rgbLayerIdx.textContent = String(activeLayer);
          if (els.rgbLayerEnable) els.rgbLayerEnable.checked = Boolean(rl.enable);
          if (els.rgbLayerMode && document.activeElement !== els.rgbLayerMode) {
            els.rgbLayerMode.value = String(rl.mode === 255 ? 1 : rl.mode);
          }
          if (els.rgbLayerHue && document.activeElement !== els.rgbLayerHue) els.rgbLayerHue.value = String(rl.hue);
          if (els.rgbLayerSat && document.activeElement !== els.rgbLayerSat) els.rgbLayerSat.value = String(rl.sat);
          if (els.rgbLayerVal && document.activeElement !== els.rgbLayerVal) els.rgbLayerVal.value = String(rl.val);
        }
      }
    }

    function renderCompositorTable(compLayers) {
      if (!els.compositorLayersBody) return;
      els.compositorLayersBody.innerHTML = "";
      if (!Array.isArray(compLayers) || compLayers.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 4;
        td.className = "muted";
        td.textContent = "Sin capas en compositor.";
        tr.appendChild(td);
        els.compositorLayersBody.appendChild(tr);
        return;
      }
      for (const item of compLayers) {
        const tr = document.createElement("tr");
        const tdName = document.createElement("td");
        tdName.className = "mono";
        tdName.textContent = item.name;
        const tdPrio = document.createElement("td");
        tdPrio.className = "mono";
        tdPrio.textContent = String(item.priority);
        const tdLeds = document.createElement("td");
        tdLeds.className = "mono";
        tdLeds.textContent = `${item.non_transparent_leds}/119`;
        const tdAct = document.createElement("td");
        if (item.name === "base") {
          const b = document.createElement("span");
          b.className = "badge-status is-solid";
          b.textContent = "[BASE L0]";
          tdAct.appendChild(b);
        } else {
          const btnTog = document.createElement("button");
          btnTog.type = "button";
          btnTog.className = "btn btn-sm " + (item.enabled ? "btn-primary" : "");
          btnTog.textContent = item.enabled ? "[ON]" : "[OFF]";
          btnTog.addEventListener("click", async () => {
            await runLayerAction({ action: "toggle_compositor_layer", name: item.name, enabled: !item.enabled });
          });
          tdAct.appendChild(btnTog);
          if (item.custom) {
            const btnDel = document.createElement("button");
            btnDel.type = "button";
            btnDel.className = "btn btn-sm";
            btnDel.textContent = "ELIMINAR";
            btnDel.addEventListener("click", async () => {
              await runLayerAction({ action: "delete_compositor_layer", name: item.name });
            });
            tdAct.appendChild(btnDel);
          }
        }
        tr.append(tdName, tdPrio, tdLeds, tdAct);
        els.compositorLayersBody.appendChild(tr);
      }
    }

    function renderLayersSnapshot(data) {
      if (!data) return;
      layersSnapshot = data;
      if (data.active_layer !== undefined) {
        activeLayer = Number(data.active_layer);
        ctrl.shared.activeLayer = activeLayer;
      }
      if (els.layerStrip && Array.isArray(data.hardware_layers)) {
        els.layerStrip.innerHTML = "";
        for (const item of data.hardware_layers) {
          const pill = document.createElement("button");
          pill.type = "button";
          pill.className = "layer-pill" + (Number(item.layer) === activeLayer ? " is-selected" : "");
          pill.dataset.layer = String(item.layer);

          const head = document.createElement("div");
          head.className = "layer-pill-head";
          const title = document.createElement("span");
          title.className = "layer-pill-name";
          title.textContent = item.name;
          const badge = document.createElement("span");
          badge.className = "badge-status " + (item.overlay_enable ? "is-solid" : "is-muted");
          badge.textContent = item.overlay_enable ? "[ACTIVA]" : "[OFF]";
          head.append(title, badge);

          const meta = document.createElement("div");
          meta.className = "layer-pill-meta";
          const kmLabel = item.mapped_keys_count === null || item.mapped_keys_count === undefined
            ? "keymap ?"
            : `${item.mapped_keys_count} teclas`;
          const rlText = item.rgb_layer && item.rgb_layer.enable ? " · RGBL" : "";
          meta.textContent = `${item.lit_count}/119 LEDs · ${kmLabel}${rlText}`;

          pill.append(head, meta);
          pill.addEventListener("click", () => selectHardwareLayer(Number(item.layer)));
          els.layerStrip.appendChild(pill);
        }
      }
      renderCompositorTable(data.compositor_layers || []);
      syncActiveLayerUi();
      ctrl.updateInspector(ctrl.shared.selectedLed);
    }

    async function fetchLayers(scanKeymap) {
      if (els.actionNotice && scanKeymap) els.actionNotice.textContent = "[ESCANEANDO CAPAS L0..L7 + TECLAS QMK...]";
      try {
        const res = await apiFetch(
          `/api/layers?scan_keymap=${scanKeymap ? 1 : 0}`,
          null,
          "layers"
        );
        renderLayersSnapshot(res);
        if (els.actionNotice && scanKeymap) {
          els.actionNotice.textContent = `[CAPAS OK] ${res.layer_count || 8} capas leidas de RAM/Keymap`;
        }
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR CAPAS] ${err.message}`;
        }
      }
    }

    async function selectHardwareLayer(layer) {
      try {
        const res = await apiFetch(
          "/api/layers/action",
          { method: "POST", body: { action: "select", layer, scan_keymap: true } },
          "layerAction"
        );
        activeLayer = Number(layer);
        ctrl.shared.activeLayer = activeLayer;
        draftDirty = false;
        if (res.overlay && Array.isArray(res.overlay.pixels)) {
          draftPixels = res.overlay.pixels.map((p) => p.slice());
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
        }
        if (res.layers) renderLayersSnapshot(res.layers);
        if (els.actionNotice) els.actionNotice.textContent = `[CAPA L${activeLayer}] Lista para editar en RAM`;
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    async function runLayerAction(body) {
      try {
        const res = await apiFetch(
          "/api/layers/action",
          { method: "POST", body },
          "layerAction"
        );
        if (res.overlay && Array.isArray(res.overlay.pixels)) {
          if (res.overlay.layer !== undefined) {
            activeLayer = Number(res.overlay.layer);
            ctrl.shared.activeLayer = activeLayer;
          }
          draftDirty = false;
          draftPixels = res.overlay.pixels.map((p) => p.slice());
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
        }
        if (res.layers) renderLayersSnapshot(res.layers);
        if (els.actionNotice) els.actionNotice.textContent = `[CAPA OK] ${res.action}`;
        return res;
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR CAPA] ${err.message}`;
        }
        return null;
      }
    }

    async function pushDraftToRam() {
      if (!ctrl.shared.status || !ctrl.shared.status.connected) return;
      if (els.actionNotice) els.actionNotice.textContent = `[SINCRONIZANDO L${activeLayer} RAM...]`;
      try {
        const res = await apiFetch(
          "/api/overlay/apply",
          {
            method: "POST",
            body: {
              layer: activeLayer,
              pixels: draftPixels,
              brightness_mode: els.brightnessSelect ? els.brightnessSelect.value : "BOOST",
              auto_enable: true,
            },
          },
          "apply"
        );
        draftDirty = false;
        if (Array.isArray(res.pixels)) {
          draftPixels = res.pixels.map((p) => p.slice());
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
          ctrl.updateInspector(ctrl.shared.selectedLed);
        }
        fetchLayers(false);
        if (els.actionNotice) {
          els.actionNotice.textContent = `[RAM OK L${activeLayer}] ${res.tx_packets} tramas · ${res.estimated_power_pct}%`;
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    function scheduleAutoLive() {
      if (!els.autoLiveCheck || !els.autoLiveCheck.checked) return;
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(pushDraftToRam, 90);
    }

    function populatePresets(presets) {
      if (!els.presetSelect || !presets) return;
      els.presetSelect.innerHTML = "";
      for (const p of presets.builtin || []) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = `[BASE] ${p.title}`;
        els.presetSelect.appendChild(opt);
      }
      for (const p of presets.saved || []) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = `[GUARDADO] ${p.title}`;
        els.presetSelect.appendChild(opt);
      }
    }

    const ctrl = createSharedController(els, {
      onStatus: (status, canControl) => {
        if (els.btnEepromPrep) els.btnEepromPrep.disabled = !canControl;
        if (els.btnMatrixApply) els.btnMatrixApply.disabled = !status.connected;
        if (els.btnToggleLayerEnable) els.btnToggleLayerEnable.disabled = !canControl;
        if (els.btnClearLayer) els.btnClearLayer.disabled = !canControl;
        if (els.btnAddLayer) els.btnAddLayer.disabled = !canControl;
        if (els.btnRgbLayerApply) els.btnRgbLayerApply.disabled = !status.connected;
        if (status.lighting) {
          if (els.brightnessSelect && document.activeElement !== els.brightnessSelect) {
            els.brightnessSelect.value = status.lighting.brightness_mode || "ESTANDAR";
          }
          const mat = status.lighting.rgb_matrix;
          if (mat && els.matrixMode && document.activeElement !== els.matrixMode) {
            if (els.matrixEnable) els.matrixEnable.checked = Boolean(mat.enable);
            els.matrixMode.value = String(mat.mode);
            if (els.matrixHue) els.matrixHue.value = String(mat.hue);
            if (els.matrixSat) els.matrixSat.value = String(mat.sat);
            if (els.matrixVal) els.matrixVal.value = String(mat.val);
            if (els.matrixSpeed) els.matrixSpeed.value = String(mat.speed);
          }
        }
      },
      onLoaded: async (shared) => {
        activeLayer = Number(shared.activeLayer || 0);
        draftDirty = false;
        draftPixels = shared.pixels.map((p) => p.slice());
        syncSelectionCount();
        const [comp] = await Promise.all([
          apiFetch("/api/compositor", null, "compositor"),
          fetchLayers(true),
          fetchAnimations(),
        ]);
        if (comp && comp.presets) populatePresets(comp.presets);
      },
      onOverlayUpdated: (data) => {
        if (Array.isArray(data.pixels) && !draftDirty) draftPixels = data.pixels.map((p) => p.slice());
      },
      onPixelsReplaced: (pixels) => {
        draftDirty = false;
        draftPixels = pixels.map((p) => p.slice());
        fetchLayers(false);
      },
      onLayersUpdated: (data) => {
        renderLayersSnapshot(data);
        syncAnimScopeIds();
      },
      onAnimationsUpdated: (data) => {
        renderAnimationsSnapshot(data);
      },
      onStaticOverlaySynced: (pixels) => {
        if (!draftDirty && Array.isArray(pixels)) {
          draftPixels = pixels.map((p) => p.slice());
        }
      },
      onAnimationFrame: (data) => {
        if (!data) return;
        updateAnimHeaderStats(
          data.engine,
          data.audio,
          animSnapshot ? animSnapshot.touch_reactive_enabled : Boolean(els.animTouchReactiveCheck && els.animTouchReactiveCheck.checked)
        );
      },
      onLedClick: (ledIdx, _item, ev) => {
        const mode = els.toolMode ? els.toolMode.value : "brush";
        if (ev && ev.shiftKey) {
          const lo = Math.min(anchorLed, ledIdx);
          const hi = Math.max(anchorLed, ledIdx);
          for (let i = lo; i <= hi; i += 1) selected.add(i);
        } else if (ev && (ev.ctrlKey || ev.metaKey)) {
          if (selected.has(ledIdx)) selected.delete(ledIdx);
          else selected.add(ledIdx);
          anchorLed = ledIdx;
        } else {
          selected.clear();
          selected.add(ledIdx);
          anchorLed = ledIdx;
        }

        if (mode === "brush" || mode === "erase") {
          const px = currentBrushRgba(mode === "erase");
          for (const id of selected) draftPixels[id] = px.slice();
          draftDirty = true;
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
          scheduleAutoLive();
        } else if (mode === "eyedrop") {
          setBrushFromRgba(draftPixels[ledIdx]);
        }
        syncSelectionCount();
        ctrl.updateInspector(ledIdx);
      },
    });

    // Quick swatches normativos
    const quickSwatches = ["#ffffff", "#ff3b30", "#ff9500", "#ffd60a", "#00dcff", "#0066ff", "#00e676", "#000000"];
    if (els.paletteRow) {
      for (const hex of quickSwatches) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "swatch";
        btn.title = hex.toUpperCase();
        btn.style.backgroundColor = hex;
        btn.addEventListener("click", () => {
          const px = hexToRgba(hex, Number(els.alphaRange ? els.alphaRange.value : 255));
          setBrushFromRgba(px);
        });
        els.paletteRow.appendChild(btn);
      }
    }

    if (els.colorPicker) {
      els.colorPicker.addEventListener("input", () => {
        const [r, g, b] = hexToRgba(els.colorPicker.value, 255);
        if (els.rInput) els.rInput.value = String(r);
        if (els.gInput) els.gInput.value = String(g);
        if (els.bInput) els.bInput.value = String(b);
      });
    }
    const syncRgbToHex = () => {
      if (!els.colorPicker) return;
      els.colorPicker.value = rgbToHex(
        els.rInput ? els.rInput.value : 0,
        els.gInput ? els.gInput.value : 0,
        els.bInput ? els.bInput.value : 0
      );
    };
    if (els.rInput) els.rInput.addEventListener("input", syncRgbToHex);
    if (els.gInput) els.gInput.addEventListener("input", syncRgbToHex);
    if (els.bInput) els.bInput.addEventListener("input", syncRgbToHex);
    if (els.alphaRange) {
      els.alphaRange.addEventListener("input", () => {
        if (els.alphaVal) els.alphaVal.textContent = els.alphaRange.value;
      });
    }

    document.querySelectorAll("[data-select-zone]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const zone = btn.dataset.selectZone;
        if (zone === "none") {
          selected.clear();
          syncSelectionCount();
          return;
        }
        const regions = (ctrl.shared.layout && ctrl.shared.layout.regions) || {};
        const indices = regions[zone] || [];
        selected.clear();
        for (const i of indices) selected.add(i);
        if (indices.length > 0) ctrl.updateInspector(indices[0]);
        syncSelectionCount();
      });
    });

    if (els.btnPaintSelected) {
      els.btnPaintSelected.addEventListener("click", () => {
        const px = currentBrushRgba(false);
        for (const id of selected) draftPixels[id] = px.slice();
        draftDirty = true;
        ctrl.shared.pixels = draftPixels;
        updateKeyboardPixels(els.kbdGrid, draftPixels);
        ctrl.updateInspector(ctrl.shared.selectedLed);
        scheduleAutoLive();
      });
    }
    if (els.btnClearSelected) {
      els.btnClearSelected.addEventListener("click", () => {
        for (const id of selected) draftPixels[id] = [0, 0, 0, 0];
        draftDirty = true;
        ctrl.shared.pixels = draftPixels;
        updateKeyboardPixels(els.kbdGrid, draftPixels);
        ctrl.updateInspector(ctrl.shared.selectedLed);
        scheduleAutoLive();
      });
    }
    if (els.btnApply) els.btnApply.addEventListener("click", pushDraftToRam);

    if (els.btnLoadPreset) {
      els.btnLoadPreset.addEventListener("click", async () => {
        if (!els.presetSelect || !els.presetSelect.value) return;
        try {
          const res = await apiFetch(
            "/api/presets/load",
            { method: "POST", body: { id: els.presetSelect.value, layer: activeLayer } },
            "presetLoad"
          );
          draftDirty = false;
          if (Array.isArray(res.pixels)) {
            draftPixels = res.pixels.map((p) => p.slice());
            ctrl.shared.pixels = draftPixels;
            updateKeyboardPixels(els.kbdGrid, draftPixels);
            ctrl.updateInspector(ctrl.shared.selectedLed);
          }
          fetchLayers(false);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[PRESET L${activeLayer}] ${res.preset_title || els.presetSelect.value} (${res.tx_packets} tramas)`;
          }
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
      });
    }

    if (els.btnScanLayers) {
      els.btnScanLayers.addEventListener("click", () => fetchLayers(true));
    }
    if (els.btnToggleLayerEnable) {
      els.btnToggleLayerEnable.addEventListener("click", () => {
        const info = findActiveLayerInfo();
        const nextEn = info ? !info.overlay_enable : true;
        runLayerAction({ action: "toggle_overlay_layer", layer: activeLayer, enable: nextEn });
      });
    }
    if (els.btnClearLayer) {
      els.btnClearLayer.addEventListener("click", () => {
        runLayerAction({ action: "clear_overlay_layer", layer: activeLayer, disable: false });
      });
    }
    if (els.addLayerMode && els.addCompLayerWrap) {
      const syncAddModeUi = () => {
        const isComp = els.addLayerMode.value === "compositor";
        els.addCompLayerWrap.classList.toggle("is-hidden", !isComp);
        if (els.addLayerTarget) els.addLayerTarget.disabled = isComp;
      };
      els.addLayerMode.addEventListener("change", syncAddModeUi);
      syncAddModeUi();
    }
    if (els.btnAddLayer) {
      els.btnAddLayer.addEventListener("click", () => {
        const mode = els.addLayerMode ? els.addLayerMode.value : "mapped_keys";
        const color = els.addLayerColor ? els.addLayerColor.value : "#00dcff";
        if (mode === "compositor") {
          const name = els.addCompLayerName ? els.addCompLayerName.value.trim() : "";
          const pxArr = new Array(119).fill(null).map(() => [0, 0, 0, 0]);
          const [r, g, b] = hexToRgba(color, 255);
          if (selected.size > 0 && selected.size < 119) {
            for (const id of selected) pxArr[id] = [r, g, b, 255];
            runLayerAction({ action: "add_compositor_layer", name: name || "capa_extra", priority: 150, pixels: pxArr });
          } else {
            runLayerAction({ action: "add_compositor_layer", name: name || "capa_extra", priority: 150, zone: "wasd", color });
          }
          return;
        }
        const targetRaw = els.addLayerTarget ? els.addLayerTarget.value : "auto";
        const body = {
          action: "add_overlay_layer",
          strategy: mode,
          color,
          brightness_mode: els.brightnessSelect ? els.brightnessSelect.value : "BOOST",
          enable: true,
          auto_select: true,
        };
        if (targetRaw !== "auto") body.layer = Number(targetRaw);
        runLayerAction(body);
      });
    }
    if (els.btnSelectMappedKeys) {
      els.btnSelectMappedKeys.addEventListener("click", () => {
        selected.clear();
        for (const id of mappedLedSet) selected.add(id);
        syncSelectionCount();
        if (els.actionNotice) {
          els.actionNotice.textContent = mappedLedSet.size > 0
            ? `[SELECCION CAPA L${activeLayer}] ${mappedLedSet.size} tecla(s) mapeadas`
            : `[AVISO] Capa L${activeLayer} sin teclas QMK propias mapeadas`;
        }
      });
    }
    if (els.btnRgbLayerApply) {
      els.btnRgbLayerApply.addEventListener("click", () => {
        runLayerAction({
          action: "set_rgb_layer",
          layer: activeLayer,
          enable: els.rgbLayerEnable ? els.rgbLayerEnable.checked : false,
          mode: Number(els.rgbLayerMode ? els.rgbLayerMode.value : 1),
          hue: Number(els.rgbLayerHue ? els.rgbLayerHue.value : 0),
          sat: Number(els.rgbLayerSat ? els.rgbLayerSat.value : 255),
          val: Number(els.rgbLayerVal ? els.rgbLayerVal.value : 159),
        });
      });
    }

    if (els.btnSavePreset) {
      els.btnSavePreset.addEventListener("click", async () => {
        const name = els.presetNameInput ? els.presetNameInput.value.trim() : "";
        if (!name) {
          if (els.actionNotice) els.actionNotice.textContent = "[AVISO] Ingresa un nombre para guardar.";
          return;
        }
        try {
          const res = await apiFetch(
            "/api/presets/save",
            {
              method: "POST",
              body: {
                name,
                pixels: draftPixels,
                brightness_mode: els.brightnessSelect ? els.brightnessSelect.value : "BOOST",
              },
            },
            "presetSave"
          );
          if (res.presets) populatePresets(res.presets);
          if (els.presetSelect && res.id) els.presetSelect.value = res.id;
          if (els.actionNotice) els.actionNotice.textContent = `[GUARDADO JSON] ${res.file}`;
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
      });
    }

    if (els.btnExportJson) {
      els.btnExportJson.addEventListener("click", () => {
        const data = {
          schema: "ctrl_studio_lighting_v1",
          brightness_mode: els.brightnessSelect ? els.brightnessSelect.value : "BOOST",
          pixels: draftPixels,
        };
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "ctrl_studio_lighting.json";
        a.click();
        URL.revokeObjectURL(url);
      });
    }

    if (els.btnImportJson && els.importJsonInput) {
      els.btnImportJson.addEventListener("click", () => els.importJsonInput.click());
      els.importJsonInput.addEventListener("change", async () => {
        const file = els.importJsonInput.files && els.importJsonInput.files[0];
        if (!file) return;
        try {
          const parsed = JSON.parse(await file.text());
          if (!Array.isArray(parsed.pixels) || parsed.pixels.length !== 119) {
            throw new Error("El JSON debe incluir 119 pixeles RGBA.");
          }
          draftDirty = true;
          draftPixels = parsed.pixels.map((p) => p.slice(0, 4));
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
          if (parsed.brightness_mode && els.brightnessSelect) {
            els.brightnessSelect.value = parsed.brightness_mode;
          }
          if (els.actionNotice) els.actionNotice.textContent = `[IMPORTADO] ${file.name} (pulsa APLICAR EN RAM)`;
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR IMPORT] ${err.message}`;
        } finally {
          els.importJsonInput.value = "";
        }
      });
    }

    if (els.btnMatrixApply) {
      els.btnMatrixApply.addEventListener("click", async () => {
        try {
          await apiFetch(
            "/api/matrix",
            {
              method: "POST",
              body: {
                enable: els.matrixEnable ? els.matrixEnable.checked : true,
                mode: Number(els.matrixMode ? els.matrixMode.value : 1),
                hue: Number(els.matrixHue ? els.matrixHue.value : 0),
                sat: Number(els.matrixSat ? els.matrixSat.value : 255),
                val: Number(els.matrixVal ? els.matrixVal.value : 159),
                speed: Number(els.matrixSpeed ? els.matrixSpeed.value : 127),
              },
            },
            "matrix"
          );
          if (els.actionNotice) els.actionNotice.textContent = "[MATRIX RAM OK]";
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR MATRIX] ${err.message}`;
          }
        }
      });
    }

    if (els.btnEepromPrep && els.eepromConfirmBox) {
      els.btnEepromPrep.addEventListener("click", () => {
        els.eepromConfirmBox.classList.add("is-visible");
      });
    }
    if (els.btnEepromCancel && els.eepromConfirmBox) {
      els.btnEepromCancel.addEventListener("click", () => {
        els.eepromConfirmBox.classList.remove("is-visible");
      });
    }
    if (els.btnEepromConfirm && els.eepromConfirmBox) {
      els.btnEepromConfirm.addEventListener("click", async () => {
        try {
          await apiFetch("/api/overlay/commit", { method: "POST", body: { confirm: true } }, "commit");
          els.eepromConfirmBox.classList.remove("is-visible");
          if (els.actionNotice) els.actionNotice.textContent = "[EEPROM OK] Guardado 3817 B en flash.";
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR EEPROM] ${err.message}`;
          }
        }
      });
    }

    if (els.animTouchReactiveCheck) {
      els.animTouchReactiveCheck.addEventListener("change", () => {
        runAnimationAction(
          { action: "set_touch_reactive", enabled: els.animTouchReactiveCheck.checked },
          "animTouchToggle"
        );
      });
    }
    if (els.btnSimTouch) {
      els.btnSimTouch.addEventListener("click", () => {
        const idx = ctrl.shared.selectedLed !== undefined ? Number(ctrl.shared.selectedLed) : 0;
        runAnimationAction({ action: "simulate_touch", led_index: idx, pressed: true }, "animSimTouch");
      });
    }
    if (els.btnTestVol25) {
      els.btnTestVol25.addEventListener("click", () => {
        runAnimationAction({ action: "simulate_volume", level: 0.25, muted: false }, "animVolSim");
      });
    }
    if (els.btnTestVol85) {
      els.btnTestVol85.addEventListener("click", () => {
        runAnimationAction({ action: "simulate_volume", level: 0.85, muted: false }, "animVolSim");
      });
    }
    if (els.btnTestVolMute) {
      els.btnTestVolMute.addEventListener("click", () => {
        runAnimationAction({ action: "simulate_volume", level: 0.0, muted: true }, "animVolSim");
      });
    }
    if (els.btnTestVolLive) {
      els.btnTestVolLive.addEventListener("click", () => {
        runAnimationAction({ action: "simulate_volume", level: null, muted: null }, "animVolSim");
      });
    }
    if (els.btnAnimExitSim) {
      els.btnAnimExitSim.addEventListener("click", async () => {
        const res = await runAnimationAction(
          { action: "simulate_volume", level: null, muted: null },
          "animExitSim"
        );
        if (res && els.animActionNotice) {
          els.animActionNotice.textContent =
            "[AUDIO REAL OK] Volvio al volumen real de Windows (Fn+PgUp / Fn+PgDn).";
        }
      });
    }
    if (els.btnQuickVolApply) {
      els.btnQuickVolApply.addEventListener("click", async () => {
        const submode = els.quickVolStyleSelect ? els.quickVolStyleSelect.value : "bar_and_color_shift";
        const displayMode = els.quickVolDisplaySelect ? els.quickVolDisplaySelect.value : "osd";
        const targetChoice = els.quickVolTargetSelect ? els.quickVolTargetSelect.value : "f_row";
        const alsoFn = els.quickVolAlsoFnCheck ? Boolean(els.quickVolAlsoFnCheck.checked) : true;
        const lowCol = hexToRgba(els.quickVolColorLowInput ? els.quickVolColorLowInput.value : "#00dc8c", 255);
        const midCol = hexToRgba(els.quickVolColorMidInput ? els.quickVolColorMidInput.value : "#ffc800", 255);
        const highCol = hexToRgba(els.quickVolColorHighInput ? els.quickVolColorHighInput.value : "#ff2d2d", 255);
        const selLeds = Array.from(selected).filter((n) => Number.isInteger(n) && n >= 0 && n < 119);
        const useSelection = targetChoice === "selection" && selLeds.length > 0;
        const leds = useSelection ? selLeds : ANIM_LED_REGIONS.f_row.slice();
        const tracks = animSnapshot && Array.isArray(animSnapshot.tracks) ? animSnapshot.tracks : [];
        const existing = tracks.find((t) => t && t.id === "volume_f1_f12_osd");
        const prevParams = existing && existing.params && typeof existing.params === "object" ? existing.params : {};
        const track = {
          id: "volume_f1_f12_osd",
          name: useSelection ? "Volumen Teclas Seleccionadas" : "Volumen F1..F12 OSD",
          scope: "compositor_layer",
          scope_id: "base",
          target_mode: "custom_order",
          leds,
          region: useSelection ? "keys" : "f_row",
          effect: "volume_meter",
          params: {
            ...prevParams,
            submode,
            display_mode: displayMode,
            colors: [lowCol, midCol, highCol],
            mute_color: Array.isArray(prevParams.mute_color) ? prevParams.mute_color : [255, 40, 40, 255],
            fade_in_ms: prevParams.fade_in_ms !== undefined ? Number(prevParams.fade_in_ms) : 80,
            hold_ms: prevParams.hold_ms !== undefined ? Number(prevParams.hold_ms) : 1800,
            fade_out_ms: prevParams.fade_out_ms !== undefined ? Number(prevParams.fade_out_ms) : 450,
          },
          blend_mode: "alpha",
          priority: 50,
          enabled: true,
          also_fn_layer: alsoFn,
        };
        const res = await runAnimationAction(
          existing
            ? { action: "update_track", id: "volume_f1_f12_osd", track }
            : { action: "add_track", track },
          "animQuickVolApply"
        );
        if (res && els.animActionNotice) {
          els.animActionNotice.textContent = `[VOLUMEN OK] Barra activa${alsoFn ? " (L0 + Fn L1)" : " (L0)"} · Usa Fn+PgUp / Fn+PgDn (0 EEPROM).`;
        }
      });
    }
    if (els.btnQuickVolDisable) {
      els.btnQuickVolDisable.addEventListener("click", async () => {
        const tracks = animSnapshot && Array.isArray(animSnapshot.tracks) ? animSnapshot.tracks : [];
        const volTracks = tracks.filter((t) => t && t.effect === "volume_meter" && t.enabled);
        if (!volTracks.length) {
          if (els.animActionNotice) {
            els.animActionNotice.textContent = "[VOLUMEN] No hay barra de volumen activa.";
          }
          return;
        }
        for (const t of volTracks) {
          await runAnimationAction({ action: "toggle_track", id: t.id, enabled: false }, "animQuickVolDisable");
        }
        if (els.animActionNotice) {
          els.animActionNotice.textContent = "[VOLUMEN APAGADO] Barra de volumen desactivada (0 EEPROM).";
        }
      });
    }
    if (els.btnStopAllAnimations) {
      els.btnStopAllAnimations.addEventListener("click", () => {
        runAnimationAction({ action: "stop_all" }, "animStopAll");
      });
    }

    document.querySelectorAll("[data-anim-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const presetId = btn.dataset.animPreset;
        if (presetId) runAnimationAction({ action: "load_preset", preset_id: presetId, replace: false }, "animPreset");
      });
    });

    document.querySelectorAll("[data-anim-chip]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const kind = btn.dataset.animChip;
        if (kind === "single_key") {
          const idx = ctrl.shared.selectedLed !== undefined ? Number(ctrl.shared.selectedLed) : anchorLed;
          if (els.animTargetModeSelect) els.animTargetModeSelect.value = "single_key";
          if (els.animLedOrderText) els.animLedOrderText.value = String(idx);
        } else if (kind === "selection") {
          // Conserva el orden exacto en que el usuario hizo clic sobre el lienzo.
          const ordered = Array.from(selected);
          if (els.animTargetModeSelect) {
            els.animTargetModeSelect.value = els.animTargetModeSelect.value === "custom_order" ? "custom_order" : "multi_key";
          }
          if (els.animLedOrderText) els.animLedOrderText.value = ordered.join(", ");
        } else if (kind === "all_keys") {
          if (els.animTargetModeSelect) els.animTargetModeSelect.value = "all_keys";
          if (els.animRegionSelect) els.animRegionSelect.value = "keys";
        } else if (kind === "chassis_all") {
          if (els.animTargetModeSelect) els.animTargetModeSelect.value = "chassis_all";
          if (els.animRegionSelect) els.animRegionSelect.value = "underglow";
        } else if (kind === "f_row_order") {
          if (els.animTargetModeSelect) els.animTargetModeSelect.value = "custom_order";
          if (els.animRegionSelect) els.animRegionSelect.value = "f_row";
          if (els.animLedOrderText) els.animLedOrderText.value = ANIM_LED_REGIONS.f_row.join(", ");
        } else if (kind && ANIM_LED_REGIONS[kind]) {
          if (els.animTargetModeSelect) els.animTargetModeSelect.value = "region";
          if (els.animRegionSelect) els.animRegionSelect.value = kind;
        }
        syncAnimTargetVisibility();
        updateAnimOrderPreview();
      });
    });

    if (els.btnAnimClearOrder) {
      els.btnAnimClearOrder.addEventListener("click", () => {
        if (els.animLedOrderText) els.animLedOrderText.value = "";
        updateAnimOrderPreview();
      });
    }
    if (els.animLedOrderText) els.animLedOrderText.addEventListener("input", updateAnimOrderPreview);
    if (els.animRegionSelect) els.animRegionSelect.addEventListener("change", updateAnimOrderPreview);
    if (els.animScopeSelect) els.animScopeSelect.addEventListener("change", () => syncAnimScopeIds());
    if (els.animTargetModeSelect) els.animTargetModeSelect.addEventListener("change", syncAnimTargetVisibility);
    if (els.animEffectSelect) els.animEffectSelect.addEventListener("change", syncAnimEffectVisibility);

    if (els.animFadeColorBInput && els.animFadeUseColorBCheck) {
      els.animFadeColorBInput.addEventListener("input", () => {
        els.animFadeUseColorBCheck.checked = true;
      });
    }
    if (els.animOnOffColorOffInput && els.animOnOffUseColorOffCheck) {
      els.animOnOffColorOffInput.addEventListener("input", () => {
        els.animOnOffUseColorOffCheck.checked = true;
      });
    }
    if (els.animShiftColor3Input && els.animShiftUseColor3Check) {
      els.animShiftColor3Input.addEventListener("input", () => {
        els.animShiftUseColor3Check.checked = true;
      });
    }
    if (els.animTouchColorBInput && els.animTouchUseColorBCheck) {
      els.animTouchColorBInput.addEventListener("input", () => {
        els.animTouchUseColorBCheck.checked = true;
      });
    }

    if (els.btnSaveAnimationTrack) {
      els.btnSaveAnimationTrack.addEventListener("click", async () => {
        let track = null;
        try {
          track = readAnimTrackFromForm();
        } catch (err) {
          if (els.animActionNotice) {
            els.animActionNotice.textContent = `[AVISO ANIM] ${err.message}`;
          }
          return;
        }
        const prevIds = new Set(
          (animSnapshot && Array.isArray(animSnapshot.tracks) ? animSnapshot.tracks : []).map((t) => t.id)
        );
        const action = editingTrackId ? "update_track" : "add_track";
        const body = editingTrackId ? { action, id: editingTrackId, track } : { action, track };
        const res = await runAnimationAction(body, "animSaveTrack");
        if (res && !editingTrackId && els.animTrackIdInput && Array.isArray(res.tracks)) {
          const created = res.tracks.find(
            (t) => !t.ephemeral && (t.id === track.id || (!prevIds.has(t.id) && t.name === track.name))
          );
          if (created) {
            loadAnimTrackIntoForm(created);
            if (els.animActionNotice) {
              els.animActionNotice.textContent = `[RAM ANIM OK] Pista '${created.id}' creada y activada.`;
            }
          }
        }
      });
    }
    if (els.btnResetAnimationForm) {
      els.btnResetAnimationForm.addEventListener("click", resetAnimForm);
    }

    resetAnimForm();
    ctrl.loadBase();
  }

  function initBrightnessPage() {
    const els = Object.assign(readCommonElements(), {
      brightnessModeSelect: document.getElementById("brightnessModeSelect"),
      budgetRange: document.getElementById("budgetRange"),
      budgetVal: document.getElementById("budgetVal"),
      gainRange: document.getElementById("gainRange"),
      gainVal: document.getElementById("gainVal"),
      rawPowerVal: document.getElementById("rawPowerVal"),
      finalPowerVal: document.getElementById("finalPowerVal"),
      scaleFactorVal: document.getElementById("scaleFactorVal"),
      estimatedMaVal: document.getElementById("estimatedMaVal"),
      boostedCountVal: document.getElementById("boostedCountVal"),
      budgetMeterFill: document.getElementById("budgetMeterFill"),
      btnCompareAB: document.getElementById("btnCompareAB"),
      btnDiagWhite: document.getElementById("btnDiagWhite"),
    });

    function renderPowerReport(report) {
      if (!report) return;
      if (els.rawPowerVal) els.rawPowerVal.textContent = `${Number(report.raw_power_pct).toFixed(1)}%`;
      if (els.finalPowerVal) els.finalPowerVal.textContent = `${Number(report.final_power_pct).toFixed(1)}%`;
      if (els.scaleFactorVal) {
        const suffix = report.budget_clamped ? " [RECORTADO POR GUARDIA USB]" : " [SIN RECORTE]";
        els.scaleFactorVal.textContent = `${Number(report.scale_factor).toFixed(3)}x${suffix}`;
      }
      if (els.estimatedMaVal) els.estimatedMaVal.textContent = `~${Number(report.estimated_ma).toFixed(0)} mA`;
      if (els.boostedCountVal) {
        els.boostedCountVal.textContent = `${report.boosted_led_count} / ${report.active_led_count}`;
      }
      if (els.budgetMeterFill) {
        const pct = Math.max(0, Math.min(100, Number(report.final_power_pct) || 0));
        els.budgetMeterFill.style.setProperty("--meter-pct", `${pct}%`);
      }
    }

    const ctrl = createSharedController(els, {
      onStatus: (status, canControl) => {
        if (els.btnCompareAB) els.btnCompareAB.disabled = !canControl;
        if (els.btnDiagWhite) els.btnDiagWhite.disabled = !canControl;
        const light = status.lighting || {};
        if (light.power_report) renderPowerReport(light.power_report);
        if (els.brightnessModeSelect && document.activeElement !== els.brightnessModeSelect) {
          els.brightnessModeSelect.value = light.brightness_mode || "ESTANDAR";
        }
        if (els.budgetRange && document.activeElement !== els.budgetRange) {
          const b = light.max_power_budget_pct || 75;
          els.budgetRange.value = String(b);
          if (els.budgetVal) els.budgetVal.textContent = `${b}%`;
        }
        if (els.gainRange && document.activeElement !== els.gainRange) {
          const g = Math.round((light.master_gain ?? 1) * 100);
          els.gainRange.value = String(g);
          if (els.gainVal) els.gainVal.textContent = `${g}%`;
        }
      },
      onOverlayUpdated: (data) => {
        if (data && data.power_report) renderPowerReport(data.power_report);
      },
    });

    async function applyBrightnessControls() {
      const mode = els.brightnessModeSelect ? els.brightnessModeSelect.value : "ESTANDAR";
      const budget = Number(els.budgetRange ? els.budgetRange.value : 75);
      const gain = Number(els.gainRange ? els.gainRange.value : 100) / 100;
      if (els.actionNotice) els.actionNotice.textContent = "[ACTUALIZANDO BRILLO EN RAM...]";
      try {
        const res = await apiFetch(
          "/api/brightness",
          {
            method: "POST",
            body: {
              brightness_mode: mode,
              max_power_budget_pct: budget,
              master_gain: gain,
              apply_now: true,
            },
          },
          "brightness"
        );
        if (res.power_report) renderPowerReport(res.power_report);
        if (Array.isArray(res.pixels)) {
          ctrl.shared.pixels = res.pixels;
          updateKeyboardPixels(els.kbdGrid, res.pixels);
          ctrl.updateInspector(ctrl.shared.selectedLed);
        }
        if (els.actionNotice) {
          els.actionNotice.textContent = `[BRILLO OK] ${res.power_report.brightness_mode} · max ${res.power_report.max_channel_pwm} PWM · ${res.tx_packets} tramas`;
        }
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    if (els.budgetRange) {
      els.budgetRange.addEventListener("input", () => {
        if (els.budgetVal) els.budgetVal.textContent = `${els.budgetRange.value}%`;
      });
    }
    if (els.gainRange) {
      els.gainRange.addEventListener("input", () => {
        if (els.gainVal) els.gainVal.textContent = `${els.gainRange.value}%`;
      });
    }
    document.querySelectorAll("[data-usb-budget]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.usbBudget;
        if (els.budgetRange) els.budgetRange.value = val;
        if (els.budgetVal) els.budgetVal.textContent = `${val}%`;
        applyBrightnessControls();
      });
    });

    if (els.btnApply) els.btnApply.addEventListener("click", applyBrightnessControls);
    if (els.btnCompareAB) {
      els.btnCompareAB.addEventListener("click", async () => {
        try {
          if (els.brightnessModeSelect) els.brightnessModeSelect.value = "BOOST";
          const res = await apiFetch(
            "/api/presets/load",
            { method: "POST", body: { id: "compare_191_vs_255", layer: 0 } },
            "compare"
          );
          if (res.power_report) renderPowerReport(res.power_report);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[PRUEBA A/B] F1..F4=191 vs F5..F8=255 PWM (${res.tx_packets} tramas)`;
          }
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
      });
    }
    if (els.btnDiagWhite) {
      els.btnDiagWhite.addEventListener("click", async () => {
        const white = new Array(119).fill(null).map(() => [255, 255, 255, 255]);
        try {
          const res = await apiFetch(
            "/api/overlay/apply",
            {
              method: "POST",
              body: {
                layer: 0,
                pixels: white,
                brightness_mode: els.brightnessModeSelect ? els.brightnessModeSelect.value : "BOOST",
                budget_pct: Number(els.budgetRange ? els.budgetRange.value : 75),
                master_gain: Number(els.gainRange ? els.gainRange.value : 100) / 100,
              },
            },
            "white"
          );
          if (res.power_report) renderPowerReport(res.power_report);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[BLANCO 119] Factor ${res.scale_factor}x · est. ${res.estimated_power_pct}%`;
          }
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
      });
    }

    ctrl.loadBase();
  }

  function initProfilesPage() {
    const els = Object.assign(readCommonElements(), {
      autoProfileCheck: document.getElementById("autoProfileCheck"),
      openWindowsSelect: document.getElementById("openWindowsSelect"),
      btnCaptureOpenWindow: document.getElementById("btnCaptureOpenWindow"),
      btnCaptureActive: document.getElementById("btnCaptureActive"),
      btnRefreshWindows: document.getElementById("btnRefreshWindows"),
      currentProcVal: document.getElementById("currentProcVal"),
      currentTitleVal: document.getElementById("currentTitleVal"),
      matchedRuleVal: document.getElementById("matchedRuleVal"),
      ruleIdInput: document.getElementById("ruleIdInput"),
      ruleNameInput: document.getElementById("ruleNameInput"),
      ruleEnabledCheck: document.getElementById("ruleEnabledCheck"),
      rulePriorityInput: document.getElementById("rulePriorityInput"),
      ruleProcessInput: document.getElementById("ruleProcessInput"),
      ruleTitleInput: document.getElementById("ruleTitleInput"),
      ruleModeSelect: document.getElementById("ruleModeSelect"),
      ruleBrightnessSelect: document.getElementById("ruleBrightnessSelect"),
      rulePresetBox: document.getElementById("rulePresetBox"),
      rulePresetSelect: document.getElementById("rulePresetSelect"),
      ruleZoneBox: document.getElementById("ruleZoneBox"),
      ruleAnimEffectSelect: document.getElementById("ruleAnimEffectSelect"),
      ruleAnimUseColorBCheck: document.getElementById("ruleAnimUseColorBCheck"),
      ruleAnimColorBInput: document.getElementById("ruleAnimColorBInput"),
      ruleAnimSpeedInput: document.getElementById("ruleAnimSpeedInput"),
      ruleAnimRepeatInput: document.getElementById("ruleAnimRepeatInput"),
      btnSaveRule: document.getElementById("btnSaveRule"),
      btnNewRule: document.getElementById("btnNewRule"),
      btnClearPreview: document.getElementById("btnClearPreview"),
      rulesBody: document.getElementById("rulesBody"),
    });

    const ruleAnimCtrl = createRuleAnimationController({
      effectSelect: els.ruleAnimEffectSelect,
      useColorBCheck: els.ruleAnimUseColorBCheck,
      colorBInput: els.ruleAnimColorBInput,
      speedInput: els.ruleAnimSpeedInput,
      repeatInput: els.ruleAnimRepeatInput,
      defaultColorB: "#ff3cb4",
      defaultSpeedMs: 1800,
    });

    let rulesCache = [];
    let currentWin = null;
    let activeRuleId = null;

    const zoneChecks = () => document.querySelectorAll("[data-zone-check]");
    const zoneColorInput = (zone) =>
      document.querySelector(`[data-zone-color="${zone}"]`);

    function syncModeVisibility() {
      const mode = els.ruleModeSelect ? els.ruleModeSelect.value : "zones";
      if (els.rulePresetBox) els.rulePresetBox.classList.toggle("is-hidden", mode !== "preset");
      if (els.ruleZoneBox) els.ruleZoneBox.classList.toggle("is-hidden", mode !== "zones");
    }

    function resetRuleForm() {
      if (els.ruleIdInput) els.ruleIdInput.value = "";
      if (els.ruleNameInput) els.ruleNameInput.value = "";
      if (els.ruleEnabledCheck) els.ruleEnabledCheck.checked = true;
      if (els.rulePriorityInput) els.rulePriorityInput.value = "150";
      if (els.ruleProcessInput) els.ruleProcessInput.value = "";
      if (els.ruleTitleInput) els.ruleTitleInput.value = "";
      if (els.ruleModeSelect) els.ruleModeSelect.value = "zones";
      if (els.ruleBrightnessSelect) els.ruleBrightnessSelect.value = "";
      zoneChecks().forEach((chk) => {
        chk.checked = chk.dataset.zoneCheck === "underglow";
      });
      ruleAnimCtrl.reset();
      syncModeVisibility();
    }

    function loadRuleIntoForm(rule) {
      if (!rule) return;
      if (els.ruleIdInput) els.ruleIdInput.value = rule.id || "";
      if (els.ruleNameInput) els.ruleNameInput.value = rule.name || "";
      if (els.ruleEnabledCheck) els.ruleEnabledCheck.checked = Boolean(rule.enabled);
      if (els.rulePriorityInput) els.rulePriorityInput.value = String(rule.priority ?? 100);
      if (els.ruleProcessInput) els.ruleProcessInput.value = rule.process_match || "";
      if (els.ruleTitleInput) els.ruleTitleInput.value = rule.title_contains || "";
      if (els.ruleModeSelect) els.ruleModeSelect.value = rule.lighting_mode || "zones";
      if (els.ruleBrightnessSelect) els.ruleBrightnessSelect.value = rule.brightness_mode || "";
      if (els.rulePresetSelect && rule.preset_id) {
        els.rulePresetSelect.value = rule.preset_id;
      }
      const zc = rule.zone_colors || {};
      zoneChecks().forEach((chk) => {
        const zone = chk.dataset.zoneCheck;
        const rgba = zc[zone];
        chk.checked = Array.isArray(rgba);
        const inp = zoneColorInput(zone);
        if (inp && Array.isArray(rgba)) {
          inp.value = rgbToHex(rgba[0], rgba[1], rgba[2]);
        }
      });
      ruleAnimCtrl.apply(rule.animation);
      syncModeVisibility();
    }

    function readRuleFromForm() {
      const name = els.ruleNameInput ? els.ruleNameInput.value.trim() : "";
      const processMatch = els.ruleProcessInput ? els.ruleProcessInput.value.trim() : "";
      const titleContains = els.ruleTitleInput ? els.ruleTitleInput.value.trim() : "";
      if (!name) throw new Error("Ingresa un nombre para la regla.");
      if (!processMatch && !titleContains) {
        throw new Error("Especifica al menos un proceso (.exe) o texto de titulo.");
      }
      const lightingMode = els.ruleModeSelect ? els.ruleModeSelect.value : "zones";
      const zoneColors = {};
      if (lightingMode === "zones") {
        zoneChecks().forEach((chk) => {
          if (!chk.checked) return;
          const zone = chk.dataset.zoneCheck;
          const inp = zoneColorInput(zone);
          zoneColors[zone] = hexToRgba(inp ? inp.value : "#00dcff", 255);
        });
      }
      return {
        id: (els.ruleIdInput && els.ruleIdInput.value.trim()) || name,
        name,
        enabled: els.ruleEnabledCheck ? els.ruleEnabledCheck.checked : true,
        priority: Number(els.rulePriorityInput ? els.rulePriorityInput.value : 150) || 100,
        process_match: processMatch,
        title_contains: titleContains,
        lighting_mode: lightingMode,
        preset_id: els.rulePresetSelect ? els.rulePresetSelect.value : "",
        zone_colors: zoneColors,
        brightness_mode: els.ruleBrightnessSelect && els.ruleBrightnessSelect.value ? els.ruleBrightnessSelect.value : null,
        animation: ruleAnimCtrl.read(),
      };
    }

    function renderWindowBanner(win, matchedId) {
      currentWin = win || null;
      activeRuleId = matchedId || null;
      if (els.currentProcVal) {
        els.currentProcVal.textContent = win && win.process_name ? win.process_name : "--";
      }
      if (els.currentTitleVal) {
        els.currentTitleVal.textContent = win && win.window_title ? win.window_title : "--";
      }
      if (els.matchedRuleVal) {
        const matched = rulesCache.find((r) => r.id === activeRuleId);
        els.matchedRuleVal.textContent = matched
          ? `[ACTIVA] ${matched.name}`
          : activeRuleId
            ? `[ACTIVA] ${activeRuleId}`
            : "[SIN REGLA ACTIVA]";
      }
    }

    function populatePresets(presets) {
      if (!els.rulePresetSelect || !presets) return;
      const prev = els.rulePresetSelect.value;
      els.rulePresetSelect.innerHTML = "";
      for (const p of [...(presets.builtin || []), ...(presets.saved || [])]) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = `${p.title} (${p.brightness_mode})`;
        els.rulePresetSelect.appendChild(opt);
      }
      if (prev) els.rulePresetSelect.value = prev;
    }

    function populateOpenWindows(windows) {
      if (!els.openWindowsSelect || !Array.isArray(windows)) return;
      els.openWindowsSelect.innerHTML = "";
      if (windows.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "Sin ventanas detectadas";
        els.openWindowsSelect.appendChild(opt);
        return;
      }
      for (const w of windows) {
        const opt = document.createElement("option");
        opt.value = w.process_name || "";
        const shortTitle = (w.window_title || "").slice(0, 56);
        opt.textContent = `${w.process_name} — ${shortTitle}`;
        els.openWindowsSelect.appendChild(opt);
      }
    }

    function renderRulesTable(rules) {
      rulesCache = Array.isArray(rules) ? rules : [];
      if (!els.rulesBody) return;
      els.rulesBody.innerHTML = "";
      if (rulesCache.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 4;
        td.className = "muted";
        td.textContent = "Sin reglas configuradas.";
        tr.appendChild(td);
        els.rulesBody.appendChild(tr);
        return;
      }

      for (const rule of rulesCache) {
        const tr = document.createElement("tr");

        const tdName = document.createElement("td");
        const strong = document.createElement("strong");
        strong.textContent = rule.name;
        const meta = document.createElement("div");
        meta.className = "mono muted";
        meta.textContent = `${rule.process_match || "*"}${rule.title_contains ? ` · "${rule.title_contains}"` : ""}`;
        tdName.append(strong, meta);

        const tdSpec = document.createElement("td");
        tdSpec.className = "mono";
        const zoneCount = Object.keys(rule.zone_colors || {}).length;
        const modeTxt = rule.lighting_mode === "preset" ? `PRESET:${rule.preset_id}` : `ZONAS(${zoneCount})`;
        const animTxt = formatRuleAnimationText(rule.animation);
        tdSpec.textContent = `P${rule.priority} · ${modeTxt}${rule.brightness_mode ? ` · ${rule.brightness_mode}` : ""}${animTxt}`;

        const tdState = document.createElement("td");
        const badge = document.createElement("span");
        const isCurrent = rule.id === activeRuleId;
        badge.className = "badge-status " + (isCurrent ? "is-solid" : "is-muted");
        badge.textContent = isCurrent ? "[APLICADA]" : rule.enabled ? "[LISTA]" : "[PAUSA]";
        tdState.appendChild(badge);

        const tdActions = document.createElement("td");
        const btnEdit = document.createElement("button");
        btnEdit.type = "button";
        btnEdit.className = "btn btn-sm";
        btnEdit.textContent = "EDITAR";
        btnEdit.addEventListener("click", () => loadRuleIntoForm(rule));

        const btnTest = document.createElement("button");
        btnTest.type = "button";
        btnTest.className = "btn btn-sm";
        btnTest.textContent = "RAM";
        btnTest.addEventListener("click", () => testRulePayload({ id: rule.id }));

        const btnToggle = document.createElement("button");
        btnToggle.type = "button";
        btnToggle.className = "btn btn-sm";
        btnToggle.textContent = rule.enabled ? "PAUSAR" : "ACTIVAR";
        btnToggle.addEventListener("click", async () => {
          const updated = Object.assign({}, rule, { enabled: !rule.enabled });
          await saveRulePayload(updated);
        });

        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.className = "btn btn-sm";
        btnDel.textContent = "BORRAR";
        btnDel.addEventListener("click", async () => {
          try {
            const res = await apiFetch("/api/profiles/delete", { method: "POST", body: { id: rule.id } }, "ruleDel");
            applyProfilesSnapshot(res);
            if (els.actionNotice) els.actionNotice.textContent = `[ELIMINADA] ${rule.id}`;
          } catch (err) {
            if (err.name !== "AbortError" && els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        });

        tdActions.append(btnEdit, " ", btnTest, " ", btnToggle, " ", btnDel);
        tr.append(tdName, tdSpec, tdState, tdActions);
        els.rulesBody.appendChild(tr);
      }
    }

    function applyProfilesSnapshot(data) {
      if (!data) return;
      if (els.autoProfileCheck && typeof data.auto_enabled === "boolean") {
        els.autoProfileCheck.checked = data.auto_enabled;
      }
      if (data.presets) populatePresets(data.presets);
      if (Array.isArray(data.open_windows)) populateOpenWindows(data.open_windows);
      if (Array.isArray(data.rules)) rulesCache = data.rules;
      renderWindowBanner(data.current_window || currentWin, data.active_rule_id);
      renderRulesTable(rulesCache);
      if (Array.isArray(data.pixels)) {
        ctrl.shared.pixels = data.pixels;
        updateKeyboardPixels(els.kbdGrid, data.pixels);
        ctrl.updateInspector(ctrl.shared.selectedLed);
      }
    }

    async function refreshProfiles(includeWindows) {
      try {
        const res = await apiFetch(`/api/profiles?windows=${includeWindows ? "1" : "0"}`, null, "profilesGet");
        applyProfilesSnapshot(res);
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    async function saveRulePayload(ruleObj) {
      try {
        const res = await apiFetch("/api/profiles/rule", { method: "POST", body: ruleObj }, "ruleSave");
        applyProfilesSnapshot(res);
        if (els.ruleIdInput && res.saved_rule) els.ruleIdInput.value = res.saved_rule.id;
        if (els.actionNotice) {
          els.actionNotice.textContent = `[REGLA GUARDADA] ${res.saved_rule ? res.saved_rule.name : ruleObj.name}`;
        }
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    async function testRulePayload(body) {
      try {
        const res = await apiFetch("/api/profiles/test", { method: "POST", body }, "ruleTest");
        applyProfilesSnapshot(res);
        if (els.actionNotice) {
          els.actionNotice.textContent = body.clear
            ? "[CAPA PERFIL LIMPIA EN RAM]"
            : `[PRUEBA RAM OK] ${res.tx_packets} tramas · 0 EEPROM`;
        }
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    const ctrl = createSharedController(els, {
      onStatus: (status, canControl) => {
        if (els.btnClearPreview) els.btnClearPreview.disabled = !canControl;
        if (status.profiles) {
          if (els.autoProfileCheck && document.activeElement !== els.autoProfileCheck) {
            els.autoProfileCheck.checked = Boolean(status.profiles.auto_enabled);
          }
          renderWindowBanner(status.profiles.current_window || currentWin, status.profiles.active_rule_id);
        }
      },
      onLoaded: async () => {
        await refreshProfiles(true);
        if (rulesCache.length > 0 && els.ruleNameInput && !els.ruleNameInput.value) {
          loadRuleIntoForm(rulesCache[0]);
        }
      },
      onWindowChanged: (data) => {
        renderWindowBanner(data.window, data.active_rule_id);
        renderRulesTable(rulesCache);
      },
      onProfilesUpdated: (data) => applyProfilesSnapshot(data),
    });

    if (els.ruleModeSelect) els.ruleModeSelect.addEventListener("change", syncModeVisibility);
    if (els.autoProfileCheck) {
      els.autoProfileCheck.addEventListener("change", async () => {
        try {
          const res = await apiFetch(
            "/api/profiles/config",
            { method: "POST", body: { auto_enabled: els.autoProfileCheck.checked } },
            "profCfg"
          );
          applyProfilesSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = els.autoProfileCheck.checked
              ? `[AUTO-PERFILES ACTIVO] (${res.tx_packets} tramas)`
              : "[AUTO-PERFILES EN PAUSA]";
          }
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
      });
    }
    if (els.btnCaptureActive) {
      els.btnCaptureActive.addEventListener("click", async () => {
        await refreshProfiles(false);
        if (currentWin && currentWin.process_name && els.ruleProcessInput) {
          els.ruleProcessInput.value = currentWin.process_name;
          if (els.ruleNameInput && !els.ruleNameInput.value.trim()) {
            els.ruleNameInput.value = currentWin.process_name.replace(/\.exe$/i, "").toUpperCase();
          }
        }
      });
    }
    if (els.btnCaptureOpenWindow) {
      els.btnCaptureOpenWindow.addEventListener("click", () => {
        const proc = els.openWindowsSelect ? els.openWindowsSelect.value : "";
        if (!proc || !els.ruleProcessInput) return;
        els.ruleProcessInput.value = proc;
        if (els.ruleNameInput && !els.ruleNameInput.value.trim()) {
          els.ruleNameInput.value = proc.replace(/\.exe$/i, "").toUpperCase();
        }
      });
    }
    if (els.btnRefreshWindows) els.btnRefreshWindows.addEventListener("click", () => refreshProfiles(true));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", () => refreshProfiles(true));
    if (els.btnNewRule) els.btnNewRule.addEventListener("click", resetRuleForm);
    if (els.btnSaveRule) {
      els.btnSaveRule.addEventListener("click", async () => {
        try {
          await saveRulePayload(readRuleFromForm());
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[AVISO] ${err.message}`;
        }
      });
    }
    if (els.btnApply) {
      els.btnApply.addEventListener("click", async () => {
        try {
          const rule = readRuleFromForm();
          await testRulePayload({ rule, require_device: true });
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[AVISO] ${err.message}`;
        }
      });
    }
    if (els.btnClearPreview) {
      els.btnClearPreview.addEventListener("click", () => testRulePayload({ clear: true, require_device: false }));
    }

    syncModeVisibility();
    ctrl.loadBase();
  }

  function initAlertsPage() {
    const els = Object.assign(readCommonElements(), {
      autoAlertsCheck: document.getElementById("autoAlertsCheck"),
      btnAckAlert: document.getElementById("btnAckAlert"),
      btnSimExitOk: document.getElementById("btnSimExitOk"),
      btnSimDialog: document.getElementById("btnSimDialog"),
      activeAlertTitle: document.getElementById("activeAlertTitle"),
      activeAlertMeta: document.getElementById("activeAlertMeta"),
      activeAlertMsg: document.getElementById("activeAlertMsg"),
      runningProcSelect: document.getElementById("runningProcSelect"),
      watchColorInput: document.getElementById("watchColorInput"),
      watchTtlInput: document.getElementById("watchTtlInput"),
      btnWatchProc: document.getElementById("btnWatchProc"),
      btnCopyProcName: document.getElementById("btnCopyProcName"),
      watchesTableBody: document.getElementById("watchesTableBody"),
      webhookTitleInput: document.getElementById("webhookTitleInput"),
      webhookEventInput: document.getElementById("webhookEventInput"),
      webhookSeveritySelect: document.getElementById("webhookSeveritySelect"),
      webhookColorInput: document.getElementById("webhookColorInput"),
      btnSendWebhook: document.getElementById("btnSendWebhook"),
      alertRuleIdInput: document.getElementById("alertRuleIdInput"),
      alertRuleNameInput: document.getElementById("alertRuleNameInput"),
      alertTriggerSelect: document.getElementById("alertTriggerSelect"),
      alertProcessInput: document.getElementById("alertProcessInput"),
      alertTitleInput: document.getElementById("alertTitleInput"),
      alertEventKeyInput: document.getElementById("alertEventKeyInput"),
      alertExitFilterSelect: document.getElementById("alertExitFilterSelect"),
      alertSeveritySelect: document.getElementById("alertSeveritySelect"),
      alertPriorityInput: document.getElementById("alertPriorityInput"),
      alertTtlInput: document.getElementById("alertTtlInput"),
      alertBrightnessSelect: document.getElementById("alertBrightnessSelect"),
      alertAutoClearCheck: document.getElementById("alertAutoClearCheck"),
      alertEnabledCheck: document.getElementById("alertEnabledCheck"),
      azCheckFrow: document.getElementById("azCheckFrow"),
      azColorFrow: document.getElementById("azColorFrow"),
      azCheckUnderglow: document.getElementById("azCheckUnderglow"),
      azColorUnderglow: document.getElementById("azColorUnderglow"),
      azCheckIndicators: document.getElementById("azCheckIndicators"),
      azColorIndicators: document.getElementById("azColorIndicators"),
      azCheckWasd: document.getElementById("azCheckWasd"),
      azColorWasd: document.getElementById("azColorWasd"),
      azCheckArrows: document.getElementById("azCheckArrows"),
      azColorArrows: document.getElementById("azColorArrows"),
      azCheckEsc: document.getElementById("azCheckEsc"),
      azColorEsc: document.getElementById("azColorEsc"),
      alertAnimEffectSelect: document.getElementById("alertAnimEffectSelect"),
      alertAnimUseColorBCheck: document.getElementById("alertAnimUseColorBCheck"),
      alertAnimColorBInput: document.getElementById("alertAnimColorBInput"),
      alertAnimSpeedInput: document.getElementById("alertAnimSpeedInput"),
      alertAnimRepeatInput: document.getElementById("alertAnimRepeatInput"),
      btnSaveAlertRule: document.getElementById("btnSaveAlertRule"),
      btnClearAlertForm: document.getElementById("btnClearAlertForm"),
      alertRulesCountBadge: document.getElementById("alertRulesCountBadge"),
      alertRulesTableBody: document.getElementById("alertRulesTableBody"),
      btnClearHistory: document.getElementById("btnClearHistory"),
      alertHistoryBody: document.getElementById("alertHistoryBody"),
    });

    const alertAnimCtrl = createRuleAnimationController({
      effectSelect: els.alertAnimEffectSelect,
      useColorBCheck: els.alertAnimUseColorBCheck,
      colorBInput: els.alertAnimColorBInput,
      speedInput: els.alertAnimSpeedInput,
      repeatInput: els.alertAnimRepeatInput,
      defaultColorB: "#ff9500",
      defaultSpeedMs: 900,
    });

    let rulesCache = [];

    const zoneWidgets = [
      { zone: "f_row", check: els.azCheckFrow, color: els.azColorFrow, def: "#00e676" },
      { zone: "underglow", check: els.azCheckUnderglow, color: els.azColorUnderglow, def: "#00e676" },
      { zone: "indicators", check: els.azCheckIndicators, color: els.azColorIndicators, def: "#ff3b30" },
      { zone: "wasd", check: els.azCheckWasd, color: els.azColorWasd, def: "#00dcff" },
      { zone: "arrows", check: els.azCheckArrows, color: els.azColorArrows, def: "#ffa500" },
    ];

    function resetAlertForm() {
      if (els.alertRuleIdInput) els.alertRuleIdInput.value = "";
      if (els.alertRuleNameInput) els.alertRuleNameInput.value = "";
      if (els.alertTriggerSelect) els.alertTriggerSelect.value = "process_exit";
      if (els.alertProcessInput) els.alertProcessInput.value = "";
      if (els.alertTitleInput) els.alertTitleInput.value = "";
      if (els.alertEventKeyInput) els.alertEventKeyInput.value = "";
      if (els.alertExitFilterSelect) els.alertExitFilterSelect.value = "any";
      if (els.alertSeveritySelect) els.alertSeveritySelect.value = "success";
      if (els.alertPriorityInput) els.alertPriorityInput.value = "320";
      if (els.alertTtlInput) els.alertTtlInput.value = "0";
      if (els.alertBrightnessSelect) els.alertBrightnessSelect.value = "BOOST";
      if (els.alertAutoClearCheck) els.alertAutoClearCheck.checked = true;
      if (els.alertEnabledCheck) els.alertEnabledCheck.checked = true;
      for (const w of zoneWidgets) {
        if (w.check) w.check.checked = w.zone === "f_row" || w.zone === "underglow";
        if (w.color) w.color.value = w.def;
      }
      if (els.azCheckEsc) els.azCheckEsc.checked = false;
      if (els.azColorEsc) els.azColorEsc.value = "#ff3b30";
      alertAnimCtrl.reset();
    }

    function loadAlertRuleIntoForm(rule) {
      if (!rule) return;
      if (els.alertRuleIdInput) els.alertRuleIdInput.value = rule.id || "";
      if (els.alertRuleNameInput) els.alertRuleNameInput.value = rule.name || "";
      if (els.alertTriggerSelect) els.alertTriggerSelect.value = rule.trigger_type || "process_exit";
      if (els.alertProcessInput) els.alertProcessInput.value = rule.process_match || "";
      if (els.alertTitleInput) els.alertTitleInput.value = rule.title_contains || "";
      if (els.alertEventKeyInput) els.alertEventKeyInput.value = rule.event_key || "";
      if (els.alertExitFilterSelect) els.alertExitFilterSelect.value = rule.exit_code_filter || "any";
      if (els.alertSeveritySelect) els.alertSeveritySelect.value = rule.severity || "info";
      if (els.alertPriorityInput) els.alertPriorityInput.value = String(rule.priority || 320);
      if (els.alertTtlInput) els.alertTtlInput.value = String(rule.ttl_seconds || 0);
      if (els.alertBrightnessSelect) els.alertBrightnessSelect.value = rule.brightness_mode || "";
      if (els.alertAutoClearCheck) els.alertAutoClearCheck.checked = rule.auto_clear_on_focus !== false;
      if (els.alertEnabledCheck) els.alertEnabledCheck.checked = rule.enabled !== false;

      const zmap = rule.zone_colors || {};
      for (const w of zoneWidgets) {
        const rgba = zmap[w.zone];
        if (w.check) w.check.checked = Boolean(rgba);
        if (w.color && rgba) w.color.value = rgbToHex(rgba[0], rgba[1], rgba[2]);
      }
      const hasEsc = Array.isArray(rule.led_indices) && rule.led_indices.includes(0);
      if (els.azCheckEsc) els.azCheckEsc.checked = hasEsc;
      if (els.azColorEsc && Array.isArray(rule.led_color)) {
        els.azColorEsc.value = rgbToHex(rule.led_color[0], rule.led_color[1], rule.led_color[2]);
      }
      alertAnimCtrl.apply(rule.animation);
    }

    function readAlertRuleFromForm() {
      const zoneColors = {};
      for (const w of zoneWidgets) {
        if (w.check && w.check.checked && w.color) {
          zoneColors[w.zone] = hexToRgba(w.color.value, 255);
        }
      }
      const ledIndices = [];
      let ledColor = null;
      if (els.azCheckEsc && els.azCheckEsc.checked) {
        ledIndices.push(0);
        ledColor = hexToRgba(els.azColorEsc ? els.azColorEsc.value : "#ff3b30", 255);
      }
      return {
        id: els.alertRuleIdInput ? els.alertRuleIdInput.value.trim() : "",
        name: els.alertRuleNameInput ? els.alertRuleNameInput.value.trim() : "",
        trigger_type: els.alertTriggerSelect ? els.alertTriggerSelect.value : "process_exit",
        process_match: els.alertProcessInput ? els.alertProcessInput.value.trim() : "",
        title_contains: els.alertTitleInput ? els.alertTitleInput.value.trim() : "",
        event_key: els.alertEventKeyInput ? els.alertEventKeyInput.value.trim() : "",
        exit_code_filter: els.alertExitFilterSelect ? els.alertExitFilterSelect.value : "any",
        severity: els.alertSeveritySelect ? els.alertSeveritySelect.value : "info",
        priority: Number(els.alertPriorityInput ? els.alertPriorityInput.value : 320),
        ttl_seconds: Number(els.alertTtlInput ? els.alertTtlInput.value : 0),
        brightness_mode: els.alertBrightnessSelect ? els.alertBrightnessSelect.value : null,
        auto_clear_on_focus: Boolean(els.alertAutoClearCheck ? els.alertAutoClearCheck.checked : true),
        enabled: Boolean(els.alertEnabledCheck ? els.alertEnabledCheck.checked : true),
        zone_colors: zoneColors,
        led_indices: ledIndices,
        led_color: ledColor,
        animation: alertAnimCtrl.read(),
      };
    }

    function renderActiveAlertBanner(activeAlert) {
      if (!activeAlert) {
        if (els.activeAlertTitle) els.activeAlertTitle.textContent = "[SIN ALERTA ACTIVA]";
        if (els.activeAlertMeta) els.activeAlertMeta.textContent = "CAPA ALERT INACTIVA (ALPHA=0)";
        if (els.activeAlertMsg) {
          els.activeAlertMsg.textContent =
            "La capa alert (prioridad 300) permanece transparente mientras no haya eventos pendientes.";
        }
        return;
      }
      if (els.activeAlertTitle) {
        els.activeAlertTitle.textContent = `[ALERTA ACTIVA] ${activeAlert.title}`;
      }
      if (els.activeAlertMeta) {
        els.activeAlertMeta.textContent = `${(activeAlert.source || "ALERTA").toUpperCase()} // ${(activeAlert.severity || "info").toUpperCase()}`;
      }
      if (els.activeAlertMsg) {
        els.activeAlertMsg.textContent = activeAlert.message || "--";
      }
    }

    function renderRunningProcesses(procs) {
      if (!els.runningProcSelect || !Array.isArray(procs)) return;
      const currentVal = els.runningProcSelect.value;
      els.runningProcSelect.innerHTML = "";
      if (procs.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "(Sin procesos enumerados)";
        els.runningProcSelect.appendChild(opt);
        return;
      }
      for (const p of procs) {
        const opt = document.createElement("option");
        opt.value = JSON.stringify({ pid: p.pid, process_name: p.process_name });
        opt.textContent = `${p.process_name} (PID ${p.pid})`;
        els.runningProcSelect.appendChild(opt);
      }
      if (currentVal) els.runningProcSelect.value = currentVal;
    }

    function renderWatchesTable(watches) {
      if (!els.watchesTableBody) return;
      els.watchesTableBody.innerHTML = "";
      if (!Array.isArray(watches) || watches.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 5;
        td.className = "mono";
        td.textContent = "Sin vigilancias puntuales activas.";
        tr.appendChild(td);
        els.watchesTableBody.appendChild(tr);
        return;
      }
      for (const w of watches) {
        const tr = document.createElement("tr");
        const tdId = document.createElement("td");
        tdId.className = "mono";
        tdId.textContent = w.watch_id;

        const tdLabel = document.createElement("td");
        tdLabel.className = "mono";
        tdLabel.textContent = w.label;

        const tdSev = document.createElement("td");
        tdSev.className = "mono";
        tdSev.textContent = `[${(w.severity || "success").toUpperCase()}]`;

        const tdZones = document.createElement("td");
        tdZones.className = "mono";
        tdZones.textContent = Object.keys(w.zone_colors || {}).join(", ") || "f_row, underglow";

        const tdAct = document.createElement("td");
        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.className = "btn btn-sm";
        btnDel.textContent = "CANCELAR";
        btnDel.addEventListener("click", async () => {
          try {
            const res = await apiFetch(
              "/api/alerts/watch",
              { method: "POST", body: { action: "remove", watch_id: w.watch_id } },
              "watchDel"
            );
            applyAlertsSnapshot(res);
          } catch (err) {
            if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        });
        tdAct.appendChild(btnDel);

        tr.append(tdId, tdLabel, tdSev, tdZones, tdAct);
        els.watchesTableBody.appendChild(tr);
      }
    }

    function renderAlertRulesTable(rules) {
      if (!els.alertRulesTableBody) return;
      els.alertRulesTableBody.innerHTML = "";
      if (els.alertRulesCountBadge) {
        els.alertRulesCountBadge.textContent = `[${Array.isArray(rules) ? rules.length : 0} REGLAS]`;
      }
      if (!Array.isArray(rules) || rules.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 5;
        td.className = "mono";
        td.textContent = "Sin reglas configuradas.";
        tr.appendChild(td);
        els.alertRulesTableBody.appendChild(tr);
        return;
      }

      for (const r of rules) {
        const tr = document.createElement("tr");

        const tdPrio = document.createElement("td");
        tdPrio.className = "mono";
        tdPrio.textContent = String(r.priority);

        const tdName = document.createElement("td");
        const st = document.createElement("strong");
        st.textContent = r.name;
        const sub = document.createElement("div");
        sub.className = "muted mono";
        sub.textContent = `${r.id} · [${(r.trigger_type || "").toUpperCase()}]`;
        tdName.append(st, sub);

        const tdCrit = document.createElement("td");
        tdCrit.className = "mono-break";
        if (r.trigger_type === "webhook") {
          tdCrit.textContent = `event_key=${r.event_key}`;
        } else if (r.trigger_type === "action_required") {
          tdCrit.textContent = `${r.process_match || "*"} // ${r.title_contains || "(dialogo modal)"}`;
        } else {
          tdCrit.textContent = `${r.process_match} (exit: ${r.exit_code_filter || "any"})`;
        }

        const tdZones = document.createElement("td");
        const zlist = Object.keys(r.zone_colors || {});
        if (Array.isArray(r.led_indices) && r.led_indices.length) {
          zlist.push(`LEDs(${r.led_indices.join(",")})`);
        }
        const zText = document.createElement("div");
        zText.className = "mono";
        zText.textContent = (zlist.join(", ") || "f_row, underglow") + formatRuleAnimationText(r.animation);
        const badge = document.createElement("span");
        badge.className = "badge-status " + (r.enabled ? "is-solid" : "is-muted");
        badge.textContent = r.enabled ? "[ACTIVA]" : "[PAUSA]";
        tdZones.append(zText, badge);

        const tdAct = document.createElement("td");
        const row = document.createElement("div");
        row.className = "chip-row";

        const btnTest = document.createElement("button");
        btnTest.type = "button";
        btnTest.className = "btn btn-sm";
        btnTest.textContent = "PROBAR RAM";
        btnTest.addEventListener("click", async () => {
          try {
            const res = await apiFetch(
              "/api/alerts/evaluate",
              { method: "POST", body: { action: "test_rule", id: r.id } },
              "testAlert"
            );
            applyAlertsSnapshot(res);
            if (els.actionNotice) {
              els.actionNotice.textContent = `[PRUEBA RAM] Regla '${r.name}' proyectada en capa alert (${res.tx_packets || 0} tramas).`;
            }
          } catch (err) {
            if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        });

        const btnEdit = document.createElement("button");
        btnEdit.type = "button";
        btnEdit.className = "btn btn-sm";
        btnEdit.textContent = "EDITAR";
        btnEdit.addEventListener("click", () => loadAlertRuleIntoForm(r));

        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.className = "btn btn-sm";
        btnDel.textContent = "ELIMINAR";
        btnDel.addEventListener("click", async () => {
          try {
            const res = await apiFetch(
              "/api/alerts/delete",
              { method: "POST", body: { id: r.id } },
              "delAlertRule"
            );
            applyAlertsSnapshot(res);
          } catch (err) {
            if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        });

        row.append(btnTest, btnEdit, btnDel);
        tdAct.appendChild(row);

        tr.append(tdPrio, tdName, tdCrit, tdZones, tdAct);
        els.alertRulesTableBody.appendChild(tr);
      }
    }

    function renderAlertHistory(history) {
      if (!els.alertHistoryBody) return;
      els.alertHistoryBody.innerHTML = "";
      if (!Array.isArray(history) || history.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 5;
        td.className = "mono";
        td.textContent = "Sin alertas disparadas en esta sesion.";
        tr.appendChild(td);
        els.alertHistoryBody.appendChild(tr);
        return;
      }
      for (const h of history.slice(0, 25)) {
        const tr = document.createElement("tr");
        const tdTime = document.createElement("td");
        tdTime.className = "mono";
        tdTime.textContent = (h.created_utc || "").slice(11, 19) || "--";

        const tdSrc = document.createElement("td");
        tdSrc.className = "mono";
        tdSrc.textContent = h.source || "ALERTA";

        const tdSev = document.createElement("td");
        tdSev.className = "mono";
        tdSev.textContent = `[${(h.severity || "info").toUpperCase()}]`;

        const tdMsg = document.createElement("td");
        const st = document.createElement("strong");
        st.textContent = h.title || "";
        const sub = document.createElement("div");
        sub.className = "muted mono-break";
        sub.textContent = h.message || "";
        tdMsg.append(st, sub);

        const tdAck = document.createElement("td");
        tdAck.className = "mono";
        tdAck.textContent = h.acknowledged ? "[RECONOCIDA]" : "[ACTIVA]";

        tr.append(tdTime, tdSrc, tdSev, tdMsg, tdAck);
        els.alertHistoryBody.appendChild(tr);
      }
    }

    function applyAlertsSnapshot(data) {
      if (!data) return;
      if (els.autoAlertsCheck && typeof data.auto_enabled === "boolean") {
        els.autoAlertsCheck.checked = data.auto_enabled;
      }
      renderActiveAlertBanner(data.active_alert || null);
      if (Array.isArray(data.running_processes) && data.running_processes.length > 0) {
        renderRunningProcesses(data.running_processes);
      }
      if (Array.isArray(data.watched_targets)) {
        renderWatchesTable(data.watched_targets);
      }
      if (Array.isArray(data.rules)) {
        rulesCache = data.rules;
        renderAlertRulesTable(rulesCache);
      }
      if (Array.isArray(data.history)) {
        renderAlertHistory(data.history);
      }
      if (Array.isArray(data.pixels)) {
        ctrl.shared.pixels = data.pixels;
        updateKeyboardPixels(els.kbdGrid, data.pixels);
        ctrl.updateInspector(ctrl.shared.selectedLed);
      }
    }

    async function refreshAlerts(includeProcs) {
      const q = includeProcs ? "?processes=1" : "?processes=0";
      try {
        const data = await apiFetch(`/api/alerts${q}`, null, "alertsGet");
        applyAlertsSnapshot(data);
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    const ctrl = createSharedController(els, {
      onLoaded: async () => {
        await refreshAlerts(true);
        if (rulesCache.length > 0 && els.alertRuleNameInput && !els.alertRuleNameInput.value) {
          loadAlertRuleIntoForm(rulesCache[0]);
        }
      },
      onAlertsUpdated: (data) => applyAlertsSnapshot(data),
    });

    if (els.autoAlertsCheck) {
      els.autoAlertsCheck.addEventListener("change", async () => {
        try {
          const res = await apiFetch(
            "/api/alerts/config",
            { method: "POST", body: { auto_enabled: els.autoAlertsCheck.checked } },
            "alertsCfg"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = els.autoAlertsCheck.checked
              ? "[MONITOR WIN32 DE PROCESOS Y DIALOGOS ACTIVO]"
              : "[MONITOR WIN32 EN PAUSA]";
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnAckAlert) {
      els.btnAckAlert.addEventListener("click", async () => {
        try {
          const res = await apiFetch(
            "/api/alerts/ack",
            { method: "POST", body: { reason: "Alerta reconocida manualmente en UI" } },
            "ackAlert"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[CAPA ALERT LIMPIA EN RAM] (${res.tx_packets || 0} tramas)`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnSimExitOk) {
      els.btnSimExitOk.addEventListener("click", async () => {
        try {
          const res = await apiFetch(
            "/api/alerts/evaluate",
            {
              method: "POST",
              body: { action: "simulate_exit", process_name: "blender.exe", pid: 4820, exit_code: 0 },
            },
            "simExit"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[SIMULACION PROCESO OK] (${res.tx_packets || 0} tramas en RAM)`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnSimDialog) {
      els.btnSimDialog.addEventListener("click", async () => {
        try {
          const res = await apiFetch(
            "/api/alerts/evaluate",
            {
              method: "POST",
              body: {
                action: "simulate_dialog",
                process_name: "acad.exe",
                window_title: "Confirmar - Guardar cambios antes de cerrar",
                hwnd: 9012,
              },
            },
            "simDlg"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[SIMULACION ACCION REQUERIDA] (${res.tx_packets || 0} tramas en RAM)`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnWatchProc) {
      els.btnWatchProc.addEventListener("click", async () => {
        const raw = els.runningProcSelect ? els.runningProcSelect.value : "";
        if (!raw) return;
        try {
          const parsed = JSON.parse(raw);
          const color = els.watchColorInput ? els.watchColorInput.value : "#00e676";
          const ttl = Number(els.watchTtlInput ? els.watchTtlInput.value : 0);
          const res = await apiFetch(
            "/api/alerts/watch",
            {
              method: "POST",
              body: {
                action: "add",
                pid: parsed.pid,
                process_name: parsed.process_name,
                color,
                zones: ["f_row", "underglow"],
                ttl_seconds: ttl,
              },
            },
            "watchAdd"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[VIGILANDO PROCESO] ${parsed.process_name} (PID ${parsed.pid})`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnCopyProcName) {
      els.btnCopyProcName.addEventListener("click", () => {
        const raw = els.runningProcSelect ? els.runningProcSelect.value : "";
        if (!raw || !els.alertProcessInput) return;
        try {
          const parsed = JSON.parse(raw);
          els.alertProcessInput.value = parsed.process_name || "";
          if (els.alertRuleNameInput && !els.alertRuleNameInput.value.trim()) {
            els.alertRuleNameInput.value = `Finalizacion ${parsed.process_name}`;
          }
        } catch (_err) {
          // ignore
        }
      });
    }

    if (els.btnSendWebhook) {
      els.btnSendWebhook.addEventListener("click", async () => {
        try {
          const body = {
            title: els.webhookTitleInput ? els.webhookTitleInput.value.trim() : "Aviso Webhook",
            event_key: els.webhookEventInput ? els.webhookEventInput.value.trim() : "task_done",
            severity: els.webhookSeveritySelect ? els.webhookSeveritySelect.value : "success",
            color: els.webhookColorInput ? els.webhookColorInput.value : "#00e676",
            zones: ["f_row", "underglow"],
          };
          const whAnim = alertAnimCtrl.read();
          if (whAnim) body.animation = whAnim;
          const res = await apiFetch(
            "/api/notify",
            { method: "POST", body },
            "sendWhk"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[WEBHOOK /API/NOTIFY EN RAM] (${res.tx_packets || 0} tramas)`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnSaveAlertRule) {
      els.btnSaveAlertRule.addEventListener("click", async () => {
        try {
          const rule = readAlertRuleFromForm();
          const res = await apiFetch(
            "/api/alerts/rule",
            { method: "POST", body: rule },
            "saveAlertRule"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[REGLA GUARDADA] '${res.saved_rule.name}'`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[AVISO] ${err.message}`;
        }
      });
    }

    if (els.btnApply) {
      els.btnApply.addEventListener("click", async () => {
        try {
          const rule = readAlertRuleFromForm();
          const res = await apiFetch(
            "/api/alerts/evaluate",
            { method: "POST", body: { action: "test_rule", rule, require_device: true } },
            "testFormRule"
          );
          applyAlertsSnapshot(res);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[PRUEBA RAM] Regla '${rule.name || rule.id}' proyectada (${res.tx_packets || 0} tramas, 0 EEPROM).`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[AVISO] ${err.message}`;
        }
      });
    }

    if (els.btnClearAlertForm) els.btnClearAlertForm.addEventListener("click", resetAlertForm);
    if (els.btnClearHistory) {
      els.btnClearHistory.addEventListener("click", async () => {
        try {
          const res = await apiFetch(
            "/api/alerts/ack",
            { method: "POST", body: { clear_history: true, reason: "Historial y alerta limpiados" } },
            "clrHist"
          );
          applyAlertsSnapshot(res);
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", () => refreshAlerts(true));

    ctrl.loadBase();
  }

  function initWhatsappPage() {
    const els = Object.assign(readCommonElements(), {
      waAutoEnabledCheck: document.getElementById("waAutoEnabledCheck"),
      waBackendSelect: document.getElementById("waBackendSelect"),
      waPollInput: document.getElementById("waPollInput"),
      waTtlInput: document.getElementById("waTtlInput"),
      waBrightnessSelect: document.getElementById("waBrightnessSelect"),
      waAutoClearCheck: document.getElementById("waAutoClearCheck"),
      waAnyWhatsappCheck: document.getElementById("waAnyWhatsappCheck"),
      waAumidInput: document.getElementById("waAumidInput"),
      waLedIndicesInput: document.getElementById("waLedIndicesInput"),
      waLedColorInput: document.getElementById("waLedColorInput"),
      waStatusText: document.getElementById("waStatusText"),
      waBackendActive: document.getElementById("waBackendActive"),
      waWinrtStatus: document.getElementById("waWinrtStatus"),
      waCountIds: document.getElementById("waCountIds"),
      waFallbackReason: document.getElementById("waFallbackReason"),
      wazCheckIndicators: document.getElementById("wazCheckIndicators"),
      wazColorIndicators: document.getElementById("wazColorIndicators"),
      wazCheckUnderglow: document.getElementById("wazCheckUnderglow"),
      wazColorUnderglow: document.getElementById("wazColorUnderglow"),
      wazCheckFrow: document.getElementById("wazCheckFrow"),
      wazColorFrow: document.getElementById("wazColorFrow"),
      wazCheckWasd: document.getElementById("wazCheckWasd"),
      wazColorWasd: document.getElementById("wazColorWasd"),
      wazCheckArrows: document.getElementById("wazCheckArrows"),
      wazColorArrows: document.getElementById("wazColorArrows"),
      wazCheckKeys: document.getElementById("wazCheckKeys"),
      wazColorKeys: document.getElementById("wazColorKeys"),
      waAnimEffectSelect: document.getElementById("waAnimEffectSelect"),
      waAnimUseColorBCheck: document.getElementById("waAnimUseColorBCheck"),
      waAnimColorBInput: document.getElementById("waAnimColorBInput"),
      waAnimSpeedInput: document.getElementById("waAnimSpeedInput"),
      waAnimRepeatInput: document.getElementById("waAnimRepeatInput"),
      btnSaveWaConfig: document.getElementById("btnSaveWaConfig"),
      btnAckWa: document.getElementById("btnAckWa"),
      btnProbeWinrt: document.getElementById("btnProbeWinrt"),
      btnProbeSqlite: document.getElementById("btnProbeSqlite"),
      waHandlersBadge: document.getElementById("waHandlersBadge"),
      waHandlersTableBody: document.getElementById("waHandlersTableBody"),
      waPrivacyMode: document.getElementById("waPrivacyMode"),
      waLayerSummary: document.getElementById("waLayerSummary"),
      waDbPath: document.getElementById("waDbPath"),
      waForegroundWindow: document.getElementById("waForegroundWindow"),
      waLastEventUtc: document.getElementById("waLastEventUtc"),
    });

    const waAnimCtrl = createRuleAnimationController({
      effectSelect: els.waAnimEffectSelect,
      useColorBCheck: els.waAnimUseColorBCheck,
      colorBInput: els.waAnimColorBInput,
      speedInput: els.waAnimSpeedInput,
      repeatInput: els.waAnimRepeatInput,
      defaultColorB: "#00dcff",
      defaultSpeedMs: 1400,
    });

    const zoneWidgets = [
      { zone: "indicators", check: els.wazCheckIndicators, color: els.wazColorIndicators, def: "#25d366" },
      { zone: "underglow", check: els.wazCheckUnderglow, color: els.wazColorUnderglow, def: "#25d366" },
      { zone: "f_row", check: els.wazCheckFrow, color: els.wazColorFrow, def: "#25d366" },
      { zone: "wasd", check: els.wazCheckWasd, color: els.wazColorWasd, def: "#00e676" },
      { zone: "arrows", check: els.wazCheckArrows, color: els.wazColorArrows, def: "#00e676" },
      { zone: "keys", check: els.wazCheckKeys, color: els.wazColorKeys, def: "#25d366" },
    ];

    let formSynced = false;
    let initialLoaded = false;

    function populateFormFromConfig(cfg) {
      if (!cfg) return;
      if (els.waAutoEnabledCheck) els.waAutoEnabledCheck.checked = Boolean(cfg.auto_enabled);
      if (els.waBackendSelect) els.waBackendSelect.value = cfg.backend_mode || "auto";
      if (els.waPollInput) els.waPollInput.value = String(cfg.poll_interval_s || 1.5);
      if (els.waTtlInput) els.waTtlInput.value = String(cfg.ttl_seconds || 0);
      if (els.waBrightnessSelect) els.waBrightnessSelect.value = cfg.brightness_mode || "";
      if (els.waAutoClearCheck) els.waAutoClearCheck.checked = cfg.auto_clear_on_focus !== false;
      if (els.waAnyWhatsappCheck) els.waAnyWhatsappCheck.checked = cfg.include_any_whatsapp !== false;
      if (els.waAumidInput) els.waAumidInput.value = cfg.aumid || "";
      if (els.waLedIndicesInput) {
        els.waLedIndicesInput.value = Array.isArray(cfg.led_indices) ? cfg.led_indices.join(", ") : "";
      }
      if (els.waLedColorInput && Array.isArray(cfg.led_color)) {
        els.waLedColorInput.value = rgbToHex(cfg.led_color[0], cfg.led_color[1], cfg.led_color[2]);
      }
      const zmap = cfg.zone_colors || {};
      for (const w of zoneWidgets) {
        const rgba = zmap[w.zone];
        if (w.check) w.check.checked = Boolean(rgba);
        if (w.color) {
          w.color.value = rgba ? rgbToHex(rgba[0], rgba[1], rgba[2]) : w.def;
        }
      }
      waAnimCtrl.apply(cfg.animation);
      formSynced = true;
    }

    function readConfigFromForm() {
      const zoneColors = {};
      for (const w of zoneWidgets) {
        if (w.check && w.check.checked && w.color) {
          zoneColors[w.zone] = hexToRgba(w.color.value, 255);
        }
      }
      const ledIndices = parseOrderedLedIndices(els.waLedIndicesInput ? els.waLedIndicesInput.value : "");
      const ledColor = els.waLedColorInput ? hexToRgba(els.waLedColorInput.value, 255) : [37, 211, 102, 255];
      return {
        auto_enabled: els.waAutoEnabledCheck ? els.waAutoEnabledCheck.checked : false,
        backend_mode: els.waBackendSelect ? els.waBackendSelect.value : "auto",
        poll_interval_s: Number(els.waPollInput ? els.waPollInput.value : 1.5) || 1.5,
        ttl_seconds: Number(els.waTtlInput ? els.waTtlInput.value : 0) || 0,
        brightness_mode: els.waBrightnessSelect && els.waBrightnessSelect.value ? els.waBrightnessSelect.value : null,
        auto_clear_on_focus: els.waAutoClearCheck ? els.waAutoClearCheck.checked : true,
        include_any_whatsapp: els.waAnyWhatsappCheck ? els.waAnyWhatsappCheck.checked : true,
        aumid: els.waAumidInput ? els.waAumidInput.value.trim() : "",
        zone_colors: zoneColors,
        led_indices: ledIndices,
        led_color: ledIndices.length > 0 ? ledColor : null,
        animation: waAnimCtrl.read(),
      };
    }

    function renderHandlersTable(handlers) {
      if (!els.waHandlersTableBody) return;
      els.waHandlersTableBody.innerHTML = "";
      const list = Array.isArray(handlers) ? handlers : [];
      if (els.waHandlersBadge) {
        els.waHandlersBadge.textContent = `[${list.length} HANDLERS]`;
      }
      if (list.length === 0) {
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 4;
        td.className = "mono";
        td.textContent = "Sin handlers WhatsApp detectados en wpndatabase.db.";
        tr.appendChild(td);
        els.waHandlersTableBody.appendChild(tr);
        return;
      }

      for (const h of list) {
        const tr = document.createElement("tr");

        const tdId = document.createElement("td");
        tdId.className = "mono";
        tdId.textContent = `#${h.record_id}`;

        const tdAumid = document.createElement("td");
        tdAumid.className = "mono-break";
        tdAumid.textContent = h.aumid || "--";

        const tdType = document.createElement("td");
        tdType.className = "mono";
        tdType.textContent = h.handler_type || "--";

        const tdAct = document.createElement("td");
        const btnUse = document.createElement("button");
        btnUse.type = "button";
        btnUse.className = "btn btn-sm";
        btnUse.textContent = "USAR AUMID";
        btnUse.addEventListener("click", () => {
          if (els.waAumidInput) els.waAumidInput.value = h.aumid || "";
          if (els.actionNotice) {
            els.actionNotice.textContent = `[AUMID] Seleccionado ${h.aumid}. Pulsa GUARDAR CONFIGURACION.`;
          }
        });
        tdAct.appendChild(btnUse);

        tr.append(tdId, tdAumid, tdType, tdAct);
        els.waHandlersTableBody.appendChild(tr);
      }
    }

    function renderForegroundWindow(win) {
      if (!els.waForegroundWindow) return;
      if (!win) {
        els.waForegroundWindow.textContent = "--";
        return;
      }
      els.waForegroundWindow.textContent = `${win.process_name || "--"} // ${win.window_title || "(sin titulo)"}`;
    }

    function applyWhatsappSnapshot(data, forceFormSync) {
      if (!data) return;
      if (data.config && (forceFormSync || !formSynced)) {
        populateFormFromConfig(data.config);
      } else if (data.config && els.waAutoEnabledCheck) {
        els.waAutoEnabledCheck.checked = Boolean(data.config.auto_enabled);
      }

      const rt = data.runtime || {};
      const pending = Boolean(rt.pending);
      const unread = Number(rt.unread_count || 0);
      const simCount = Number(rt.simulated_count || 0);

      if (els.waStatusText) {
        if (pending) {
          els.waStatusText.textContent = simCount > 0
            ? `[AVISO SIMULADO EN RAM · ${unread} PENDIENTE(S)]`
            : `[AVISO WHATSAPP ACTIVO · ${unread} PENDIENTE(S)]`;
        } else {
          els.waStatusText.textContent = "[SIN AVISOS PENDIENTES]";
        }
      }
      if (els.waBackendActive) {
        const mon = rt.monitor_running ? "HILO OK" : "DETENIDO";
        els.waBackendActive.textContent = `${String(rt.backend_active || "idle").toUpperCase()} · ${mon}`;
      }
      if (els.waWinrtStatus) {
        els.waWinrtStatus.textContent = String(rt.winrt_access_status || "Unknown");
      }
      if (els.waCountIds) {
        const ids = Array.isArray(rt.active_notification_ids) ? rt.active_notification_ids : [];
        els.waCountIds.textContent = ids.length
          ? `${unread} pendiente(s) · IDs [${ids.join(", ")}]`
          : `${unread} pendiente(s) · vistas=${rt.seen_ids_count || 0}`;
      }
      if (els.waFallbackReason) {
        els.waFallbackReason.textContent = rt.fallback_reason
          ? `${rt.fallback_reason} (sin lectura de mensajes)`
          : "Operacion normal sin lectura de Payload/Visual ni textos de chat.";
      }
      if (els.waPrivacyMode && data.privacy_mode) {
        els.waPrivacyMode.textContent = `${data.privacy_mode} (sin Payload/Visual)`;
      }
      if (els.waLayerSummary && data.layer) {
        const lyr = data.layer;
        els.waLayerSummary.textContent = lyr.enabled
          ? `whatsapp (prioridad ${lyr.priority || 400}) · ACTIVA (${lyr.lit_count || 0} LEDs)`
          : `whatsapp (prioridad ${lyr.priority || 400}) · transparente (alpha=0)`;
      }
      if (els.waDbPath && data.wpn_db_path) {
        els.waDbPath.textContent = data.wpn_db_path;
      }
      if (data.current_window !== undefined) {
        renderForegroundWindow(data.current_window);
      }
      if (els.waLastEventUtc) {
        const evT = rt.last_event_utc || "--";
        const clT = rt.last_cleared_utc || "--";
        els.waLastEventUtc.textContent = `evento: ${evT} | limpio: ${clT}`;
      }
      if (Array.isArray(data.handlers)) {
        renderHandlersTable(data.handlers);
      }
    }

    async function refreshWhatsapp(includeHandlers, forceFormSync) {
      const q = includeHandlers ? "?handlers=1" : "?handlers=0";
      try {
        const data = await apiFetch(`/api/whatsapp${q}`, null, "waGet");
        applyWhatsappSnapshot(data, Boolean(forceFormSync));
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      }
    }

    async function runWhatsappEvaluate(body, abortKey, noticeBuilder) {
      try {
        const res = await apiFetch(
          "/api/whatsapp/evaluate",
          { method: "POST", body },
          abortKey
        );
        applyWhatsappSnapshot(res, false);
        if (els.actionNotice && noticeBuilder) {
          els.actionNotice.textContent = noticeBuilder(res);
        }
        return res;
      } catch (err) {
        if (err.name !== "AbortError" && els.actionNotice) {
          els.actionNotice.textContent = `[AVISO] ${err.message}`;
        }
        return null;
      }
    }

    const ctrl = createSharedController(els, {
      onLoaded: async () => {
        if (!initialLoaded) {
          initialLoaded = true;
          await refreshWhatsapp(true, true);
        }
      },
      onWindowChanged: (data) => {
        if (data && data.window !== undefined) renderForegroundWindow(data.window);
      },
      onWhatsappUpdated: (data) => applyWhatsappSnapshot(data, false),
      onWhatsappNotification: (data) => {
        if (!els.actionNotice || !data) return;
        if (data.pending) {
          els.actionNotice.textContent = `[WHATSAPP] ${data.unread_count || 1} aviso(s) en RAM (${data.tx_packets || 0} tramas).`;
        } else {
          els.actionNotice.textContent = `[WHATSAPP] Capa whatsapp despejada en RAM (${data.tx_packets || 0} tramas).`;
        }
      },
    });

    if (els.waAutoEnabledCheck) {
      els.waAutoEnabledCheck.addEventListener("change", async () => {
        try {
          const res = await apiFetch(
            "/api/whatsapp/config",
            { method: "POST", body: { auto_enabled: els.waAutoEnabledCheck.checked } },
            "waToggle"
          );
          applyWhatsappSnapshot(res, false);
          if (els.actionNotice) {
            els.actionNotice.textContent = els.waAutoEnabledCheck.checked
              ? "[MONITOR WHATSAPP ACTIVO] Sondeando WinRT / SQLite RO sin leer mensajes."
              : "[MONITOR WHATSAPP EN PAUSA]";
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnSaveWaConfig) {
      els.btnSaveWaConfig.addEventListener("click", async () => {
        try {
          const cfg = readConfigFromForm();
          const res = await apiFetch(
            "/api/whatsapp/config",
            { method: "POST", body: cfg },
            "waSave"
          );
          applyWhatsappSnapshot(res, true);
          if (els.actionNotice) {
            els.actionNotice.textContent = "[GUARDADO] Configuracion WhatsApp guardada en profiles/whatsapp_config.json.";
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnApply) {
      els.btnApply.addEventListener("click", async () => {
        const cfg = readConfigFromForm();
        await runWhatsappEvaluate(
          { action: "test_visual", config: cfg, count: 1, require_device: true },
          "waTest",
          (res) => `[PRUEBA RAM] Capa whatsapp proyectada (${res.tx_packets || 0} tramas, 0 EEPROM).`
        );
      });
    }

    if (els.btnAckWa) {
      els.btnAckWa.addEventListener("click", async () => {
        try {
          const res = await apiFetch(
            "/api/whatsapp/ack",
            { method: "POST", body: { reason: "Aviso WhatsApp marcado como visto en UI" } },
            "waAck"
          );
          applyWhatsappSnapshot(res, false);
          if (els.actionNotice) {
            els.actionNotice.textContent = `[CAPA WHATSAPP DESPEJADA] (${res.tx_packets || 0} tramas en RAM).`;
          }
        } catch (err) {
          if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
        }
      });
    }

    if (els.btnProbeWinrt) {
      els.btnProbeWinrt.addEventListener("click", async () => {
        await runWhatsappEvaluate(
          { action: "probe_winrt" },
          "waWinrt",
          (res) => {
            const snap = res.snapshot || {};
            return `[WINRT] access=${snap.access_status || "--"} · whatsapp=${snap.unread_count || 0} · total_toast=${snap.total_system_toasts || 0}`;
          }
        );
      });
    }

    if (els.btnProbeSqlite) {
      els.btnProbeSqlite.addEventListener("click", async () => {
        await runWhatsappEvaluate(
          { action: "probe_sqlite" },
          "waSqlite",
          (res) => {
            const snap = res.snapshot || {};
            return `[SQLITE RO] access=${snap.access_status || "--"} · whatsapp=${snap.unread_count || 0} · total_toast=${snap.total_system_toasts || 0}`;
          }
        );
      });
    }

    if (els.btnRefresh) {
      els.btnRefresh.addEventListener("click", async () => {
        await refreshWhatsapp(true, false);
        await runWhatsappEvaluate(
          { action: "poll" },
          "waPoll",
          (res) => `[SONDEO] backend=${(res.runtime && res.runtime.backend_active) || "--"} · pendientes=${(res.runtime && res.runtime.unread_count) || 0}`
        );
      });
    }

    ctrl.loadBase();
  }

  global.CtrlStudio = {
    apiFetch,
    hexToRgba,
    rgbToHex,
    formatPixelCss,
    renderKeyboardGrid,
    updateKeyboardPixels,
    renderLogs,
    prependLog,
    renderModulesTable,
    connectEvents,
    initHubPage,
    initLightingPage,
    initBrightnessPage,
    initProfilesPage,
    initAlertsPage,
    initWhatsappPage,
  };
})(window);

