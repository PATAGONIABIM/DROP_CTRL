# Diseño Arquitectónico: Arranque Seguro de Iluminación y Favicon Compartido

**Fecha**: 2026-11-16  
**Proyecto**: CTRL-Studio (`d:\DROP_CTRL`, Drop CTRL v2 · Firmware XAP `1.1.0`)  
**Estado**: Especificación aprobada para conversión a plan TDD; la fase documental no modifica código, pruebas ni perfiles.

---

## 1. Objetivo y Alcance

Diagnosticar y eliminar el blanco de iluminación que aparece cuando Windows inicia CTRL-Studio, sin escribir EEPROM y sin destruir la iluminación que el usuario ya tiene en RAM.

La causa raíz es una condición de carrera: `BridgeState.__init__()` llama a `start_animation_loop()` antes de que exista el primer HID; cuando el teclado aparece, el motor empieza a proyectar frames y la matriz RGB global permanece activa en RAM con `mode=1`, `hue=0`, `sat=0` y `val>0`, que se manifiesta como blanco. La política de arranque debe resolverse antes de autorizar cualquier escritura HID del motor de animaciones.

El alcance cubre cinco entregas acopladas:

1. Una política persistida en `profiles/system_settings.local.json → startup_lighting`.
2. Una transición de arranque de un solo disparo sobre el primer HID conectado, con estado observable.
3. Una transacción Web que aplica, verifica y confirma o revierte por completo un cambio de preset.
4. Una reconexión USB que reproyecta el estado RAM de sesión sin volver a cargar el preset de arranque.
5. Un favicon ICO determinista generado en memoria desde la misma fuente de píxeles que el icono de bandeja.

No se modifica el catálogo de presets, la semántica de `volume_f1_f12_osd`, las preferencias locales del usuario ni la interfaz de las seis vistas más allá de los controles y enlaces aquí descritos.

---

## 2. Invariantes No Negociables

1. **EEPROM intacto en la ruta normal**: la política de arranque, el cambio Web, la neutralización de matriz y la reconexión nunca llaman a `SaveRGBOverlay`, `save_rgb_layers()` ni a `set_rgb_matrix_config(..., persist=True)` ni a `set_rgb_layer(..., persist=True)`. El único punto autorizado para escribir EEPROM sigue siendo `POST /api/overlay/commit` con `confirm=true`.
2. **RAM primero, confirmación después**: la aplicación de un preset y la neutralización de matriz son operaciones RAM; la selección local solo se persiste después de verificar por lectura HID.
3. **Transacción todo o nada**: ante cualquier fallo de validación, conexión, escritura o verificación se restaura HID, compositor, cachés, enablements, matriz RGB, metadatos de preset, flags de animación y selección local previa.
4. **Fuente única de catálogo**: se reutilizan `list_lighting_presets()`, `load_lighting_preset()`, `BridgeState.list_presets()`, `GET /api/presets`, `POST /api/presets/load` y `BridgeState.load_preset()`. No se duplica `{"builtin": [...], "saved": [...]}` ni la lógica de conversión de preset a frame.
5. **Lista abierta de presets**: el valor inicial es `lighting_nec_2_capas`, pero cualquier identificador válido devuelto por el catálogo o guardado en disco es seleccionable. Un valor no listado se conserva como opción personalizada en la UI; no se valida contra una lista cerrada.
6. **Bloqueo temporal del motor**: mientras la política no esté resuelta, `_flush_animation_frames_to_hid_locked()` y `_step_animation_tick()` no escriben en HID. El cómputo interno puede continuar, pero la proyección permanece bloqueada.
7. **Arranque una sola vez**: el preset de arranque se aplica únicamente en la transición `prev_connected is None → True`. Las reconexiones `False → True` solo reproyectan `_session_ram_layers`, `_static_overlay_cache`, `_overlay_cache` y las pistas activas.
8. **Matriz neutralizable solo de forma explícita**: si `neutralize_rgb_matrix=false`, la matriz RGB no se toca. Si es `true`, se conservan `mode`, `hue`, `sat`, `val`, `speed` y `flags`; solo se fija `enable=False` y se verifica por lectura. Si ya está deshabilitada, no se escribe.
9. **Preservación del perfil de volumen**: `volume_f1_f12_osd` mantiene `display_mode="always"` y su proyección simultánea sobre `base` y `hardware_layer:1`. La transacción de arranque no lo desactiva ni lo sustituye.
10. **Favicon sin artefactos**: `GET /favicon.ico` devuelve bytes ICO cacheados en memoria con `Content-Type: image/x-icon`; no se genera ni se commitea ningún `.ico`.
11. **Desacople Web estricto**: las seis vistas siguen sin `<style>`, sin atributos `style="..."`, sin `<script>` inline y sin emojis. Toda la lógica nueva va en `web/core.js` y los estilos en `web/style.css`.
12. **Una publicación por cambio**: cada `POST /api/system` que altere preferencias publica exactamente un evento `system_updated` y un evento `status`,即使 la transacción internamente reutilice `apply_overlay()`.

