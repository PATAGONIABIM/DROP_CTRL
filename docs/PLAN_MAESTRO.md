# Plan Maestro: CTRL-Studio (Drop CTRL v2 Lighting & Automation Suite)

> ### Reglas Obligatorias de Continuidad, Arquitectura y Despliegue:
>
> 1. **Actualización Obligatoria de Documentación (Documento Vivo)**:
>    - Se deben actualizar obligatoriamente las secciones de **Bitácora de Progreso** y **Hallazgos Importantes** al concluir con éxito cada una de las etapas del plan.
>    - El plan no es un artefacto estático: es un documento vivo que evoluciona, registra impedimentos resueltos, índices LED físicos verificados, particularidades HID/Windows y nuevos requerimientos surgidos durante cada sesión de trabajo.
>
> 2. **Arquitectura Desacoplada y Homogeneidad Estricta**:
>    - Cada módulo o vista se divide obligatoriamente en tres capas desacopladas:
>      - **Capa de Presentación / Entrada Semántica**: Un archivo HTML independiente por función en `web/` (`index.html`, `lighting.html`, `profiles.html`, `alerts.html`, `whatsapp.html`, `brightness.html`).
>      - **Capa de Estilos Compartida (`web/style.css`)**: Archivo único central bajo el sistema visual **Editorial Monocromático Barlow**. Queda prohibido duplicar hojas CSS dispersas o usar estilos inline decorativos.
>      - **Capa de Lógica Central Compartida (`web/core.js` y `src/`)**: Funciones únicas reutilizables de transporte HTTP/SSE, cancelación `AbortController`, mapeo de los `119` LEDs, composición de capas y exportación JSON.
>    - **Estandarización Rigurosa de Identificadores y Clases**: Todas las vistas compartirán exactamente `.container`, `.topbar`, `.card`, `.stat-card`, `.stat-val`, `.table-container`, `.kbd-grid`, `.btn`, `.badge-status`, `#deviceStatus`, `#btnApply`, `#btnStop`, `#logBody`, `#statLeds`, `#statMaxPwm`.
>
> 3. **Regeneración de Herramientas de Análisis y Grafos (Auditoría Técnica Previa)**:
>    - Al contar con `graphify` (`python -m graphify update .`) y scripts de verificación en el entorno, es **obligatorio ejecutar la actualización del grafo y las pruebas de la etapa sin errores antes de realizar el `git push`** al concluir cada etapa.
>
> 4. **Sincronización Git Obligatoria y Atómica (`git push` por etapa)**:
>    - Por cada etapa concluida y verificada con éxito, se realizará commit descriptivo y `git push origin main` inmediato, sin acumular múltiples etapas.
>
> 5. **Cadencia de Incorporación Controlada (1 Módulo por Sesión)**:
>    - Cada nuevo módulo o integración se implementará y verificará en hardware real a razón de **uno por sesión de trabajo** antes de pasar al siguiente.
>
> 6. **Seguridad Estricta de Credenciales, Privacidad y Pruebas Seguras**:
>    - Nunca almacenar credenciales, tokens ni contenido privado de chats en código fuente o Git.
>    - Usar `.env` local (ignorado en `.gitignore`) sincronizado con `.env.example` y validado con `scripts/test_env_config.py`.
>    - El monitor de WhatsApp leerá solo contadores/identificadores de aplicación en RAM, sin guardar cuerpos de mensajes en disco.
>
> 7. **Diagnóstico Preciso y de Bajo Consumo**:
>    - Todo cambio dinámico por programa activo o notificación se enviará **exclusivamente a RAM** (`SetMultipleRGBOverlayLEDs`) usando *diff* incremental, sin desgastar la EEPROM (`SaveRGBOverlay` queda reservado al botón manual de guardado). Los monitores usarán eventos Win32 o intervalos ligeros.
>
> 8. **Aislamiento de Red y Puente Local Seguro sin Dependencias Pesadas**:
>    - La comunicación HID con `mi_02` (`0xFF51/0x0058`) y la observación del SO correrán en un micro-puente local (`src/bridge_server.py`) basado en biblioteca estándar de Python en `127.0.0.1`, lanzado con `INICIAR_CTRL_STUDIO.bat`.

---

## Descripción del Proyecto y Arquitectura

**CTRL-Studio** es un sistema local desacoplado de gestión, edición visual e iluminación reactiva en tiempo real para el teclado **Drop CTRL v2**, diseñado para subsanar las carencias del configurador oficial de Drop y convertir el teclado en un indicador contextual de aplicaciones activas, estado de procesos del sistema y notificaciones pendientes de WhatsApp.

### Características y Especificaciones de la Aplicación:
- **Naturaleza del Sistema**: Aplicación web local + demonio Python estándar (`src/`) desacoplados en vistas semánticas (`web/*.html`), estilos compartidos (`web/style.css`), núcleo cliente (`web/core.js`) y drivers nativos (`ctypes` Win32 HID/WinEvent + WinRT).
- **Mecanismo de Ejecución Rápida**: Lanzador `INICIAR_CTRL_STUDIO.bat` que inicia el puente local en loopback y abre `web/index.html` sin dependencias pesadas.
- **Diagnóstico Preciso y de Bajo Consumo**: Comandos read-only XAP (`0x00/0x01/0x02/0x06`), lotes de hasta `11` LEDs en `57 B` sobre RAM y hooks Win32 guiados por eventos.
- **Sistema Visual y Conceptual**: Rigor editorial impreso, tipografía **Barlow / Barlow Mono**, escala monocromática de alto contraste y cero relleno visual (*anti AI slop*), reservando el color RGB estrictamente al mapa de `119` LEDs del teclado.

---

## 1. Diagnóstico Técnico y de Diseño Inicial

### 1.1 Estado del Repositorio y Hardware Inicial
- **Ubicación de trabajo**: `d:\DROP_CTRL` (referencia original en `docs/plantilla.md`).
- **Dispositivo detectado en vivo (lectura 0 escrituras)**:
  - `Drop Inc. CTRL v2` (`VID=0x359B`, `PID=0x0009`, `Ver=0x0200`).
  - Interfaz HID XAP (`mi_02`): `usagePage=0xFF51` (`65361`), `usage=0x0058` (`88`), `in=65 B`, `out=65 B`, `feat=0 B`.
  - Estado inicial leído antes del upgrade a `1.1.0`: `XAP 0.3.0`, `QMK 0.20.8`, `ConfigBlob 1615 B` (`STM32F303`, `tinyuf2`, matriz `8x11`, `IS31FL3733`, `max_brightness: 191`), `Keyboard Caps = 0x1F` (solo rutas `0..4`, sin `RGBOverlay`), `Lighting Caps = 0x12` (`RGB Matrix Caps = 0x3E`, modo actual `22 Raindrops`, `val=191`).

