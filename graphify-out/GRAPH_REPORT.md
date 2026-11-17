# Graph Report - DROP_CTRL  (2026-11-17)

## Corpus Check
- 53 files · ~140,687 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1452 nodes · 3874 edges · 74 communities (63 shown, 10 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 242 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `a388e960`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- compositor.py
- 5. Bitácora de Progreso
- 4. Plan de Trabajo en Etapas
- config.py
- RgbMatrixConfig
- CtrlV2XapClient
- .transparent
- __init__.py
- test_startup_lighting.py
- initLightingPage
- WasapiVolumeBackend
- CtrlBridgeServer
- xap_hid.py
- ForegroundWindowInfo
- bridge_server.py
- _Harness
- WhatsappMonitorConfig
- tray.py
- XapHidError
- .__init__
- AnimationEngine
- test_etapa7_e2e.py
- RgbLayerConfig
- BridgeState
- whatsapp_monitor.py
- TestMultiLayerApiAndKeymap
- .refresh_status
- is_whatsapp_window
- test_animations.py
- EventBus
- WindowsAudioMonitor
- TestBridgeAnimationsHttpAndTray
- animations.py
- RgbaPixel
- DropCtrlRawInputMonitor
- Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)
- ._mark_anim_dirty_locked
- load_process_alerts_store
- Any
- ProcessMonitor
- eval_touch_reactive
- XapDisconnectedError
- Win32TrayIcon
- ._apply_window_evaluation
- XapTransport
- TestSharedIconAndFavicon
- TestAnimationsUiDecouplingContract
- Global Constraints
- WinRtNotificationWorker
- audio_monitor.py
- Global Constraints
- TestStage6HttpAndCompositorIntegration
- ProcessAlertRule
- BridgeRequestHandler
- Any
- UsbDeviceWatcher
- usb_watcher.py
- RunningProcessInfo
- TestBridgeServer
- Diseño Arquitectónico: Arranque Seguro de Iluminación y Favicon Compartido
- _clamp_unit_level
- _FakeAudioBackend
- DisconnectableFakeTransport
- 10. Favicon Compartido con la Bandeja
- 11. Estrategia de Verificación
- 5. Transacción de Arranque y Cambio Web
- 8. Superficie HTTP y SSE
- Arranque Seguro de Iluminación y Favicon Compartido — Plan de Implementación
- 3. Contrato de Configuración Persistida
- 4. Estados de Arranque
- 6. Primer HID, Reconexión y Motor de Animaciones
- _FakeAudioBackend
- TestStartupLightingUiContract

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 213 edges
2. `RgbaPixel` - 149 edges
3. `CtrlV2XapClient` - 104 edges
4. `CtrlBridgeServer` - 57 edges
5. `AnimationEngine` - 47 edges
6. `FakeXapTransport` - 47 edges
7. `AnimationTrack` - 43 edges
8. `initLightingPage()` - 39 edges
9. `apiFetch()` - 32 edges
10. `ForegroundWindowInfo` - 30 edges

## Surprising Connections (you probably didn't know these)
- `run_smoke()` --uses--> `XapDisconnectedError`  [INFERRED]
  scripts/smoke_test_animations.py → src/xap_hid.py
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestWindowsAudioMonitor` --uses--> `VolumeSample`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestStartupLightingRuntime` --uses--> `AnimationTrack`  [INFERRED]
  tests/test_startup_lighting.py → src/animations.py
- `TestAnimationEngineExtended` --uses--> `AnimationEngine`  [INFERRED]
  tests/test_animations.py → src/animations.py

## Import Cycles
- None detected.

## Communities (74 total, 10 thin omitted)

### Community 0 - "compositor.py"
Cohesion: 0.06
Nodes (44): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), blend_rgba(), built_in_lighting_presets(), _clone_spec_value() (+36 more)

### Community 1 - "5. Bitácora de Progreso"
Cohesion: 0.10
Nodes (19): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+11 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "config.py"
Cohesion: 0.16
Nodes (17): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+9 more)

