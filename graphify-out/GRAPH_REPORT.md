# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 19 files · ~43,600 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 393 nodes · 916 edges · 13 communities (12 shown, 1 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 55 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `9fdf3274`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- bridge_server.py
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- load_config
- xap_hid.py
- CtrlV2XapClient
- BridgeState
- __init__.py
- test_xap_hid.py
- core.js
- XapTransport
- CtrlBridgeServer
- BridgeRequestHandler

## God Nodes (most connected - your core abstractions)
1. `CtrlV2XapClient` - 54 edges
2. `BridgeState` - 47 edges
3. `RgbaPixel` - 46 edges
4. `CtrlBridgeServer` - 20 edges
5. `FakeXapTransport` - 20 edges
6. `FrameCompositor` - 18 edges
7. `validate_layer()` - 17 edges
8. `BridgeRequestHandler` - 16 edges
9. `WinXapChannel` - 16 edges
10. `initLightingPage()` - 15 edges

## Surprising Connections (you probably didn't know these)
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestBridgeSecurityAndDisconnectedState` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  tests/test_bridge_server.py → src/xap_hid.py
- `TestFrameCompositor` --uses--> `RgbaPixel`  [INFERRED]
  tests/test_compositor.py → src/xap_hid.py

## Import Cycles
- None detected.

## Communities (13 total, 1 thin omitted)

### Community 0 - "bridge_server.py"
Cohesion: 0.09
Nodes (28): main(), Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., run_server(), blend_rgba(), built_in_lighting_presets(), CompositorLayer, FrameCompositor, list_lighting_presets() (+20 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+4 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "load_config"
Cohesion: 0.13
Nodes (18): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+10 more)

### Community 4 - "xap_hid.py"
Cohesion: 0.06
Nodes (40): Array, RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM. (+32 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.07
Nodes (20): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM., Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual., Captura en memoria el estado completo actual del RGBOverlay para poder…, Restaura en RAM una instantanea previa sin tocar EEPROM. (+12 more)

### Community 6 - "BridgeState"
Cohesion: 0.08
Nodes (23): Queue, BridgeState, build_diagnostic_frame(), EventBus, parse_color_input(), Any, Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`., Genera un patron RGB de 119 LEDs en memoria para pruebas RAM o zonas. (+15 more)

### Community 8 - "test_xap_hid.py"
Cohesion: 0.10
Nodes (18): IntEnum, KeyboardRoute, Error base de comunicacion HID/XAP., Error devuelto por el firmware QMK XAP para una ruta especifica., Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig (+10 more)

### Community 9 - "core.js"
Cohesion: 0.14
Nodes (32): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), showBanner() (+24 more)

### Community 10 - "XapTransport"
Cohesion: 0.25
Nodes (3): Protocol, Contrato minimo de transporte XAP sincrono/hilo-seguro., XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.09
Nodes (13): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., CtrlBridgeServer (+5 more)

### Community 12 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

## Knowledge Gaps
- **24 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 134 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `bridge_server.py`, `xap_hid.py`, `BridgeState`, `test_xap_hid.py`, `XapTransport`, `CtrlBridgeServer`?**
  _High betweenness centrality (0.143) - this node is a cross-community bridge._
- **Why does `BridgeState` connect `BridgeState` to `bridge_server.py`, `load_config`, `xap_hid.py`, `CtrlV2XapClient`, `test_xap_hid.py`, `CtrlBridgeServer`?**
  _High betweenness centrality (0.110) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `CtrlV2XapClient` to `bridge_server.py`, `test_xap_hid.py`, `xap_hid.py`, `BridgeState`?**
  _High betweenness centrality (0.102) - this node is a cross-community bridge._
- **Are the 5 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 5 INFERRED edges - model-reasoned connections that need verification._
- **Are the 12 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 12 INFERRED edges - model-reasoned connections that need verification._
- **Are the 8 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 8 INFERRED edges - model-reasoned connections that need verification._
- **Are the 3 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 3 INFERRED edges - model-reasoned connections that need verification._