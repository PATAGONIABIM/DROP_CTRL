# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 40 files · ~82,180 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 868 nodes · 2270 edges · 32 communities (28 shown, 3 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 131 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `aa984386`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- compositor.py
- Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)
- 4. Plan de Trabajo en Etapas
- config.py
- RgbaPixel
- CtrlV2XapClient
- BridgeState
- __init__.py
- FakeXapTransport
- apiFetch
- WindowRule
- CtrlBridgeServer
- xap_hid.py
- ForegroundWindowInfo
- process_monitor.py
- validate_layer
- whatsapp_monitor.py
- UsbDeviceWatcher
- BridgeRequestHandler
- test_system_controls.py
- test_etapa7_e2e.py
- bridge_server.py
- RgbLayerConfig
- tray.py
- Win32TrayIcon
- TestMultiLayerApiAndKeymap
- .set_multiple_rgb_overlay_leds
- TestBridgeServer
- TestStage4HttpIntegration
- EventBus
- .snapshot_overlay

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 148 edges
2. `CtrlV2XapClient` - 84 edges
3. `RgbaPixel` - 82 edges
4. `CtrlBridgeServer` - 48 edges
5. `FakeXapTransport` - 37 edges
6. `ForegroundWindowInfo` - 30 edges
7. `apiFetch()` - 28 edges
8. `validate_layer()` - 24 edges
9. `initLightingPage()` - 24 edges
10. `WhatsappNotificationSnapshot` - 23 edges

## Surprising Connections (you probably didn't know these)
- `TestBridgeSecurityAndDisconnectedState` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestBridgeServer` --uses--> `BridgeState`  [INFERRED]
  tests/test_bridge_server.py → src/bridge_server.py
- `TestStage3HttpIntegration` --uses--> `BridgeState`  [INFERRED]
  tests/test_compositor.py → src/bridge_server.py
- `TestStage7FullE2EReconnectAndShutdown` --uses--> `BridgeState`  [INFERRED]
  tests/test_etapa7_e2e.py → src/bridge_server.py
- `TestMultiLayerApiAndKeymap` --uses--> `BridgeState`  [INFERRED]
  tests/test_layers.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (32 total, 3 thin omitted)

### Community 0 - "compositor.py"
Cohesion: 0.11
Nodes (20): built_in_lighting_presets(), CompositorLayer, FrameCompositor, list_lighting_presets(), load_lighting_preset(), Any, Path, Compositor multicapa RGBA, control de brillo lineal 255 PWM y guardia de… (+12 more)

### Community 1 - "Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)"
Cohesion: 0.12
Nodes (16): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+8 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "config.py"
Cohesion: 0.23
Nodes (11): main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, AppConfig, load_config(), parse_env_file(), _parse_int(), Path, Configuracion central compartida y constantes de hardware Drop CTRL v2. (+3 more)

### Community 4 - "RgbaPixel"
Cohesion: 0.12
Nodes (19): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), blend_rgba(), PowerBudgetReport, Aplica tope PWM, ganancia maestra y presupuesto USB a un frame de 119 LEDs. (+11 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.14
Nodes (3): CtrlV2XapClient, Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual., Cliente XAP de alto nivel para Drop CTRL v2 con operaciones seguras en RAM.

### Community 6 - "BridgeState"
Cohesion: 0.06
Nodes (28): BridgeState, build_diagnostic_frame(), parse_color_input(), Any, Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB., Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM., Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom`…, Estado actual del compositor multicapa RGBA, energia USB y presets. (+20 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.17
Nodes (11): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, FakeXapTransport (+3 more)

### Community 9 - "apiFetch"
Cohesion: 0.07
Nodes (76): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createSharedController(), applyStatus(), loadBase(), reconnectUsb() (+68 more)

### Community 10 - "WindowRule"
Cohesion: 0.15
Nodes (13): default_window_rules(), load_window_profiles_store(), _parse_rgba(), Any, Path, Evalua si esta regla habilitada aplica a `info`., Genera el frame de 119 LEDs RGBA y el modo brillo sugerido para capa…, Catalogo inicial de reglas listas para editar/activar en CTRL-Studio. (+5 more)

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.05
Nodes (35): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+27 more)

### Community 12 - "xap_hid.py"
Cohesion: 0.06
Nodes (43): Array, Protocol, RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK. (+35 more)

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.11
Nodes (21): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), _query_process_image_win32(), Motor de perfiles automaticos por ventana activa usando Win32 ctypes (0 deps)., Devuelve la regla habilitada de mayor prioridad/especificidad que coincide con…, Obtiene `(process_name, exe_path)` sin requerir privilegios de administrador. (+13 more)

### Community 14 - "process_monitor.py"
Cohesion: 0.05
Nodes (39): ActionDialogInfo, AlertEvent, default_process_alert_rules(), enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), load_process_alerts_store(), _matches_process_pattern(), _matches_title_pattern() (+31 more)