### Community 4 - "RgbMatrixConfig"
Cohesion: 0.13
Nodes (22): capture_startup_lighting_snapshot(), _clone_overlay_snapshot(), CompositorLayerSnapshot, neutralize_matrix_config(), Any, RuntimeError, Política de iluminación de arranque, estados y transacción RAM-only., Desactiva `enable` preservando los otros seis campos de la matriz RGB. (+14 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.09
Nodes (9): CtrlV2XapClient, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido., Pone todos los 119 LEDs de la capa en `(0, 0, 0, 0)` (transparente) en RAM., Persiste todo el overlay (3817 B) en EEPROM. Usar solo bajo guardado manual., Captura en memoria el estado completo actual del RGBOverlay para poder…, Restaura en RAM una instantanea previa sin tocar EEPROM. (+1 more)

### Community 6 - ".transparent"
Cohesion: 0.13
Nodes (13): build_diagnostic_frame(), parse_color_input(), Compone una capa hardware `L1..L7` estatica + pistas `hardware_layer` con…, Preserva pixeles estaticos previos de hardware L1..L7 antes de animar sobre…, Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB., Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM., Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom`…, Actualiza modo ESTANDAR/BOOST, presupuesto USB y ganancia maestra en RAM. (+5 more)

### Community 8 - "test_startup_lighting.py"
Cohesion: 0.11
Nodes (18): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, _drain_bus() (+10 more)

### Community 9 - "initLightingPage"
Cohesion: 0.05
Nodes (104): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createRuleAnimationController(), apply(), read(), reset() (+96 more)

### Community 10 - "WasapiVolumeBackend"
Cohesion: 0.17
Nodes (8): Any, Serializa la instantanea para telemetria HTTP/SSE., Lector Core Audio COM (`IMMDeviceEnumerator` + `IAudioEndpointVolume`) en hilo…, Lee `(level, muted)` del endpoint predeterminado via el hilo MTA dedicado., Detiene el hilo MTA dedicado, libera punteros COM y desinicializa COM., _ReadRequest, _setup_ole32(), WasapiVolumeBackend

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.07
Nodes (32): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+24 more)

### Community 12 - "xap_hid.py"
Cohesion: 0.14
Nodes (23): capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +… (+15 more)

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.06
Nodes (35): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any (+27 more)

### Community 14 - "bridge_server.py"
Cohesion: 0.19
Nodes (15): default_autostart_provider(), Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Consulta, instala o desinstala el autoarranque silencioso mediante…, enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), _PROCESSENTRY32W, query_process_exit_code_win32(), Monitor de procesos finalizados, dialogos de accion requerida y alertas webhook… (+7 more)

### Community 15 - "_Harness"
Cohesion: 0.21
Nodes (8): _Harness, _make_server(), Any, Path, Thread, _seed_default_preset(), TestStartupLightingHttpAndRollback, TestStartupLightingRuntime

### Community 16 - "WhatsappMonitorConfig"
Cohesion: 0.15
Nodes (10): _parse_rgba(), Any, Configuracion persistente del indicador LED para WhatsApp Desktop (solo…, Genera la mascara RGBA (alpha=0 en LEDs no asignados) para capa `whatsapp`…, Observador no intrusivo de avisos pendientes de WhatsApp en capa `whatsapp`…, Consulta WinRT (primario) o SQLite RO (fallback automatico cuando WinRT…, Consulta notificaciones reales sin leer contenido e informa si cambio el estado…, _utc_now_iso() (+2 more)

### Community 17 - "tray.py"
Cohesion: 0.16
Nodes (13): _BITMAPINFO, _BITMAPINFOHEADER, _create_badge_icon(), format_tray_status_menu_text(), format_tray_tooltip(), _GUID, _ICONINFO, _NOTIFYICONDATAW (+5 more)

### Community 18 - "XapHidError"
Cohesion: 0.13
Nodes (18): _AuditedChannelProxy, _AuditedCtrlClient, http_get_json(), http_post_json(), _LiveXapAuditStats, main(), Any, Smoke test en vivo (solo RAM, 0 EEPROM) para el motor de animaciones en Drop… (+10 more)

### Community 19 - ".__init__"
Cohesion: 0.07
Nodes (20): load_system_settings_store(), _normalize_startup_lighting_dict(), Path, Normaliza `startup_lighting` conservando subclaves desconocidas si es dict…, Carga preferencias locales conservando claves desconocidas y con fallback…, Escribe preferencias locales mediante reemplazo atómico en el mismo directorio., Lee el token opcional LOCAL_NOTIFY_TOKEN sin exponerlo en AppConfig., Inicia el hilo en tiempo real (~30 FPS) para animaciones en RAM. (+12 more)

### Community 20 - "AnimationEngine"
Cohesion: 0.13
Nodes (7): AnimationEngine, Gestor de pistas apilables, pulsos tactiles, muestras de audio y evaluacion RAM., Evalua una pista individual y devuelve un frame completo de 119 `RgbaPixel`., Devuelve True si la pista indicada esta habilitada y activa en `now_mono`., Evalua todas las pistas activas agrupadas por `(scope, scope_id)`., Devuelve overlays evaluados por `(scope, scope_id)` ordenados por prioridad., _touch_total_ms()

### Community 21 - "test_etapa7_e2e.py"
Cohesion: 0.15
Nodes (7): _is_bridge_already_running(), Metadatos anonimizados de notificaciones pendientes (sin cuerpos de chat ni…, WhatsappNotificationSnapshot, Pruebas unitarias e integracion E2E para Etapa 7 (Bandeja, USB Watcher,…, TestStage7FullE2EReconnectAndShutdown, TestStage7LauncherScriptsAndDecoupling, TestWhatsappMonitorFallbackAndLifecycle

### Community 22 - "RgbLayerConfig"
Cohesion: 0.13
Nodes (7): pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., Codifica solicitud fija de 13 B para `GetMultipleRGBOverlayLEDs` (0x02, 0x0B)., Empaqueta actualizaciones arbitrarias en tramas fijas de 57 B (hasta 11…, RgbLayerConfig, TestXapHidModelsAndPackets

### Community 23 - "BridgeState"
Cohesion: 0.07
Nodes (11): BridgeState, Sincroniza una capa L0..L7 hacia RAM HID consultando HW si falta en cache., Envia deltas L0 y L1..L7 a RAM del teclado solo cuando cambia el frame o falta…, Actualiza cache de estado y difunde `animations_updated` fuera de locks., Devuelve estado completo del motor de animaciones, pistas, audio y tacto., Procesa CRUD, presets, simulacion, tacto y detencion de animaciones en RAM., Reabre el canal HID XAP y resincroniza las capas activas en RAM., Devuelve el último estado de conexión cacheado sin consultar HID. (+3 more)

### Community 24 - "whatsapp_monitor.py"
Cohesion: 0.19
Nodes (16): Connection, get_wpn_database_path(), list_whatsapp_handlers_sqlite_ro(), load_whatsapp_config_store(), _matches_aumid(), _open_sqlite_readonly(), Path, query_whatsapp_sqlite_ro() (+8 more)

### Community 25 - "TestMultiLayerApiAndKeymap"
Cohesion: 0.18
Nodes (5): format_qmk_keycode(), Any, Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., Lee los keycodes asignados a las 87 teclas fisicas de una capa QMK., TestMultiLayerApiAndKeymap

### Community 26 - ".refresh_status"
Cohesion: 0.11
Nodes (12): Compone capas hardware `L1..L7` afectadas por pistas `hardware_layer` con…, Ejecuta un paso de evaluacion, composicion, envio HID y evento SSE., Resuelve la política de arranque en el primer HID conectado (`prev_connected is…, Ejecuta transacción atómica RAM-only: validar -> capturar -> aplicar ->…, Actualiza autoarranque, bandeja y política de iluminación RAM con rollback…, Re-proyecta capas activas en RAM tras reconexion USB sin tocar EEPROM., Consulta estado HID/XAP de forma segura ante desconexiones, reconexion USB o…, Estado actual del compositor multicapa RGBA, energia USB y presets. (+4 more)

### Community 27 - "is_whatsapp_window"
Cohesion: 0.24
Nodes (6): is_whatsapp_window(), Detecta si el foco activo pertenece a WhatsApp Desktop (UWP o Win32)., _create_synthetic_wpn_db(), Path, Crea un wpndatabase.db sintetico con payloads secretos para validar privacidad…, TestWhatsappPrivacyAndModels

### Community 28 - "test_animations.py"
Cohesion: 0.11
Nodes (17): AnimationTrack, built_in_animation_presets(), _compositor_profiles_dir(), load_animations_store(), Path, Catalogo de presets de animacion en RAM listos para cargar o editar., Carga estado y pistas persistentes desde `profiles/animations.local.json`., Guarda de forma atomica pistas y ajustes globales en… (+9 more)

### Community 29 - "EventBus"
Cohesion: 0.29
Nodes (3): EventBus, Queue, Difusor pub/sub hilo-seguro basado en colas por cliente SSE.

### Community 30 - "WindowsAudioMonitor"
Cohesion: 0.16
Nodes (9): skipUnless, AudioVolumeSnapshot, Instantanea normalizada de volumen maestro Windows y estado de disponibilidad., Convierte la instantanea a `VolumeSample` para `AnimationEngine`., Monitor thread-safe de volumen maestro con deteccion de deltas y simulacion UI., Lee el estado actual de volumen (simulado o real) y detecta cambios., Cierra de forma idempotente el backend subyacente., WindowsAudioMonitor (+1 more)

### Community 31 - "TestBridgeAnimationsHttpAndTray"
Cohesion: 0.18
Nodes (9): _http_get_json(), _http_post_json(), Any, Event, Queue, Thread, Pruebas de integracion para bucle RAM en BridgeState, /api/animations, SSE y…, TestBridgeAnimationsHttpAndTray (+1 more)

### Community 33 - "animations.py"
Cohesion: 0.33
Nodes (20): _coerce_channel(), _coerce_color_list(), _coerce_rgba(), _normalize_color_shift_params(), _normalize_fade_params(), _normalize_on_off_params(), _normalize_touch_params(), _normalize_volume_params() (+12 more)

### Community 34 - "RgbaPixel"
Cohesion: 0.14
Nodes (24): _blank_frame(), blend_animation_pixel(), _clamp_u8(), _ease_01(), _envelope_trapezoid(), eval_color_shift(), eval_fade_in_out(), eval_on_off() (+16 more)

### Community 35 - "DropCtrlRawInputMonitor"
Cohesion: 0.07
Nodes (29): DropCtrlRawInputMonitor, _HIDP_CAPS, is_drop_ctrl_device_name(), is_volume_control_vkey(), map_raw_keyboard_to_led(), Any, Event, Receptor Win32 WM_INPUT (ctypes, 0 deps) filtrado por hardware Drop CTRL v2. (+21 more)

### Community 36 - "Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)"
Cohesion: 0.11
Nodes (17): 1. Objetivo y Alcance, 2. Invariantes de Seguridad, Privacidad y Hardware, 3.1 `src/animations.py` — Modelo de Datos, Evaluadores y Persistencia, 3.2 `src/monitors/raw_input.py` — Receptor `WM_INPUT` Filtrado por Hardware, 3.3 `src/monitors/audio_monitor.py` — Lector Nativo Windows Core Audio (`WASAPI`), 3.4 Bucle de Renderizado e Integración con `FrameCompositor` y `BridgeState`, 3. Diseño de Componentes Backend, 4. Superficie HTTP/SSE y Bandeja del Sistema (+9 more)

### Community 37 - "._mark_anim_dirty_locked"
Cohesion: 0.16
Nodes (5): Muestrea audio fuera de locks y actualiza el engine; retorna si cambio., Bucle dedicado ~30 FPS con reposo inteligente en inactividad (0% CPU)., Marca flush pendiente bajo `_anim_lock` incrementando generacion monotona., Recibe teclas/volumen de WM_INPUT; solo toma `_anim_lock` (nunca `self._lock`)., Persiste solo las pistas configuradas (nunca efimeras) sin tocar EEPROM.

### Community 38 - "load_process_alerts_store"
Cohesion: 0.28
Nodes (6): default_process_alert_rules(), load_process_alerts_store(), Path, Catalogo inicial de reglas para procesos finalizados, dialogos modales y…, Carga `profiles/process_alerts.json` o inicializa el catalogo por defecto., TestCompositorAndRuleAnimationSchema

### Community 39 - "Any"
Cohesion: 0.10
Nodes (11): _build_ephemeral_track_from_spec(), Any, Sincroniza una pista efimera en AnimationEngine; devuelve True si hubo cambios., Sincroniza pistas efimeras de app_profile, alert y whatsapp bajo `self._lock`., Recompone capas activas + animaciones y sincroniza RAM (capa base 0) sin EEPROM., Previsualiza una regla en la capa `app_profile` en RAM sin escribir EEPROM., Dispara una alerta en la capa `alert` (prioridad 300) desde `/api/notify` en…, Evalua o simula reglas de procesos/dialogos en la capa `alert` en RAM. (+3 more)

### Community 40 - "ProcessMonitor"
Cohesion: 0.17
Nodes (5): AlertEvent, ProcessMonitor, Evento de alerta activo o historico proyectable sobre la capa `alert` (119…, Observador en segundo plano de procesos finalizados y dialogos que requieren…, Ejecuta un ciclo de deteccion de procesos terminados, dialogos y expiracion TTL.

### Community 41 - "eval_touch_reactive"
Cohesion: 0.15
Nodes (11): _collect_active_touch_pulses(), eval_touch_reactive(), _normalize_scope(), Resuelve y valida la lista ordenada de LEDs destino segun `target_mode`., Pulso tactil capturado desde el teclado fisico Drop CTRL v2., Devuelve la lista ordenada de indices LED `[0..118]` afectados., Evaluador determinista de pulsos tactiles (`key_fade`, `ripple`,…, resolve_target_leds() (+3 more)

### Community 42 - "XapDisconnectedError"
Cohesion: 0.11
Nodes (10): Array, _OVERLAPPED, El teclado se desconecto o la interfaz HID se invalido durante I/O., Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel, XapDisconnectedError (+2 more)

### Community 43 - "Win32TrayIcon"
Cohesion: 0.21
Nodes (7): main(), run_server(), Any, Icono de bandeja de Windows con menu contextual y refresco por eventos del…, Alias para refrescar estado e icono de bandeja sin bloquear el llamador., _setup_win32_apis(), Win32TrayIcon

### Community 45 - "XapTransport"
Cohesion: 0.20
Nodes (5): Protocol, Error devuelto por el firmware QMK XAP para una ruta especifica., Contrato minimo de transporte XAP sincrono/hilo-seguro., XapCommandError, XapTransport

### Community 46 - "TestSharedIconAndFavicon"
Cohesion: 0.18
Nodes (10): badge_bgra_dwords(), badge_rgba(), _build_ico(), favicon_ico_bytes(), Fuente pura del icono compartido: raster RGBA, DWORD BGRA e ICO en memoria., Devuelve 256 tuplas (r, g, b, a) en orden row-major top-down., Empaqueta el raster como enteros 0xAARRGGBB para DIBSection top-down., Construye un ICO de una sola entrada 16x16x32bpp (1150 bytes) en memoria. (+2 more)

### Community 48 - "Global Constraints"
Cohesion: 0.18
Nodes (10): Checklist Self-Review vs Spec (`docs/superpowers/specs/2026-11-13-animation-engine-design.md`), Global Constraints, Motor de Animaciones en Tiempo Real, Tacto Hibrido y Barra de Volumen — Plan de Implementacion, Task 1: Motor Puro de Animaciones, Evaluadores Matematicos, Presets y Persistencia (`src/animations.py`), Task 2: Monitor Táctil `WM_INPUT` Filtrado por Hardware (`src/monitors/raw_input.py`), Task 3: Monitor de Audio Nativo Windows WASAPI (`src/monitors/audio_monitor.py`), Task 4: Compositor No Destructivo e Integracion en Modelos de Reglas (`compositor.py`, `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`), Task 5: Bucle en Tiempo Real en `BridgeState`, Endpoints `/api/animations`, SSE y Bandeja (`src/bridge_server.py`, `src/tray.py`) (+2 more)

### Community 49 - "WinRtNotificationWorker"
Cohesion: 0.28
Nodes (4): Popen, Subproceso persistente hidden de Windows PowerShell para WinRT…, Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer…, WinRtNotificationWorker

### Community 50 - "audio_monitor.py"
Cohesion: 0.25
Nodes (10): c_void_p, _check_hr(), _com_release(), _ComEndpointState, _get_vtable_fn(), _GUID, _guid_from_str(), Monitor nativo de volumen maestro Windows WASAPI (Core Audio via ctypes, 0… (+2 more)

### Community 51 - "Global Constraints"
Cohesion: 0.25
Nodes (8): Global Constraints, Task 1: Política, persistencia segura y error de verificación, Task 2: Fuente de icono compartida, ICO en memoria, bandeja y favicon HTTP, Task 3: Snapshot transaccional ampliado, Task 4: Helper compartido de preset y publicación controlada, Task 5: Máquina de estados, transacción RAM, primer HID, reconexión y API, Task 6: Selector Web de iluminación de arranque, Task 7: Regresión, Plan Maestro y cierre de etapa

### Community 53 - "ProcessAlertRule"
Cohesion: 0.24
Nodes (7): ActionDialogInfo, _matches_process_pattern(), _matches_title_pattern(), ProcessAlertRule, Ventana o cuadro de dialogo visible susceptible de requerir accion del usuario., Regla declarativa para disparar alertas visuales en la capa `alert` (prioridad…, TestProcessMonitorModelsAndLoop

### Community 54 - "BridgeRequestHandler"
Cohesion: 0.26
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 55 - "Any"
Cohesion: 0.14
Nodes (6): _parse_rgba(), Any, _query_exe_path_win32(), Vigilancia puntual (one-shot) de un proceso o PID activo hasta su finalizacion., Genera los 119 pixeles RGBA de la capa `alert` (alpha=0 donde no pinta)., WatchedProcessTarget

### Community 56 - "UsbDeviceWatcher"
Cohesion: 0.16
Nodes (5): _configure_stdio_streams(), Redirige stdout/stderr para ejecutarse sin consola (pythonw.exe) o hacia…, Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con…, UsbDeviceWatcher, TestStage7UsbWatcherTrayAndHelpers

### Community 57 - "usb_watcher.py"
Cohesion: 0.27
Nodes (7): _DEV_BROADCAST_DEVICEINTERFACE_W, _GUID, Any, Event, Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de…, _setup_win32(), _WNDCLASSEXW

### Community 58 - "RunningProcessInfo"
Cohesion: 0.24
Nodes (4): Instantanea de un proceso activo del sistema operativo., Sincroniza la linea base de procesos activos sin disparar falsas salidas…, RunningProcessInfo, TestStage5HttpIntegration

### Community 60 - "Diseño Arquitectónico: Arranque Seguro de Iluminación y Favicon Compartido"
Cohesion: 0.29
Nodes (7): 1. Objetivo y Alcance, 2. Invariantes No Negociables, 7. Neutralización de la Matriz RGB, 9.1 Controles del Hub, 9.2 Comportamiento en `web/core.js`, 9. Interfaz Web, Diseño Arquitectónico: Arranque Seguro de Iluminación y Favicon Compartido

### Community 61 - "_clamp_unit_level"
Cohesion: 0.33
Nodes (4): _clamp_unit_level(), Actualiza la marca de actividad OSD aunque el volumen OS no haya cambiado., Aplica o limpia un estado simulado en RAM sin tocar el hardware ni el OS., _require_finite_float()

### Community 64 - "10. Favicon Compartido con la Bandeja"
Cohesion: 0.40
Nodes (5): 10.1 Fuente única, 10.2 Formato ICO exacto, 10.3 Servicio HTTP, 10.4 Enlaces HTML, 10. Favicon Compartido con la Bandeja

### Community 65 - "11. Estrategia de Verificación"
Cohesion: 0.40
Nodes (5): 11.1 Pruebas unitarias y de integración, 11.2 Contratos HTML/JS, 11.3 Comandos de cierre, 11.4 Criterios de cierre, 11. Estrategia de Verificación

### Community 66 - "5. Transacción de Arranque y Cambio Web"
Cohesion: 0.40
Nodes (5): 5.1 Snapshot transaccional ampliado, 5.2 Secuencia canónica, 5.3 Rollback, 5.4 Helper compartido de preset, 5. Transacción de Arranque y Cambio Web

### Community 67 - "8. Superficie HTTP y SSE"
Cohesion: 0.40
Nodes (5): 8.1 `GET /api/system`, 8.2 `POST /api/system`, 8.3 Códigos de error, 8.4 Eventos, 8. Superficie HTTP y SSE

### Community 69 - "3. Contrato de Configuración Persistida"
Cohesion: 0.50
Nodes (4): 3.1 Ubicación y forma, 3.2 Validación, 3.3 Persistencia segura, 3. Contrato de Configuración Persistida

### Community 70 - "4. Estados de Arranque"
Cohesion: 0.50
Nodes (4): 4.1 Modelo observable, 4.2 Semántica, 4.3 Transiciones, 4. Estados de Arranque

### Community 71 - "6. Primer HID, Reconexión y Motor de Animaciones"
Cohesion: 0.50
Nodes (4): 6.1 Resolución en la primera conexión, 6.2 Reconexión, 6.3 Bloqueo del motor, 6. Primer HID, Reconexión y Motor de Animaciones

## Knowledge Gaps
- **101 isolated node(s):** `_RAWINPUTHEADER`, `_RAWMOUSE_BUTTONS`, `_RAWMOUSE_UNION`, `_RAWMOUSE`, `_RAWKEYBOARD` (+96 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 483 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **10 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `compositor.py`, `config.py`, `RgbMatrixConfig`, `CtrlV2XapClient`, `.transparent`, `test_startup_lighting.py`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `bridge_server.py`, `_Harness`, `WhatsappMonitorConfig`, `XapHidError`, `.__init__`, `AnimationEngine`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `whatsapp_monitor.py`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `is_whatsapp_window`, `test_animations.py`, `WindowsAudioMonitor`, `TestBridgeAnimationsHttpAndTray`, `RgbaPixel`, `DropCtrlRawInputMonitor`, `._mark_anim_dirty_locked`, `Any`, `ProcessMonitor`, `XapDisconnectedError`, `Win32TrayIcon`, `._apply_window_evaluation`, `TestSharedIconAndFavicon`, `TestStage6HttpAndCompositorIntegration`, `ProcessAlertRule`, `UsbDeviceWatcher`, `RunningProcessInfo`, `TestBridgeServer`, `_FakeAudioBackend`?**
  _High betweenness centrality (0.173) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `compositor.py`, `RgbMatrixConfig`, `CtrlV2XapClient`, `.transparent`, `test_startup_lighting.py`, `xap_hid.py`, `ForegroundWindowInfo`, `bridge_server.py`, `_Harness`, `WhatsappMonitorConfig`, `AnimationEngine`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `BridgeState`, `whatsapp_monitor.py`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `is_whatsapp_window`, `test_animations.py`, `TestBridgeAnimationsHttpAndTray`, `animations.py`, `load_process_alerts_store`, `Any`, `ProcessMonitor`, `eval_touch_reactive`, `XapDisconnectedError`, `TestStage6HttpAndCompositorIntegration`, `Any`, `RunningProcessInfo`, `DisconnectableFakeTransport`?**
  _High betweenness centrality (0.116) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `compositor.py`, `RgbMatrixConfig`, `.transparent`, `test_startup_lighting.py`, `CtrlBridgeServer`, `xap_hid.py`, `ForegroundWindowInfo`, `bridge_server.py`, `_Harness`, `XapHidError`, `.__init__`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `BridgeState`, `whatsapp_monitor.py`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `is_whatsapp_window`, `test_animations.py`, `TestBridgeAnimationsHttpAndTray`, `XapTransport`, `TestSharedIconAndFavicon`, `TestStage6HttpAndCompositorIntegration`, `RunningProcessInfo`, `TestBridgeServer`, `_FakeAudioBackend`?**
  _High betweenness centrality (0.043) - this node is a cross-community bridge._
- **Are the 45 inferred relationships involving `BridgeState` (e.g. with `AnimationEngine` and `AnimationTrack`) actually correct?**
  _`BridgeState` has 45 INFERRED edges - model-reasoned connections that need verification._
- **Are the 38 inferred relationships involving `RgbaPixel` (e.g. with `AnimationEngine` and `_blank_frame()`) actually correct?**
  _`RgbaPixel` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 17 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeAnimationsHttpAndTray`) actually correct?**
  _`CtrlV2XapClient` has 17 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeAnimationsHttpAndTray` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlBridgeServer` has 11 INFERRED edges - model-reasoned connections that need verification._