### 1.2 Diagnóstico de Usabilidad ("Por Qué No Se Pueden Setear Teclas en Drop Configurator")
1. **UI sin soporte por tecla ni global directo**: `CustomizeLighting/index.tsx` y `LayerOptions.tsx` solo exponen override global por capa (`SetRGBLayer` en todas las teclas juntas), sin selector por tecla (`87` teclas + `32` underglow) ni control directo de `Lighting 0x06.0x04`.
2. **Desbloqueo físico obligatorio en JS**: `UnlockBanner.tsx` y `packages/main/dist/index.mjs` exigen mantener/pulsar `ESC` (`[0,0]`) durante hasta `5 s` con caducidad a `60 s` antes de permitir editar iluminación, pese a que el firmware no exige bit seguro en esas rutas.
3. **Funcionalidad oculta en el firmware `1.1.0` oficial**: `drop_ctrl_v2_stock_xap_enabled_1_1_0.uf2` ya implementa `RGBOverlay` (`0x02` rutas `5..12, 15`) para los `119` LEDs con mezcla alfa, pero el configurador oficial ni expone sus rutas en IPC ni incluye UI para editarlas, además de que el teclado viene con `0.20.8` de fábrica.

### 1.3 Diagnóstico de Código y Particularidades Técnicas Heredadas
1. **Estado desincronizado en `CustomizeLighting/index.tsx`**: Uso de `useState` inicializado al montar + `throttle(..., 250)` en `useCallback(..., [])`.
2. **Lista blanca incompleta en `packages/main/dist/index.mjs`**: Faltan rutas `5..12, 15` (`RGBOverlay`) y rutas `2..5` de `Lighting -> RGB Matrix (0x06.0x04)`.
3. **Consumo innecesario de Electron (~100+ MB)**: Reemplazable por micro-puente Python stdlib (`ctypes` + `ThreadingHTTPServer`) + navegador local.

---

## 2. Hallazgos Importantes

> *Sección viva actualizada tras completar cada etapa.*

1. **[Protocolo `RGBOverlay` (`drop_ctrl_v2_stock_xap_enabled_1_1_0.uf2`)]**:
   - Subsistema `Keyboard (0x02)` agrega rutas `5` (`GetRGBOverlayEnabled`), `6` (`SetRGBOverlayEnabled`), `7` (`GetRGBOverlayLayerEnable`), `8` (`SetRGBOverlayLayerEnable`), `9` (`GetRGBOverlayLED`), `10` (`SetRGBOverlayLED`), `11` (`GetMultipleRGBOverlayLEDs`), `12` (`SetMultipleRGBOverlayLEDs`: paquete fijo de `57 B` `[layer, count<=11, idx[11], rgba[44]]`), `15` (`SaveRGBOverlay` -> EEPROM `3817 B`).
   - Blending por canal `alpha`: `0` transparente (pasa animación base), `255` sólido directo, `1..254` mezcla sobre framebuffer vivo (`(alpha * overlay + (255-alpha) * base) >> 8`).
2. **[Cero Bloqueo `ESC` Necesario en Firmware]**:
   - Desensamblado `0x0800998E..0x080099AE` y tabla `0x0800FF30..0x08010040`: las rutas de iluminación (`0x06.0x04.*`) y `RGBLayer`/`RGBOverlay` (`0x02` `2..17`) llevan `flags = 0x02` (sin bit `0x08` SECURE). Automatización en segundo plano funciona sin pedir `ESC`.
3. **[Diagnóstico Completo de Brillo Máximo: Hardware vs Software]**:
   - **IS31FL3733 (`0x0800939E`)**: Ya corre a corriente global máxima `GCC = 0xFF` (`255`).
   - **Doble recorte en modos HSV de fábrica**: `rgb_matrix_sethsv` (`0x0800913A`) y `SetRGBLayer` (`0x0800474A`) capan `VAL <= 191 (0xBF)`, y `hsv_to_rgb` (`0x08006C34`) aplica la curva `CIE1931` (`0x0800FDB4`) donde **`tbl[191] = 123` (`48.2%` PWM lineal)**.
   - **Boost por Software `255 PWM` (`2.07x`) sin firmware custom**: `RGBOverlay` con `alpha = 0xFF` llama directo a `is31fl3733_set_color` (`0x080093CC`) escribiendo `(r, g, b)` `0..255` sin recorte `191` y sin atenuación `CIE1931`. Incluye resguardo de presupuesto eléctrico por riesgo de sobrepasar `500 mA` en puertos USB 2.0 si los `119` LEDs están en blanco puro `(255,255,255)`.
4. **[Notificaciones WhatsApp y Procesos OS (Verificado)]**:
   - Paquete detectado: `5319275A.WhatsAppDesktop_cv1g1gvanyjgm` (`WhatsApp.Root`).
   - WinRT `UserNotificationListener` respondió `AccessStatus=Allowed` sin permisos Admin, y `wpndatabase.db` registra el handler ID `178` (`5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App`).
