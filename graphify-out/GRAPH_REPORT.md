# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 39 files · ~80,251 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 837 nodes · 2187 edges · 33 communities (29 shown, 3 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 124 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `6f6da3fe`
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
- read_config_blob
- CtrlBridgeServer
- WinXapChannel
- ForegroundWindowInfo
- process_monitor.py
- xap_hid.py
- WhatsappMonitor
- UsbDeviceWatcher
- BridgeRequestHandler
- test_whatsapp_monitor.py
- test_etapa7_e2e.py
- ProcessMonitor
- ProcessAlertRule
- Any
- flash_stock_1_1_0.py
- whatsapp_monitor.py
- XapDisconnectedError
- WinRtNotificationWorker
- collect_telemetry
- TestStage6HttpAndCompositorIntegration
- .setUp
- _parse_rgba

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 140 edges
2. `RgbaPixel` - 82 edges
3. `CtrlV2XapClient` - 80 edges
4. `CtrlBridgeServer` - 45 edges
5. `FakeXapTransport` - 34 edges
6. `ForegroundWindowInfo` - 30 edges
7. `apiFetch()` - 25 edges
8. `validate_layer()` - 24 edges
9. `initLightingPage()` - 24 edges
10. `WhatsappNotificationSnapshot` - 23 edges

## Surprising Connections (you probably didn't know these)
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestStage7FullE2EReconnectAndShutdown` --uses--> `BridgeState`  [INFERRED]
  tests/test_etapa7_e2e.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (33 total, 3 thin omitted)

### Community 0 - "RgbaPixel"
Cohesion: 0.07
Nodes (38): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), blend_rgba(), built_in_lighting_presets(), CompositorLayer (+30 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.12
Nodes (16): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+8 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "bridge_server.py"
Cohesion: 0.09
Nodes (21): Queue, main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, _configure_stdio_streams(), EventBus, Path, Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Lee el token opcional LOCAL_NOTIFY_TOKEN sin exponerlo en AppConfig. (+13 more)

### Community 4 - "backup_keyboard_config.py"
Cohesion: 0.32
Nodes (7): RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM.

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.05
Nodes (24): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido. (+16 more)

### Community 6 - "BridgeState"
Cohesion: 0.06
Nodes (29): BridgeState, build_diagnostic_frame(), parse_color_input(), Any, Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM., Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom`…, Estado actual del compositor multicapa RGBA, energia USB y presets., Actualiza modo ESTANDAR/BOOST, presupuesto USB y ganancia maestra en RAM. (+21 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.06
Nodes (17): IntEnum, format_qmk_keycode(), KeyboardRoute, Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y… (+9 more)

### Community 9 - "apiFetch"
Cohesion: 0.07
Nodes (73): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), reconnectUsb() (+65 more)

### Community 10 - "read_config_blob"
Cohesion: 0.18
Nodes (7): Protocol, Error devuelto por el firmware QMK XAP para una ruta especifica., Contrato minimo de transporte XAP sincrono/hilo-seguro., Descarga y descomprime el JSON ConfigBlob desde QMK XAP (`0x01, 0x05/0x06`)., read_config_blob(), XapCommandError, XapTransport

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.08
Nodes (31): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+23 more)

### Community 12 - "WinXapChannel"
Cohesion: 0.19
Nodes (6): Array, _OVERLAPPED, Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.07
Nodes (34): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any (+26 more)

### Community 14 - "process_monitor.py"
Cohesion: 0.19
Nodes (14): ActionDialogInfo, enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), _PROCESSENTRY32W, query_process_exit_code_win32(), Monitor de procesos finalizados, dialogos de accion requerida y alertas webhook…, Instantanea de un proceso activo del sistema operativo., Ventana o cuadro de dialogo visible susceptible de requerir accion del usuario. (+6 more)

### Community 15 - "xap_hid.py"
Cohesion: 0.31
Nodes (9): enumerate_drop_hid_interfaces(), find_drop_xap_interface(), _GUID, _HIDD_ATTRIBUTES, _HIDP_CAPS, Driver HID/XAP en Python estandar + ctypes Win32 para Drop CTRL v2 (STM32F303)., Lista todas las interfaces HID de Drop conectadas actualmente en Windows., Busca la interfaz HID XAP mi_02 activa del Drop CTRL v2. (+1 more)

