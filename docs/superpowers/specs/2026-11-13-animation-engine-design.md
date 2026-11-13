# Diseño Arquitectónico: Motor de Animaciones en Tiempo Real, Respuesta al Tacto Híbrida y Medidor de Volumen (`0` EEPROM)

**Fecha**: 2026-11-13  
**Proyecto**: CTRL-Studio (`d:\DROP_CTRL`, Drop CTRL v2 · Firmware XAP `1.1.0`)  
**Estado**: Borrador de especificación para revisión del usuario

---

## 1. Objetivo y Alcance

Implementar un motor de animaciones en tiempo real ejecutado **exclusivamente en RAM** mediante `SetMultipleRGBOverlayLEDs` (`0` escrituras en EEPROM) dentro de la arquitectura actual de 6 vistas desacopladas (`web/*.html`, `web/style.css`, `web/core.js`) y puente Python stdlib (`src/`):

1. **Destinos apilables por capa y aviso**:
   - Múltiples pistas simultáneas (`AnimationTrack`) ordenadas por prioridad y mezcladas mediante canal alfa RGBA (`blend_rgba`, preservando `alpha=0` como transparencia hacia QMK nativo).
   - Aplicable sobre **capas del compositor** (`base:100`, `app_profile:200`, `alert:300`, `whatsapp:400` y capas personalizadas en hardware `L0`), **capas hardware QMK** (`L1..L7` en RAM para activarse al pulsar `Fn` o cambiar capa QMK en el teclado) y **reglas de aviso/perfil** (`alerts`, `whatsapp`, `profiles`).
2. **Selección granular de LEDs (`0..118`) conservando orden**:
   - Tecla única (`single_key`), múltiples teclas/LEDs arbitrarios en orden elegido (`multi_key` / `custom_order`), todas las `87` teclas (`all_keys`), cuerpo/perímetro completo (`chassis_all`: `87..118`) o lados (`underglow_front`, `underglow_left`, `underglow_back`, `underglow_right`), y regiones de `LED_REGIONS` (`f_row`, `wasd`, `arrows`, `indicators`, `all`).
3. **Catálogo de efectos**:
   - `fade_in_out`: respiración continua o pulso único (`once`) con curvas `sine`, `ease_in_out` o `triangle`.
   - `on_off`: encendido/apagado rítmico o finito (`repeat_count`) para avisos, alertas y balizas.
   - `color_shift`: transición sincronizada de paleta (`sync_palette`), ciclo de espectro (`spectrum`) u onda espacial por coordenadas físicas `(qx, qy)` / índice ordenado (`spatial_wave`).
   - `touch_reactive` (**Modo híbrido configurable**): captura filtrada de pulsaciones vía Win32 `WM_INPUT` (únicamente hardware `VID=0x359B&PID=0x0009`, solo índices físicos `0..86` en RAM sin historial ni texto) combinada con transparencia `alpha=0` para convivir con modos reactivos nativos QMK, más interruptor explícito en UI, API y bandeja.
   - `volume_meter` (**Barra de Volumen Windows en vivo**): lectura WASAPI nativa (`ctypes` sobre `IMMDeviceEnumerator` / `IAudioEndpointVolume`) sensible a `Fn+PgUp`, `Fn+PgDn`, `Fn+Mute` o volumen del sistema, pensada para mapear secuencias como **`F1..F12` (`f_row`)** iluminando proporcionalmente al nivel (`0..100%`) y cambiando de color a medida que sube o baja, con modo **OSD temporal (fade-in/hold/fade-out)** o **siempre visible**.

---

## 2. Invariantes de Seguridad, Privacidad y Hardware

1. **Cero desgaste de EEPROM**: Ninguna ruta, pista, preajuste o bucle de animación invoca `save_rgb_overlay()` ni `save_rgb_layers()`. Toda la escritura ocurre en RAM volátil mediante `set_overlay_frame(..., previous=cache)` (`SetMultipleRGBOverlayLEDs`).
2. **Privacidad estricta en captura táctil (`WM_INPUT`)**:
   - El receptor `RawInputTouchMonitor` filtra mediante `GetRawInputDeviceInfoW(RIDI_DEVICENAME)` aceptando exclusivamente dispositivos cuya ruta HID contenga `vid_359b` y `pid_0009`.
   - Nunca convierte pulsaciones a caracteres Unicode ni mantiene registro o persistencia de secuencias escritas. Solo registra eventos efímeros `(led_index, pressed, monotonic_ts)` descartados en memoria apenas termina su estela de desvanecimiento (`ttl <= max_fade_ms`).
   - Cuando `touch_reactive_enabled=False`, el hilo desregistra `RAWINPUTDEVICE` / detiene el listener por completo.
