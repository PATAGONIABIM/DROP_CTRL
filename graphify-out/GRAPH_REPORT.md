# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 12 files · ~28,799 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 215 nodes · 433 edges · 11 communities (10 shown, 1 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 19 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `3f035fe2`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- RgbaPixel
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- load_config
- xap_hid.py
- CtrlV2XapClient
- WinXapChannel
- __init__.py
- test_xap_hid.py
- RgbLayerConfig
- XapTransport

## God Nodes (most connected - your core abstractions)
1. `CtrlV2XapClient` - 43 edges
2. `RgbaPixel` - 27 edges
3. `WinXapChannel` - 16 edges
4. `FakeXapTransport` - 14 edges
5. `validate_layer()` - 13 edges
6. `TestCtrlV2XapClient` - 13 edges
7. `collect_telemetry()` - 12 edges
8. `RgbMatrixConfig` - 11 edges
9. `RgbLayerConfig` - 11 edges
10. `enumerate_drop_hid_interfaces()` - 11 edges

## Surprising Connections (you probably didn't know these)
- `FakeXapTransport` --uses--> `RgbaPixel`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py
- `TestCtrlV2XapClient` --uses--> `RgbaPixel`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py
- `FakeXapTransport` --uses--> `RgbMatrixConfig`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py
- `TestXapHidModelsAndPackets` --uses--> `RgbMatrixConfig`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py
- `FakeXapTransport` --uses--> `RgbLayerConfig`  [INFERRED]
  tests/test_xap_hid.py → src/xap_hid.py

## Import Cycles
- None detected.

## Communities (11 total, 1 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.10
Nodes (19): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, compute_frame_power_ratio(), pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), No se encontro la interfaz XAP del Drop CTRL v2. (+11 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+4 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "load_config"
Cohesion: 0.23
Nodes (11): main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, AppConfig, load_config(), parse_env_file(), _parse_int(), Path, Configuracion central compartida y constantes de hardware Drop CTRL v2. (+3 more)

### Community 4 - "xap_hid.py"
Cohesion: 0.10
Nodes (29): capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., find_uf2_drive(), main() (+21 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.11
Nodes (11): CtrlV2XapClient, OverlaySnapshot, Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM., Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual., Captura en memoria el estado completo actual del RGBOverlay para poder…, Restaura en RAM una instantanea previa sin tocar EEPROM., Instantanea completa en RAM del estado RGBOverlay para restauracion segura., Cliente XAP de alto nivel para Drop CTRL v2 con operaciones seguras en RAM. (+3 more)

### Community 6 - "WinXapChannel"
Cohesion: 0.15
Nodes (8): Array, _OVERLAPPED, El teclado se desconecto o la interfaz HID se invalido durante I/O., Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel, XapDisconnectedError

### Community 8 - "test_xap_hid.py"
Cohesion: 0.17
Nodes (14): IntEnum, RuntimeError, KeyboardRoute, Error base de comunicacion HID/XAP., Error devuelto por el firmware QMK XAP para una ruta especifica., RgbMatrixRoute, XapCommandError, XapHidError (+6 more)

### Community 9 - "RgbLayerConfig"
Cohesion: 0.20
Nodes (4): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig

### Community 10 - "XapTransport"
Cohesion: 0.25
Nodes (3): Protocol, Contrato minimo de transporte XAP sincrono/hilo-seguro., XapTransport

## Knowledge Gaps
- **24 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 88 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `xap_hid.py`, `test_xap_hid.py`, `RgbLayerConfig`, `XapTransport`?**
  _High betweenness centrality (0.194) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `test_xap_hid.py`, `xap_hid.py`, `CtrlV2XapClient`?**
  _High betweenness centrality (0.087) - this node is a cross-community bridge._
- **Why does `WinXapChannel` connect `WinXapChannel` to `xap_hid.py`, `CtrlV2XapClient`?**
  _High betweenness centrality (0.083) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `RgbaPixel` (e.g. with `FakeXapTransport` and `TestCtrlV2XapClient`) actually correct?**
  _`RgbaPixel` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Are the 7 inferred relationships involving `FakeXapTransport` (e.g. with `KeyboardRoute` and `RgbaPixel`) actually correct?**
  _`FakeXapTransport` has 7 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")` to the rest of the system?**
  _24 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `RgbaPixel` be split into smaller, more focused modules?**
  _Cohesion score 0.09841269841269841 - nodes in this community are weakly interconnected._