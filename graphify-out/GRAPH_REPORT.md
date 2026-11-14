# Graph Report - DROP_CTRL  (2026-11-14)

## Corpus Check
- 47 files · ~125,128 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1293 nodes · 3460 edges · 62 communities (53 shown, 8 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 194 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `85587068`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- FrameCompositor
- 5. Bitácora de Progreso
- 4. Plan de Trabajo en Etapas
- config.py
- compute_frame_power_ratio
- CtrlV2XapClient
- .append_log
- __init__.py
- FakeXapTransport
- initLightingPage
- audio_monitor.py
- CtrlBridgeServer
- xap_hid.py
- ForegroundWindowInfo
- process_monitor.py
- RgbaPixel
- WhatsappMonitor
- tray.py
- smoke_test_animations.py
- TestSystemAutostartAndTrayControls
- AnimationEngine
- test_etapa7_e2e.py
- RgbLayerConfig
- BridgeState
- query_whatsapp_sqlite_ro
- TestMultiLayerApiAndKeymap
- .refresh_status
- bridge_server.py
- AnimationTrack
- EventBus
- ._sync_whatsapp_layer_locked
- TestBridgeAnimationsHttpAndTray
- animations.py
- ._eval_single
- DropCtrlRawInputMonitor
- Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)
- ._mark_anim_dirty_locked
- compositor.py
- Any
- ProcessMonitor
- eval_touch_reactive
- WinXapChannel
- Win32TrayIcon
- ._apply_window_evaluation
- XapTransport
- test_compositor.py
- TestAnimationsUiDecouplingContract
- Global Constraints
- WinRtNotificationWorker
- .apply_overlay
- .compose_with_extras
- TestStage6HttpAndCompositorIntegration
- test_animations.py
- BridgeRequestHandler
- Any
- UsbDeviceWatcher
- usb_watcher.py
- TestStage5HttpIntegration
- .__init__
- _matches_process_pattern
- blend_rgba

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 195 edges
2. `RgbaPixel` - 137 edges
3. `CtrlV2XapClient` - 90 edges
4. `CtrlBridgeServer` - 53 edges
5. `AnimationEngine` - 47 edges
6. `AnimationTrack` - 41 edges
7. `FakeXapTransport` - 39 edges
8. `initLightingPage()` - 39 edges
9. `apiFetch()` - 31 edges
10. `ForegroundWindowInfo` - 30 edges

## Surprising Connections (you probably didn't know these)
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestWindowsAudioMonitor` --uses--> `VolumeSample`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestAnimationEngineExtended` --uses--> `AnimationEngine`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestAnimationEngineMathAndModels` --uses--> `AnimationEngine`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestBridgeAnimationsHttpAndTray` --uses--> `BridgeState`  [INFERRED]
  tests/test_animations.py → src/bridge_server.py

## Import Cycles
- None detected.

## Communities (62 total, 8 thin omitted)