3. **Presupuesto de energía USB y tope PWM**:
   - Toda composición de `L0` y cada capa hardware animada `L1..L7` pasan por `apply_brightness_and_budget` respetando `ESTANDAR` (75% USB, tope efectivo) o `BOOST` (100% USB, hasta 255 PWM lineal).
4. **Cero dependencias externas y desacoplamiento UI**:
   - Backend 100% Python stdlib (`ctypes` Win32/WASAPI, `threading`, `math`, `json`).
   - Frontend estrictamente dentro de las 6 vistas actuales (`web/*.html` sin `<style>`, sin `style="..."`, sin `<script>` inline, sin emojis) compartiendo `web/style.css` y `web/core.js`.

---

## 3. Diseño de Componentes Backend

### 3.1 `src/animations.py` — Modelo de Datos, Evaluadores y Persistencia

#### Entidades principales (`dataclasses` inmutables/serializables)

```python
VALID_ANIMATION_SCOPES = {"compositor_layer", "hardware_layer", "alert_rule", "whatsapp_alert", "profile_rule"}
VALID_TARGET_MODES = {"single_key", "multi_key", "all_keys", "chassis_all", "region", "custom_order"}
VALID_EFFECTS = {"fade_in_out", "on_off", "color_shift", "touch_reactive", "volume_meter"}
```

**`AnimationTrack`**:
- `id: str` — slug seguro (`sanitize_preset_slug`).
- `name: str` — etiqueta visible en UI.
- `enabled: bool = True` — conmutable por pista sin eliminar su configuración.
- `scope: str` — destino lógico: `"compositor_layer"` (`L0` compuesto), `"hardware_layer"` (`L1..L7` QMK RAM), `"alert_rule"`, `"whatsapp_alert"` o `"profile_rule"`.
- `scope_id: str` — nombre de capa compositor (`"base"`, `"app_profile"`, `"alert"`, `"whatsapp"`, o capa personalizada), número de capa hardware (`"1".."7"`; `"0"` se normaliza a `"compositor_layer"`/`"base"`), o `id` de regla vinculada.
- `priority: int = 150` — orden de apilado dentro del mismo destino (menor -> abajo, mayor -> arriba).
- `target_mode: str` — `"single_key"`, `"multi_key"`, `"all_keys"`, `"chassis_all"`, `"region"`, `"custom_order"`.
- `leds: list[int]` — lista ordenada sin duplicados de índices `0..118` (ej. `[1,2,...,12]` para `F1..F12` en orden izquierdo-a-derecho).
- `region: str = ""` — opcional si `target_mode == "region"` (ej. `"f_row"`, `"underglow_front"`, `"wasd"`), resuelto vía `LED_REGIONS`.
- `effect: str` — `"fade_in_out"`, `"on_off"`, `"color_shift"`, `"touch_reactive"` o `"volume_meter"`.
- `blend_mode: str = "alpha"` — `"alpha"` (`blend_rgba` estándar) o `"additive"` (`min(255, bottom + top * top.a // 255)` preservando `max(bottom.a, top.a)` para estelas táctiles sobre fondo).
- `params: dict[str, Any]` — parámetros validados según efecto:

1. **`fade_in_out`**:
   - `color: [r, g, b, a]` (default `[0, 220, 255, 255]`)
   - `min_alpha: int` (`0..255`, default `0`)
   - `period_ms: int` (`200..30000`, default `2400`)
   - `fade_in_ms: int`, `hold_ms: int`, `fade_out_ms: int` (si `once=True` o envolvente asimétrica)
   - `easing: "sine" | "ease_in_out" | "triangle"` (default `"sine"`)
   - `once: bool = False` (útil para avisos puntuales o activaciones)

