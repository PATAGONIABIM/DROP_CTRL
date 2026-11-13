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
        el.addEventListener("click", () => onSelect(item.led, item));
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
      cell.dataset.rgba = px.join(",");
    }
  }

  function highlightSelectedLed(container, ledIndex) {
    if (!container) return;
    const prev = container.querySelector(".led-cell.is-selected");
    if (prev) prev.classList.remove("is-selected");
    const target = container.querySelector(`.led-cell[data-led="${ledIndex}"]`);
    if (target) target.classList.add("is-selected");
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

  function initHubPage() {
    const els = {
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
      presetSelect: document.getElementById("presetSelect"),
      zoneSelect: document.getElementById("zoneSelect"),
      colorPicker: document.getElementById("colorPicker"),
      brightnessSelect: document.getElementById("brightnessSelect"),
      actionNotice: document.getElementById("actionNotice"),
      inspectorLed: document.getElementById("inspectorLed"),
      inspectorKey: document.getElementById("inspectorKey"),
      inspectorRgba: document.getElementById("inspectorRgba"),
      inspectorRegion: document.getElementById("inspectorRegion"),
      modulesBody: document.getElementById("modulesBody"),
      logBody: document.getElementById("logBody"),
    };

    const state = {
      layout: null,
      pixels: new Array(119).fill(null).map(() => [0, 0, 0, 0]),
      selectedLed: 0,
      status: null,
    };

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
      state.selectedLed = ledIdx;
      highlightSelectedLed(els.kbdGrid, ledIdx);
      const item =
        state.layout && state.layout.leds
          ? state.layout.leds.find((x) => x.led === ledIdx)
          : null;
      const px = state.pixels[ledIdx] || [0, 0, 0, 0];
      if (els.inspectorLed) els.inspectorLed.textContent = `LED #${String(ledIdx).padStart(3, "0")}`;
      if (els.inspectorKey) {
        els.inspectorKey.textContent = item
          ? `${item.label} (${item.kind.toUpperCase()})`
          : "--";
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
      state.status = status;

      if (els.deviceStatus) {
        els.deviceStatus.textContent = status.status_badge || "[DESCONECTADO]";
        els.deviceStatus.className =
          "badge-status " + (status.connected ? "is-solid" : "is-muted");
      }

      const hw = status.hardware || {};
      if (els.statLeds) els.statLeds.textContent = String(hw.led_count || 119);
      if (els.statLedsSub) {
        els.statLedsSub.textContent = `${hw.key_count || 87} teclas + ${hw.underglow_count || 32} perimetro`;
      }

      const light = status.lighting || {};
      if (els.statMaxPwm) {
        els.statMaxPwm.textContent = `${light.max_pwm || 191} PWM`;
      }
      if (els.statMaxPwmSub) {
        els.statMaxPwmSub.textContent = `Modo ${light.brightness_mode || "ESTANDAR"} | Tope HSV ${light.hsv_max_pwm || 191}`;
      }

      if (els.statFw) {
        els.statFw.textContent = status.connected && status.qmk ? `QMK ${status.qmk.version}` : "OFFLINE";
      }
      if (els.statFwSub) {
        if (status.connected && status.xap && status.keyboard) {
          const ovTxt = status.keyboard.rgb_overlay_supported
            ? status.keyboard.active_layer_overlay_enabled
              ? "Overlay ACTIVO"
              : "Overlay listo"
            : "Sin RGBOverlay";
          els.statFwSub.textContent = `XAP ${status.xap.version} | ${ovTxt}`;
        } else if (status.bootloader_present) {
          els.statFwSub.textContent = "TinyUF2 montado (PID 0x0008)";
        } else {
          els.statFwSub.textContent = "Conectar teclado Drop CTRL v2";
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

      if (status.modules) renderModulesTable(els.modulesBody, status.modules);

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
    }

    async function loadInitial() {
      try {
        const [layout, status, overlay, logData] = await Promise.all([
          apiFetch("/api/layout", null, "layout"),
          apiFetch("/api/status?refresh=1", null, "status"),
          apiFetch("/api/overlay?layer=0", null, "overlay"),
          apiFetch("/api/logs", null, "logs"),
        ]);
        state.layout = layout;
        state.pixels = overlay.pixels || state.pixels;
        renderKeyboardGrid(els.kbdGrid, layout, state.pixels, updateInspector);
        updateInspector(state.selectedLed);
        applyStatus(status);
        renderLogs(els.logBody, logData.logs || []);
      } catch (err) {
        if (err.name === "AbortError") return;
        showBanner(`[PUENTE CAIDO] No hay respuesta en loopback (${err.message}).`);
      }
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
          state.pixels = res.pixels;
          updateKeyboardPixels(els.kbdGrid, state.pixels);
          updateInspector(state.selectedLed);
        }
        if (els.actionNotice) {
          els.actionNotice.textContent = `[RAM OK] ${res.tx_packets} tramas · est. ${res.estimated_power_pct}%`;
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    async function handleStop() {
      if (els.actionNotice) els.actionNotice.textContent = "[RESTAURANDO RAM...]";
      try {
        const res = await apiFetch(
          "/api/overlay/stop",
          { method: "POST", body: { layer: 0 } },
          "stop"
        );
        if (Array.isArray(res.pixels)) {
          state.pixels = res.pixels;
          updateKeyboardPixels(els.kbdGrid, state.pixels);
          updateInspector(state.selectedLed);
        }
        if (els.actionNotice) {
          els.actionNotice.textContent = `[DETENIDO] ${res.action}`;
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (els.actionNotice) els.actionNotice.textContent = `[ERROR] ${err.message}`;
      }
    }

    if (els.btnApply) els.btnApply.addEventListener("click", handleApply);
    if (els.btnStop) els.btnStop.addEventListener("click", handleStop);
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadInitial);
    if (els.presetSelect && els.zoneSelect) {
      const syncZoneState = () => {
        const isZone = els.presetSelect.value === "zone";
        els.zoneSelect.disabled = !isZone;
        if (els.colorPicker) els.colorPicker.disabled = !isZone;
      };
      els.presetSelect.addEventListener("change", syncZoneState);
      syncZoneState();
    }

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
        if (Array.isArray(data.pixels)) {
          state.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, state.pixels);
          updateInspector(state.selectedLed);
        }
      },
      onOverlayStopped: (data) => {
        if (Array.isArray(data.pixels)) {
          state.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, state.pixels);
          updateInspector(state.selectedLed);
        }
      },
      onLog: (entry) => prependLog(els.logBody, entry, 120),
    });

    loadInitial();
  }

  global.CtrlStudio = {
    apiFetch,
    hexToRgba,
    formatPixelCss,
    renderKeyboardGrid,
    updateKeyboardPixels,
    renderLogs,
    prependLog,
    renderModulesTable,
    connectEvents,
    initHubPage,
  };
})(window);

