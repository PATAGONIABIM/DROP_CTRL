# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 16 files · ~36,622 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 317 nodes · 707 edges · 13 communities (12 shown, 1 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 43 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `13fc0741`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- RgbaPixel
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- bridge_server.py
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
1. `CtrlV2XapClient` - 51 edges
2. `BridgeState` - 35 edges
3. `RgbaPixel` - 32 edges
4. `validate_layer()` - 17 edges
5. `FakeXapTransport` - 17 edges
6. `BridgeRequestHandler` - 16 edges
7. `WinXapChannel` - 16 edges
8. `CtrlBridgeServer` - 15 edges
9. `RgbMatrixConfig` - 14 edges
10. `load_config()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeSecurityAndDisconnectedState` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  tests/test_bridge_server.py → src/xap_hid.py
- `FakeXapTransport` --uses--> `RgbaPixel`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py

## Import Cycles
- None detected.

## Communities (13 total, 1 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.10
Nodes (23): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, build_diagnostic_frame(), parse_color_input(), Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`., Genera un patron RGB de 119 LEDs en memoria para pruebas RAM o zonas. (+15 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+4 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "bridge_server.py"
Cohesion: 0.11
Nodes (23): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+15 more)

### Community 4 - "xap_hid.py"
Cohesion: 0.08
Nodes (31): Array, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., main() (+23 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.11
Nodes (10): CtrlV2XapClient, OverlaySnapshot, Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM., Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual., Captura en memoria el estado completo actual del RGBOverlay para poder…, Restaura en RAM una instantanea previa sin tocar EEPROM., Instantanea completa en RAM del estado RGBOverlay para restauracion segura., Cliente XAP de alto nivel para Drop CTRL v2 con operaciones seguras en RAM. (+2 more)

### Community 6 - "BridgeState"
Cohesion: 0.13
Nodes (12): Any, Queue, BridgeState, EventBus, Difusor pub/sub hilo-seguro basado en colas por cliente SSE., Estado compartido del teclado Drop CTRL v2, overlay en RAM y log SSE., Consulta estado HID/XAP de forma segura ante desconexiones o bootloader., Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM. (+4 more)

### Community 8 - "test_xap_hid.py"
Cohesion: 0.09
Nodes (21): IntEnum, RuntimeError, KeyboardRoute, Error base de comunicacion HID/XAP., No se encontro la interfaz XAP del Drop CTRL v2., Error devuelto por el firmware QMK XAP para una ruta especifica., Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`). (+13 more)

### Community 9 - "core.js"
Cohesion: 0.21
Nodes (19): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), formatPixelCss(), highlightSelectedLed(), initHubPage(), applyStatus() (+11 more)

### Community 10 - "XapTransport"
Cohesion: 0.25
Nodes (3): Protocol, Contrato minimo de transporte XAP sincrono/hilo-seguro., XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.14
Nodes (7): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, CtrlBridgeServer, Servidor ThreadingHTTPServer en loopback con bus SSE y poller HID., TestBridgeSecurityAndDisconnectedState, TestBridgeServer, ThreadingHTTPServer

### Community 12 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

## Knowledge Gaps
- **24 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 115 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `bridge_server.py`, `xap_hid.py`, `BridgeState`, `test_xap_hid.py`, `XapTransport`, `CtrlBridgeServer`?**
  _High betweenness centrality (0.166) - this node is a cross-community bridge._
- **Why does `BridgeState` connect `BridgeState` to `RgbaPixel`, `bridge_server.py`, `xap_hid.py`, `CtrlV2XapClient`, `test_xap_hid.py`, `CtrlBridgeServer`?**
  _High betweenness centrality (0.085) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `bridge_server.py`, `xap_hid.py`, `CtrlV2XapClient`, `BridgeState`, `test_xap_hid.py`?**
  _High betweenness centrality (0.073) - this node is a cross-community bridge._
- **Are the 4 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `BridgeState` (e.g. with `AppConfig` and `CtrlV2XapClient`) actually correct?**
  _`BridgeState` has 10 INFERRED edges - model-reasoned connections that need verification._
- **Are the 4 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `FakeXapTransport`) actually correct?**
  _`RgbaPixel` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 8 inferred relationships involving `FakeXapTransport` (e.g. with `TestBridgeServer` and `KeyboardRoute`) actually correct?**
  _`FakeXapTransport` has 8 INFERRED edges - model-reasoned connections that need verification._