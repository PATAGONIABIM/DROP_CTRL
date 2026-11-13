# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 34 files · ~74,317 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 748 nodes · 1990 edges · 26 communities (23 shown, 3 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 113 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `3c3f39f9`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- RgbaPixel
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- bridge_server.py
- backup_keyboard_config.py
- CtrlV2XapClient
- BridgeState
- __init__.py
- FakeXapTransport
- apiFetch
- XapTransport
- CtrlBridgeServer
- WinXapChannel
- window_monitor.py
- process_monitor.py
- xap_hid.py
- WhatsappMonitorConfig
- format_qmk_keycode
- BridgeRequestHandler
- test_whatsapp_monitor.py
- ForegroundWindowInfo
- compositor.py
- RgbLayerConfig
- EventBus
- flash_stock_1_1_0.py
- pack_get_multiple_overlay_leds

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 127 edges
2. `RgbaPixel` - 78 edges
3. `CtrlV2XapClient` - 73 edges
4. `CtrlBridgeServer` - 38 edges
5. `FakeXapTransport` - 32 edges
6. `ForegroundWindowInfo` - 30 edges
7. `validate_layer()` - 24 edges
8. `apiFetch()` - 24 edges
9. `initLightingPage()` - 24 edges
10. `WhatsappMonitorConfig` - 23 edges