2. **`on_off`**:
   - `color_on: [r, g, b, a]` (default `[255, 59, 48, 255]`)
   - `color_off: [r, g, b, a]` (default `[0, 0, 0, 0]` — transparente hacia capas inferiores)
   - `on_ms: int` (`40..15000`, default `400`)
   - `off_ms: int` (`40..15000`, default `400`)
   - `edge_ms: int` (`0..300`, default `30` — rampa anti-parpadeo brusco opcional)
   - `repeat_count: int` (`0` = continuo, `1..200` = ciclos finitos antes de quedar transparente)

3. **`color_shift`**:
   - `submode: "sync_palette" | "spectrum" | "spatial_wave"` (default `"sync_palette"`)
   - `colors: list[[r, g, b, a]]` (mínimo 2 colores para `sync_palette` o paleta en onda)
   - `period_ms: int` (`300..60000`, default `3600`)
   - `direction: "ltr" | "rtl" | "center_out" | "order"` (default `"ltr"` usando `(qx, qy)` físicos de `TKL_KEY_GEOMETRY` / `UNDERGLOW_GEOMETRY`, o índice ordinal en `leds`)
   - `wave_cycles: float` (`0.25..4.0`, default `1.0`)

4. **`touch_reactive`**:
   - `submode: "key_fade" | "ripple" | "target_burst"` (default `"key_fade"`)
   - `color: [r, g, b, a]` (default `[255, 255, 255, 255]`)
   - `color_end: [r, g, b, a] | None` (cambio de color opcional mientras decae la pulsación)
   - `fade_in_ms: int` (`0..1000`, default `20`)
   - `hold_ms: int` (`0..3000`, default `80`)
   - `fade_out_ms: int` (`50..8000`, default `650`)
   - `ripple_speed_px_s: float` (`20..600`, default `180.0`) — distancia sobre coordenadas `qx/qy` QMK (`224 x 64`)
   - `ripple_width_px: float` (`8..120`, default `32.0`)
   - `respect_target_mask: bool = True` — si `submode == "key_fade"`, limita respuesta a los LEDs seleccionados en `leds` (permite animar táctilmente solo WASD, o todas las teclas, o hacer que cualquier pulsación dispare un `target_burst` en el cuerpo/perímetro `87..118`).

5. **`volume_meter`**:
   - `fill_mode: "bar_and_color_shift" | "bar_gradient" | "uniform_color_shift"` (default `"bar_and_color_shift"`):
     - `bar_and_color_shift`: ilumina proporcionalmente `k = volume * N` LEDs de la secuencia `leds` (`F1..F12`), y además **cambia el color global de toda la barra iluminada** interpolando entre `color_low` -> `color_mid` -> `color_high` conforme el volumen del sistema sube o baja. El último LED parcial modula su intensidad/alfa linealmente.
     - `bar_gradient`: cada LED fijo en su posición toma el color del punto del gradiente (`F1` bajo .. `F12` alto) a medida que la barra avanza.
     - `uniform_color_shift`: ilumina todos los LEDs seleccionados simultáneamente cambiando su color continuo según `0%..100%`.
   - `colors: list[[r, g, b, a]]` (default `[[0, 230, 118, 255], [255, 193, 7, 255], [255, 59, 48, 255]]` — verde -> ámbar -> rojo).
   - `inactive_color: [r, g, b, a]` (default `[0, 0, 0, 0]` transparente, o tenue `[18, 20, 24, 180]` para barra siempre visible).
   - `mute_color: [r, g, b, a]` (default `[255, 59, 48, 255]`, pulso opcional en el primer LED o toda la barra al silenciar).
   - `display_mode: "osd" | "always"` (default `"osd"`):
     - `osd`: permanece en `alpha=0` mientras no cambia el volumen; al cambiar nivel o mute (p. ej. `Fn+PgUp` / `Fn+PgDn`), hace *fade-in* rápido (`fade_in_ms=80`), permanece visible `hold_ms=1800` (reiniciado con cada ajuste), y desaparece con *fade-out* suave (`fade_out_ms=450`).
     - `always`: barra de volumen visible permanentemente sobre los LEDs seleccionados.
   - `min_lit_on_zero: bool = False` — opción para mostrar 1er LED tenue en volumen 0%.