---

## 3. Contrato de Configuración Persistida

### 3.1 Ubicación y forma

Archivo: `profiles/system_settings.local.json` (gitignorado). Clave raíz agregada: `startup_lighting`.

```json
{
  "schema": "ctrl_studio_system_v1",
  "tray_enabled": true,
  "startup_lighting": {
    "enabled": true,
    "preset": "lighting_nec_2_capas",
    "neutralize_rgb_matrix": false
  }
}
```

Valores por defecto cuando falta la clave o algún campo:

- `enabled = True`
- `preset = "lighting_nec_2_capas"`
- `neutralize_rgb_matrix = False`

### 3.2 Validación

`StartupLightingPolicy.from_dict(raw)`:

- `raw` debe ser `dict`; si no, lanza `ValueError("startup_lighting debe ser un objeto")`.
- `enabled` y `neutralize_rgb_matrix` deben ser `bool` strict; un entero, cadena o `None` se rechaza con `ValueError`.
- `preset` debe ser `str` no vacía después de `strip()`; no se valida contra el catálogo.
- Las claves desconocidas dentro de `startup_lighting` se ignoran para el modelo, pero se conservan al persistir.

`StartupLightingPolicy.to_dict()` devuelve exactamente `enabled`, `preset` y `neutralize_rgb_matrix`.

### 3.3 Persistencia segura

`load_system_settings_store(profiles_dir=None) -> dict[str, Any]`:

- Parte de `{"tray_enabled": True}`.
- Si el archivo existe y es JSON válido, conserva **todas** las claves raíz, incluidas las desconocidas.
- Si `startup_lighting` está presente y es inválido, conserva el raw bajo esa clave pero sustituye el valor efectivo por los defaults al construir la política.
- Nunca lanza por JSON corrupto; registra el fallback con los defaults.

`save_system_settings_store(settings, profiles_dir=None) -> Path`:

- Construye el payload con `schema="ctrl_studio_system_v1"`, conserva todas las claves de `settings` excepto la proveniente de un objeto interno, y reemplaza `startup_lighting` por `policy.to_dict()` cuando se le pasa una política ya validada.
- Escritura atómica: `NamedTemporaryFile` en el mismo directorio, `flush()`, `os.fsync()`, `os.replace()`, y limpieza del temporal en `finally`.
- No altera `profiles/lighting_nec_2_capas.json`, `profiles/animations.local.json` ni ningún otro perfil.

---

## 4. Estados de Arranque

### 4.1 Modelo observable

`StartupLightingState`:

```python
@dataclass(frozen=True)
class StartupLightingState:
    status: str
    policy: StartupLightingPolicy
    preset_id: str
    preset_title: str
    applied: bool
    connected: bool
    animation_writes_blocked: bool
    reason: str
    last_error: str
    attempts: int
```

 Estados válidos: `pending`, `ready`, `degraded`, `error`.