### Community 15 - "validate_layer"
Cohesion: 0.14
Nodes (10): pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Codifica solicitud fija de 13 B para `GetMultipleRGBOverlayLEDs` (0x02, 0x0B)., Empaqueta actualizaciones arbitrarias en tramas fijas de 57 B (hasta 11…, Lee los keycodes asignados a las 87 teclas fisicas de una capa QMK., validate_layer() (+2 more)

### Community 16 - "whatsapp_monitor.py"
Cohesion: 0.06
Nodes (40): Connection, Popen, get_wpn_database_path(), is_whatsapp_window(), list_whatsapp_handlers_sqlite_ro(), load_whatsapp_config_store(), _matches_aumid(), _open_sqlite_readonly() (+32 more)

### Community 17 - "UsbDeviceWatcher"
Cohesion: 0.13
Nodes (10): _DEV_BROADCAST_DEVICEINTERFACE_W, _GUID, Any, Event, Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de…, Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con…, _setup_win32(), UsbDeviceWatcher (+2 more)

### Community 18 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 19 - "test_system_controls.py"
Cohesion: 0.13
Nodes (5): load_system_settings_store(), Carga preferencias locales de bandeja/sistema (archivo gitignorado)., _FakeTrayController, Pruebas unitarias e integracion HTTP/SSE para controles de Autoarranque y…, TestSystemAutostartAndTrayControls

### Community 20 - "test_etapa7_e2e.py"
Cohesion: 0.25
Nodes (5): format_tray_status_menu_text(), format_tray_tooltip(), Genera tooltip conciso <=127 chars para `NOTIFYICONDATAW.szTip`., Pruebas unitarias e integracion E2E para Etapa 7 (Bandeja, USB Watcher,…, TestStage7LauncherScriptsAndDecoupling

### Community 21 - "bridge_server.py"
Cohesion: 0.15
Nodes (14): _configure_stdio_streams(), default_autostart_provider(), _is_bridge_already_running(), main(), Path, Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Consulta, instala o desinstala el autoarranque silencioso mediante…, Lee el token opcional LOCAL_NOTIFY_TOKEN sin exponerlo en AppConfig. (+6 more)

### Community 22 - "RgbLayerConfig"
Cohesion: 0.22
Nodes (4): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig

### Community 23 - "tray.py"
Cohesion: 0.21
Nodes (10): _BITMAPINFO, _BITMAPINFOHEADER, _create_badge_icon(), _GUID, _ICONINFO, _NOTIFYICONDATAW, Event, Icono de bandeja del sistema Windows en ctypes puro (0 dependencias) para CTRL-… (+2 more)

### Community 24 - "Win32TrayIcon"
Cohesion: 0.31
Nodes (4): Any, Icono de bandeja de Windows con menu contextual y refresco por eventos del…, _setup_win32_apis(), Win32TrayIcon

### Community 25 - "TestMultiLayerApiAndKeymap"
Cohesion: 0.24
Nodes (3): format_qmk_keycode(), Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., TestMultiLayerApiAndKeymap

### Community 26 - ".set_multiple_rgb_overlay_leds"
Cohesion: 0.25
Nodes (4): Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido., Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM., Restaura en RAM una instantanea previa sin tocar EEPROM.

### Community 29 - "EventBus"
Cohesion: 0.29
Nodes (3): Queue, EventBus, Difusor pub/sub hilo-seguro basado en colas por cliente SSE.

### Community 30 - ".snapshot_overlay"
Cohesion: 0.40
Nodes (3): OverlaySnapshot, Captura en memoria el estado completo actual del RGBOverlay para poder…, Instantanea completa en RAM del estado RGBOverlay para restauracion segura.

## Knowledge Gaps
- **31 isolated node(s):** `_GUID`, `_NOTIFYICONDATAW`, `_BITMAPINFOHEADER`, `Características y Especificaciones de la Aplicación:`, `1.1 Estado del Repositorio y Hardware Inicial` (+26 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 278 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `compositor.py`, `config.py`, `RgbaPixel`, `CtrlV2XapClient`, `FakeXapTransport`, `WindowRule`, `CtrlBridgeServer`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `whatsapp_monitor.py`, `UsbDeviceWatcher`, `test_system_controls.py`, `test_etapa7_e2e.py`, `bridge_server.py`, `RgbLayerConfig`, `TestMultiLayerApiAndKeymap`, `TestBridgeServer`, `TestStage4HttpIntegration`, `.snapshot_overlay`?**
  _High betweenness centrality (0.218) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `compositor.py`, `CtrlV2XapClient`, `BridgeState`, `FakeXapTransport`, `WindowRule`, `CtrlBridgeServer`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `validate_layer`, `whatsapp_monitor.py`, `test_etapa7_e2e.py`, `bridge_server.py`, `TestMultiLayerApiAndKeymap`, `.set_multiple_rgb_overlay_leds`, `TestStage4HttpIntegration`, `.snapshot_overlay`?**
  _High betweenness centrality (0.099) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `compositor.py`, `RgbaPixel`, `BridgeState`, `FakeXapTransport`, `CtrlBridgeServer`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `validate_layer`, `whatsapp_monitor.py`, `test_system_controls.py`, `test_etapa7_e2e.py`, `bridge_server.py`, `RgbLayerConfig`, `TestMultiLayerApiAndKeymap`, `.set_multiple_rgb_overlay_leds`, `TestBridgeServer`, `TestStage4HttpIntegration`, `.snapshot_overlay`?**
  _High betweenness centrality (0.093) - this node is a cross-community bridge._
- **Are the 31 inferred relationships involving `BridgeState` (e.g. with `FrameCompositor` and `AppConfig`) actually correct?**
  _`BridgeState` has 31 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlV2XapClient` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Are the 19 inferred relationships involving `RgbaPixel` (e.g. with `BridgeState` and `CompositorLayer`) actually correct?**
  _`RgbaPixel` has 19 INFERRED edges - model-reasoned connections that need verification._
- **Are the 9 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeSecurityAndDisconnectedState` and `TestBridgeServer`) actually correct?**
  _`CtrlBridgeServer` has 9 INFERRED edges - model-reasoned connections that need verification._