#### Presets rápidos incorporados (`built_in_animation_presets()`)
- **`volume_f1_f12_osd`**: `volume_meter` sobre `F1..F12` (`LED_REGIONS["f_row"]`), prioridad `450` (encima de compositor/alertas mientras ajustas volumen, transparente en reposo), modo `osd` + `bar_and_color_shift`.
- **`chassis_breathe_cyan`**: `fade_in_out` suave sobre todo el perímetro (`87..118`) en capa `base`.
- **`touch_ripple_keys`**: `touch_reactive` (`ripple`) en `all` (`0..118`) con decaimiento `650 ms`.
- **`fn_mapped_pulse`**: `fade_in_out` sobre teclas mapeadas en capa hardware `L1`.

#### Persistencia
- Archivo `profiles/animations.local.json` (cubierto por `profiles/*.local.json` en `.gitignore`):
  - `touch_reactive_enabled: bool`
  - `target_fps: int` (default `30`, rango `10..40`)
  - `tracks: list[AnimationTrack]` (excluyendo pistas efímeras generadas en vuelo por avisos activos, ya que las reglas guardan su propia `animation` embebida).

---

### 3.2 `src/monitors/raw_input.py` — Receptor `WM_INPUT` Filtrado por Hardware

- **Clase `DropCtrlRawInputMonitor`**:
  - Hilo dedicado creando ventana oculta `HWND_MESSAGE` (`CreateWindowExW`) con `RegisterRawInputDevices`:
    - `usUsagePage = 0x01` (Generic Desktop Controls), `usUsage = 0x06` (Keyboard), `dwFlags = RIDEV_INPUTSINK | RIDEV_DEVNOTIFY`.
  - Al recibir `WM_INPUT`:
    - Consulta `GetRawInputData` (`RID_INPUT`).
    - Cachea `hDevice -> is_drop_ctrl: bool` vía `GetRawInputDeviceInfoW(hDevice, RIDI_DEVICENAME)` comprobando `"vid_359b"` y `"pid_0009"` en minúsculas. Si no coincide, retorna inmediatamente sin procesar el paquete.
    - Extrae `(MakeCode, Flags, VKey)` de `RAWKEYBOARD`:
      - Distingue `RI_KEY_E0` (p. ej. flechas, `INS/HOME/PGUP/DEL/END/PGDN`, `RCTL`, `RALT`, `APP`) vs scancodes estándar AT Set-1 (`ESC`, `F1..F12`, `0..9`, `A..Z`, `LCTL/LGUI/LALT/SPC/LSFT/RSFT/ENT`).
      - Mapea a índice LED `0..86` usando tabla estática `_SCANCODE_TO_LED_INDEX`. (Nota: `Fn` QMK `MO(1)` se procesa en firmware sin código HID hacia Windows, por lo que no genera `WM_INPUT`, activando directamente `RGBOverlay L1` en teclado).
      - Actualiza estado de pulsaciones activas (`pressed=True/False`) e inserta evento efímero `(led_index, pressed, now_mono)` en callback/ringbuffer.
  - Si `WM_INPUT` recibe teclas repetidas del auto-repeat de Windows mientras la tecla sigue abajo, conserva la marca inicial o refresca brillo de tecla sostenida sin generar múltiples ondas falsas al mantenerla presionada (nueva onda solo en flanco de subida `not already_pressed`).
  - Método `inject_event(led_index: int, pressed: bool = True)` para simulación directa desde API (`/api/animations`) y pruebas offline.

---

### 3.3 `src/monitors/audio_monitor.py` — Lector Nativo Windows Core Audio (`WASAPI`)

- **Clase `AudioVolumeSnapshot`** (`level: float`, `muted: bool`, `available: bool`, `last_change_mono: float`, `last_delta: float`, `error: str`).
- **Clase `WindowsAudioMonitor`**:
  - Encapsula `ole32.CoInitializeEx(COINIT_MULTITHREADED)` + `IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender=0, eConsole=0)` + `IMMDevice::Activate(IID_IAudioEndpointVolume)`.
  - `sample()` lee `GetMasterVolumeLevelScalar()` (`0.0..1.0`) y `GetMute()` (`bool`). Ante `HRESULT` de dispositivo invalidado (`0x88890004` o error COM), libera punteros y re-adquiere automáticamente el nuevo endpoint predeterminado (audífonos/altavoces).
  - Mantiene marca temporal `last_change_mono` cada vez que `abs(level - prev_level) >= 0.004` o `muted != prev_muted` — disparando instantáneamente las pistas `volume_meter` en modo `osd`. Adicionalmente, si `DropCtrlRawInputMonitor` detecta `VK_VOLUME_UP/DOWN/MUTE` (o Consumer Control `0x0C` del teclado) cuando el nivel ya está en `0%` o `100%`, refresca también el temporizador de despertar `OSD` para dar feedback visual aunque Windows no cambie el valor escalar.
  - Método `set_simulated_state(level: float | None, muted: bool | None)` para pruebas offline/unitarias y previsualización desde la web sin alterar el volumen real de Windows.

