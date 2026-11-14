# Graph Report - DROP_CTRL  (2026-11-13)

## Corpus Check
- 47 files · ~122,465 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1285 nodes · 3432 edges · 54 communities (48 shown, 5 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 194 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `66187eaf`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- FrameCompositor
- 5. Bitácora de Progreso
- 4. Plan de Trabajo en Etapas
- .__init__
- compute_frame_power_ratio
- CtrlV2XapClient
- .transparent
- __init__.py
- FakeXapTransport
- initLightingPage
- audio_monitor.py
- CtrlBridgeServer
- xap_hid.py
- ForegroundWindowInfo
- process_monitor.py
- RgbaPixel
- WhatsappMonitorConfig
- Win32TrayIcon
- smoke_test_animations.py
- TestSystemAutostartAndTrayControls
- AnimationEngine
- bridge_server.py
- RgbLayerConfig
- BridgeState
- whatsapp_monitor.py
- TestMultiLayerApiAndKeymap
- .refresh_status
- TestBridgeServer
- VolumeSample
- EventBus
- Any
- TestBridgeAnimationsHttpAndTray
- animations.py
- ._eval_single
- DropCtrlRawInputMonitor
- Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)
- ._mark_anim_dirty_locked
- compositor.py
- ._clear_active_alert_locked
- raw_input.py
- eval_touch_reactive
- WinXapChannel
- backup_keyboard_config.py
- ._apply_window_evaluation
- read_config_blob
- test_compositor.py
- test_animations.py
- Global Constraints
- WinRtNotificationWorker
- ._process_raw_input_message
- .compose_with_extras
- TestStage6HttpAndCompositorIntegration
- TestStage7FullE2EReconnectAndShutdown

## God Nodes (most connected - your core abstractions)
1. `BridgeState` - 193 edges
2. `RgbaPixel` - 135 edges
3. `CtrlV2XapClient` - 90 edges
4. `CtrlBridgeServer` - 53 edges
5. `AnimationEngine` - 46 edges
6. `AnimationTrack` - 39 edges
7. `FakeXapTransport` - 39 edges
8. `initLightingPage()` - 38 edges
9. `apiFetch()` - 31 edges
10. `ForegroundWindowInfo` - 30 edges

## Surprising Connections (you probably didn't know these)
- `run_smoke()` --uses--> `XapHidError`  [INFERRED]
  scripts/smoke_test_animations.py → src/xap_hid.py
- `main()` --uses--> `XapDeviceNotFoundError`  [INFERRED]
  scripts/smoke_test_etapa1.py → src/xap_hid.py