### 4.2 Semántica

| Estado | Significado | Escrituras HID del motor |
| :--- | :--- | :--- |
| `pending` | La política está activa pero aún no se aplicó al primer HID, o el dispositivo no está conectado. | Bloqueadas. |
| `ready` | Política resuelta: preset aplicado y verificado, o `enabled=false`. | Permitidas. |
| `degraded` | Preset aplicado y verificado, pero no se pudo neutralizar la matriz porque el firmware no expone la lectura de matriz RGB; la iluminación está resuelta. | Permitidas. |
| `error` | Falló la transacción inicial y no existe un estado comprometido previo al que volver. | Bloqueadas hasta un reintento o hasta desactivar la política. |

`applied=False` con `status="ready"` significa que la política está desactivada y no requiere acción.

`last_error` describe el último intento fallido sin sustituir el `status` comprometido. Así, si un cambio Web falla desde `ready`, la respuesta sigue informando `ready` junto con `last_error`, y la selección devuelta es la anterior.

### 4.3 Transiciones

1. Al construir `BridgeState`, si `enabled=false`, el estado nace `ready`, `applied=false`, `animation_writes_blocked=false`.
2. Si `enabled=true`, el estado nace `pending` con `animation_writes_blocked=true`.
3. En la primera conexión HID (`prev_connected is None`) se ejecuta la transacción de arranque. Éxito → `ready`; matriz no consultable → `degraded`; fallo sin estado previo → `error`.
4. Un `POST /api/system` con `enabled=false` resuelve inmediatamente a `ready`, sin HID, y desbloquea el motor.
5. Un `POST /api/system` con `enabled=true` y HID conectado ejecuta la transacción Web; el éxito conserva o actualiza el estado comprometido, el fallo restaura el estado previo y escribe `last_error`.
6. Un `POST /api/system` con `enabled=true` y sin HID guarda la selección pero deja el estado `pending`; no hay transacción HID.
7. Una reconexión nunca cambia el estado a `pending` ni vuelve a ejecutar el preset de arranque.

---

## 5. Transacción de Arranque y Cambio Web

### 5.1 Snapshot transaccional ampliado

`OverlaySnapshot` de `src/xap_hid.py` no cubre toda la memoria que `apply_overlay()` muta. Se define `StartupLightingSnapshot` en `src/startup_lighting.py`:

```python
@dataclass(frozen=True)
class CompositorLayerSnapshot:
    name: str
    priority: int
    enabled: bool
    pixels: tuple[RgbaPixel, ...]

@dataclass(frozen=True)
class StartupLightingSnapshot:
    overlay: OverlaySnapshot
    rgb_matrix: RgbMatrixConfig | None
    matrix_readable: bool
    pre_edit_snapshot: OverlaySnapshot | None
    active_layer: int
    brightness_mode: str
    max_power_budget_pct: int
    master_gain: float
    overlay_cache: dict[int, tuple[RgbaPixel, ...]]
    overlay_layer_enables: dict[int, bool]
    overlay_synced_layers: frozenset[int]
    session_ram_layers: frozenset[int]
    static_overlay_cache: dict[int, tuple[RgbaPixel, ...]]
    static_layer_enables: dict[int, bool]
    static_synced_layers: frozenset[int]
    hw_anim_active_layers: frozenset[int]
    anim_needs_flush: bool
    anim_dirty_gen: int
    compositor_layers: dict[str, CompositorLayerSnapshot]
    policy: StartupLightingPolicy
```

Reglas de captura:

- `overlay = client.snapshot_overlay(range(OVERLAY_LAYER_COUNT))` captura enablement global, enablement por capa y píxeles de todas las capas RAM.
- `rgb_matrix = client.get_rgb_matrix_config()`; si la lectura lanza `XapHidError`, se guarda `None` y `matrix_readable=False`.
- `master_gain = self.compositor.master_gain` se captura explícitamente porque `apply_overlay()` puede mutarlo mediante `set_brightness_controls(..., master_gain=...)`.
- Las copias son profundas e inmutables (`tuple`/`frozenset`/`dataclass(frozen=True)`).
- La captura ocurre bajo `self._lock`, antes de cualquier mutación.