---

### 3.4 Bucle de Renderizado e Integración con `FrameCompositor` y `BridgeState`

1. **Compositor (`src/compositor.py`)**:
   - Se mantiene `FrameCompositor.compose()` como compositor determinista puro (`119` píxeles + `PowerBudgetReport`).
   - El motor de animaciones construye los buffers evaluados por capa destino y alimenta capas dedicadas o mezcla no destructiva:
     - **Capas compositor estáticas + pistas animadas**: cada capa del compositor (`base`, `app_profile`, custom, `alert`, `whatsapp`) conserva su base estática (colores puestos manualmente o por regla) sobre la cual se apilan sus pistas activas ordenadas por `priority` (`blend_rgba`), más capas virtuales de orden superior para pistas tipo `osd` (`volume_meter` en prioridad `450` cuando es visible) o `touch_reactive` (`priority=250` por defecto sobre perfil, debajo de avisos críticos `300/400`, o configurable).
     - **Capas hardware `L1..L7`**: cuando existen pistas con `scope == "hardware_layer"` habilitadas para `L1..L7`, se componen sobre la base caché de esa capa `L_n` y pasan por `scale_pixels_for_budget` antes de enviar `set_overlay_frame(n, ..., previous=cache_n)`.

2. **Arbiter único de tick en `src/bridge_server.py`**:
   - Hilo `_anim_thread` (`CTRL-AnimLoop`):
     - Calcula si hay trabajo dinámico pendiente (`has_active_work`):
       - al menos una pista `enabled=True` en efecto continuo (`fade_in_out` no terminado, `on_off` con repeticiones restantes, `color_shift`), **o**
       - estela táctil `touch_reactive` vigente (`now - event.ts < total_ms`) y `touch_reactive_enabled=True`, **o**
       - pista `volume_meter` habilitada (en modo `always`, o monitoreando delta cada `40 ms`, o con OSD visible en `fade-in`/`hold`/`fade-out`).
     - Si NO hay pistas dinámicas habilitadas (`0` tracks activos): duerme en `_anim_wakeup.wait()` (`0%` CPU, `0` HID).
     - Si solo hay monitores pasivos esperando evento (`touch_reactive` esperando tecla o `volume_meter` OSD dormido en `alpha=0`):
       - Para `touch_reactive`: despierta inmediatamente mediante `_anim_wakeup.set()` desde el callback de `WM_INPUT`.
       - Para `volume_meter` OSD dormido: muestrea Core Audio cada `50 ms` (~20 Hz sin tocar USB mientras no cambie el nivel) y despierta render a 30 FPS en cuanto cambia el volumen!
     - Durante render activo (`~30 FPS`, paso `33 ms`):
       - **Orden de bloqueo seguro**:
         1. Evalúa `AnimationEngine.evaluate(now_mono)` bajo `_anim_lock` (puro cómputo en memoria, `< 0.5 ms`, jamás toca USB ni locks de lectura HTTP).
         2. Adquiere `self._lock` brevemente para leer `_overlay_cache`, actualizar capas en `compositor` / cache y enviar **solo si el frame final cambió respecto al último frame enviado** (`composed != prev_sent`), manteniendo locks libres entre ticks y evitando saturar el endpoint HID cuando HTTP solicita `/api/status` o `/api/layers`.
       - Si una pista finita (`once` o `repeat_count > 0`) o pulso OSD concluye en `alpha=0`, actualiza frame limpio una última vez (`restaurando capas inferiores` / desactivando capa temporal) y vuelve a reposo.
   - **Throttling SSE**:
     - Emite evento `"animation_frame"` (conteniendo `pixels` finales de `L0` + `volume` snapshot + `active_tracks` + `fps`/`tx_packets`) solo si `self.bus.subscriber_count() > 0` y al menos cada `80 ms` (`~12.5 Hz`).