- `TestAnimationEngineExtended` --uses--> `VolumeSample`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestWindowsAudioMonitor` --uses--> `VolumeSample`  [INFERRED]
  tests/test_animations.py → src/animations.py
- `TestAnimationEngineMathAndModels` --uses--> `AnimationTrack`  [INFERRED]
  tests/test_animations.py → src/animations.py

## Import Cycles
- None detected.

## Communities (54 total, 5 thin omitted)

### Community 0 - "FrameCompositor"
Cohesion: 0.16
Nodes (5): CompositorLayer, FrameCompositor, Compositor determinista de capas RGBA + pipeline de brillo y energia USB., Elimina una capa logica personalizada (protege 'base')., Capa logica ordenada por prioridad (mayor prioridad sobrescribe/mezcla sobre…

### Community 1 - "5. Bitácora de Progreso"
Cohesion: 0.11
Nodes (17): 1.1 Estado del Repositorio y Hardware Inicial, 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator"), 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+9 more)

### Community 2 - "4. Plan de Trabajo en Etapas"
Cohesion: 0.09
Nodes (21): 1.1 Estado del Repositorio Actual, 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop"), 1.3 Diagnóstico de Código y Errores Detectados, 1. Diagnóstico Técnico y de Diseño Inicial, 2. Hallazgos Importantes, 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos), 4. Plan de Trabajo en Etapas, 5. Bitácora de Progreso (+13 more)

### Community 3 - ".__init__"
Cohesion: 0.16
Nodes (14): main(), Valida .gitignore, .env.example, configuracion local y seguridad sin exponer…, Inicia el hilo en tiempo real (~30 FPS) para animaciones en RAM., AppConfig, load_config(), parse_env_file(), _parse_int(), Path (+6 more)

### Community 4 - "compute_frame_power_ratio"
Cohesion: 0.26
Nodes (10): build_smoke_frame(), main(), Smoke test vivo de Etapa 1 en RAM (nunca escribe EEPROM) sobre Drop CTRL v2., Construye un patron de prueba nitido (ESC boost blanco, F1-F4 ambar,…, apply_brightness_and_budget(), Aplica tope PWM, ganancia maestra y presupuesto USB a un frame de 119 LEDs., compute_frame_power_ratio(), Estima fraccion de consumo LED (0.0..1.0) considerando brillo efectivo por… (+2 more)

### Community 5 - "CtrlV2XapClient"
Cohesion: 0.08
Nodes (19): CtrlV2XapClient, OverlaySnapshot, pack_get_multiple_overlay_leds(), pack_set_multiple_overlay_leds(), Any, Lee lotes arbitrarios de LEDs en paquetes XAP de hasta 11 slots., Aplica actualizaciones en RAM mediante lotes de 57 B. Devuelve total de tramas., Aplica un mapa RGBA en RAM usando diff opcional cuando `previous` es conocido. (+11 more)

### Community 6 - ".transparent"
Cohesion: 0.13
Nodes (12): build_diagnostic_frame(), parse_color_input(), Aplica cambios RGBA en RAM por lotes de 57 B respetando presupuesto USB., Restaura snapshot pre-edicion en RAM o apaga capa overlay sin tocar EEPROM., Actualiza RGB Matrix global (`0x06.0x04.0x04`) en RAM (`confirm_eeprom`…, Convierte `#RRGGBB`, `#RRGGBBAA`, `{r,g,b,a}` o `[r,g,b,a]` a `RgbaPixel`., Persiste manualmente RGBOverlay (3817 B) en EEPROM solo bajo confirmacion…, Lee estado de todas las capas hardware L0..L7 (RGBOverlay, RGBLayer y Keymap) y… (+4 more)

### Community 8 - "FakeXapTransport"
Cohesion: 0.14
Nodes (12): IntEnum, KeyboardRoute, RgbMatrixRoute, XapStatus, XapSubsystem, Pruebas unitarias y de integracion HTTP/SSE para `src/bridge_server.py` y…, Pruebas unitarias e integracion HTTP para lectura, agregado y edicion de capas…, Pruebas unitarias e integracion HTTP/SSE para controles de Autoarranque y… (+4 more)

### Community 9 - "initLightingPage"
Cohesion: 0.06
Nodes (98): abortPrevious(), apiFetch(), connectEvents(), createLogRow(), createRuleAnimationController(), apply(), read(), reset() (+90 more)

### Community 10 - "audio_monitor.py"
Cohesion: 0.06
Nodes (33): c_void_p, skipUnless, AudioVolumeSnapshot, _check_hr(), _clamp_unit_level(), _com_release(), _ComEndpointState, _get_vtable_fn() (+25 more)