### 5.2 Secuencia canónica

La transacción, implementada en `BridgeState._run_startup_light_transaction_locked(client, policy, *, is_initial: bool, emit_events: bool = True)`, sigue estrictamente este orden:

1. **Validar**: `policy` ya validada; verificar `client.supports_rgb_overlay()`; si no, fallar con `XapHidError`.
2. **Capturar**: crear `StartupLightingSnapshot` de todo el estado anterior.
3. **Aplicar preset**: invocar al helper compartido `_apply_lighting_preset_locked(preset_id, layer=0, emit_events=False)`, que reutiliza `load_lighting_preset()` y `apply_overlay()` igual que `load_preset()`. Nunca construye un frame propio ni duplica el catálogo.
4. **Neutralizar matriz**: solo si `policy.neutralize_rgb_matrix` es `true`.
   - Leer configuración actual.
   - Si `enable=True`, calcular `dataclasses.replace(cfg, enable=False)` y escribir con `set_rgb_matrix_config(target, persist=False)`.
   - Si `enable=False`, no escribir.
   - Volver a leer y comparar los siete campos con el objetivo.
5. **Verificar**:
   - Leer `get_all_rgb_overlay_leds(layer)` y comparar con los píxeles **efectivos** devueltos por `apply_overlay()`, no con los píxeles crudos del preset.
   - Leer `get_rgb_overlay_enabled()` y `get_rgb_overlay_layer_enable(layer)`; ambos deben ser `True` cuando `auto_enable=True`.
   - Si se neutralizó matriz, verificar la lectura descrita en el paso 4.
   - Una diferencia lanza `StartupLightingVerificationError`.
6. **Confirmar**: solo después de verificar, persistir la selección local cuando el origen fue Web, actualizar el estado y desbloquear las escrituras HID del motor.
7. **Publicar**: una sola llamada a `refresh_status(emit_event=False)`; si `emit_events=True`, publicar un único `system_updated` y un único `status`. La ruta Web invoca la transacción con `emit_events=False` y `update_system_settings()` publica una sola vez al final, de modo que un `POST /api/system` nunca produce dos eventos.

### 5.3 Rollback

Ante cualquier excepción en los pasos 2 a 5:

1. Si se escribió matriz, restaurar `snapshot.rgb_matrix` con `set_rgb_matrix_config(..., persist=False)`.
2. Restaurar HID con `client.restore_overlay(snapshot.overlay)`.
3. Restaurar `pre_edit_snapshot`, compositor, active layer, brightness mode, budget, `master_gain`, todas las cachés, enablements, conjuntos sincronizados, `_anim_needs_flush` y `_anim_dirty_gen`.
4. Restaurar la política y el estado runtime previos en memoria. No se escribe el archivo de preferencias con la selección fallida.
5. Si existía un estado comprometido `ready`/`degraded`, conservarlo y rellenar `last_error`; si no, fijar `status="error"`.
6. Si `emit_events=True`, publicar `system_updated` y `status` una sola vez; si es `False`, el llamador Web publica una sola vez con el estado ya revertido.

El rollback no lanza excepciones nuevas: si una restauración parcial falla, se registra en el log y se señala `last_error`, pero la respuesta HTTP ya fue clasificada por el error original.

### 5.4 Helper compartido de preset

`BridgeState._apply_lighting_preset_locked(preset_id: str, *, layer: int, emit_events: bool = True) -> dict[str, Any]`:

- Llama a `load_lighting_preset(preset_id, profiles_dir=self.profiles_dir)`.
- Construye el mismo `apply_body` que `load_preset()`: `layer`, `pixels`, `brightness_mode`, `auto_enable=True`, y opcionalmente `budget_pct` y `master_gain`.
- Llama a `apply_overlay(apply_body, emit_events=emit_events)`.
- Añade `preset_id` y `preset_title` al resultado.
- `BridgeState.load_preset()` delega en este helper con `emit_events=True`, de modo que `POST /api/presets/load` conserva su comportamiento actual.
- La transacción lo invoca con `emit_events=False` para concentrar las publicaciones.

`apply_overlay()` acepta el nuevo parámetro `emit_events: bool = True`; cuando es `False`, omite `bus.publish("overlay_updated", ...)` y usa `refresh_status(sync_pixels=False, emit_event=False)`. El resto de su comportamiento no cambia.

---

## 6. Primer HID, Reconexión y Motor de Animaciones

### 6.1 Resolución en la primera conexión

`refresh_status()` ya distingue `prev_connected is None` de una reconexión `False → True`. Solo la primera transición llama a `_resolve_startup_light_locked(client, ov_supported)`.

Si la política está desactivada, la resolución es inmediata y no hace HID.

Si está activada, se ejecuta la transacción descrita en la sección 5. Se marca `_startup_light_resolved = True` únicamente cuando el estado final es `ready` o `degraded`. En `error` permanece `False` para permitir un reintento explícito desde la Web.

### 6.2 Reconexión

En `False → True`, `refresh_status()` continúa llamando a `_restore_ram_after_reconnect_locked()`. Esa función:

- No llama a `load_lighting_preset()`, a `list_lighting_presets()` ni a `_resolve_startup_light_locked()`.
- Reprojecta L0 cuando existe píxel encendido o estado de sesión.
- Reprojecta `L1..L7` desde `_session_ram_layers`, `_static_overlay_cache` o `_overlay_cache`.
- Conserva la pista `volume_f1_f12_osd` y su capa hardware 1.

### 6.3 Bloqueo del motor

`_flush_animation_frames_to_hid_locked()` y `_step_animation_tick()` consultan `_startup_light_state.animation_writes_blocked` bajo `self._lock`. Si está activo:

- No invocan `set_overlay_frame()` ni ninguna otra escritura HID.
- No marcan `_anim_dirty_gen`.
- Pueden seguir evaluando el motor en memoria, pero no publican frames visuales hasta la resolución.

El bloqueo se libera cuando el estado pasa a `ready` o `degraded`, o cuando `enabled=false` se confirma desde la Web.

Orden de locks obligatorio: `self._lock` antes que `self._anim_lock`; nunca al revés.

---

## 7. Neutralización de la Matriz RGB

La causa predicha del blanco es matriz activa con `mode=1`, `hue=0`, `sat=0` y `val>0`. La neutralización es independiente del preset, por lo que puede combinarse con cualquier selección.

Contrato exacto:

```python
def neutralize_matrix_config(cfg: RgbMatrixConfig) -> RgbMatrixConfig:
    return dataclasses.replace(cfg, enable=False)
```

- Solo se invoca si `policy.neutralize_rgb_matrix is True`.
- Si `cfg.enable is False`, no se llama a `set_rgb_matrix_config()`; solo se relee para verificar.
- Si `cfg.enable is True`, se escribe con `persist=False`.
- La comparación posterior incluye `enable`, `mode`, `hue`, `sat`, `val`, `speed` y `flags`.
- No existe `supports_rgb_matrix()` en `CtrlV2XapClient`; la disponibilidad se determina intentando `get_rgb_matrix_config()`. Una excepción `XapHidError` durante esa lectura lleva a:
  - `degraded` en el arranque inicial, siempre que el preset haya sido aplicado y verificado;
  - fallo transaccional con rollback en un cambio Web que explícitamente pidió neutralizar.
- En ningún caso se usa `persist=True`.

---

## 8. Superficie HTTP y SSE

### 8.1 `GET /api/system`

Conserva todas las claves actuales y agrega:

```json
"startup_lighting": {
  "enabled": true,
  "preset": "lighting_nec_2_capas",
  "neutralize_rgb_matrix": false,
  "state": "pending",
  "applied": false,
  "connected": false,
  "animation_writes_blocked": true,
  "reason": "Esperando primer HID",
  "last_error": "",
  "attempts": 0
}
```

No incluye el catálogo de presets. La UI lo obtiene de `GET /api/presets`.

### 8.2 `POST /api/system`

Acepta la clave opcional `startup_lighting` con cualquiera de los tres campos de política:

```json
{
  "startup_lighting": {
    "enabled": true,
    "preset": "lighting_nec_2_capas",
    "neutralize_rgb_matrix": true
  },
  "tray_enabled": true,
  "autostart": false
}
```

Reglas:

- Los campos parciales se combinan con la política comprometida; la política resultante se valida por completo.
- El orden de ejecución dentro de `update_system_settings()` es: validar todo → aplicar cambios de bandeja/autoarranque → resolver transacción de iluminación → persistir preferencias → publicar eventos.
- Si la transacción falla, se revierte todo lo que este POST cambió, incluidas bandeja y autoarranque cuando forman parte del mismo payload.
- La respuesta es el payload completo de `GET /api/system` con el estado comprometido.

### 8.3 Códigos de error

| Código | Causa |
| :--- | :--- |
| `400` | `ValueError`: payload inválido, preset inexistente, campo de política con tipo incorrecto. |
| `503` | `XapDeviceNotFoundError` o `XapDisconnectedError`: HID ausente o desconectado durante la transacción. |
| `409` | `StartupLightingVerificationError`: la lectura HID no coincide con el frame esperado o la matriz no quedó como se pidió. |
| `500` | Excepción inesperada; el mensaje se registra en el log y la respuesta no expone trazas. |

Si el HID no está conectado y el usuario solo guarda la selección, no es error: se devuelve `200` con `state="pending"`.

### 8.4 Eventos

- `system_updated`: publicado exactamente una vez por `POST /api/system`, con el payload de `startup_lighting` comprometido.
- `status`: publicado exactamente una vez por el mismo POST.
- `overlay_updated`: sigue publicándose en `POST /api/presets/load` y otras operaciones normales, pero se suprime dentro de la transacción de arranque.
- `startup_light_resolved`: evento interno opcional de diagnóstico; no sustituye a `system_updated`.

---

## 9. Interfaz Web

### 9.1 Controles del Hub

En `web/index.html`, dentro de la tarjeta existente de sistema, se agregan controles sin estilos inline:

| Elemento | Tipo | Propósito |
| :--- | :--- | :--- |
| `#startupLightingEnabled` | checkbox | Activa o desactiva la política. |
| `#startupLightingPreset` | select | Preset de arranque; opciones tomadas de `GET /api/presets`. |
| `#startupLightingNeutralizeMatrix` | checkbox | Activa la neutralización de matriz. |
| `#startupLightingState` | texto | Muestra `[ARRANQUE PENDIENTE]`, `[ARRANQUE LISTO]`, `[ARRANQUE DEGRADADO]` o `[ARRANQUE ERROR]` con `last_error` cuando aplica. |
| `#startupLightingApply` | botón | Reintento explícito de la política actual. |

### 9.2 Comportamiento en `web/core.js`

`initHubPage()` amplía sus elementos y:

- `renderSystem(sys)` actualiza los tres controles y el texto de estado desde `sys.startup_lighting`.
- `loadStartupLightingPresets()` llama a `GET /api/presets`, recorre `builtin` y `saved` exactamente igual que `populatePresets()` y conserva la selección comprometida; si el preset comprometido no aparece en la respuesta, agrega una opción `[PERSONALIZADO] <id>`.
- Los eventos `change` de los tres controles llaman de inmediato a `updateSystem({startup_lighting: <politica actual>}, ...)`; no requieren pulsar `#startupLightingApply`.
- `#startupLightingApply` llama a la misma función como reintento explícito.
- Ante `409`, `503`, `400` o `500`, `updateSystem()` muestra el error y vuelve a `loadSystem()` para repintar la selección comprometida; la selección local fallida nunca queda como estado visible.
- El listener existente de `system_updated` ya llama a `renderSystem`, por lo que no se duplica lógica de suscripción.