3. **Integración en Reglas y Monitores Existentes**:
   - `ProcessAlertRule` (`src/monitors/process_monitor.py`): nuevo campo opcional `animation: dict[str, Any] | None = None`. Al activarse la alerta (`alert` prio `300`), el engine activa/adjunta su pista efímera vinculada a `"alert"` usando los LEDs/colores de la regla + la curva elegida (`fade_in_out`, `on_off`, `color_shift`, etc.); al reconocer o caducar (`ttl_seconds` / `auto_clear_on_focus`), elimina la pista efímera y re-sincroniza inmediatamente el fondo debajo.
   - `WhatsappMonitorConfig` (`src/monitors/whatsapp_monitor.py`): nuevo campo opcional `animation: dict[str, Any] | None = None` gestionado simétricamente sobre capa `"whatsapp"` (`prio=400`).
   - `WindowRule` (`src/monitors/window_monitor.py`): nuevo campo opcional `animation: dict[str, Any] | None = None` activado/desactivado automáticamente al entrar/salir la aplicación en foco (`prio=200`).
   - Compatibilidad retroactiva: archivos JSON existentes sin clave `"animation"` cargan idéntico a hoy (`animation = None` -> iluminación estática).

---

## 4. Superficie HTTP/SSE y Bandeja del Sistema

### Nuevos endpoints en `src/bridge_server.py`
- **`GET /api/animations`**:
  Devuelve:
  - `touch_reactive_enabled: bool`
  - `touch_backend: {"running": bool, "supported": bool, "device_filter": "VID=0x359B PID=0x0009", "active_keys": int}`
  - `audio: {"available": bool, "level": float, "percent": int, "muted": bool, "simulated": bool}`
  - `engine: {"running": bool, "fps": float, "last_tx_packets": int, "active_track_count": int}`
  - `tracks: list[dict]` (todas las pistas persistidas + estado de pistas efímeras activas)
  - `presets: dict` (`volume_f1_f12_osd`, `chassis_breathe_cyan`, `touch_ripple_keys`, `fn_mapped_pulse`)
- **`POST /api/animations`**:
  Acciones soportadas bajo clave `"action"`:
  - `add_track` / `update_track`: crea o actualiza pista validando índices `0..118`, destino y efecto; persiste en `profiles/animations.local.json` (y despierta engine).
  - `toggle_track` (`id`, `enabled`): enciende/apaga pista sin borrarla.
  - `delete_track` (`id`): elimina pista y limpia su contribución en RAM.
  - `set_touch_reactive` (`enabled: bool`): activa o desactiva la captura `WM_INPUT` global.
  - `simulate_touch` (`led_index: int`, `pressed: bool = True`): dispara evento reactivo de prueba.
  - `simulate_volume` (`level: float | None`, `muted: bool | None`): permite probar visualmente `F1..F12` o resetear a lectura real de Windows (`level=None`).
  - `load_preset` (`preset_id: str`): carga/activa uno de los presets de animación (ej. `volume_f1_f12_osd`).
  - `stop_all`: deshabilita todas las pistas activas en RAM y limpia contribuciones temporales en `0` EEPROM.

### Eventos SSE
- `animations_updated`: enviado al crear, editar, conmutar o borrar pistas o cambiar `touch_reactive_enabled`.
- `animation_frame`: trama en vivo throttled (`~12.5 Hz` máx.) para actualizar mapa 119 LEDs y barra de volumen en UI web sin sondeos.

### Bandeja Windows ([src/tray.py](file:///d:/DROP_CTRL/src/tray.py))
- Nuevas entradas en el menú contextual:
  - `ID_TOGGLE_TOUCH_REACTIVE = 1023`: `Activar Tacto Hibrido (WM_INPUT)` / `Desactivar Tacto Hibrido (WM_INPUT)`.
  - `ID_STOP_ANIMATIONS = 1024`: `Detener Animaciones RAM`.

---

## 5. Integración Frontend (6 Vistas Desacopladas)

Siguiendo estrictamente HTML semántico + `web/style.css` + `web/core.js` (`0` estilos inline, `0` scripts inline, `0` emojis):