5. **[Herramientas del Entorno Verificadas en Etapa 0]**:
   - `scripts/test_env_config.py`: Valida `.gitignore` (`.env`), `.env.example`, rutas UF2 y rangos seguros de potencia sin exponer tokens.
   - `scripts/probe_xap_readonly.py`: Probado en vivo sin dependencias externas usando Win32 Overlapped HID (`ctypes`); captura inicial sobre fábrica detectó `XAP 0.3.0`, `QMK 0.20.8` y `KeyboardCaps=0x1f`; tras el flasheo a `1.1.0` verificó `QMK 0.25.17`, `KeyboardCaps=0x39fff`, `RGBOverlay` soportado y habilitado, `LEDs=119`, `max_brightness=191` y `ConfigBlob` con `RGB_OVERLAY_TOGGLE` + `SOCD_TOGGLE`.
   - `scripts/backup_keyboard_config.py`: Backup read-only completo ejecutado y guardado en `profiles/backup_ctrlv2_qmk_0_20_8_20261113_112539.json` (`8` capas × `87` teclas: `L0` 87 mapeadas, `L1` 23 mapeadas, `L2..L7` vacías + estado RGB global y por capa + `ConfigBlob`), complementado con el volcado físico TinyUF2 de fábrica en `backup/CURRENT.UF2` (`262,144 B`).
   - `scripts/flash_stock_1_1_0.py`: Validó integridad `SHA-256` (`ec2a7318...`) de `drop_ctrl_v2_stock_xap_enabled_1_1_0.uf2` (`109,568 B`), detectó `TinyUF2 drop-1.0.0` montado en `H:\` (`CTRL_V2`), copió el `.uf2` y dejó parcheada la tolerancia a `TimeoutError`/`OSError` durante la re-enumeración HID post-reinicio.
   - `python -m graphify update .`: Operativo sobre Python (`graphify-out/` sincronizado antes de push).
6. **[Hallazgo Bootloader `TinyUF2` (`0.20.8` vs `1.1.0`) y Seguridad de Teclas]**:
   - `drop_ctrl_v2` en `0.20.8` tenía `L2..L7` vacías en el backup (`QK_BOOT 0x7C00` no mapeado en capas activas), mientras que `1.1.0` mapea `MO(2)` en `L1[2,8]` (`LCtrl`) y `QK_BOOT 0x7C00` en `L2[3,13]` (`Backspace`), exigiendo pulsar primero `Fn`, luego `LCtrl` y luego `Backspace`, o usar **Bootmagic Lite** (`Esc [0,0]` al conectar USB, `0x08009D24 -> 0x0800AE18`) / botón físico.
   - **Precaución**: `L1[5,3]` (`Fn + Space`) corresponde a `0x7C03` (`QK_CLEAR_EEPROM`), nunca al bootloader.
7. **[Driver HID/XAP Etapa 1 y Protocolo Exacto `RGBOverlay` en RAM (`1.1.0`)]**:
   - Las rutas `0x02, 0x05..0x0C, 0x0F` operan sin bit `SECURE` (`flags=0x0200`); `GetMultipleRGBOverlayLEDs (0x02, 0x0B)` exige `13 B` exactos (`[layer, count(1..11), idx[11]]`, respuesta `44 B`) y `SetMultipleRGBOverlayLEDs (0x02, 0x0C)` exige `57 B` exactos (`[layer, count(<=11), idx[11], rgba[44]]`).
   - Mapa físico `119` LEDs verificados (`KEY_LED_INDEX` `0..86` en `LAYOUT_tkl_ansi` + `32` perimetrales `87..118`) centralizado en `src/xap_hid.py` con `WinXapChannel` hilo-seguro (`RLock`), `CtrlV2XapClient`, escalado de potencia USB y envío diff incremental.
   - En estado inicial de `1.1.0`, el flag global `RGBOverlay` arranca activo (`True`) mientras `L0..L7` arrancan deshabilitadas (`False`); `set_overlay_frame(..., auto_enable=True)` habilita ambos flags únicamente en RAM sin invocar `SaveRGBOverlay (0x02, 0x0F)`.
8. **[Puente HTTP/SSE Stdlib, Geometría 119-LED y Hub Editorial (`Etapa 2`)]**:
   - `src/bridge_server.py` opera únicamente en biblioteca estándar (`ThreadingHTTPServer` en `127.0.0.1:18432`) con `EventBus` SSE (`hello`, `status`, `overlay_updated`, `overlay_stopped`, `log`), poller HID no bloqueante y protección de rutas estáticas + token opcional `LOCAL_NOTIFY_TOKEN`.
   - `get_physical_layout()` (`src/xap_hid.py`) reproduce las `87` teclas TKL + `32` LEDs perimetrales de `ConfigBlob` en un lienzo normalizado `20.5 × 8.5` unidades con verificación automatizada de `0` solapamientos y `0` desbordamientos.
   - Capa frontend compartida desacoplada en `web/style.css` (Editorial Monocromático Barlow ancho completo `width: 100%` adaptable de móvil/portátil hasta `4K 3840px` vía `clamp()`, `cqi` en `.kbd-grid` y grilla `.workspace-grid` de 2 columnas desde `1600px`), `web/core.js` (`AbortController`, `EventSource`, diff DOM por celda) y `web/index.html`; nota de entorno: Chrome en esta sesión no tenía habilitado `remote-debugging` (`DevToolsActivePort`), por lo que la validación se ejecutó sobre HTTP/SSE vivo, `node --check web/core.js` y tests de geometría/DOM.
9. **[Compositor Multicapa RGBA, Editor 119-LED y Guardia PWM (`Etapa 3`)]**:
   - `src/compositor.py` implementa `FrameCompositor` determinista por prioridad (`base:100 < app_profile:200 < alert:300 < whatsapp:400`), mezcla Porter-Duff preservando `alpha=0` como pass-through hacia RGB Matrix de QMK, límite por modo (`ESTANDAR 191` vs `BOOST 255`), ganancia maestra `0.0..1.0` y escalado proporcional por presupuesto USB (`PowerBudgetReport`, ~`80 mA` MCU + hasta `760 mA` matriz).
   - `src/bridge_server.py` expone `/api/compositor`, `/api/presets`, `/api/brightness`, `/api/presets/save`, `/api/presets/load` y candado explícito `POST /api/overlay/commit` (exige `{"confirm": true}` para `SaveRGBOverlay 0x02, 0x0F`).
   - `web/lighting.html` (pincel/selección/borrador/cuentagotas, zonas rápidas, presets JSON, RGB Matrix RAM y doble confirmación EEPROM) y `web/brightness.html` (comparativa A/B `191 vs 255`, slider de guardia USB `10..100%`, medidor mA y marcadores de boost `.is-boost::after`) extienden `web/style.css` y `web/core.js` sin estilos inline.
10. **[Motor de Perfiles por Ventana Activa Win32 (`Etapa 4`)]**:
   - `src/monitors/window_monitor.py` implementa `WindowMonitor` en `ctypes` puro (`SetWinEventHook(EVENT_SYSTEM_FOREGROUND)` con `CreateEventW`/`MsgWaitForMultipleObjects` + respaldo ligero de cambio de título, lectura de `.exe` sin requerir Admin via `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)`/`QueryFullProcessImageNameW` y resolución del proceso hijo UWP bajo `ApplicationFrameHost.exe`).
   - `WindowRule` (`profiles/app_profiles.json`) soporta coincidencia por proceso/glob (`code.exe`, `*acad*`, múltiples separados por `,`), fragmento opcional de título (`|`), prioridad, iluminación por zonas transparentes (`alpha=0`) o por preset `119-LED` y brillo sugerido; opera únicamente en la capa `app_profile` (`priority=200`) del `FrameCompositor` sin borrar la capa `base` y enviando exclusivamente a RAM (`0` EEPROM).
   - Nota de entorno de pruebas: en el terminal sandboxed del agente, `GetForegroundWindow()` / `EnumWindows()` quedan restringidos a una estación de ventana aislada (`hwnd=0`), mientras `OpenProcess` + `QueryFullProcessImageNameW` sobre el PID real y la suite completa `tests/test_window_monitor.py` + `scripts/smoke_test_etapa4.py` validaron la ruta Win32, SSE `window_changed`/`profiles_updated`, preservación de capa base y restauración exacta en RAM.

---

## 3. Sistema de Diseño Editorial Monocromático (Reglas para `web/style.css`)

```
+-----------------------------------------------------------------------+
| NORMAS DE ESTILO DEL PROYECTO (EDITORIAL MONOCROMATICO EN STYLE.CSS)  |
+-----------------------------------------------------------------------+
| 1. Tipografia       | Barlow (300..700) en UI; Barlow Mono en datos   |
|                     | tecnicos, indices LED, RGB, PIDs y rutas XAP.   |
| 2. Color            | Monocromatico (#ffffff / #f8f8f6 / #111 / #555).|
|                     | Color RGB permitido unicamente en las celdas de |
|                     | los 119 LEDs y swatch del selector de color.    |
| 3. Composicion      | Tablas tecnicas con filetes 1px, box-shadow:none|
|                     | backdrop-filter:none, border-radius <= 2px.     |
| 4. Iconografia      | Cero emojis/iconos decorativos; estados en caja |
|                     | alta: [CONECTADO], [ACTIVO], [ALERTA], [BOOST]. |
+-----------------------------------------------------------------------+
```

---

## 4. Plan de Trabajo en Etapas

- **Etapa 0 (COMPLETADO)**: Inicialización Git, estructura desacoplada, `.env.example`, `scripts/test_env_config.py`, `scripts/probe_xap_readonly.py`, `scripts/flash_stock_1_1_0.py`, backups JSON/UF2 y upgrade verificado a firmware `1.1.0`.
- **Etapa 1 (COMPLETADO)**: Driver HID/XAP en Python estándar (`src/xap_hid.py`), deduplicación en `scripts/`, suite `tests/test_xap_hid.py` + smoke test vivo en RAM (`scripts/smoke_test_etapa1.py`).
- **Etapa 2 (COMPLETADO)**: Puente HTTP/SSE local (`src/bridge_server.py`) + `web/style.css` + `web/core.js` + Hub `web/index.html` + tests (`tests/test_bridge_server.py`, `scripts/smoke_test_etapa2.py`).
- **Etapa 3 (COMPLETADO)**: Motor de composición multicapa RGBA (`src/compositor.py`), API de presets/brillo/candado EEPROM (`src/bridge_server.py`), Editor 119-LED (`web/lighting.html`), Control `255 PWM` y Guardia USB (`web/brightness.html`), tests (`tests/test_compositor.py`) y smoke live (`scripts/smoke_test_etapa3.py`).
- **Etapa 4 (COMPLETADO)**: Motor de perfiles automáticos por ventana activa (`src/monitors/window_monitor.py`), endpoints `/api/profiles/*` + eventos SSE `window_changed`/`profiles_updated` en `src/bridge_server.py`, UI desacoplada en `web/profiles.html` + `web/style.css` + `web/core.js`, tests `tests/test_window_monitor.py` y smoke live `scripts/smoke_test_etapa4.py`.
- **Etapa 5 (COMPLETADO)**: Monitor de procesos finalizados, acción requerida y webhook `/api/notify` (`src/monitors/process_monitor.py`, `web/alerts.html`, `tests/test_process_monitor.py`, `scripts/smoke_test_etapa5.py`).
- **Etapa 6 (COMPLETADO)**: Monitor nativo WhatsApp Desktop vía WinRT `UserNotificationListener` + fallback SQLite RO `wpndatabase.db` (`src/monitors/whatsapp_monitor.py`, `web/whatsapp.html`, `tests/test_whatsapp_monitor.py`, `scripts/smoke_test_etapa6.py`).
- **Etapa 7 (COMPLETADO)**: Lanzador `INICIAR_CTRL_STUDIO.bat`, bandeja Windows `src/tray.py`, observador USB PnP `src/monitors/usb_watcher.py`, autoarranque silencioso `scripts/install_autostart.ps1`, reconexión automática RAM (`/api/reconnect`, `/api/shutdown`), suite E2E (`tests/test_etapa7_e2e.py`) y smoke live (`scripts/smoke_test_etapa7.py`).
- **Motor de Animaciones RAM (COMPLETADO)**: Motor en tiempo real `src/animations.py` (~30 FPS en RAM, `0` EEPROM), captura táctil `WM_INPUT` filtrada a Drop CTRL v2 (`src/monitors/raw_input.py`), medidor WASAPI en hilo MTA (`src/monitors/audio_monitor.py`), compositor híbrido no destructivo (`src/compositor.py`), endpoints `GET/POST /api/animations` + SSE (`src/bridge_server.py`), controles UI en `web/` + bandeja `src/tray.py`, suite `tests/test_animations.py` (`40/40`) y sonda hardware real (`scripts/smoke_test_animations.py`).
- **Etapa 8 (Opcional)**: Firmware QMK custom con `RGB_MATRIX_MAXIMUM_BRIGHTNESS 255` para animaciones autónomas sin PC.

---

## 5. Bitácora de Progreso

| Etapa | Módulo / Componente | Archivo Estructura | Archivos Compartidos | Estado | Notas / Resultados |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Diagnóstico y Plan** | Ingeniería Inversa + Plan | `docs/PLAN_MAESTRO.md` | - | **COMPLETADO** | Auditoría completa `app.asar`, firmware `0.20.8`/`1.1.0`/`via`/`vial`, `IS31FL3733`, WinRT WhatsApp. |
| **Etapa 0** | Bootstrap + Backup + Repo Privado + Firmware `1.1.0` | `src/config.py`, `scripts/*.py`, `profiles/backup_ctrlv2_*.json`, `backup/CURRENT.UF2` | `.gitignore`, `.env.example`, `docs/PLAN_MAESTRO.md` | **COMPLETADO** | Repo privado `PATAGONIABIM/DROP_CTRL` sincronizado, backups `0.20.8` (JSON XAP + UF2 físico) guardados, `1.1.0` flasheado vía `TinyUF2` (`H:\CTRL_V2`) y verificado en vivo (`QMK 0.25.17`, `KeyboardCaps=0x39fff`, `RGBOverlay` activo). |
| **Etapa 1** | Transporte HID/XAP | `src/xap_hid.py`, `tests/test_xap_hid.py`, `scripts/smoke_test_etapa1.py` | `scripts/probe_xap_readonly.py`, `scripts/backup_keyboard_config.py`, `scripts/flash_stock_1_1_0.py` | **COMPLETADO** | Driver `mi_02` hilo-seguro (`WinXapChannel`/`CtrlV2XapClient`), deduplicación Win32 en `scripts/`, 11 tests unitarios y smoke test en vivo en RAM (`119` LEDs, diff y boost `255` con restauración exacta, `0` escrituras EEPROM). |
| **Etapa 2** | Puente Local + Hub | `src/bridge_server.py`, `web/index.html`, `tests/test_bridge_server.py`, `scripts/smoke_test_etapa2.py` | `web/style.css`, `web/core.js`, `src/xap_hid.py` | **COMPLETADO** | Loopback HTTP/SSE (`ThreadingHTTPServer` + `EventBus`), geometría 119-LED (`0` solapamientos), Hub fluido 100% ancho ventana adaptable hasta 4K (`clamp` + `cqi` + `.workspace-grid`) con prueba RAM (`0` EEPROM), 15 tests + smoke live OK. |
| **Etapa 3** | Editor 119-LEDs + Boost + Capas `L0..L7` | `web/lighting.html`, `web/brightness.html`, `src/compositor.py`, `tests/test_compositor.py`, `tests/test_layers.py`, `scripts/smoke_test_etapa3.py` | `web/style.css`, `web/core.js`, `src/bridge_server.py`, `src/xap_hid.py`, `web/index.html` | **COMPLETADO** | Compositor multicapa (`base`/`app_profile`/`alert`/`whatsapp` + capas custom), soporte completo de las 8 capas hardware (`L0..L7`, incluyendo `L1 Fn` con 24 teclas QMK y `L2` con 7 teclas), `RGBLayer` RAM, modo `BOOST 255 PWM` vs `ESTANDAR 191` con guardia USB y candado EEPROM (`confirm:true`). |
| **Etapa 4** | Perfiles por Programa | `src/monitors/window_monitor.py`, `web/profiles.html`, `tests/test_window_monitor.py`, `scripts/smoke_test_etapa4.py` | `src/bridge_server.py`, `web/style.css`, `web/core.js`, `web/index.html`, `web/lighting.html`, `web/brightness.html` | **COMPLETADO** | Hook `SetWinEventHook` + resolución UWP, catálogo `WindowRule` sobre capa `app_profile` (zonas transparentes o preset) anclado a `L0` sin sobreescribir `L1 Fn`, UI sin estilos inline, 30/30 unit tests + smoke RAM (`0` EEPROM). |
| **Etapa 5** | Procesos y Acción Req. | `src/monitors/process_monitor.py`, `web/alerts.html`, `tests/test_process_monitor.py`, `scripts/smoke_test_etapa5.py` | `src/bridge_server.py`, `web/style.css`, `web/core.js`, `web/index.html`, `web/lighting.html`, `web/brightness.html`, `web/profiles.html` | **COMPLETADO** | Monitor Win32 `CreateToolhelp32Snapshot` + `GetExitCodeProcess` + diálogos modales `#32770`, vigilancia puntual por PID, webhook `POST /api/notify`, capa `alert` (`priority=300`) con auto-limpieza al enfocar y `0` EEPROM (`35/35` unit tests + smoke live OK). |
| **Etapa 6** | Monitor WhatsApp | `src/monitors/whatsapp_monitor.py`, `web/whatsapp.html`, `tests/test_whatsapp_monitor.py`, `scripts/smoke_test_etapa6.py` | `src/bridge_server.py`, `web/style.css`, `web/core.js`, `web/index.html`, `web/lighting.html`, `web/brightness.html`, `web/profiles.html`, `web/alerts.html` | **COMPLETADO** | Worker WinRT `UserNotificationListener` (`access=Allowed`) + fallback automático SQLite Read-Only (`wpndatabase.db`, `PRAGMA query_only=ON`) sin lectura de `Payload`/chats, anti-spam por `Notification.Id`, auto-clear al enfocar WhatsApp Desktop, capa `whatsapp` (`priority=400`, `0` EEPROM), `41/41` tests + smoke live OK. |
| **Etapa 7** | Lanzador, Bandeja y Reconexión | `INICIAR_CTRL_STUDIO.bat`, `src/tray.py`, `src/monitors/usb_watcher.py`, `scripts/install_autostart.ps1`, `tests/test_etapa7_e2e.py`, `scripts/smoke_test_etapa7.py` | `src/bridge_server.py`, `web/index.html`, `web/core.js` | **COMPLETADO** | Lanzador silencioso (`pythonw.exe` + redirección stdio), bandeja Win32 `Shell_NotifyIconW`, hook `WM_DEVICECHANGE` HID con auto-restauración RAM `L0..L7`, autoarranque sin Admin, `50/50` tests E2E y smoke live OK (`0` EEPROM). |
| **Animaciones RAM** | Motor Tiempo Real, Táctil y Audio WASAPI | `src/animations.py`, `src/monitors/raw_input.py`, `src/monitors/audio_monitor.py`, `tests/test_animations.py`, `scripts/smoke_test_animations.py` | `src/compositor.py`, `src/bridge_server.py`, `src/tray.py`, `src/monitors/*.py`, `web/*.html`, `web/core.js`, `web/style.css` | **COMPLETADO** | Bucle ~30 FPS en reposo 0% CPU (`0` EEPROM), 5 efectos + 5 presets, filtro hardware `WM_INPUT` (`VID_359B&PID_0009`), COM WASAPI MTA + OSD `F1..F12` dual `L0+L1 (Fn)` (`also_fn_layer`), UI rápida 1 clic + salida automática de modo simulado (`43/43` `test_animations.py`, `96/96` suite completa, smoke live OK). |
| **Etapa 8 (Opc.)** | Firmware QMK `255` HSV | `.uf2` custom | - | **PENDIENTE** | Solo si se requiere >191 sin PC. |

*(Estados válidos: `COMPLETADO`, `EN PROGRESO`, `PENDIENTE`, `BLOQUEADO`)*

### Hallazgo #11 — Arquitectura Multi-Capa QMK (`L0..L7`, `Fn` = `MO(1)`) en Firmware `1.1.0`:
- **Comportamiento del Firmware (`0x08004a18..0x08004ac6` y `0x08004794..0x080047e4`)**: Al presionar **`Fn`** (`MO(1)` en `L0[81]`), QMK cambia `get_highest_layer(layer_state)` (`0x08005016`) de `0` a `1`. Tanto `RGBOverlay` (`0x08004a2e`, indexando `0x20001333 + layer * 0x1dd`) como `RGBLayer` indexan directamente `layers[highest_layer]` (`0..7`). Como `L1` trae `overlay_enable=False` por defecto, mantener presionada `Fn` apagaba el overlay de `L0` sin mostrar colores propios en `L1`.
- **Mapeo Real Leído por XAP (`0x04.0x02/0x03`)**: `L0` tiene `87` teclas mapeadas; **`L1 (Fn)`** tiene **`24` teclas QMK activas** (`MUTE`, `VOLU`, `VOLD`, `RGB_TOG`, `RGB_MOD`, `RGB_HUI/HUD`, `RGB_SAI/SAD`, `RGB_VAI/VAD`, `RGB_SPI/SPD`, `NK_TOGG`, `MO(2)`, `QK_CLR_EE`, etc.); **`L2`** tiene **`7` teclas activas** (`SEL_1..4`, `QK_BOOT`, etc.); `L3..L7` están libres (`0` teclas).
- **Solución Implementada (100% RAM, `0` EEPROM)**: Decodificador QMK (`format_qmk_keycode`, `get_layer_keymap_entries`), endpoints `GET /api/layers` y `POST /api/layers/action` (`select`, `toggle_overlay_layer`, `add_overlay_layer` con estrategias `mapped_keys`/`clone`/`blank`, `clear_overlay_layer`, `set_rgb_layer`, `add_compositor_layer`, `toggle_compositor_layer`, `delete_compositor_layer`), aislamiento del compositor automático sobre `L0` para no pisar `L1..L7`, y panel interactivo de capas en `web/lighting.html`.

### Hallazgo #12 — Monitor de Procesos Finalizados, Diálogos de Acción Requerida y Webhook `/api/notify` (`Etapa 5`):
- **Enumeración Win32 Sin Privilegios de Administrador (`src/monitors/process_monitor.py`)**: `CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS)` + `Process32FirstW/NextW` y `GetExitCodeProcess(PROCESS_QUERY_LIMITED_INFORMATION)` permiten rastrear tanto reglas permanentes (`process_exit` filtradas por `any`/`zero`/`nonzero`) como vigilancias puntuales (`WatchedProcessTarget` por PID o `.exe`), mientras `EnumWindows` + `GetClassNameW` detectan diálogos modales (`#32770`, propietario modal o título coincidente) sin repetir alertas ya reconocidas.
- **Capa `alert` (`priority=300`) y Limpieza Automática por Foco**: Las alertas pintan únicamente las zonas o teclas seleccionadas con `alpha=0` en el resto del teclado para preservar simultáneamente `base (100)` y `app_profile (200)`. Cuando `auto_clear_on_focus=True` y el usuario enfoca la ventana o proceso que originó la alerta (detectado por `WindowMonitor`), la capa `alert` se desactiva automáticamente en RAM (`0` EEPROM).

### Hallazgo #13 — Monitor Privacidad-Primero de WhatsApp Desktop vía WinRT + Fallback SQLite Read-Only (`Etapa 6`):
- **Doble Backend Sin Lectura de Mensajes (`src/monitors/whatsapp_monitor.py`)**: El trabajador persistente PowerShell/WinRT consulta `UserNotificationListener.Current` (`access=Allowed` verificado en Windows 11), mientras que ante denegación o error de WinRT conmuta automáticamente a SQLite solo lectura (`sqlite3` URI `mode=ro` + `PRAGMA query_only = ON`) sobre `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db` leyendo únicamente `NotificationHandler.PrimaryId` (`5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App` / `*WhatsApp*`), `Notification.Id`, `Type='toast'` y `ArrivalTime`, sin consultar jamás la columna `Payload` ni `Notification.Visual`.
- **Anti-Spam por IDs Vistos, Auto-Clear al Enfocar y Capa `whatsapp` (`priority=400`)**: `WhatsappMonitor` recuerda IDs ya reconocidos (`_seen_ids`) hasta que salen del Action Center de Windows, soporta TTL y reconocimiento manual (`/api/whatsapp/ack`), y limpia automáticamente la capa `whatsapp` (prioridad máxima `400` sobre `alert:300`, `app_profile:200` y `base:100`) cuando `WindowMonitor` detecta foco en `WhatsApp.exe`, `WhatsApp.Root.exe` o `ApplicationFrameHost.exe` con título `WhatsApp`, todo en RAM (`0` escrituras EEPROM).

### Hallazgo #14 — Bandeja Nativa Win32, Auto-Restauración RAM USB (`WM_DEVICECHANGE`) y Lanzador Silencioso (`Etapa 7`):
- **Detección Rápida PnP + Re-Proyección Limpia en RAM (`src/monitors/usb_watcher.py`, `src/bridge_server.py`)**: `UsbDeviceWatcher` registra `GUID_DEVINTERFACE_HID` mediante `RegisterDeviceNotificationW` (`WM_DEVICECHANGE`, debounce `220 ms`). Al pasar de `prev_connected=False` a conectado (o tras `POST /api/reconnect`), `_restore_ram_after_reconnect_locked` re-proyecta la composición `FrameCompositor.compose()` (`base` + `app_profile` + `alert` + `whatsapp` + capas custom) en `L0` junto con las capas activas de sesión (`L1..L7`) en RAM (`0` EEPROM), evitando copiar la lectura hardware de vuelta a la capa `"base"` para no contaminarla, y publica los eventos SSE `usb_reconnected` y `overlay_updated`.
- **Bandeja Windows `Shell_NotifyIconW` Sin Dependencias (`src/tray.py`)**: `Win32TrayIcon` construye los iconos `16x16` BGRA en memoria (`CreateIconIndirect`, sin archivos `.ico` ni librerías externas), maneja reconstrucción ante `TaskbarCreated`, soporta ciclo reversible `start()`/`stop()` con `DestroyWindow(hwnd)` limpio, expone accesos directos a las 6 vistas web, estado dinámico con contador de reconexiones USB, reconexión manual, apagado de overlay RAM, conmutador `Activar/Desactivar Autoarranque Windows` y dos acciones explícitas y separadas: `Ocultar icono (mantener servidor)` frente a `Salir de CTRL-Studio` (`/api/shutdown`).
- **Arranque Silencioso y Control de Sistema (`INICIAR_CTRL_STUDIO.bat`, `scripts/install_autostart.ps1`, `/api/system`)**: `_configure_stdio_streams()` redirige `sys.stdout`/`sys.stderr` cuando son `None` bajo `pythonw.exe` hacia `logs/ctrl_studio.log` o `os.devnull`, `_is_bridge_already_running()` evita instancias duplicadas en el puerto configurado (`--tray`, `--open-browser`, `--quiet`, `--log-file`), `scripts/install_autostart.ps1` gestiona acceso directo en Startup (`Shortcut`) o tarea `AtLogOn` (`Task`) sin requerir privilegios de administrador (`CREATE_NO_WINDOW` para evitar flashes de consola), `profiles/system_settings.local.json` persiste `tray_enabled`, y el Hub (`web/index.html`, `web/core.js`) sincroniza por SSE (`system_updated`) los controles `#autostartCheck`, `#trayEnabledCheck`, `#btnHideTray` y `#btnShutdownBridge`.

### Hallazgo #15 — Motor de Animaciones en RAM en Tiempo Real (`src/animations.py`, Táctil `WM_INPUT`, Audio WASAPI y Compositor Híbrido):
- **Motor Determinista Multicapa y Presets (`src/animations.py`, `profiles/animations.local.json`)**: `AnimationEngine` evalúa pistas apilables (`AnimationTrack`) en `scope` (`compositor_layer`, `hardware_layer`, `alert_rule`, `whatsapp_rule`, `window_rule`), `target_mode` (`single_key`, `multi_key`, `custom_order`, `all_keys`, `chassis_all`, `region` incluyendo `LED_REGIONS["f_row"]` = índices `1..12` para `F1..F12`), mezcla `alpha`/`additive` (`blend_animation_pixel`) y 5 efectos (`fade_in_out`, `on_off`, `color_shift` [`sync_palette`/`spectrum`/`spatial_wave` en ejes `x`/`ltr`/`rtl`/`y`/`radial`/`order`], `touch_reactive` [`key_fade`/`ripple`/`target_burst`] y `volume_meter` [`bar_and_color_shift`/`bar_gradient`/`uniform_color_shift`]). Expone 5 presets integrados en `built_in_animation_presets()`: `volume_f1_f12_osd`, `touch_ripple_all`, `touch_chassis_burst`, `chassis_wave_cyan_magenta` y `keys_breathing_cyan`.
- **Captura Táctil Híbrida Filtrada por Hardware (`src/monitors/raw_input.py`)**: `DropCtrlRawInputMonitor` registra `WM_INPUT` (`RIDEV_INPUTSINK | RIDEV_DEVNOTIFY`) sobre `Generic Keyboard` (`0x01/0x06`) y `Consumer Control` (`0x0C/0x01` vía `HidP_GetUsages`), filtrando `RIDI_DEVICENAME` estrictamente por `VID_359B&PID_0009` (`is_drop_ctrl_device_name`), deduplicando auto-repetición en RAM sin almacenar texto ni historial en disco, mapeando scancodes AT Set-1 (`MakeCode`, `RI_KEY_E0`, `RI_KEY_E1`) hacia `KEY_LED_INDEX` (`0..86`) y disparando `bump_wakeup()` ante teclas de volumen (`VK_VOLUME_MUTE`/`DOWN`/`UP` y usos Consumer `0xE2`/`0xE9`/`0xEA`).
- **Audio Maestro WASAPI en Hilo MTA e Histéresis OSD (`src/monitors/audio_monitor.py`)**: `WasapiVolumeBackend` mantiene un hilo COM MTA dedicado (`ctrl-wasapi-com`, `CoInitializeEx(COINIT_MULTITHREADED)`) consultando `IMMDeviceEnumerator` + `IAudioEndpointVolume` (`GetMasterVolumeLevelScalar` / `GetMute`), mientras `WindowsAudioMonitor` detecta variaciones reales (`last_change_mono`), soporta overrides en RAM (`set_simulated_state`) y alimenta la envolvente OSD auto-ocultable (`fade_in_ms` + `hold_ms` + `fade_out_ms`, `80 + 1800 + 450 ms` en `volume_f1_f12_osd`).
- **Compositor Híbrido, Bucle ~30 FPS y Despliegue Seguro (`src/compositor.py`, `src/bridge_server.py`, `src/tray.py`, `web/`)**: `FrameCompositor.compose_with_extras()` combina capas estáticas, reglas animadas (`WindowRule.animation`, `ProcessAlertRule.animation`, `WhatsappMonitorConfig.animation`) y pistas activas sin destruir la base; `_anim_loop` ajusta el ritmo (`5..60` FPS efectivos en runtime, motor `1..60` FPS, `30` por defecto) con reposo en 0% CPU cuando no hay trabajo continuo, envía solo diffs delta en RAM hacia `L0` y `L1..L7` (`0` escrituras EEPROM), publica eventos SSE (`animations_updated`, `animation_frame` limitado a >= `80 ms` más trama final de reposo), atiende `GET /api/animations` y `POST /api/animations` (`add_track`, `update_track`, `toggle_track`, `delete_track`, `set_touch_reactive`, `simulate_touch`, `simulate_volume`, `load_preset`, `stop_all`), suma acciones en bandeja (`ID_TOGGLE_TOUCH_REACTIVE`, `ID_STOP_ANIMATIONS`) y extiende `web/lighting.html`, `web/profiles.html`, `web/alerts.html` y `web/whatsapp.html` sin estilos inline. Verificado con `40/40` pruebas en `tests/test_animations.py`, `93/93` en la suite `unittest` completa y sonda en vivo `scripts/smoke_test_animations.py` (`0` escrituras EEPROM y restauración exacta `L0..L7`).

### Hallazgo #16 — Barra de Volumen Dual `L0 + Fn (L1)`, HID Consumer y UI Rápida en 1 Clic (`Animaciones RAM`):
- **Diagnóstico hardware (`VID_359B&PID_0009`)**: Al mantener `Fn` para pulsar `Fn+PgUp` / `Fn+PgDn`, el firmware cambia activamente a la capa `L1`, cuyos LEDs opacos `[0,0,0,255]` sobre `F1..F12` tapaban cualquier OSD escrito solo en `L0`. Además, `simulate_volume` dejaba bloqueada la lectura real WASAPI y `_raw_input_monitor` dejaba de capturar Consumer HID si `touch_reactive_enabled=False`.
- **Proyección dual `also_fn_layer` y caché estática `L1..L7` (`src/animations.py`, `src/bridge_server.py`)**: `AnimationTrack.also_fn_layer` (`True` en el preset `volume_f1_f12_osd`) proyecta simultáneamente sobre `compositor_layer:base` (`L0`) y `hardware_layer:1` (`L1`); `_ensure_hw_static_cache_synced_locked` sincroniza los píxeles estáticos previos de `L1..L7` antes de animar para restaurar intactas las teclas cyan de `Fn` al expirar el OSD (`0` EEPROM). `_sync_raw_input_lifecycle` mantiene activo `WM_INPUT` Consumer HID (`MI_01&Col03`, `UP=0x0C/U=0x01`) siempre que haya pistas `volume_meter` habilitadas y `_activate_volume_track_if_needed` limpia automáticamente `set_simulated_state(None, None)` e inicia preview inmediato al activar/guardar pistas de volumen.
- **Simplificación UI (`web/lighting.html`, `web/core.js`, `web/style.css`)**: Nueva tarjeta superior `BARRA DE VOLUMEN EN TECLAS (Fn+PgUp / Fn+PgDn)` con selector de estilo, colores Bajo/Medio/Alto, toggle `L1 (Fn)` y botón en 1 clic (`#btnQuickVolApply`), aviso visible `#animSimWarning` cuando el audio está en modo prueba y controles avanzados colapsados en `<details id="animAdvancedDetails">`. Verificado con `43/43` pruebas en `tests/test_animations.py` (incluyendo contrato Node VM), `96/96` suite `unittest`, `scripts/smoke_test_animations.py` y hardware físico en vivo (`84%` WASAPI, `L0`+`L1` sincronizados, `0` EEPROM).

### Control de Tareas Detallado:
- [x] Definir plan maestro desacoplado en `docs/PLAN_MAESTRO.md`.
- [x] Inicializar repositorio Git local en `d:\DROP_CTRL` (`main`), `.gitignore` y `.env.example`.
- [x] Verificar `.env` / configuración con `scripts/test_env_config.py`.
- [x] Validar lectura HID/XAP en vivo sin escrituras con `scripts/probe_xap_readonly.py`.
- [x] Respaldar configuración actual de teclas, capas RGB y `ConfigBlob` (`scripts/backup_keyboard_config.py`).
- [x] Crear repositorio privado `PATAGONIABIM/DROP_CTRL` en GitHub y sincronizar `main`.
- [x] Flashear `drop_ctrl_v2_stock_xap_enabled_1_1_0.uf2` vía `TinyUF2` (`CTRL_V2`) y confirmar `RGBOverlay` activo.
- [x] Implementar driver HID/XAP thread-safe en `src/xap_hid.py` (`WinXapChannel`, `CtrlV2XapClient`, rutas `0x02`/`0x06.0x04`, lotes `13 B`/`57 B`, `KEY_LED_INDEX`, presupuesto USB).
- [x] Eliminar duplicación Win32 HID en `scripts/probe_xap_readonly.py`, `scripts/backup_keyboard_config.py` y `scripts/flash_stock_1_1_0.py` reutilizando `src/xap_hid.py`.
- [x] Incorporar suite unitaria offline `tests/test_xap_hid.py` (11 pruebas) y verificar smoke test vivo en RAM (`scripts/smoke_test_etapa1.py`) con restauración exacta sin escrituras EEPROM.
- [x] Implementar puente local stdlib HTTP/SSE `src/bridge_server.py` (`EventBus`, `BridgeState`, endpoints `/api/status`, `/api/layout`, `/api/overlay/*`, `/api/events`).
- [x] Maquetar capa visual Editorial Monocromática Barlow compartida (`web/style.css`), núcleo cliente con `AbortController` (`web/core.js`) y Hub (`web/index.html`) con esquema 119-LED sin solapamientos.
- [x] Validar integración HTTP/SSE y hardware RAM (`tests/test_bridge_server.py` + `scripts/smoke_test_etapa2.py`) con `0` escrituras EEPROM.
- [x] Implementar compositor multicapa RGBA (`src/compositor.py`), modos `ESTANDAR 191` / `BOOST 255`, guardia USB (`PowerBudgetReport`) y catálogo de presets JSON (`profiles/lighting_*.json`).
- [x] Extender `src/bridge_server.py`, `web/style.css` y `web/core.js` con `/api/compositor`, `/api/brightness`, `/api/presets/*`, candado manual `/api/overlay/commit` y vistas desacopladas `web/lighting.html` + `web/brightness.html`.
- [x] Verificar suite completa offline (`tests/test_compositor.py` — 21/21 tests OK) y smoke test en vivo en RAM (`scripts/smoke_test_etapa3.py`: comparativa A/B `191 vs 255`, candado EEPROM HTTP `400` y restauración sin escribir EEPROM).
- [x] Implementar observador Win32 `src/monitors/window_monitor.py` (`SetWinEventHook` + `EnumWindows` + UWP child + `WindowRule` sobre `profiles/app_profiles.json`), integrar capa `app_profile` y endpoints `/api/profiles/*` + SSE `window_changed`/`profiles_updated` en `src/bridge_server.py`.
- [x] Crear vista `web/profiles.html` y lógica `initProfilesPage()` en `web/core.js` + estilos compartidos en `web/style.css`, enlazando navegación en todas las vistas sin estilos inline.
- [x] Validar integración y hardware RAM (`tests/test_window_monitor.py` — 26/26 tests OK + `scripts/smoke_test_etapa4.py`) preservando capa base y restaurando snapshot sin tocar EEPROM.
- [x] Añadir lectura, creación, activación y edición en RAM de las 8 capas de hardware (`L0..L7`, incluyendo capa `L1 Fn` con 24 teclas mapeadas y `L2` con 7 teclas), control `RGBLayer` RAM y capas personalizadas del `FrameCompositor` (`GET /api/layers`, `POST /api/layers/action`, UI en `web/lighting.html`, `tests/test_layers.py` — 30/30 tests OK + verificación en vivo en RAM sin escrituras EEPROM).
- [x] Implementar monitor de procesos finalizados, diálogos de acción requerida y webhook `/api/notify` (`src/monitors/process_monitor.py`, `/api/alerts/*`, `web/alerts.html`, `tests/test_process_monitor.py` — 35/35 tests OK + `scripts/smoke_test_etapa5.py` en vivo en RAM sin escrituras EEPROM).
- [x] Implementar monitor de WhatsApp Desktop vía WinRT + fallback SQLite Read-Only (`src/monitors/whatsapp_monitor.py`, `/api/whatsapp*`, `web/whatsapp.html`, `tests/test_whatsapp_monitor.py` — 41/41 tests OK + `scripts/smoke_test_etapa6.py` en vivo en RAM sin escrituras EEPROM ni lectura de contenido de chats).
- [x] Implementar observador USB PnP `WM_DEVICECHANGE` con auto-restauración RAM `L0..L7` (`src/monitors/usb_watcher.py`), bandeja Win32 nativa (`src/tray.py`), endpoints `/api/reconnect` y `/api/shutdown` + botón `#btnReconnectUsb` en Hub, lanzador `INICIAR_CTRL_STUDIO.bat`, instalador sin Admin `scripts/install_autostart.ps1`, suite E2E (`tests/test_etapa7_e2e.py` — 50/50 tests OK) y smoke live (`scripts/smoke_test_etapa7.py` — `0` EEPROM).
- [x] Implementar controles de autoarranque Windows y bandeja ocultable en tiempo real (`/api/system`, `profiles/system_settings.local.json`, SSE `system_updated`, controles `#autostartCheck`, `#trayEnabledCheck`, `#btnHideTray`, `#btnShutdownBridge` en Hub, menú tray separado `Ocultar icono (mantener servidor)` vs `Salir de CTRL-Studio`, acceso directo Startup `CTRL-Studio.lnk` instalado y pruebas `tests/test_system_controls.py`).
- [x] Implementar motor de animaciones en tiempo real en RAM (`src/animations.py`, `profiles/animations.local.json`), captura híbrida `WM_INPUT` filtrada a `VID_359B&PID_0009` (`src/monitors/raw_input.py`), monitor WASAPI en hilo COM MTA (`src/monitors/audio_monitor.py`) con OSD `F1..F12` (`LED_REGIONS["f_row"]`), compositor no destructivo `compose_with_extras` + campo `animation` en reglas (`src/compositor.py`, `window_monitor.py`, `process_monitor.py`, `whatsapp_monitor.py`), bucle ~30 FPS, `GET/POST /api/animations`, SSE `animations_updated`/`animation_frame`, acciones en bandeja (`src/tray.py`), controles UI desacoplados (`web/lighting.html`, `web/profiles.html`, `web/alerts.html`, `web/whatsapp.html`, `web/core.js`, `web/style.css`), pruebas (`tests/test_animations.py` — 40/40 OK; suite completa — 93/93 OK) y sonda hardware real (`scripts/smoke_test_animations.py` — `0` escrituras EEPROM y restauración `L0..L7`).
- [x] Simplificar UX de volumen `F1..F12` y corregir proyección simultánea en capa `L1 (Fn)` (`AnimationTrack.also_fn_layer`, sincronización estática previa `_ensure_hw_static_cache_synced_locked`, monitor HID Consumer activo aunque el tacto esté desactivado, limpieza automática de audio simulado al activar pistas de volumen, tarjeta rápida en 1 clic + banner de simulación + sección avanzada colapsable en `web/lighting.html`/`web/core.js`/`web/style.css`, verificado con `43/43` `test_animations.py`, `96/96` suite completa, `scripts/smoke_test_animations.py` y hardware en vivo con `0` EEPROM).