### Community 11 - "CtrlBridgeServer"
Cohesion: 0.07
Nodes (32): main(), Smoke test integrado en vivo para Etapa 2 (Bridge HTTP/SSE + Drop CTRL v2 en…, http_get_json(), http_get_text(), http_post_json(), main(), Smoke test en RAM viva (sin EEPROM) para Etapa 3 sobre Drop CTRL v2 real., http_get_json() (+24 more)

### Community 12 - "xap_hid.py"
Cohesion: 0.15
Nodes (19): find_uf2_drive(), main(), Path, Actualizador seguro TinyUF2 para flashear firmware oficial 1.1.0 con RGBOverlay., Busca la unidad montada por TinyUF2 verificando etiqueta de volumen e…, sha256_file(), main(), Sonda XAP read-only para Drop CTRL v2 usando exclusivamente Python stdlib +… (+11 more)

### Community 13 - "ForegroundWindowInfo"
Cohesion: 0.06
Nodes (35): Observadores nativos de bajo consumo (Win32 / WinRT) para CTRL-Studio., default_window_rules(), enumerate_open_windows_win32(), ForegroundWindowInfo, get_foreground_window_win32(), load_window_profiles_store(), _parse_rgba(), Any (+27 more)

### Community 14 - "process_monitor.py"
Cohesion: 0.05
Nodes (38): ActionDialogInfo, AlertEvent, default_process_alert_rules(), enumerate_action_dialogs_win32(), enumerate_running_processes_win32(), load_process_alerts_store(), _matches_process_pattern(), _matches_title_pattern() (+30 more)

### Community 15 - "RgbaPixel"
Cohesion: 0.15
Nodes (10): blend_animation_pixel(), Combina `top` sobre `bottom` en modo `alpha` o `additive`., blend_additive(), blend_rgba(), Combina `top` sobre `bottom` preservando alpha=0 para transparencia sobre…, Combina `top` sobre `bottom` mediante suma aditiva escalada por `top.a / 255`., Color RGBA para RGBOverlay (`alpha=255` aplica boost 0..255 directo en…, RgbaPixel (+2 more)

### Community 16 - "WhatsappMonitorConfig"
Cohesion: 0.12
Nodes (13): _parse_rgba(), Any, Configuracion persistente del indicador LED para WhatsApp Desktop (solo…, Genera la mascara RGBA (alpha=0 en LEDs no asignados) para capa `whatsapp`…, Observador no intrusivo de avisos pendientes de WhatsApp en capa `whatsapp`…, Consulta WinRT (primario) o SQLite RO (fallback automatico cuando WinRT…, Consulta notificaciones reales sin leer contenido e informa si cambio el estado…, Metadatos anonimizados de notificaciones pendientes (sin cuerpos de chat ni… (+5 more)

### Community 17 - "Win32TrayIcon"
Cohesion: 0.06
Nodes (28): _DEV_BROADCAST_DEVICEINTERFACE_W, _GUID, Any, Event, Observador Win32 `WM_DEVICECHANGE` (ctypes, 0 deps) para deteccion rapida de…, Escucha eventos HID PnP (`WM_DEVICECHANGE`) y dispara resincronizacion USB con…, _setup_win32(), UsbDeviceWatcher (+20 more)

### Community 18 - "smoke_test_animations.py"
Cohesion: 0.06
Nodes (25): BaseHTTPRequestHandler, HTTPStatus, _AuditedChannelProxy, _AuditedCtrlClient, http_get_json(), http_post_json(), _LiveXapAuditStats, main() (+17 more)

### Community 20 - "AnimationEngine"
Cohesion: 0.11
Nodes (10): AnimationEngine, AnimationTrack, Gestor de pistas apilables, pulsos tactiles, muestras de audio y evaluacion RAM., Evalua una pista individual y devuelve un frame completo de 119 `RgbaPixel`., Devuelve True si la pista indicada esta habilitada y activa en `now_mono`., Evalua todas las pistas activas agrupadas por `(scope, scope_id)`., Devuelve overlays evaluados por `(scope, scope_id)` ordenados por prioridad., Pista de animacion apilable vinculada a una capa, regla o destino fisico. (+2 more)

### Community 21 - "bridge_server.py"
Cohesion: 0.13
Nodes (16): _configure_stdio_streams(), default_autostart_provider(), _is_bridge_already_running(), load_system_settings_store(), main(), Path, Puente local HTTP + SSE en Python stdlib para CTRL-Studio (loopback 127.0.0.1)., Carga preferencias locales de bandeja/sistema (archivo gitignorado). (+8 more)

### Community 22 - "RgbLayerConfig"
Cohesion: 0.20
Nodes (4): Configuracion global RGB Matrix (0x06.0x04.0x03/0x04)., Configuracion RGB por capa QMK (`0x02.0x02` / `0x02.0x03`)., RgbLayerConfig, RgbMatrixConfig

### Community 23 - "BridgeState"
Cohesion: 0.10
Nodes (6): BridgeState, Envia deltas L0 y L1..L7 a RAM del teclado solo cuando cambia el frame o falta…, Reabre el canal HID XAP y resincroniza las capas activas en RAM., Estado compartido del teclado Drop CTRL v2, overlay en RAM y log SSE., Detiene el hilo de animaciones de forma segura sin esperas dentro de locks., Sincroniza una capa L0..L7 hacia RAM HID consultando HW si falta en cache.

### Community 24 - "whatsapp_monitor.py"
Cohesion: 0.13
Nodes (22): Connection, get_wpn_database_path(), is_whatsapp_window(), list_whatsapp_handlers_sqlite_ro(), load_whatsapp_config_store(), _matches_aumid(), _open_sqlite_readonly(), Path (+14 more)

### Community 25 - "TestMultiLayerApiAndKeymap"
Cohesion: 0.24
Nodes (3): format_qmk_keycode(), Convierte un keycode uint16 de QMK 0.25.x en etiqueta legible compacta., TestMultiLayerApiAndKeymap

### Community 26 - ".refresh_status"
Cohesion: 0.13
Nodes (11): Ejecuta un paso de evaluacion, composicion, envio HID y evento SSE., Habilita o deshabilita el autoarranque Windows y el icono de bandeja sin cerrar…, Re-proyecta capas activas en RAM tras reconexion USB sin tocar EEPROM., Consulta estado HID/XAP de forma segura ante desconexiones, reconexion USB o…, Actualiza modo ESTANDAR/BOOST, presupuesto USB y ganancia maestra en RAM., Resumen compacto de animaciones seguro para incluir en `/api/status`., Evalua pistas activas bajo `_anim_lock` y devuelve datos puros inmutables., Compone L0 de forma no destructiva combinando capas estaticas y pistas activas. (+3 more)

### Community 28 - "VolumeSample"
Cohesion: 0.13
Nodes (13): built_in_animation_presets(), _compositor_profiles_dir(), load_animations_store(), Path, Catalogo de presets de animacion en RAM listos para cargar o editar., Carga estado y pistas persistentes desde `profiles/animations.local.json`., Guarda de forma atomica pistas y ajustes globales en…, Instantanea normalizada del volumen maestro Windows para pistas OSD. (+5 more)

### Community 29 - "EventBus"
Cohesion: 0.29
Nodes (3): EventBus, Queue, Difusor pub/sub hilo-seguro basado en colas por cliente SSE.

### Community 30 - "Any"
Cohesion: 0.12
Nodes (7): Any, Actualiza cache de estado y difunde `animations_updated` fuera de locks., Devuelve estado completo del motor de animaciones, pistas, audio y tacto., Procesa CRUD, presets, simulacion, tacto y detencion de animaciones en RAM., Estado actual del compositor multicapa RGBA, energia USB y presets., Ejecuta acciones sobre capas hardware L0..L7 y capas logicas del compositor., Consulta WinRT/SQLite RO o simula aviso WhatsApp en capa `whatsapp` (RAM).

### Community 31 - "TestBridgeAnimationsHttpAndTray"
Cohesion: 0.17
Nodes (9): _http_get_json(), _http_post_json(), Any, Event, Queue, Pruebas de integracion para bucle RAM en BridgeState, /api/animations, SSE y…, TestBridgeAnimationsHttpAndTray, _wait_until() (+1 more)

### Community 33 - "animations.py"
Cohesion: 0.33
Nodes (20): _coerce_channel(), _coerce_color_list(), _coerce_rgba(), _normalize_color_shift_params(), _normalize_fade_params(), _normalize_on_off_params(), _normalize_touch_params(), _normalize_volume_params() (+12 more)

### Community 34 - "._eval_single"
Cohesion: 0.20
Nodes (18): _blank_frame(), _clamp_u8(), _ease_01(), _envelope_trapezoid(), eval_color_shift(), eval_fade_in_out(), eval_on_off(), eval_volume_meter() (+10 more)

### Community 35 - "DropCtrlRawInputMonitor"
Cohesion: 0.16
Nodes (7): DropCtrlRawInputMonitor, Evento tactil efimero en RAM (sin texto ni historial en disco)., Monitor WM_INPUT exclusivo de Drop CTRL para tacto efimero en RAM y teclas de…, Inyecta un evento tactil o de volumen simulado sin escribir en hardware ni…, Detecta usos de volumen en pagina HID Consumer Control (0x0C) de Drop CTRL., RawKeyEvent, TestRawInputFilterAndMapping

### Community 36 - "Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)"
Cohesion: 0.11
Nodes (17): 1. Objetivo y Alcance, 2. Invariantes de Seguridad, Privacidad y Hardware, 3.1 `src/animations.py` — Modelo de Datos, Evaluadores y Persistencia, 3.2 `src/monitors/raw_input.py` — Receptor `WM_INPUT` Filtrado por Hardware, 3.3 `src/monitors/audio_monitor.py` — Lector Nativo Windows Core Audio (`WASAPI`), 3.4 Bucle de Renderizado e Integración con `FrameCompositor` y `BridgeState`, 3. Diseño de Componentes Backend, 4. Superficie HTTP/SSE y Bandeja del Sistema (+9 more)

### Community 37 - "._mark_anim_dirty_locked"
Cohesion: 0.18
Nodes (5): Muestrea audio fuera de locks y actualiza el engine; retorna si cambio., Bucle dedicado ~30 FPS con reposo inteligente en inactividad (0% CPU)., Marca flush pendiente bajo `_anim_lock` incrementando generacion monotona., Recibe teclas/volumen de WM_INPUT; solo toma `_anim_lock` (nunca `self._lock`)., Persiste solo las pistas configuradas (nunca efimeras) sin tocar EEPROM.

### Community 38 - "compositor.py"
Cohesion: 0.20
Nodes (17): built_in_lighting_presets(), _clone_spec_value(), _coerce_int_no_bool(), list_lighting_presets(), load_lighting_preset(), _normalize_animation_timing_fields(), normalize_rule_animation_spec(), Any (+9 more)

### Community 39 - "._clear_active_alert_locked"
Cohesion: 0.14
Nodes (5): _build_ephemeral_track_from_spec(), Sincroniza una pista efimera en AnimationEngine; devuelve True si hubo cambios., Dispara una alerta en la capa `alert` (prioridad 300) desde `/api/notify` en…, Evalua o simula reglas de procesos/dialogos en la capa `alert` en RAM., Construye y valida una AnimationTrack efimera a partir de una regla y sus…

### Community 40 - "raw_input.py"
Cohesion: 0.14
Nodes (13): Event, Receptor Win32 WM_INPUT (ctypes, 0 deps) filtrado por hardware Drop CTRL v2., _RAWHID, _RAWINPUT, _RAWINPUT_DATA, _RAWINPUTDEVICE, _RAWINPUTHEADER, _RAWKEYBOARD (+5 more)

### Community 41 - "eval_touch_reactive"
Cohesion: 0.15
Nodes (11): _collect_active_touch_pulses(), eval_touch_reactive(), _normalize_scope(), Resuelve y valida la lista ordenada de LEDs destino segun `target_mode`., Pulso tactil capturado desde el teclado fisico Drop CTRL v2., Devuelve la lista ordenada de indices LED `[0..118]` afectados., Evaluador determinista de pulsos tactiles (`key_fade`, `ripple`,…, resolve_target_leds() (+3 more)

### Community 42 - "WinXapChannel"
Cohesion: 0.18
Nodes (6): Array, _OVERLAPPED, Canal HID overlapped hilo-seguro para tramas QMK XAP en Windows., Envia trama XAP con ruta de 2 o mas bytes y devuelve (status, payload)., Atajo compatible para rutas estandar de 2 bytes `(subsystem, route)`., WinXapChannel

### Community 43 - "backup_keyboard_config.py"
Cohesion: 0.19
Nodes (9): RuntimeError, capture_full_backup(), describe_keycode(), main(), Backup completo read-only de keymap (todas las capas), RGB y ConfigBlob del…, Devuelve etiqueta legible aproximada junto al codigo hex QMK., Lee por XAP toda la configuracion viva del teclado sin modificar RAM ni EEPROM., format_qmk_version() (+1 more)

### Community 44 - "._apply_window_evaluation"
Cohesion: 0.23
Nodes (3): Sincroniza pistas efimeras de app_profile, alert y whatsapp bajo `self._lock`., Previsualiza una regla en la capa `app_profile` en RAM sin escribir EEPROM., Evalua manualmente o con ventana simulada las reglas activas en RAM.

### Community 45 - "read_config_blob"
Cohesion: 0.18
Nodes (7): Protocol, Error devuelto por el firmware QMK XAP para una ruta especifica., Contrato minimo de transporte XAP sincrono/hilo-seguro., Descarga y descomprime el JSON ConfigBlob desde QMK XAP (`0x01, 0x05/0x06`)., read_config_blob(), XapCommandError, XapTransport

### Community 46 - "test_compositor.py"
Cohesion: 0.21
Nodes (7): Normaliza un identificador seguro de archivo bajo…, Guarda un preset visual JSON de 119 LEDs en `profiles/lighting_<slug>.json`., sanitize_preset_slug(), save_lighting_preset(), _parse_rgba(), Genera los 119 pixeles RGBA de la capa `alert` (alpha=0 donde no pinta)., Pruebas unitarias y HTTP de composicion multicapa, brillo 255 PWM, presets y…

### Community 47 - "test_animations.py"
Cohesion: 0.21
Nodes (7): is_volume_control_vkey(), map_raw_keyboard_to_led(), Indica si el Virtual-Key corresponde a control de volumen Windows., Convierte (MakeCode, Flags, VKey) de RAWKEYBOARD a indice LED fisico [0..86]., Procesa un paquete RAWKEYBOARD ya filtrado y deduplica auto-repeat MAKE., Pruebas unitarias del motor puro de animaciones (Task 1)., TestAnimationsUiDecouplingContract

### Community 48 - "Global Constraints"
Cohesion: 0.18
Nodes (10): Checklist Self-Review vs Spec (`docs/superpowers/specs/2026-11-13-animation-engine-design.md`), Global Constraints, Motor de Animaciones en Tiempo Real, Tacto Hibrido y Barra de Volumen — Plan de Implementacion, Task 1: Motor Puro de Animaciones, Evaluadores Matematicos, Presets y Persistencia (`src/animations.py`), Task 2: Monitor Táctil `WM_INPUT` Filtrado por Hardware (`src/monitors/raw_input.py`), Task 3: Monitor de Audio Nativo Windows WASAPI (`src/monitors/audio_monitor.py`), Task 4: Compositor No Destructivo e Integracion en Modelos de Reglas (`compositor.py`, `process_monitor.py`, `whatsapp_monitor.py`, `window_monitor.py`), Task 5: Bucle en Tiempo Real en `BridgeState`, Endpoints `/api/animations`, SSE y Bandeja (`src/bridge_server.py`, `src/tray.py`) (+2 more)

### Community 49 - "WinRtNotificationWorker"
Cohesion: 0.28
Nodes (4): Popen, Subproceso persistente hidden de Windows PowerShell para WinRT…, Consulta WinRT devolviendo solo acceso, AUMID e IDs de toast (sin leer…, WinRtNotificationWorker

### Community 50 - "._process_raw_input_message"
Cohesion: 0.32
Nodes (4): _HIDP_CAPS, is_drop_ctrl_device_name(), Any, Devuelve True solo si el device path HID corresponde a Drop CTRL…

### Community 51 - ".compose_with_extras"
Cohesion: 0.33
Nodes (4): PowerBudgetReport, Fusiona capas estaticas habilitadas y overlays temporales sin mutar…, Fusiona capas activas, aplica ganancia/modo de brillo y guardia USB., Telemetria de consumo estimado y recorte/escalado por presupuesto USB.

## Knowledge Gaps
- **61 isolated node(s):** `_RAWINPUTHEADER`, `_RAWMOUSE_BUTTONS`, `_RAWMOUSE_UNION`, `_RAWMOUSE`, `_RAWKEYBOARD` (+56 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 407 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **5 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `BridgeState` connect `BridgeState` to `FrameCompositor`, `.__init__`, `CtrlV2XapClient`, `.transparent`, `FakeXapTransport`, `audio_monitor.py`, `CtrlBridgeServer`, `ForegroundWindowInfo`, `process_monitor.py`, `RgbaPixel`, `WhatsappMonitorConfig`, `Win32TrayIcon`, `smoke_test_animations.py`, `TestSystemAutostartAndTrayControls`, `AnimationEngine`, `bridge_server.py`, `RgbLayerConfig`, `whatsapp_monitor.py`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `TestBridgeServer`, `Any`, `TestBridgeAnimationsHttpAndTray`, `DropCtrlRawInputMonitor`, `._mark_anim_dirty_locked`, `._clear_active_alert_locked`, `._apply_window_evaluation`, `test_compositor.py`, `test_animations.py`, `TestStage6HttpAndCompositorIntegration`, `TestStage7FullE2EReconnectAndShutdown`?**
  _High betweenness centrality (0.198) - this node is a cross-community bridge._
- **Why does `RgbaPixel` connect `RgbaPixel` to `FrameCompositor`, `compute_frame_power_ratio`, `CtrlV2XapClient`, `.transparent`, `FakeXapTransport`, `xap_hid.py`, `ForegroundWindowInfo`, `process_monitor.py`, `WhatsappMonitorConfig`, `smoke_test_animations.py`, `AnimationEngine`, `bridge_server.py`, `BridgeState`, `whatsapp_monitor.py`, `TestMultiLayerApiAndKeymap`, `.refresh_status`, `VolumeSample`, `TestBridgeAnimationsHttpAndTray`, `animations.py`, `._eval_single`, `compositor.py`, `._clear_active_alert_locked`, `eval_touch_reactive`, `test_compositor.py`, `test_animations.py`, `.compose_with_extras`, `TestStage6HttpAndCompositorIntegration`, `TestStage7FullE2EReconnectAndShutdown`?**
  _High betweenness centrality (0.111) - this node is a cross-community bridge._
- **Why does `AnimationEngine` connect `AnimationEngine` to `animations.py`, `._eval_single`, `.__init__`, `eval_touch_reactive`, `RgbaPixel`, `test_animations.py`, `bridge_server.py`, `BridgeState`, `VolumeSample`?**
  _High betweenness centrality (0.040) - this node is a cross-community bridge._
- **Are the 38 inferred relationships involving `BridgeState` (e.g. with `AnimationEngine` and `AnimationTrack`) actually correct?**
  _`BridgeState` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 32 inferred relationships involving `RgbaPixel` (e.g. with `AnimationEngine` and `_blank_frame()`) actually correct?**
  _`RgbaPixel` has 32 INFERRED edges - model-reasoned connections that need verification._
- **Are the 12 inferred relationships involving `CtrlV2XapClient` (e.g. with `BridgeState` and `TestBridgeAnimationsHttpAndTray`) actually correct?**
  _`CtrlV2XapClient` has 12 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `CtrlBridgeServer` (e.g. with `TestBridgeAnimationsHttpAndTray` and `TestBridgeSecurityAndDisconnectedState`) actually correct?**
  _`CtrlBridgeServer` has 10 INFERRED edges - model-reasoned connections that need verification._