### Community 0 - "FrameCompositor"
Cohesion: 0.17
Nodes (6): CompositorLayer, FrameCompositor, Compositor determinista de capas RGBA + pipeline de brillo y energia USB., Elimina una capa logica personalizada (protege 'base')., Capa logica ordenada por prioridad (mayor prioridad sobrescribe/mezcla sobre…, TestFrameCompositor

### Community 1 - "5. Bitácora de Progreso"
Cohesion: 0.11
Nodes (18): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+10 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - "config.py"
Cohesion: 0.13
Nodes (19): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer… (+11 more)

### Community 4 - "compute_frame_power_ratio"
Cohesion: 0.26
Nodes (10): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), Aplica tope PWM, ganancia maestra y presupuesto USB a un frame de 119 LEDs., compute_frame_power_ratio(), Estima fraccion de consumo LED (0.0..1.0) considerando brillo efectivo por… (+2 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.08
Nodes (19): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido. (+11 more)

### Community 6 - ".append_log"
Cohesion: 0.13
Nodes (7): Sincroniza una capa L0..L7 hacia RAM HID consultando HW si falta en cache., Envia deltas L0 y L1..L7 a RAM del teclado solo cuando cambia el frame o falta…, Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom`…, Actualiza modo ESTANDAR/BOOST, presupuesto USB y ganancia maestra en RAM., Persiste manualmente RGBOverlay (3817 B) en EEPROM solo bajo confirmacion…, Recompone capas activas + animaciones y sincroniza RAM (capa base 0) sin EEPROM., Preserva pixeles estaticos previos de hardware L1..L7 antes de animar sobre…

### Community 8 - "FakeXapTransport"
Cohesion: 0.16
Nodes (12): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, Pruebas unitarias e integracion HTTP/SSE para controles de Autoarranque y… (+4 more)

### Community 9 - "initLightingPage"
Cohesion: 0.06
Nodes (99): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createRuleAnimationController(), apply(), read(), reset() (+91 more)

### Community 10 - "audio_monitor.py"
Cohesion: 0.05
Nodes (32): c_void_p, skipUnless, _check_hr(), _clamp_unit_level(), _com_release(), _ComEndpointState, _get_vtable_fn(), _GUID (+24 more)

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.06
Nodes (33): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+25 more)

### Community 12 - "xap_hid.py"
Cohesion: 0.11
Nodes (26): RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., main() (+18 more)

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.07
Nodes (34): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any (+26 more)

### Community 14 - "process_monitor.py"
Cohesion: 0.16
Nodes (17): default_process_alert_rules(), enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), load_process_alerts_store(), _PROCESSENTRY32W, Path, query_process_exit_code_win32(), Monitor de procesos finalizados, dialogos de accion requerida y alertas webhook… (+9 more)

### Community 15 - "RgbaPixel"
Cohesion: 0.12
Nodes (13): blend_animation_pixel(), Combina `top` sobre `bottom` en modo `alpha` o `additive`., build_diagnostic_frame(), Genera un patron RGB de 119 LEDs en memoria para pruebas RAM o zonas., Compone una capa hardware `L1..L7` estatica + pistas `hardware_layer` con…, blend_additive(), Combina `top` sobre `bottom` mediante suma aditiva escalada por `top.a / 255`., Genera los 119 pixeles RGBA de la capa `alert` (alpha=0 donde no pinta). (+5 more)

### Community 16 - "WhatsappMonitor"
Cohesion: 0.20
Nodes (6): Any, Observador no intrusivo de avisos pendientes de WhatsApp en capa `whatsapp`…, Consulta WinRT (primario) o SQLite RO (fallback automatico cuando WinRT…, Consulta notificaciones reales sin leer contenido e informa si cambio el estado…, _utc_now_iso(), WhatsappMonitor

### Community 17 - "tray.py"
Cohesion: 0.16
Nodes (13): _BITMAPINFO, _BITMAPINFOHEADER, _create_badge_icon(), format_tray_status_menu_text(), format_tray_tooltip(), _GUID, _ICONINFO, _NOTIFYICONDATAW (+5 more)

### Community 18 - "smoke_test_animations.py"
Cohesion: 0.13
Nodes (19): _AuditedChannelProxy, _AuditedCtrlClient, http_get_json(), http_post_json(), _LiveXapAuditStats, main(), Any, Smoke test en vivo (solo RAM, 0 EEPROM) para el motor de animaciones en Drop… (+11 more)

### Community 20 - "AnimationEngine"
Cohesion: 0.13
Nodes (7): AnimationEngine, Gestor de pistas apilables, pulsos tactiles, muestras de audio y evaluacion RAM., Evalua una pista individual y devuelve un frame completo de 119 `RgbaPixel`., Devuelve True si la pista indicada esta habilitada y activa en `now_mono`., Evalua todas las pistas activas agrupadas por `(scope, scope_id)`., Devuelve overlays evaluados por `(scope, scope_id)` ordenados por prioridad., _touch_total_ms()

### Community 21 - "test_etapa7_e2e.py"
Cohesion: 0.09
Nodes (10): _configure_stdio_streams(), _is_bridge_already_running(), Redirige stdout/stderr para ejecutarse sin consola (pythonw.exe) o hacia…, Metadatos anonimizados de notificaciones pendientes (sin cuerpos de chat ni…, WhatsappNotificationSnapshot, DisconnectableFakeTransport, Pruebas unitarias e integracion E2E para Etapa 7 (Bandeja, USB Watcher,…, Simulador XAP que emula desconexion USB y perdida de RAM del teclado al… (+2 more)

### Community 22 - "RgbLayerConfig"
Cohesion: 0.15
Nodes (5): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig, TestXapHidModelsAndPackets

### Community 23 - "BridgeState"
Cohesion: 0.08
Nodes (8): BridgeState, Actualiza cache de estado y difunde `animations_updated` fuera de locks., Devuelve estado completo del motor de animaciones, pistas, audio y tacto., Procesa CRUD, presets, simulacion, tacto y detencion de animaciones en RAM., Reabre el canal HID XAP y resincroniza las capas activas en RAM., Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor., Estado compartido del teclado Drop CTRL v2, overlay en RAM y log SSE., Detiene el hilo de animaciones de forma segura sin esperas dentro de locks.

### Community 24 - "query_whatsapp_sqlite_ro"
Cohesion: 0.21
Nodes (12): Connection, get_wpn_database_path(), list_whatsapp_handlers_sqlite_ro(), _open_sqlite_readonly(), Path, query_whatsapp_sqlite_ro(), Lista los handlers AUMID relacionados con WhatsApp sin leer payloads ni chats., Lee unicamente contadores e IDs anonimos de toast en `wpndatabase.db` (sin… (+4 more)

### Community 25 - "TestMultiLayerApiAndKeymap"
Cohesion: 0.24
Nodes (3): format_qmk_keycode(), Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., TestMultiLayerApiAndKeymap

### Community 26 - ".refresh_status"
Cohesion: 0.17
Nodes (8): load_system_settings_store(), Path, Carga preferencias locales de bandeja/sistema (archivo gitignorado)., Habilita o deshabilita el autoarranque Windows y el icono de bandeja sin cerrar…, Consulta estado HID/XAP de forma segura ante desconexiones, reconexion USB o…, Resumen compacto de animaciones seguro para incluir en `/api/status`., save_system_settings_store(), utc_now_iso()

### Community 27 - "bridge_server.py"
Cohesion: 0.16
Nodes (17): default_autostart_provider(), Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Consulta, instala o desinstala el autoarranque silencioso mediante…, AudioVolumeSnapshot, Instantanea normalizada de volumen maestro Windows y estado de disponibilidad., is_whatsapp_window(), load_whatsapp_config_store(), Monitor nativo de WhatsApp Desktop via WinRT UserNotificationListener con… (+9 more)

### Community 28 - "AnimationTrack"
Cohesion: 0.10
Nodes (17): AnimationTrack, built_in_animation_presets(), _compositor_profiles_dir(), load_animations_store(), Path, Catalogo de presets de animacion en RAM listos para cargar o editar., Carga estado y pistas persistentes desde `profiles/animations.local.json`., Guarda de forma atomica pistas y ajustes globales en… (+9 more)

### Community 29 - "EventBus"
Cohesion: 0.29
Nodes (3): EventBus, Queue, Difusor pub/sub hilo-seguro basado en colas por cliente SSE.

### Community 31 - "TestBridgeAnimationsHttpAndTray"
Cohesion: 0.18
Nodes (9): _http_get_json(), _http_post_json(), Any, Event, Queue, Pruebas de integracion para bucle RAM en BridgeState, /api/animations, SSE y…, TestBridgeAnimationsHttpAndTray, _wait_until() (+1 more)

### Community 33 - "animations.py"
Cohesion: 0.33
Nodes (20): _coerce_channel(), _coerce_color_list(), _coerce_rgba(), _normalize_color_shift_params(), _normalize_fade_params(), _normalize_on_off_params(), _normalize_touch_params(), _normalize_volume_params() (+12 more)

### Community 34 - "._eval_single"
Cohesion: 0.20
Nodes (18): _blank_frame(), _clamp_u8(), _ease_01(), _envelope_trapezoid(), eval_color_shift(), eval_fade_in_out(), eval_on_off(), eval_volume_meter() (+10 more)

### Community 35 - "DropCtrlRawInputMonitor"
Cohesion: 0.07
Nodes (29): DropCtrlRawInputMonitor, _HIDP_CAPS, is_drop_ctrl_device_name(), is_volume_control_vkey(), map_raw_keyboard_to_led(), Any, Event, Receptor Win32 WM_INPUT (ctypes, 0 deps) filtrado por hardware Drop CTRL v2. (+21 more)

### Community 36 - "Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)"
Cohesion: 0.11
Nodes (17): 1. Objetivo y Alcance, 2. Invariantes de Seguridad, Privacidad y Hardware, 3.1 `src/animations.py` — Modelo de Datos, Evaluadores y Persistencia, 3.2 `src/monitors/raw_input.py` — Receptor `WM_INPUT` Filtrado por Hardware, 3.3 `src/monitors/audio_monitor.py` — Lector Nativo Windows Core Audio (`WASAPI`), 3.4 Bucle de Renderizado e Integración con `FrameCompositor` y `BridgeState`, 3. Diseño de Componentes Backend, 4. Superficie HTTP/SSE y Bandeja del Sistema (+9 more)

### Community 37 - "._mark_anim_dirty_locked"
Cohesion: 0.16
Nodes (5): Muestrea audio fuera de locks y actualiza el engine; retorna si cambio., Bucle dedicado ~30 FPS con reposo inteligente en inactividad (0% CPU)., Marca flush pendiente bajo `_anim_lock` incrementando generacion monotona., Recibe teclas/volumen de WM_INPUT; solo toma `_anim_lock` (nunca `self._lock`)., Persiste solo las pistas configuradas (nunca efimeras) sin tocar EEPROM.

### Community 38 - "compositor.py"
Cohesion: 0.27
Nodes (9): _clone_spec_value(), _normalize_animation_timing_fields(), normalize_rule_animation_spec(), Any, Compositor multicapa RGBA, control de brillo lineal 255 PWM y guardia de…, Devuelve `(minimum, strictly_positive)` para un campo temporal segun `effect`., Valida y normaliza una especificacion declarativa `animation` sin mutar la…, _timing_bounds_for_field() (+1 more)

### Community 39 - "Any"
Cohesion: 0.17
Nodes (8): _build_ephemeral_track_from_spec(), parse_color_input(), Any, Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`., Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y…, Dispara una alerta en la capa `alert` (prioridad 300) desde `/api/notify` en…, Evalua o simula reglas de procesos/dialogos en la capa `alert` en RAM., Construye y valida una AnimationTrack efimera a partir de una regla y sus…

### Community 40 - "ProcessMonitor"
Cohesion: 0.15
Nodes (6): AlertEvent, ProcessMonitor, Evento de alerta activo o historico proyectable sobre la capa `alert` (119…, Observador en segundo plano de procesos finalizados y dialogos que requieren…, Sincroniza la linea base de procesos activos sin disparar falsas salidas…, Ejecuta un ciclo de deteccion de procesos terminados, dialogos y expiracion TTL.

### Community 41 - "eval_touch_reactive"
Cohesion: 0.15
Nodes (11): _collect_active_touch_pulses(), eval_touch_reactive(), _normalize_scope(), Resuelve y valida la lista ordenada de LEDs destino segun `target_mode`., Pulso tactil capturado desde el teclado fisico Drop CTRL v2., Devuelve la lista ordenada de indices LED `[0..118]` afectados., Evaluador determinista de pulsos tactiles (`key_fade`, `ripple`,…, resolve_target_leds() (+3 more)

### Community 42 - "WinXapChannel"
Cohesion: 0.16
Nodes (6): Array, _OVERLAPPED, Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel

### Community 43 - "Win32TrayIcon"
Cohesion: 0.21
Nodes (7): main(), run_server(), Any, Icono de bandeja de Windows con menu contextual y refresco por eventos del…, Alias para refrescar estado e icono de bandeja sin bloquear el llamador., _setup_win32_apis(), Win32TrayIcon

### Community 44 - "._apply_window_evaluation"
Cohesion: 0.17
Nodes (5): Sincroniza una pista efimera en AnimationEngine; devuelve True si hubo cambios., Sincroniza pistas efimeras de app_profile, alert y whatsapp bajo `self._lock`., Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM., Previsualiza una regla en la capa `app_profile` en RAM sin escribir EEPROM., Evalua manualmente o con ventana simulada las reglas activas en RAM.

### Community 45 - "XapTransport"
Cohesion: 0.25
Nodes (3): Protocol, Contrato minimo de transporte XAP sincrono/hilo-seguro., XapTransport

### Community 46 - "test_compositor.py"
Cohesion: 0.23
Nodes (12): built_in_lighting_presets(), list_lighting_presets(), load_lighting_preset(), Path, Normaliza un identificador seguro de archivo bajo…, Catalogo base de presets seguros listos para probar sin hardware previo., Enumera presets incorporados y guardados en disco (`profiles/lighting_*.json`)., Guarda un preset visual JSON de 119 LEDs en `profiles/lighting_<slug>.json`. (+4 more)

### Community 48 - "Global Constraints"
Cohesion: 0.18
Nodes (10): Checklist Self-Review vs Spec (`docs/superpowers/specs/2026-11-13-animation-engine-design.md`), Global Constraints, Motor de Animaciones en Tiempo Real, Tacto Hibrido y Barra de Volumen — Plan de Implementacion, Task 1: Motor Puro de Animaciones, Evaluadores Matematicos, Presets y Persistencia (`src/animations.py`), Task 2: Monitor Táctil `WM_INPUT` Filtrado por Hardware (`src/monitors/raw_input.py`), Task 3: Monitor de Audio Nativo Windows WASAPI (`src/monitors/audio_monitor.py`), Task 4: Compositor No Destructivo e Integracion en Modelos de Reglas (`compositor.py`, `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`), Task 5: Bucle en Tiempo Real en `BridgeState`, Endpoints `/api/animations`, SSE y Bandeja (`src/bridge_server.py`, `src/tray.py`) (+2 more)

### Community 49 - "WinRtNotificationWorker"
Cohesion: 0.24
Nodes (5): Popen, _matches_aumid(), Subproceso persistente hidden de Windows PowerShell para WinRT…, Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer…, WinRtNotificationWorker

### Community 50 - ".apply_overlay"
Cohesion: 0.17
Nodes (7): Ejecuta un paso de evaluacion, composicion, envio HID y evento SSE., Re-proyecta capas activas en RAM tras reconexion USB sin tocar EEPROM., Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB., Estado actual del compositor multicapa RGBA, energia USB y presets., Evalua pistas activas bajo `_anim_lock` y devuelve datos puros inmutables., Compone L0 de forma no destructiva combinando capas estaticas y pistas activas., Compone capas hardware `L1..L7` afectadas por pistas `hardware_layer` con…

### Community 51 - ".compose_with_extras"
Cohesion: 0.29
Nodes (5): _coerce_int_no_bool(), PowerBudgetReport, Fusiona capas estaticas habilitadas y overlays temporales sin mutar…, Fusiona capas activas, aplica ganancia/modo de brillo y guardia USB., Telemetria de consumo estimado y recorte/escalado por presupuesto USB.

### Community 53 - "test_animations.py"
Cohesion: 0.26
Nodes (9): ActionDialogInfo, ProcessAlertRule, Instantanea de un proceso activo del sistema operativo., Ventana o cuadro de dialogo visible susceptible de requerir accion del usuario., Regla declarativa para disparar alertas visuales en la capa `alert` (prioridad…, RunningProcessInfo, Pruebas unitarias del motor puro de animaciones (Task 1)., TestCompositorAndRuleAnimationSchema (+1 more)

### Community 54 - "BridgeRequestHandler"
Cohesion: 0.25
Nodes (4): BaseHTTPRequestHandler, HTTPStatus, BridgeRequestHandler, Manejador HTTP/SSE estandar para UI estatica (`web/`) y API `/api/*`.

### Community 55 - "Any"
Cohesion: 0.18
Nodes (5): _parse_rgba(), Any, _query_exe_path_win32(), Vigilancia puntual (one-shot) de un proceso o PID activo hasta su finalizacion., WatchedProcessTarget

### Community 56 - "UsbDeviceWatcher"
Cohesion: 0.22
Nodes (3): Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con…, UsbDeviceWatcher, TestStage7UsbWatcherTrayAndHelpers

### Community 57 - "usb_watcher.py"
Cohesion: 0.27
Nodes (7): _DEV_BROADCAST_DEVICEINTERFACE_W, _GUID, Any, Event, Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de…, _setup_win32(), _WNDCLASSEXW

### Community 59 - ".__init__"
Cohesion: 0.40
Nodes (3): Inicia el hilo en tiempo real (~30 FPS) para animaciones en RAM., get_physical_layout(), Devuelve geometria normalizada en unidades clave para los 119 LEDs en UI.

## Knowledge Gaps
- **62 isolated node(s):** `_RAWINPUTHEADER`, `_RAWMOUSE_BUTTONS`, `_RAWMOUSE_UNION`, `_RAWMOUSE`, `_RAWKEYBOARD` (+57 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 409 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **8 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `FrameCompositor`, `config.py`, `CtrlV2XapClient`, `.append_log`, `FakeXapTransport`, `audio_monitor.py`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `process_monitor.py`, `RgbaPixel`, `WhatsappMonitor`, `smoke_test_animations.py`, `TestSystemAutostartAndTrayControls`, `AnimationEngine`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `query_whatsapp_sqlite_ro`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `bridge_server.py`, `AnimationTrack`, `._sync_whatsapp_layer_locked`, `TestBridgeAnimationsHttpAndTray`, `DropCtrlRawInputMonitor`, `._mark_anim_dirty_locked`, `Any`, `ProcessMonitor`, `Win32TrayIcon`, `._apply_window_evaluation`, `test_compositor.py`, `.apply_overlay`, `TestStage6HttpAndCompositorIntegration`, `test_animations.py`, `UsbDeviceWatcher`, `TestStage5HttpIntegration`, `.__init__`?**
  _High betweenness centrality (0.191) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `FrameCompositor`, `compute_frame_power_ratio`, `CtrlV2XapClient`, `.append_log`, `FakeXapTransport`, `audio_monitor.py`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `AnimationEngine`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `BridgeState`, `TestMultiLayerApiAndKeymap`, `bridge_server.py`, `AnimationTrack`, `TestBridgeAnimationsHttpAndTray`, `animations.py`, `._eval_single`, `compositor.py`, `Any`, `ProcessMonitor`, `eval_touch_reactive`, `._apply_window_evaluation`, `test_compositor.py`, `.apply_overlay`, `.compose_with_extras`, `TestStage6HttpAndCompositorIntegration`, `test_animations.py`, `Any`, `TestStage5HttpIntegration`, `blend_rgba`?**
  _High betweenness centrality (0.123) - this node is a cross-community bridge._
- **Why does `CtrlV2XapClient` connect `CtrlV2XapClient` to `compute_frame_power_ratio`, `.append_log`, `FakeXapTransport`, `audio_monitor.py`, `CtrlBridgeServer`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `smoke_test_animations.py`, `TestSystemAutostartAndTrayControls`, `test_etapa7_e2e.py`, `RgbLayerConfig`, `BridgeState`, `query_whatsapp_sqlite_ro`, `TestMultiLayerApiAndKeymap`, `bridge_server.py`, `TestBridgeAnimationsHttpAndTray`, `Any`, `XapTransport`, `test_compositor.py`, `.apply_overlay`, `TestStage6HttpAndCompositorIntegration`, `test_animations.py`, `TestStage5HttpIntegration`, `.__init__`?**
  _High betweenness centrality (0.043) - this node is a cross-community bridge._
- **Are the 38 inferred relationships involving `BridgeState` (e.g. with `AnimationEngine` and `AnimationTrack`) actually correct?**
  _`BridgeState` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 32 inferred relationships involving `RgbaPixel` (e.g. with `AnimationEngine` and `_blank_frame()`) actually correct?**
  _`RgbaPixel` has 32 INFERRED edges - model-reasoned connections that need verification._
- **Are the 12 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeAnimationsHttpAndTray`) actually correct?**
  _`CtrlV2XapClient` has 12 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeAnimationsHttpAndTray` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlBridgeServer` has 10 INFERRED edges - model-reasoned connections that need verification._