El catálogo no se copia a `web/core.js`: solo se consume la respuesta de `GET /api/presets`.

---

## 10. Favicon Compartido con la Bandeja

### 10.1 Fuente única

`src/icon.py` expone una única verdad de píxeles:

```python
ICON_SIZE = 16

def badge_rgba(*, connected: bool) -> tuple[tuple[int, int, int, int], ...]: ...
def badge_bgra_dwords(*, connected: bool) -> tuple[int, ...]: ...
def favicon_ico_bytes(*, connected: bool) -> bytes: ...
```

`badge_rgba()` devuelve 256 tuplas `(r, g, b, a)` en orden row-major, derivadas de:

- Fondo: `#141414` en ambos estados.
- Conectado: borde `#FAFAFA`, acento `#25D366`, interior `#F2F2EE`.
- Desconectado: borde `#8C8C8C`, acento `#666666`, interior `#8C8C8C`.
- Geometría idéntica a la bandeja actual:
  - borde si `x in (1, 14)` o `y in (1, 14)`;
  - interior si `4 <= x <= 11`, `5 <= y <= 10` y (`x in (4, 5)` o `y in (5, 10)`);
  - acento con prioridad si `10 <= x <= 13` y `10 <= y <= 13`.

`badge_bgra_dwords()` empaqueta cada píxel como `0xAARRGGBB` en el mismo orden top-down que hoy consume `_create_badge_icon()`.

`src/tray.py::_create_badge_icon()` deja de calcular colores y geometría: copia `badge_bgra_dwords(connected=connected)` al DIBSection. El HICON resultante debe ser visualmente idéntico al actual.

### 10.2 Formato ICO exacto

`favicon_ico_bytes()` construye un ICO de una sola entrada:

```
ICONDIR (6 B):
  reserved=0, type=1, count=1

ICONDIRENTRY (16 B):
  width=16, height=16, color_count=0, reserved=0,
  planes=1, bit_count=32,
  bytes_in_res=1128, image_offset=22

BITMAPINFOHEADER (40 B):
  size=40, width=16, height=32, planes=1, bit_count=32,
  compression=BI_RGB, size_image=1024,
  x_ppm=0, y_ppm=0, clr_used=0, clr_important=0

XOR bitmap (1024 B):
  16 filas bottom-up; cada fila 16 píxeles BGRA.

AND mask (64 B):
  16 filas de 4 bytes, todas cero.
```

Total: `6 + 16 + 1128 = 1150` bytes. La altura del DIB es positiva (`32`) porque la máscara AND duplica la altura; las filas XOR se escriben en orden inverso al raster lógico. El DIB de bandeja permanece top-down (`biHeight=-16`); son representaciones distintas de la misma fuente RGBA.

Los bytes se cachean en memoria para los dos estados. No se crea archivo `.ico` en `web/`, `profiles/` ni en ningún directorio de build.

### 10.3 Servicio HTTP

`BridgeRequestHandler.do_GET()` intercepta `/favicon.ico` antes del fallback a `_serve_static()`:

```python
body = favicon_ico_bytes(connected=<estado actual de conexión>)
self._send_bytes(HTTPStatus.OK, "image/x-icon", body)
```

La decisión de conectado/desconectado se toma desde `BridgeState.get_status_payload()` o desde el último estado cacheado de `refresh_status()`, sin consultar HID adicional. Se conservan las cabeceras de `_send_bytes()`.

### 10.4 Enlaces HTML

Las seis vistas (`index.html`, `lighting.html`, `brightness.html`, `profiles.html`, `alerts.html`, `whatsapp.html`) insertan inmediatamente después de `<title>`:

```html
<link rel="icon" type="image/x-icon" href="/favicon.ico">
```

No se agrega ningún `<link>` alternativo ni archivo externo.

---

## 11. Estrategia de Verificación

### 11.1 Pruebas unitarias y de integración

`tests/test_startup_lighting.py` nueva:

1. Persistencia: claves desconocidas sobreviven; escritura atómica; defaults correctos; política inválida produce `ValueError`.
2. Arranque: primer HID aplica `lighting_nec_2_capas` en RAM; `eeprom_saves == 0`; no hay `SAVE`; estado `ready`.
3. Matriz: neutralización preserva seis campos; ya deshabilitada no escribe; lectura de verificación coincide; fallo revierte matriz.
4. Transacción Web: éxito persiste la nueva selección; fallo de verificación devuelve `409` y restaura HID, compositor, cachés, matriz y selección anterior.
5. Errores: `400` por payload inválido, `503` por desconexión, `409` por verificación, `500` por excepción inesperada.
6. Reconexión: `load_lighting_preset()` se llama una sola vez en el arranque; una reconexión solo reproyecta RAM.
7. Motor: while `pending` no hay escrituras HID del animador; after `ready` se reanuda; `volume_f1_f12_osd` sigue proyectando en `base` y `hardware_layer:1`.
8. SSE: un solo `system_updated` y un solo `status` por POST.
9. Icono: longitud 1150, cabeceras exactas, filas bottom-up, máscara cero, coherencia con `badge_rgba()`, Content-Type y ausencia de archivo `.ico`.

Se reutilizan los patrones de `tests/test_system_controls.py` y `tests/test_etapa7_e2e.py`: `FakeXapTransport`, `BridgeState` inyectado, `CtrlBridgeServer` en puerto 0 con `poll_interval_s=0.0`, `urllib` para HTTP y `bus.subscribe()` para SSE.

### 11.2 Contratos HTML/JS

- Las seis vistas conservan: sin `<style`, sin `style=`, sin emojis.
- Las seis contienen `<link rel="icon" type="image/x-icon" href="/favicon.ico">`.
- `index.html` contiene los cinco IDs del selector.
- `web/core.js` contiene `/api/presets`, `/api/system`, `system_updated` y los cinco IDs; no contiene una copia literal de `{"builtin": [...], "saved": [...]}`.
- `node --check web/core.js` termina con código `0`.

### 11.3 Comandos de cierre

```bash
python -m py_compile src/startup_lighting.py src/icon.py src/bridge_server.py src/tray.py tests/test_startup_lighting.py
python -m unittest tests.test_startup_lighting -v
python -m unittest tests.test_system_controls tests.test_etapa7_e2e tests.test_xap_hid tests.test_compositor -v
node --check web/core.js
python -m unittest discover -s tests -v
git diff --check
git status --short
```

Opcional con hardware real: `scripts/smoke_test_startup_lighting.py` debe capturar `snapshot_overlay(range(8))` y la matriz, ejecutar el arranque y un cambio Web, verificar por lectura y restaurar todo con `0` EEPROM.

### 11.4 Criterios de cierre

- `GET /favicon.ico` devuelve `200 image/x-icon` de 1150 bytes sin archivo en disco.
- El arranque con la política por defecto no produce blanco y no escribe EEPROM.
- Un cambio Web de preset se aplica en RAM de inmediato cuando la iluminación de arranque está habilitada; si falla, la UI muestra el estado comprometido anterior.
- La matriz solo se modifica con `neutralize_rgb_matrix=true`.
- Una reconexión USB no vuelve a cargar el preset de arranque.
- `volume_f1_f12_osd` permanece con `display_mode="always"` y proyección dual.
- `docs/PLAN_MAESTRO.md` actualiza bitácora, Hallazgo #17 y casillas solo después de que los documentos y la implementación existan realmente.
- `git status --short` confirma que los perfiles locales del usuario no fueron Alterados por esta fase documental.