## Surprising Connections (you probably didn't know these)
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestMultiLayerApiAndKeymap` --uses--> `BridgeState`  [INFERRED]
  tests/test_layers.py → src/bridge_server.py
- `TestStage5HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_process_monitor.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (26 total, 3 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.06
Nodes (30): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), blend_rgba(), CompositorLayer, FrameCompositor (+22 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.12
Nodes (15): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+7 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "bridge_server.py"
Cohesion: 0.14
Nodes (19): main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, main(), Path, Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Lee el token opcional LOCAL_NOTIFY_TOKEN sin exponerlo en AppConfig., read_local_notify_token(), run_server() (+11 more)

### Community 4 - "backup_keyboard_config.py"
Cohesion: 0.19
Nodes (9): RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., format_qmk_version() (+1 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.09
Nodes (17): http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en vivo (solo RAM, 0 EEPROM) para Etapa 6 sobre Drop CTRL v2 +…, CtrlV2XapClient, OverlaySnapshot, Any (+9 more)

### Community 6 - "BridgeState"
Cohesion: 0.07
Nodes (26): BridgeState, build_diagnostic_frame(), parse_color_input(), Any, Persiste manualmente RGBOverlay (3817 B) en EEPROM solo bajo confirmacion…, Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y…, Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor., Recompone capas activas y sincroniza el frame final en RAM (capa base 0) sin… (+18 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.19
Nodes (10): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, FakeXapTransport, Pruebas unitarias offline para `src/xap_hid.py` (protocolo HID/XAP y… (+2 more)

### Community 9 - "apiFetch"
Cohesion: 0.07
Nodes (72): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), showBanner() (+64 more)

### Community 10 - "XapTransport"
Cohesion: 0.20
Nodes (5): Protocol, Error devuelto por el firmware QMK XAP para una ruta especifica., Contrato minimo de transporte XAP sincrono/hilo-seguro., XapCommandError, XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.06
Nodes (25): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+17 more)

### Community 12 - "WinXapChannel"
Cohesion: 0.15
Nodes (8): Array, _OVERLAPPED, El teclado se desconecto o la interfaz HID se invalido durante I/O., Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel, XapDisconnectedError

### Community 13 - "window_monitor.py"
Cohesion: 0.11
Nodes (27): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any, Path (+19 more)

### Community 14 - "process_monitor.py"
Cohesion: 0.05
Nodes (39): ActionDialogInfo, AlertEvent, default_process_alert_rules(), enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), load_process_alerts_store(), _matches_process_pattern(), _matches_title_pattern() (+31 more)

### Community 15 - "xap_hid.py"
Cohesion: 0.20
Nodes (15): main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +…, collect_telemetry(), enumerate_drop_hid_interfaces(), find_drop_xap_interface(), _GUID, _HIDD_ATTRIBUTES, _HIDP_CAPS (+7 more)

### Community 16 - "WhatsappMonitorConfig"
Cohesion: 0.08
Nodes (19): Popen, _matches_aumid(), _parse_rgba(), Any, Configuracion persistente del indicador LED para WhatsApp Desktop (solo…, Genera la mascara RGBA (alpha=0 en LEDs no asignados) para capa `whatsapp`…, Subproceso persistente hidden de Windows PowerShell para WinRT…, Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer… (+11 more)

### Community 18 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 19 - "test_whatsapp_monitor.py"
Cohesion: 0.14
Nodes (21): Connection, get_wpn_database_path(), is_whatsapp_window(), list_whatsapp_handlers_sqlite_ro(), load_whatsapp_config_store(), _open_sqlite_readonly(), Path, query_whatsapp_sqlite_ro() (+13 more)

### Community 20 - "ForegroundWindowInfo"
Cohesion: 0.14
Nodes (7): ForegroundWindowInfo, Evalua si esta regla habilitada aplica a `info`., Observador de foco de ventana (SetWinEventHook + respaldo de titulo ligero)., Toma una instantanea unica e invoca `on_change` solo si hubo cambio., Hilo dedicado con `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` y pump Win32., Instantanea inmutable de la ventana que posee el foco en el sistema., WindowMonitor

### Community 21 - "compositor.py"
Cohesion: 0.23
Nodes (14): built_in_lighting_presets(), list_lighting_presets(), load_lighting_preset(), Any, Path, Compositor multicapa RGBA, control de brillo lineal 255 PWM y guardia de…, Catalogo base de presets seguros listos para probar sin hardware previo., Enumera presets incorporados y guardados en disco (`profiles/lighting_*.json`). (+6 more)

### Community 22 - "RgbLayerConfig"
Cohesion: 0.18
Nodes (5): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig, TestXapHidModelsAndPackets

### Community 23 - "EventBus"
Cohesion: 0.29
Nodes (3): Queue, EventBus, Difusor pub/sub hilo-seguro basado en colas por cliente SSE.

### Community 24 - "flash_stock_1_1_0.py"
Cohesion: 0.43
Nodes (6): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file()

## Knowledge Gaps
- **27 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+22 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 233 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `RgbaPixel`, `bridge_server.py`, `CtrlV2XapClient`, `FakeXapTransport`, `CtrlBridgeServer`, `WinXapChannel`, `window_monitor.py`, `process_monitor.py`, `WhatsappMonitorConfig`, `test_whatsapp_monitor.py`, `ForegroundWindowInfo`, `compositor.py`, `RgbLayerConfig`?**
  _High betweenness centrality (0.205) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `bridge_server.py`, `CtrlV2XapClient`, `BridgeState`, `FakeXapTransport`, `CtrlBridgeServer`, `window_monitor.py`, `process_monitor.py`, `xap_hid.py`, `WhatsappMonitorConfig`, `test_whatsapp_monitor.py`, `compositor.py`, `RgbLayerConfig`?**
  _High betweenness centrality (0.109) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `bridge_server.py`, `backup_keyboard_config.py`, `BridgeState`, `FakeXapTransport`, `XapTransport`, `CtrlBridgeServer`, `window_monitor.py`, `process_monitor.py`, `xap_hid.py`, `WhatsappMonitorConfig`, `test_whatsapp_monitor.py`, `compositor.py`, `RgbLayerConfig`?**
  _High betweenness centrality (0.095) - this node is a cross-community bridge._
- **Are the 28 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 28 INFERRED edges - model-reasoned connections that need verification._
- **Are the 17 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 17 INFERRED edges - model-reasoned connections that need verification._
- **Are the 9 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 9 INFERRED edges - model-reasoned connections that need verification._
- **Are the 7 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 7 INFERRED edges - model-reasoned connections that need verification._