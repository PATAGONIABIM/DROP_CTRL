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
      shared.selectedLed = ledIdx;
      const item =
        shared.layout && shared.layout.leds
          ? shared.layout.leds.find((x) => x.led === ledIdx)
          : null;
      const px = shared.pixels[ledIdx] || [0, 0, 0, 0];
      if (els.inspectorLed) els.inspectorLed.textContent = `LED #${String(ledIdx).padStart(3, "0")}`;
      if (els.inspectorKey) {
        els.inspectorKey.textContent = item ? `${item.label} (${item.kind.toUpperCase()})` : "--";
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
          apiFetch("/api/overlay?layer=0", null, "overlay"),
          apiFetch("/api/logs", null, "logs"),
        ]);
        shared.layout = layout;
        shared.pixels = overlay.pixels || shared.pixels;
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
        const res = await apiFetch("/api/overlay/stop", { method: "POST", body: { layer: 0 } }, "stop");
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

    if (els.btnStop) els.btnStop.addEventListener("click", stopOverlay);
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadBase);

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
          shared.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onOverlayUpdated) cb.onOverlayUpdated(data);
        }
      },
      onOverlayStopped: (data) => {
        if (Array.isArray(data.pixels)) {
          shared.pixels = data.pixels;
          updateKeyboardPixels(els.kbdGrid, shared.pixels);
          updateInspector(shared.selectedLed);
          if (cb.onOverlayStopped) cb.onOverlayStopped(data);
        }
      },
      onLog: (entry) => prependLog(els.logBody, entry, 120),
    });

    return { shared, showBanner, updateInspector, loadBase, stopOverlay };
  }

  function initHubPage() {
    const els = Object.assign(readCommonElements(), {
      presetSelect: document.getElementById("presetSelect"),
      zoneSelect: document.getElementById("zoneSelect"),
      colorPicker: document.getElementById("colorPicker"),
      brightnessSelect: document.getElementById("brightnessSelect"),
    });
    const ctrl = createSharedController(els);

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
  }

  function initLightingPage() {
    const els = Object.assign(readCommonElements(), {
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
      btnEepromPrep: document.getElementById("btnEepromPrep"),
      eepromConfirmBox: document.getElementById("eepromConfirmBox"),
      btnEepromConfirm: document.getElementById("btnEepromConfirm"),
      btnEepromCancel: document.getElementById("btnEepromCancel"),
    });

    const selected = new Set([0]);
    let anchorLed = 0;
    let draftPixels = new Array(119).fill(null).map(() => [0, 0, 0, 0]);
    let debounceTimer = null;

    function syncSelectionCount() {
      if (els.selectionCount) els.selectionCount.textContent = `${selected.size} LED(s)`;
      highlightSelectionSet(els.kbdGrid, selected);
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

    async function pushDraftToRam() {
      if (!ctrl.shared.status || !ctrl.shared.status.connected) return;
      if (els.actionNotice) els.actionNotice.textContent = "[SINCRONIZANDO RAM...]";
      try {
        const res = await apiFetch(
          "/api/overlay/apply",
          {
            method: "POST",
            body: {
              layer: 0,
              pixels: draftPixels,
              brightness_mode: els.brightnessSelect ? els.brightnessSelect.value : "BOOST",
              auto_enable: true,
            },
          },
          "apply"
        );
        if (Array.isArray(res.pixels)) {
          draftPixels = res.pixels.map((p) => p.slice());
          ctrl.shared.pixels = draftPixels;
          updateKeyboardPixels(els.kbdGrid, draftPixels);
          ctrl.updateInspector(ctrl.shared.selectedLed);
        }
        if (els.actionNotice) {
          els.actionNotice.textContent = `[RAM OK] ${res.tx_packets} tramas · ${res.estimated_power_pct}%`;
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
        draftPixels = shared.pixels.map((p) => p.slice());
        syncSelectionCount();
        const comp = await apiFetch("/api/compositor", null, "compositor");
        if (comp && comp.presets) populatePresets(comp.presets);
      },
      onOverlayUpdated: (data) => {
        if (Array.isArray(data.pixels)) draftPixels = data.pixels.map((p) => p.slice());
      },
      onPixelsReplaced: (pixels) => {
        draftPixels = pixels.map((p) => p.slice());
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
        ctrl.shared.pixels = draftPixels;
        updateKeyboardPixels(els.kbdGrid, draftPixels);
        ctrl.updateInspector(ctrl.shared.selectedLed);
        scheduleAutoLive();
      });
    }
    if (els.btnClearSelected) {
      els.btnClearSelected.addEventListener("click", () => {
        for (const id of selected) draftPixels[id] = [0, 0, 0, 0];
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
            { method: "POST", body: { id: els.presetSelect.value, layer: 0 } },
            "presetLoad"
          );
          if (Array.isArray(res.pixels)) {
            draftPixels = res.pixels.map((p) => p.slice());
            ctrl.shared.pixels = draftPixels;
            updateKeyboardPixels(els.kbdGrid, draftPixels);
            ctrl.updateInspector(ctrl.shared.selectedLed);
          }
          if (els.actionNotice) {
            els.actionNotice.textContent = `[PRESET] ${res.preset_title || els.presetSelect.value} (${res.tx_packets} tramas)`;
          }
        } catch (err) {
          if (err.name !== "AbortError" && els.actionNotice) {
            els.actionNotice.textContent = `[ERROR] ${err.message}`;
          }
        }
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
  };
})(window);

