# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 7 files · ~7,895 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 83 nodes · 106 edges · 8 communities (7 shown, 1 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- probe_xap_readonly.py
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]
- load_config
- WinXapChannel
- 4. Plan de Trabajo en Etapas
- flash_stock_1_1_0.py
- __init__.py

## God Nodes (most connected - your core abstractions)
1. `WinXapChannel` - 10 edges
2. `load_config()` - 10 edges
3. `collect_telemetry()` - 9 edges
4. `4. Plan de Trabajo en Etapas` - 9 edges
5. `Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]` - 8 edges
6. `enumerate_drop_hid_interfaces()` - 7 edges
7. `Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)` - 7 edges
8. `main()` - 5 edges
9. `find_uf2_drive()` - 4 edges
10. `read_config_blob()` - 4 edges

## Surprising Connections (you probably didn't know these)
- `main()` --calls--> `load_config()`  [EXTRACTED]
  scripts/flash_stock_1_1_0.py → src/config.py
- `main()` --calls--> `load_config()`  [EXTRACTED]
  scripts/test_env_config.py → src/config.py
- `main()` --calls--> `collect_telemetry()`  [EXTRACTED]
  scripts/flash_stock_1_1_0.py → scripts/probe_xap_readonly.py

## Import Cycles
- None detected.

## Communities (8 total, 1 thin omitted)

### Community 0 - "probe_xap_readonly.py"
Cohesion: 0.21
Nodes (14): collect_telemetry(), enumerate_drop_hid_interfaces(), format_qmk_version(), GUID, HIDD_ATTRIBUTES, HIDP_CAPS, main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +… (+6 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+4 more)

### Community 2 - "Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]"
Cohesion: 0.15
Nodes (12): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 5. Bitácora de Progreso, Características y Especificaciones de la Aplicación: (+4 more)

### Community 3 - "load_config"
Cohesion: 0.23
Nodes (11): main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, AppConfig, load_config(), parse_env_file(), _parse_int(), Path, Configuracion central compartida y constantes de hardware Drop CTRL v2. (+3 more)

### Community 4 - "WinXapChannel"
Cohesion: 0.22
Nodes (5): Array, OVERLAPPED, Canal HID overlapped puro para consultas XAP en Windows., Envia una trama XAP y devuelve (status, payload) verificando token BE., WinXapChannel

### Community 5 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.22
Nodes (9): 4. Plan de Trabajo en Etapas, Etapa 1: Creación del Hub Central (`index.html`), Etapa 2: Desacoplamiento, Corrección Técnica y Rediseño del Módulo Piloto, Etapa 3: Integración de Flujo y Actualización del Lanzador (`INICIAR_TESTER.bat`), Etapa 4: Protocolo Estandarizado para Incorporación de Futuros Módulos (1 por sesión), Etapa 5: [Integración Módulo / Proveedor A, ej: NVIDIA NIM] (`nvidia_nim.html`), Etapa 6: [Integración Módulo / Proveedor B, ej: OpenRouter] (`openrouter.html`), Etapa 7 a Etapa N: [Módulos Subsecuentes en Cola de Desarrollo] (+1 more)

### Community 6 - "flash_stock_1_1_0.py"
Cohesion: 0.43
Nodes (6): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file()

## Knowledge Gaps
- **24 isolated node(s):** `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")`, `1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas`, `2. Hallazgos Importantes` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 45 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `WinXapChannel` connect `WinXapChannel` to `probe_xap_readonly.py`?**
  _High betweenness centrality (0.098) - this node is a cross-community bridge._
- **Why does `collect_telemetry()` connect `probe_xap_readonly.py` to `WinXapChannel`, `flash_stock_1_1_0.py`?**
  _High betweenness centrality (0.056) - this node is a cross-community bridge._
- **Why does `Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]` connect `Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]` to `4. Plan de Trabajo en Etapas`?**
  _High betweenness centrality (0.050) - this node is a cross-community bridge._
- **What connects `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial`, `1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")` to the rest of the system?**
  _24 weakly-connected nodes found - possible documentation gaps or missing edges._