### Community 16 - "WhatsappMonitor"
Cohesion: 0.20
Nodes (6): Any, Observador no intrusivo de avisos pendientes de WhatsApp en capa `whatsapp`…, Consulta WinRT (primario) o SQLite RO (fallback automatico cuando WinRT…, Consulta notificaciones reales sin leer contenido e informa si cambio el estado…, _utc_now_iso(), WhatsappMonitor

### Community 17 - "UsbDeviceWatcher"
Cohesion: 0.06
Nodes (29): main(), run_server(), _DEV_BROADCAST_DEVICEINTERFACE_W, _GUID, Any, Event, Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de…, Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con… (+21 more)

### Community 18 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 19 - "test_whatsapp_monitor.py"
Cohesion: 0.22
Nodes (11): is_whatsapp_window(), load_whatsapp_config_store(), Configuracion persistente del indicador LED para WhatsApp Desktop (solo…, Carga `profiles/whatsapp_config.json` o crea la configuracion inicial segura., Guarda unicamente preferencias visuales/AUMID (cero mensajes) en…, Detecta si el foco activo pertenece a WhatsApp Desktop (UWP o Win32)., save_whatsapp_config_store(), WhatsappMonitorConfig (+3 more)

### Community 20 - "test_etapa7_e2e.py"
Cohesion: 0.13
Nodes (7): _is_bridge_already_running(), Configuracion central compartida y constantes de hardware Drop CTRL v2., Metadatos anonimizados de notificaciones pendientes (sin cuerpos de chat ni…, WhatsappNotificationSnapshot, Pruebas unitarias e integracion E2E para Etapa 7 (Bandeja, USB Watcher,…, TestStage7FullE2EReconnectAndShutdown, TestStage7LauncherScriptsAndDecoupling

### Community 21 - "ProcessMonitor"
Cohesion: 0.14
Nodes (6): AlertEvent, ProcessMonitor, Evento de alerta activo o historico proyectable sobre la capa `alert` (119…, Observador en segundo plano de procesos finalizados y dialogos que requieren…, Sincroniza la linea base de procesos activos sin disparar falsas salidas…, Ejecuta un ciclo de deteccion de procesos terminados, dialogos y expiracion TTL.

### Community 22 - "ProcessAlertRule"
Cohesion: 0.17
Nodes (12): default_process_alert_rules(), load_process_alerts_store(), _matches_process_pattern(), _matches_title_pattern(), ProcessAlertRule, Path, Regla declarativa para disparar alertas visuales en la capa `alert` (prioridad…, Catalogo inicial de reglas para procesos finalizados, dialogos modales y… (+4 more)

### Community 23 - "Any"
Cohesion: 0.15
Nodes (6): _parse_rgba(), Any, _query_exe_path_win32(), Vigilancia puntual (one-shot) de un proceso o PID activo hasta su finalizacion., Genera los 119 pixeles RGBA de la capa `alert` (alpha=0 donde no pinta)., WatchedProcessTarget

### Community 24 - "flash_stock_1_1_0.py"
Cohesion: 0.43
Nodes (6): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file()

### Community 25 - "whatsapp_monitor.py"
Cohesion: 0.29
Nodes (11): Connection, get_wpn_database_path(), list_whatsapp_handlers_sqlite_ro(), _matches_aumid(), _open_sqlite_readonly(), Path, query_whatsapp_sqlite_ro(), Monitor nativo de WhatsApp Desktop via WinRT UserNotificationListener con… (+3 more)

### Community 26 - "XapDisconnectedError"
Cohesion: 0.22
Nodes (4): El teclado se desconecto o la interfaz HID se invalido durante I/O., XapDisconnectedError, DisconnectableFakeTransport, Simulador XAP que emula desconexion USB y perdida de RAM del teclado al…

### Community 27 - "WinRtNotificationWorker"
Cohesion: 0.28
Nodes (4): Popen, Subproceso persistente hidden de Windows PowerShell para WinRT…, Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer…, WinRtNotificationWorker

### Community 28 - "collect_telemetry"
Cohesion: 0.38
Nodes (6): main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +…, collect_telemetry(), format_qmk_version(), Recopila telemetria completa read-only del teclado Drop CTRL v2., Convierte uint32 BCD little-endian QMK a cadena semver X.Y.Z.

### Community 30 - ".setUp"
Cohesion: 0.50
Nodes (3): _create_synthetic_wpn_db(), Path, Crea un wpndatabase.db sintetico con payloads secretos para validar privacidad…

## Knowledge Gaps
- **31 isolated node(s):** `_GUID`, `_NOTIFYICONDATAW`, `_BITMAPINFOHEADER`, `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial` (+26 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 266 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `RgbaPixel`, `bridge_server.py`, `CtrlV2XapClient`, `FakeXapTransport`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `process_monitor.py`, `WhatsappMonitor`, `UsbDeviceWatcher`, `test_whatsapp_monitor.py`, `test_etapa7_e2e.py`, `ProcessMonitor`, `ProcessAlertRule`, `XapDisconnectedError`, `TestStage6HttpAndCompositorIntegration`, `.setUp`?**
  _High betweenness centrality (0.210) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `bridge_server.py`, `CtrlV2XapClient`, `BridgeState`, `FakeXapTransport`, `ForegroundWindowInfo`, `process_monitor.py`, `xap_hid.py`, `test_whatsapp_monitor.py`, `test_etapa7_e2e.py`, `ProcessMonitor`, `Any`, `whatsapp_monitor.py`, `XapDisconnectedError`, `TestStage6HttpAndCompositorIntegration`, `_parse_rgba`?**
  _High betweenness centrality (0.105) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `RgbaPixel`, `bridge_server.py`, `backup_keyboard_config.py`, `BridgeState`, `FakeXapTransport`, `read_config_blob`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `process_monitor.py`, `xap_hid.py`, `test_whatsapp_monitor.py`, `test_etapa7_e2e.py`, `XapDisconnectedError`, `TestStage6HttpAndCompositorIntegration`, `.setUp`?**
  _High betweenness centrality (0.092) - this node is a cross-community bridge._
- **Are the 30 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 30 INFERRED edges - model-reasoned connections that need verification._
- **Are the 19 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 19 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 10 INFERRED edges - model-reasoned connections that need verification._
- **Are the 8 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 8 INFERRED edges - model-reasoned connections that need verification._