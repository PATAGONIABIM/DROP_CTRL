# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 30 files · ~66,583 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 648 nodes · 1703 edges · 20 communities (17 shown, 3 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 96 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `bef0aa6c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- RgbaPixel
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- load_config
- collect_telemetry
- CtrlV2XapClient
- BridgeState
- __init__.py
- FakeXapTransport
- initLightingPage
- XapTransport
- CtrlBridgeServer
- WinXapChannel
- ForegroundWindowInfo
- bridge_server.py
- xap_hid.py
- TestMultiLayerApiAndKeymap
- format_qmk_keycode
- BridgeRequestHandler
- XapHidError

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 111 edges
2. `RgbaPixel` - 69 edges
3. `CtrlV2XapClient` - 68 edges
4. `CtrlBridgeServer` - 33 edges
5. `FakeXapTransport` - 29 edges
6. `ForegroundWindowInfo` - 25 edges
7. `validate_layer()` - 24 edges
8. `initLightingPage()` - 24 edges
9. `ProcessMonitor` - 21 edges
10. `apiFetch()` - 21 edges

## Surprising Connections (you probably didn't know these)
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestMultiLayerApiAndKeymap` --uses--> `BridgeState`  [INFERRED]
  tests/test_layers.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (20 total, 3 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.07
Nodes (37): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), blend_rgba(), built_in_lighting_presets(), CompositorLayer (+29 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.13
Nodes (14): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+6 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "load_config"
Cohesion: 0.12
Nodes (20): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+12 more)

### Community 4 - "collect_telemetry"
Cohesion: 0.18
Nodes (14): capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +… (+6 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.06
Nodes (24): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido. (+16 more)

### Community 6 - "BridgeState"
Cohesion: 0.07
Nodes (22): BridgeState, build_diagnostic_frame(), parse_color_input(), Any, Persiste manualmente RGBOverlay (3817 B) en EEPROM solo bajo confirmacion…, Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y…, Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor., Recompone capas activas y sincroniza el frame final en RAM (capa base 0) sin… (+14 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.17
Nodes (11): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, FakeXapTransport (+3 more)

### Community 9 - "initLightingPage"
Cohesion: 0.08
Nodes (63): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), showBanner() (+55 more)

### Community 10 - "XapTransport"
Cohesion: 0.25
Nodes (3): Protocol, Contrato minimo de transporte XAP sincrono/hilo-seguro., XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.06
Nodes (24): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+16 more)

### Community 12 - "WinXapChannel"
Cohesion: 0.17
Nodes (8): Array, _OVERLAPPED, El teclado se desconecto o la interfaz HID se invalido durante I/O., Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel, XapDisconnectedError

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.06
Nodes (35): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any (+27 more)

### Community 14 - "bridge_server.py"
Cohesion: 0.05
Nodes (44): Queue, EventBus, main(), Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Difusor pub/sub hilo-seguro basado en colas por cliente SSE., run_server(), ActionDialogInfo, AlertEvent (+36 more)

### Community 15 - "xap_hid.py"
Cohesion: 0.24
Nodes (11): enumerate_drop_hid_interfaces(), find_drop_xap_interface(), get_physical_layout(), _GUID, _HIDD_ATTRIBUTES, _HIDP_CAPS, Driver HID/XAP en Python estandar + ctypes Win32 para Drop CTRL v2 (STM32F303)., Devuelve geometria normalizada en unidades clave para los 119 LEDs en UI. (+3 more)

### Community 18 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 19 - "XapHidError"
Cohesion: 0.29
Nodes (7): RuntimeError, Error base de comunicacion HID/XAP., No se encontro la interfaz XAP del Drop CTRL v2., Error devuelto por el firmware QMK XAP para una ruta especifica., XapCommandError, XapDeviceNotFoundError, XapHidError

## Knowledge Gaps
- **26 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+21 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 205 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `RgbaPixel`, `load_config`, `CtrlV2XapClient`, `FakeXapTransport`, `CtrlBridgeServer`, `WinXapChannel`, `ForegroundWindowInfo`, `bridge_server.py`, `TestMultiLayerApiAndKeymap`, `XapHidError`?**
  _High betweenness centrality (0.195) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `collect_telemetry`, `BridgeState`, `FakeXapTransport`, `XapTransport`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `bridge_server.py`, `xap_hid.py`, `TestMultiLayerApiAndKeymap`?**
  _High betweenness centrality (0.105) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `CtrlV2XapClient`, `BridgeState`, `FakeXapTransport`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `bridge_server.py`, `xap_hid.py`, `TestMultiLayerApiAndKeymap`?**
  _High betweenness centrality (0.105) - this node is a cross-community bridge._
- **Are the 24 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 24 INFERRED edges - model-reasoned connections that need verification._
- **Are the 14 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 14 INFERRED edges - model-reasoned connections that need verification._
- **Are the 8 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 8 INFERRED edges - model-reasoned connections that need verification._
- **Are the 6 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 6 INFERRED edges - model-reasoned connections that need verification._