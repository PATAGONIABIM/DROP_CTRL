# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 25 files · ~55,936 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 537 nodes · 1388 edges · 18 communities (16 shown, 2 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 77 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `165986c6`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- RgbaPixel
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- .__init__
- collect_telemetry
- CtrlV2XapClient
- BridgeState
- __init__.py
- FakeXapTransport
- initLightingPage
- XapTransport
- CtrlBridgeServer
- BridgeRequestHandler
- bridge_server.py
- RgbLayerConfig
- xap_hid.py
- TestMultiLayerApiAndKeymap
- test_layers.py

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 86 edges
2. `CtrlV2XapClient` - 63 edges
3. `RgbaPixel` - 61 edges
4. `CtrlBridgeServer` - 28 edges
5. `FakeXapTransport` - 26 edges
6. `ForegroundWindowInfo` - 24 edges
7. `validate_layer()` - 24 edges
8. `initLightingPage()` - 24 edges
9. `FrameCompositor` - 19 edges
10. `WindowRule` - 19 edges

## Surprising Connections (you probably didn't know these)
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestMultiLayerApiAndKeymap` --uses--> `BridgeState`  [INFERRED]
  tests/test_layers.py → src/bridge_server.py
- `TestStage4HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_window_monitor.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (18 total, 2 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.06
Nodes (42): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, build_diagnostic_frame(), Genera un patron RGB de 119 LEDs en memoria para pruebas RAM o zonas., apply_brightness_and_budget(), blend_rgba() (+34 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.14
Nodes (13): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+5 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - ".__init__"
Cohesion: 0.08
Nodes (25): Queue, find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main() (+17 more)

### Community 4 - "collect_telemetry"
Cohesion: 0.18
Nodes (15): RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., main() (+7 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.07
Nodes (19): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido. (+11 more)

### Community 6 - "BridgeState"
Cohesion: 0.09
Nodes (20): BridgeState, parse_color_input(), Any, Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y…, Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor., Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`., Recompone capas activas y sincroniza el frame final en RAM (capa base 0) sin…, Previsualiza una regla en la capa `app_profile` en RAM sin escribir EEPROM. (+12 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.21
Nodes (10): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, FakeXapTransport, Pruebas unitarias offline para `src/xap_hid.py` (protocolo HID/XAP y… (+2 more)

### Community 9 - "initLightingPage"
Cohesion: 0.10
Nodes (53): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), showBanner() (+45 more)

### Community 10 - "XapTransport"
Cohesion: 0.20
Nodes (5): Protocol, Error devuelto por el firmware QMK XAP para una ruta especifica., Contrato minimo de transporte XAP sincrono/hilo-seguro., XapCommandError, XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.07
Nodes (19): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+11 more)

### Community 12 - "BridgeRequestHandler"
Cohesion: 0.10
Nodes (12): Array, BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`., _OVERLAPPED, El teclado se desconecto o la interfaz HID se invalido durante I/O., Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows. (+4 more)

### Community 13 - "bridge_server.py"
Cohesion: 0.08
Nodes (36): main(), Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., run_server(), Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32() (+28 more)

### Community 14 - "RgbLayerConfig"
Cohesion: 0.16
Nodes (5): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig, TestXapHidModelsAndPackets

### Community 15 - "xap_hid.py"
Cohesion: 0.31
Nodes (9): enumerate_drop_hid_interfaces(), find_drop_xap_interface(), _GUID, _HIDD_ATTRIBUTES, _HIDP_CAPS, Driver HID/XAP en Python estandar + ctypes Win32 para Drop CTRL v2 (STM32F303)., Lista todas las interfaces HID de Drop conectadas actualmente en Windows., Busca la interfaz HID XAP mi_02 activa del Drop CTRL v2. (+1 more)

### Community 17 - "test_layers.py"
Cohesion: 0.40
Nodes (3): format_qmk_keycode(), Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…

## Knowledge Gaps
- **25 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+20 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 174 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `RgbaPixel`, `.__init__`, `CtrlV2XapClient`, `FakeXapTransport`, `CtrlBridgeServer`, `BridgeRequestHandler`, `bridge_server.py`, `RgbLayerConfig`, `TestMultiLayerApiAndKeymap`, `test_layers.py`?**
  _High betweenness centrality (0.166) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `.__init__`, `collect_telemetry`, `BridgeState`, `FakeXapTransport`, `XapTransport`, `CtrlBridgeServer`, `bridge_server.py`, `xap_hid.py`, `TestMultiLayerApiAndKeymap`, `test_layers.py`?**
  _High betweenness centrality (0.120) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `CtrlV2XapClient`, `BridgeState`, `FakeXapTransport`, `CtrlBridgeServer`, `bridge_server.py`, `RgbLayerConfig`, `xap_hid.py`, `TestMultiLayerApiAndKeymap`, `test_layers.py`?**
  _High betweenness centrality (0.104) - this node is a cross-community bridge._
- **Are the 18 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 18 INFERRED edges - model-reasoned connections that need verification._
- **Are the 7 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 7 INFERRED edges - model-reasoned connections that need verification._
- **Are the 12 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 12 INFERRED edges - model-reasoned connections that need verification._
- **Are the 5 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 5 INFERRED edges - model-reasoned connections that need verification._