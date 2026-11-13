# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 9 files · ~24,767 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 90 nodes · 124 edges · 8 communities (7 shown, 1 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `698e2813`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- probe_xap_readonly.py
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]
- load_config
- WinXapChannel
- 4. Plan de Trabajo en Etapas
- ._io_overlapped
- __init__.py

## God Nodes (most connected - your core abstractions)
1. `WinXapChannel` - 12 edges
2. `load_config()` - 10 edges
3. `enumerate_drop_hid_interfaces()` - 9 edges
4. `collect_telemetry()` - 9 edges
5. `4. Plan de Trabajo en Etapas` - 9 edges
6. `capture_full_backup()` - 8 edges
7. `Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]` - 8 edges
8. `Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)` - 7 edges
9. `read_config_blob()` - 6 edges
10. `main()` - 5 edges

## Surprising Connections (you probably didn't know these)
- `main()` --calls--> `load_config()`  [EXTRACTED]
  scripts/test_env_config.py → src/config.py
- `main()` --calls--> `load_config()`  [EXTRACTED]
  scripts/flash_stock_1_1_0.py → src/config.py
- `capture_full_backup()` --calls--> `enumerate_drop_hid_interfaces()`  [EXTRACTED]
  scripts/backup_keyboard_config.py → scripts/probe_xap_readonly.py
- `main()` --calls--> `collect_telemetry()`  [EXTRACTED]
  scripts/flash_stock_1_1_0.py → scripts/probe_xap_readonly.py
- `capture_full_backup()` --calls--> `format_qmk_version()`  [EXTRACTED]
  scripts/backup_keyboard_config.py → scripts/probe_xap_readonly.py

## Import Cycles
- None detected.

## Communities (8 total, 1 thin omitted)

### Community 0 - "probe_xap_readonly.py"
Cohesion: 0.29
Nodes (10): collect_telemetry(), enumerate_drop_hid_interfaces(), GUID, HIDD_ATTRIBUTES, HIDP_CAPS, main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +…, Lista todas las interfaces HID de Drop presentes en Windows. (+2 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+4 more)

### Community 2 - "Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 5. Bitácora de Progreso, Características y Especificaciones de la Aplicación: (+4 more)

### Community 3 - "load_config"
Cohesion: 0.16
Nodes (17): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+9 more)

### Community 4 - "WinXapChannel"
Cohesion: 0.17
Nodes (12): capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., format_qmk_version(), Canal HID overlapped puro para consultas XAP en Windows. (+4 more)

### Community 5 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.22
Nodes (9): 4. Plan de Trabajo en Etapas, Etapa 1: Creación del Hub Central (`index.html`), Etapa 2: Desacoplamiento, Corrección Técnica y Rediseño del Módulo Piloto, Etapa 3: Integración de Flujo y Actualización del Lanzador (`INICIAR_TESTER.bat`), Etapa 4: Protocolo Estandarizado para Incorporación de Futuros Módulos (1 por sesión), Etapa 5: [Integración Módulo / Proveedor A, ej: NVIDIA NIM] (`nvidia_nim.html`), Etapa 6: [Integración Módulo / Proveedor B, ej: OpenRouter] (`openrouter.html`), Etapa 7 a Etapa N: [Módulos Subsecuentes en Cola de Desarrollo] (+1 more)

### Community 6 - "._io_overlapped"
Cohesion: 0.40
Nodes (3): Array, OVERLAPPED, Envia una trama XAP y devuelve (status, payload) verificando token BE.

## Knowledge Gaps
- **24 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 48 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `WinXapChannel` connect `WinXapChannel` to `probe_xap_readonly.py`, `._io_overlapped`?**
  _High betweenness centrality (0.102) - this node is a cross-community bridge._
- **Why does `collect_telemetry()` connect `probe_xap_readonly.py` to `load_config`, `WinXapChannel`?**
  _High betweenness centrality (0.048) - this node is a cross-community bridge._
- **What connects `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")` to the rest of the system?**
  _24 weakly-connected nodes found - possible documentation gaps or missing edges._