1. **[web/lighting.html](file:///d:/DROP_CTRL/web/lighting.html)** (Estudio unificado de 119 LEDs, Capas y Animaciones):
   - Reutiliza el mapa `#kbdGrid` con selección ordenada visible (añadiendo chips de selección rápida para animaciones: `TECLA ACTUAL`, `TODAS (87)`, `CUERPO/PERIMETRO (32)`, `F1..F12 VOLUMEN`, `LIMPIAR ORDEN`).
   - Tarjeta **`MOTOR DE ANIMACIONES EN RAM (CAPAS, CUERPO, TACTO Y VOLUMEN)`**:
     - Estado en vivo: interruptor global `#animTouchReactiveCheck`, lectura `#animVolumeVal` (`--% / MUTE`), indicador `#animEngineStat` (`FPS / tramas`) y botón `#btnAnimPresetVolume` (`+ Barra Volumen F1..F12`).
     - Formulario constructor de pista:
       - Nombre, destino (`Capa Base`, `Capa Perfil`, `Capa Alerta`, `Capa WhatsApp`, `Capa Personalizada...`, `Capa QMK L1..L7` o `OSD Superior`), prioridad.
       - Efecto (`fade_in_out`, `on_off`, `color_shift`, `touch_reactive`, `volume_meter`), modo de visibilidad (`osd` / `always` para volumen, submodos para color/tacto).
       - Color principal, color secundario / alto volumen, velocidad (`ms`), repeticiones o decaimiento, botón `Usar selección actual del mapa`.
       - Botones de prueba sin guardar o guardar directo (`#btnSaveAnimationTrack`, `#btnSimTouch`, `#btnTestVolDown`, `#btnTestVolUp`, `#btnStopAllAnimations`).
     - Tabla `#animTracksBody` con pistas apiladas por destino: toggle ON/OFF, editar en formulario y eliminar.
   - Vista previa en vivo: el evento SSE `animation_frame` actualiza los 119 LEDs en `#kbdGrid` cuando hay animaciones reproduciéndose.

2. **[web/alerts.html](file:///d:/DROP_CTRL/web/alerts.html)**, **[web/whatsapp.html](file:///d:/DROP_CTRL/web/whatsapp.html)** y **[web/profiles.html](file:///d:/DROP_CTRL/web/profiles.html)**:
   - Añaden bloque compacto **Comportamiento Luminoso de la Regla**:
     - Selector `Efecto` (`Estática`, `Fade In / Fade Out`, `Encendido / Apagado (Parpadeo)`, `Cambio de Color`), Color B (para alternancia/cambio), Velocidad (`ms`) y Repeticiones (`0 = continuo hasta foco/TTL`).
   - El payload al guardar/probar cada regla serializa `animation: {...}` cuando el efecto no es estático.

---

## 6. Estrategia de Verificación (Offline + Hardware Real)

1. **Pruebas unitarias e integración HTTP/SSE (`tests/test_animations.py`)**:
   - Validación de esquemas de los 5 efectos, ordenamiento de LEDs (`0..118`), `volume_meter` con `F1..F12` verificando progresión espacial Y transición cromática al subir/bajar nivel simulado + comportamiento `OSD` (invisible en reposo -> fade-in al variar -> fade-out tras `hold_ms`).
   - `touch_reactive` simulado (`key_fade`, `ripple` sobre coordenadas QMK `(qx, qy)`, `target_burst` sobre perímetro `87..118`) y prueba de aislamiento del filtro HID (`vid_359b&pid_0009` aceptado vs teclado ajeno rechazado, sin texto guardado).
   - Apilado múltiple: capa base animada + alerta parpadeando encima -> al reconocer alerta retorna exactamente la animación base debajo.
   - Contrato estricto HTML/CSS/JS en las 6 vistas (sin inline CSS/JS, sin emojis, `node --check web/core.js`, `0` llamadas a `SaveRGBOverlay`).
2. **Sonda en hardware real Drop CTRL v2 (`scripts/smoke_test_animations.py`)**:
   - Ejecuta ráfaga controlada RAM (`fade_in_out` en perímetro, `on_off` en alerta simulada, `volume_meter` `F1..F12` simulando paso `20% -> 80% -> restore`, `touch_reactive` en teclas `WASD`) y restaura el snapshot inicial exacto con **`0` escrituras EEPROM**.
3. **Cierre de etapa**: `unittest discover`, `smoke_test`, `graphify update .`, actualización de `docs/PLAN_MAESTRO.md` y commit/push atómico.
