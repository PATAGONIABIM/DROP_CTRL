# Plan Maestro: [NOMBRE_DEL_PROYECTO_O_SISTEMA]

> ### Reglas Obligatorias de Continuidad, Arquitectura y Despliegue:
>
> 1. **Actualización Obligatoria de Documentación (Documento Vivo)**:
>    - Se deben actualizar obligatoriamente las secciones de **Bitácora de Progreso** y **Hallazgos Importantes** al concluir con éxito cada una de las etapas del plan.
>    - El plan no es un artefacto estático: es un documento vivo que evoluciona, registra impedimentos resueltos, cambios de API, particularidades técnicas y nuevos requerimientos surgidos durante cada sesión de trabajo.
>
> 2. **Arquitectura Desacoplada y Homogeneidad Estricta**:
>    - Cada módulo, vista o componente se divide obligatoriamente en tres capas desacopladas:
>      - **Capa de Presentación / Entrada Semántica**: Un archivo independiente por módulo o proveedor nombrado según el servicio (ej: `[modulo_a.html]`, `google.html`, `nvidia_nim.html`, `openrouter.html`).
>      - **Capa de Estilos Compartida (`[style.css]`)**: Archivo único central donde reside toda la uniformidad estética bajo el estándar visual del proyecto. Todos los módulos actuales y futuros deben importar este archivo; queda estrictamente prohibido duplicar estilos en archivos CSS dispersos o utilizar estilos inline.
>      - **Capa de Lógica Central Compartida (`[checkers.js / core.js]`)**: Archivo único central donde residen las funciones técnicas de procesamiento (`checkGoogleKey`, `checkNvidiaKey`, etc.), así como las utilidades comunes (manejo de concurrencia, abortos con `AbortController`, copiado al portapapeles, exportación CSV, enmascaramiento de datos sensibles).
>    - **Estandarización Rigurosa de Identificadores y Clases**: Todos los archivos de interfaz deben compartir exactamente los mismos nombres de clases CSS (ej. `.container`, `.card`, `.stat-card`, `.stat-val`, `.table-container`, `.badge-ok`, etc.) e IDs de elementos (ej. `#keysInput`, `#btnStart`, `#btnStop`, `#resultsBody`, `#statTotal`, `#statValid`, etc.) para asegurar homogeneidad e intercambiabilidad técnica.
>
> 3. **Regeneración de Herramientas de Análisis y Grafos (Auditoría Técnica Previa)**:
>    - Al contar con herramientas de auditoría o graficado de dependencias en el entorno (ej. `python -m graphify update .`, linters, analizadores de tipos o suites de pruebas unitarias), es **obligatorio ejecutar la actualización y verificar que no arroje errores antes de realizar el git push** al concluir exitosamente cada etapa.
>    - Esto garantiza que el grafo de relaciones, código y reportes arquitectónicos se mantengan perfectamente sincronizados con el código en producción.
>
> 4. **Sincronización Git Obligatoria y Atómica (`git push` por etapa)**:
>    - Por cada etapa concluida y formalmente verificada con éxito (incluyendo la auditoría técnica y actualización del grafo), se debe realizar commit con mensaje descriptivo y ejecutar **`git push`** a `origin main` de manera inmediata.
>    - Queda prohibido acumular múltiples etapas en commits masivos o postergar el push para el final de la jornada.
>
> 5. **Cadencia de Incorporación Controlada (1 Módulo por Sesión)**:
>    - Para mantener la evolución controlada, prevenir regresiones y garantizar pruebas exhaustivas, los nuevos módulos o integraciones se añadirán a razón de **uno por sesión de trabajo**, verificando minuciosamente su comportamiento antes de pasar al siguiente.
>
> 6. **Seguridad Estricta de Credenciales y Pruebas Seguras**:
>    - Nunca almacenar claves de API, tokens o credenciales reales en el código fuente ni en el historial de Git.
>    - Utilizar obligatoriamente un archivo local `.env` (ignorado de forma estricta en `.gitignore`) y mantener un archivo de muestra `.env.example` sincronizado en el repositorio con variables vacías o descriptivas.
>    - Contar con scripts de prueba local (`[test_env_keys.py]`) para validar credenciales sin riesgo de exposición.
>
> 7. **Diagnóstico Preciso y de Bajo Consumo**:
>    - Cada rutina de verificación o prueba debe optimizarse para consumir el mínimo de recursos o tokens posibles (ej. endpoints de solo autenticación o listado `/auth/key`, `/models` con costo 0, o peticiones de inferencia acotadas a `max_tokens: 1`).
>
> 8. **Aislamiento de Red y Manejo Local de Restricciones (CORS / Proxies)**:
>    - En caso de que APIs externas bloqueen peticiones directas desde el navegador por políticas CORS, se implementará un micro-puente local (`[server.py]`) basado únicamente en bibliotecas estándar (sin dependencias externas pesadas) que preserve la privacidad y ejecute las llamadas desde la propia máquina local.

---

## Descripción del Proyecto y Arquitectura

**[NOMBRE_DEL_PROYECTO]** es un sistema [tipo de solución: ej. suite de herramientas / microservicio / aplicación web / CLI / dashboard] diseñado para [propósito principal: auditar, procesar, gestionar, validar en tiempo real], permitiendo [beneficio clave o problema resuelto para el usuario o sistema].

### Características y Especificaciones de la Aplicación:
- **Naturaleza del Sistema**: [Especificar stack base y arquitectura desacoplada: ej. Aplicación web frontend local basada en arquitectura estrictamente desacoplada: vistas modulares semánticas, estilos compartidos en `style.css` y lógica centralizada en `checkers.js`].
- **Mecanismo de Ejecución Rápida**: [Describir cómo se inicia o distribuye la solución: ej. Script ejecutable batch `INICIAR_TESTER.bat` que actúa como lanzador en un solo clic, abriendo el concentrador de pruebas en el navegador predeterminado sin dependencias pesadas].
- **Diagnóstico Preciso y de Bajo Consumo**: [Definir criterios de optimización: ej. Comprobaciones de bajo impacto (listado de modelos, endpoints de autenticación o llamadas con límite de 1 token) para evaluar estado sin incurrir en consumo innecesario].
- **Sistema Visual y Conceptual**: [Definir identidad: ej. Rigor editorial impreso, tipografía Barlow, escala monocromática de alto contraste, ausencia total de redundancias textuales y exclusión completa de elementos decorativos innecesarios (*anti AI slop*)].

---

## 1. Diagnóstico Técnico y de Diseño Inicial

### 1.1 Estado del Repositorio Actual
- **Ubicación de trabajo**: `[Ruta de trabajo local, ej: c:\Users\usuario\Proyecto\]`
- **Repositorio Git remoto**: `[URL remota de Git, ej: https://github.com/organizacion/repo.git]` (Rama: `[main]`, Privado/Público).
- **Archivos existentes**:
  - `[archivo_1]`: [Descripción del componente actual, ej: herramienta monolítica con código HTML, CSS y JS acoplados].
  - `[archivo_2]`: [Descripción del script lanzador o automatización existente].
  - **Faltantes estructurales detectados**: [ej. Ausencia de índice o hub central `index.html` para orquestar los diferentes módulos].

### 1.2 Diagnóstico de Diseño y Usabilidad (Detección de "AI Slop")
[Análisis crítico de los vicios de diseño visual o maquetación genérica encontrados en el estado heredado]:
1. **Paleta y efectos visuales**: [ej. Fondos con gradientes radiales, sombras difusas pronunciadas (`box-shadow`), tarjetas con efecto vidrio (`backdrop-filter: blur`), bordes redondeados tipo iOS y botones fosforescentes].
2. **Tipografía genérica**: [ej. Empleo de fuentes estándar del sistema en lugar de una tipografía con identidad técnica/editorial como Barlow].
3. **Uso excesivo de íconos y emojis**: [ej. Presencia innecesaria de emojis en botones, badges y encabezados (`⚡`, `📋`, `💾`, `✅`, `⚠️`, `❌`)].
4. **Redundancia y verbosidad en textos**: [ej. Títulos inflados con subtítulos explicativos obvios y etiquetas repetitivas en formularios].

### 1.3 Diagnóstico de Código y Errores Detectados
[Inspección exhaustiva del código fuente heredado, señalando inconsistencias técnicas críticas a subsanar]:
1. **Etiquetas o elementos duplicados**:
   - [Línea / Componente]: [ej. En líneas X e Y existe doble `<label for="input">` idéntico dentro del mismo contenedor].
   - *Riesgo*: [Comportamiento inconsistente del DOM, conflicto en lectores de pantalla y degradación de accesibilidad].
2. **Conflictos de sintaxis o declaraciones duplicadas**:
   - [Línea / Función]: [ej. Declaración repetida de constantes `const testUrl` en el mismo bloque de código].
   - *Riesgo*: [Error fatal de sintaxis `SyntaxError: Identifier 'testUrl' has already been declared` que bloquea la ejecución en navegadores modernos].
3. **Propiedades duplicadas en objetos**:
   - [Línea / Objeto]: [ej. En las líneas X e Y se asigna dos veces consecutivas la clave `detail` en la respuesta JSON].
4. **Manejo de concurrencia y control de cancelación**:
   - [Línea / Módulo]: [ej. Peticiones simultáneas sin control de concurrencia máxima ni soporte para abortar peticiones en curso con `AbortController`].

---

## 2. Hallazgos Importantes

> *Esta sección es de actualización obligatoria al concluir cada etapa. Registra evidencia empírica, descubrimientos técnicos, limitaciones de APIs externas y soluciones arquitectónicas adoptadas.*

1. **[Verificación de Herramientas y Entorno (Confirmado y Funcional)]**:
   - [Detallar herramientas validadas en el entorno: ej. Graphify (`python -m graphify update .`), linters, servidores locales. Registrar confirmación operativa y formalizar su uso obligatorio previo a cada push].

2. **[Lógica Funcional Sólida a Preservar]**:
   - [Documentar algoritmos o funciones clave que operan bien en el código original y deben preservarse al migrar a la arquitectura desacoplada (ej. discriminación de errores HTTP 401/402/429, fallbacks a endpoints alternativos, exportación CSV)].

3. **[Arquitectura Modular Desacoplada y Cadencia de Trabajo]**:
   - [Establecer cómo se dividen los módulos para evitar monolitos y formalizar la regla de abordar 1 módulo por sesión para pruebas profundas].

4. **[Particularidades Técnicas de Integraciones y Proveedores Externos]**:
   - **[Proveedor / Módulo 1]**: [Endpoints base, encabezados de autenticación (`Authorization: Bearer`), modo de bajo consumo (1 token), modelos recomendados].
   - **[Proveedor / Módulo 2]**: [Endpoints especiales de solo consulta (ej. `/auth/key` para auditar saldo con 0 tokens de consumo)].
   - **[Proveedor / Módulo 3]**: [Requisitos de cabeceras especiales (ej. cabeceras directas de navegador como `dangerous-direct-browser-access` para evitar bloqueos)].

5. **[Restricciones de Red / CORS y Solución con Puente Local Seguro]**:
   - *Causa raíz*: [ej. APIs que no emiten cabeceras `Access-Control-Allow-Origin` para llamadas desde navegadores o protocolo `file:///`].
   - *Solución local*: [ej. Microservidor local `server.py` en Python estándar que sirve la aplicación y actúa como proxy transparente sin dependencias externas].

6. **[Infraestructura de Pruebas Segura con `.env`]**:
   - [Documentación del flujo de variables de entorno para pruebas en vivo seguras sin riesgo de fuga de credenciales].

---

## 3. Sistema de Diseño Editorial Monocromático (Reglas de Estilo para Todos los Módulos)

Para garantizar consistencia absoluta entre el índice central y todos los módulos actuales y futuros, se establecen las siguientes reglas de diseño no negociables gestionadas a través de `[style.css]`:

```
+-----------------------------------------------------------------------+
| NORMAS DE ESTILO DEL PROYECTO (EDITORIAL MONOCROMÁTICO EN STYLE.CSS)  |
+-----------------------------------------------------------------------+
| 1. Tipografía       | Barlow (300, 400, 500, 600, 700) para textos y   |
|                     | títulos. Barlow Mono o monospace para datos,   |
|                     | hashes, claves, estados técnicos y latencias.   |
| 2. Color            | Monocromático estricto.                         |
|                     | Fondo: Blanco puro (#ffffff) o Marfil (#f8f8f6) |
|                     | Texto: Negro carbón (#111111) y gris (#555555)  |
|                     | Bordes: Filetes sólidos de 1px (#dcdcd9 / #111) |
|                     | (Modo oscuro editorial: #0d0d0e, bordes         |
|                     | #242426, texto #f0f0f0, sin colores chillones). |
| 3. Composición      | Estilo editorial impreso / prensa técnica:      |
|                     | Tablas estructuradas con filetes finos de 1px.  |
|                     | Cero sombras difusas (box-shadow: none).        |
|                     | Cero desenfoques (backdrop-filter: none).       |
|                     | Bordes rectos (border-radius: 0px o máx 2px).   |
| 4. Textos           | Cero redundancias ni explicaciones obvias.      |
|                     | Etiquetas concisas, directas y utilitarias.     |
| 5. Iconografía      | Cero íconos y cero emojis.                      |
|                     | Los estados se indican con texto en caja alta:  |
|                     | [ACTIVA], [AGOTADA], [INVALIDA], [ERROR].       |
|                     | Acciones en texto directo: PROBAR, DETENER, etc.|
| 6. Anti "AI Slop"   | Sin gradientes arcoíris, sin botones inflados,  |
|                     | sin badges fosforescentes, sin relleno verbal.  |
| 7. Clases           | Reutilización estricta de nombres de clases     |
|    Compartidas      | e IDs en todos los archivos de interfaz.        |
+-----------------------------------------------------------------------+
```

---

## 4. Plan de Trabajo en Etapas

### Etapa 1: Creación del Hub Central (`index.html`)
- **Objetivo**: Desarrollar la página principal que servirá de índice central de todos los módulos o herramientas del proyecto, vinculando a `style.css`.
- **Acciones específicas**:
  1. Maquetar `index.html` bajo el sistema editorial estricto (Barlow, monocromático, líneas de 1px, sin íconos, sin redundancia).
  2. Implementar una tabla de directorio con campos: Proveedor / Módulo, Modelo de referencia, Estado de la herramienta, Archivo / Enlace directo.
  3. Registrar la primera entrada del catálogo apuntando al módulo inicial.
  4. Diseñar la estructura para admitir de forma limpia futuras filas para los siguientes módulos.
- **Criterio de Verificación**:
  - `index.html` abre localmente en cualquier navegador sin errores en consola.
  - La tipografía Barlow carga correctamente y la presentación respeta al 100% los principios monocromáticos.
  - Los enlaces de navegación funcionan inmediatamente.
  - Auditoría técnica ejecutada (ej. `python -m graphify update .`).
  - Commit atómico descriptivo y `git push origin main`.

---

### Etapa 2: Desacoplamiento, Corrección Técnica y Rediseño del Módulo Piloto
- **Objetivo**: Transformar el módulo monolítico existente en la arquitectura desacoplada (`[modulo.html]`, `style.css`, `[checkers.js]`), corrigiendo sus errores y alineándolo al diseño editorial.
- **Acciones específicas**:
  1. **Subetapa 2.1 (Creación de `style.css`)**:
     - Consolidar toda la hoja de estilos global en `style.css` bajo el estándar editorial monocromático y Barlow.
     - Definir las clases universales reutilizables para toda la suite (`.container`, `.card`, `.stat-card`, `.stat-val`, `.table-container`, `.badge-ok`, etc.).
  2. **Subetapa 2.2 (Creación de `[checkers.js]` y corrección de bugs)**:
     - Extraer el motor de lógica a `[checkers.js]`, implementando las funciones técnicas del módulo piloto.
     - Resolver el error de sintaxis eliminando declaraciones duplicadas (`const testUrl`).
     - Eliminar claves duplicadas en objetos (`detail`).
     - Unificar lógica común: enmascaramiento, copiado al portapapeles, exportación CSV, control de concurrencia y `AbortController`.
  3. **Subetapa 2.3 (Estructura desacoplada en `[modulo.html]`)**:
     - Generar el archivo HTML desacoplado importando únicamente `style.css` y `[checkers.js]`.
     - Corregir etiquetas duplicadas (`<label>`) en el formulario.
     - Retirar todos los emojis y decoraciones superfluas.
     - Incorporar cabecera editorial con enlace de retorno `[← DIRECTORIO]` hacia `index.html`.
     - Estandarizar IDs de controles (`#keysInput`, `#btnStart`, `#btnStop`, `#resultsBody`, etc.).
- **Criterio de Verificación**:
  - El módulo desacoplado ejecuta pruebas reales de forma limpia y precisa.
  - Consistencia estética exacta con `index.html` a través de `style.css`.
  - Cero errores en la consola del navegador.
  - Ejecución de auditoría técnica previa (`graphify update .`).
  - Commit atómico y `git push origin main`.

---

### Etapa 3: Integración de Flujo y Actualización del Lanzador (`INICIAR_TESTER.bat`)
- **Objetivo**: Conectar el flujo completo de usuario desde el script de arranque hacia el índice central.
- **Acciones específicas**:
  1. Modificar `INICIAR_TESTER.bat` (o script equivalente) para que lance `index.html` en lugar de la vista individual.
  2. Probar la navegación bidireccional (`INICIAR_TESTER.bat` -> `index.html` -> Módulo individual -> `index.html`).
- **Criterio de Verificación**:
  - Ejecutar el script batch abre la suite en el navegador en la vista del índice central sin fallos de ruta.
  - Auditoría técnica ejecutada y sincronización Git completada (`git push`).

---

### Etapa 4: Protocolo Estandarizado para Incorporación de Futuros Módulos (1 por sesión)
- **Objetivo**: Dejar establecido el estándar técnico y de diseño para que en cada nueva sesión se agregue un nuevo módulo sin alterar los anteriores.
- **Acciones específicas**:
  1. Definir la plantilla estructural desacoplada para nuevos módulos (`template.html`).
  2. Establecer el checklist de verificación estricto para cada sesión:
     - Creación de `[proveedor].html` importando `style.css` y `[checkers.js]`.
     - Reutilización de los mismos nombres de clases e IDs estándar.
     - Adición de la función de validación de bajo consumo en `[checkers.js]`.
     - Registro de la fila correspondiente en `index.html`.
     - Actualización de la **Bitácora** y de los **Hallazgos Importantes** en este documento.
     - Regeneración del grafo con `python -m graphify update .` (o auditoría técnica).
     - Commit descriptivo y `git push origin main`.
- **Criterio de Verificación**:
  - Documentación del protocolo clara y operativa para ser utilizada en sesiones subsecuentes.

---

### Etapa 5: [Integración Módulo / Proveedor A, ej: NVIDIA NIM] (`nvidia_nim.html`)
- **Objetivo**: Crear e integrar en una sesión dedicada el módulo para [Proveedor A] bajo la arquitectura desacoplada.
- **Acciones específicas**:
  1. Crear `[proveedor_a.html]` vinculado a `style.css` y `[checkers.js]`.
  2. Agregar función técnica en `[checkers.js]` con headers de autenticación correspondientes.
  3. Mapear respuestas específicas (errores de autenticación, saldo, cuota agotada).
  4. Registrar la herramienta en `index.html`.
  5. Regenerar grafo / ejecutar auditoría.
  6. Commit descriptivo y `git push origin main`.
- **Criterio de Verificación**:
  - Validación precisa de datos de prueba y reales, reportando estados en texto sobrio (`[ACTIVA]`, `[AGOTADA]`, `[INVALIDA]`).
  - Navegación bidireccional perfecta con el índice central.

---

### Etapa 6: [Integración Módulo / Proveedor B, ej: OpenRouter] (`openrouter.html`)
- **Objetivo**: Crear e integrar en una sesión dedicada el módulo para [Proveedor B].
- **Acciones específicas**:
  1. Crear `[proveedor_b.html]` vinculado a `style.css` y `[checkers.js]`.
  2. Agregar función técnica en `[checkers.js]` consultando endpoints de saldo o inferencia mínima.
  3. Mostrar columnas informativas de balance remanente o uso acumulado.
  4. Registrar en `index.html`.
  5. Auditoría técnica y `git push origin main`.
- **Criterio de Verificación**:
  - Detección precisa de saldo remanente y validez operativa.

---

### Etapa 7 a Etapa N: [Módulos Subsecuentes en Cola de Desarrollo]
- **Objetivo**: Incorporar secuencialmente los siguientes módulos según la cola de prioridades, abordando exactamente un módulo por sesión.
- **Acciones específicas**:
  1. Replicar el protocolo estandarizado de la Etapa 4 para cada servicio.
  2. Registrar en `index.html`, actualizar **Bitácora**, auditar y ejecutar `git push`.

---

### Etapa N+1: Expansión Continua de Nuevos Proveedores / Funcionalidades
- **Objetivo**: Marco abierto y permanente para incorporar subsecuentemente nuevos verificadores o características manteniendo siempre el ritmo de un módulo por sesión, la arquitectura desacoplada y la rigurosidad editorial.

---

## 5. Bitácora de Progreso

| Etapa | Proveedor / Componente | Archivo Estructura | Archivos Compartidos | Estado | Notas / Resultados |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Diagnóstico y Plan** | Suite Maestro y Reglas | `docs/[PLAN].md` | - | **COMPLETADO** | Repositorio Git sincronizado. Auditoría técnica validada. Reglas de desacople en `style.css` y `[core.js]` formalizadas. |
| **Etapa 1** | Hub Central / Catálogo | `index.html` | `style.css` | **COMPLETADO** | Directorio editorial monocromático con métricas, tabla de módulos y arquitectura desacoplada. |
| **Etapa 2** | Módulo Piloto (Desacople) | `[modulo_piloto.html]` | `style.css`, `[checkers.js]` | **COMPLETADO** | Estilos desacoplados a `style.css`, lógica a `[checkers.js]`, bugs de sintaxis y duplicidades subsanados. |
| **Etapa 3** | Lanzador y Flujo | `INICIAR_TESTER.bat` | - | **COMPLETADO** | Lanzador batch actualizado para abrir `index.html` en el navegador predeterminado. |
| **Etapa 4** | Protocolo y Plantilla Base | `template.html` | `style.css`, `[checkers.js]` | **COMPLETADO** | Plantilla estructural homogénea creada para incorporación controlada (1 por sesión). |
| **Etapa 5** | [Módulo / Proveedor A] | `[proveedor_a.html]` | `style.css`, `[checkers.js]` | **COMPLETADO** | Verificador desacoplado operativo, función específica en `[checkers.js]` y activo en `index.html`. |
| **Etapa 6** | [Módulo / Proveedor B] | `[proveedor_b.html]` | `style.css`, `[checkers.js]` | **COMPLETADO** | Verificador desacoplado operativo con lectura de balances y cuotas, activo en `index.html`. |
| **Etapa 7** | [Módulo / Proveedor C] | `[proveedor_c.html]` | `style.css`, `[checkers.js]` | **PENDIENTE** | Próxima herramienta en cola de desarrollo. |
| **Etapa 8** | [Módulo / Proveedor D] | `[proveedor_d.html]` | `style.css`, `[checkers.js]` | **PENDIENTE** | En planificación técnica. |
| **Etapa 9** | [Módulo / Proveedor E] | `[proveedor_e.html]` | `style.css`, `[checkers.js]` | **PENDIENTE** | En planificación técnica. |
| **Etapa N+** | Futuros Módulos | *Por definir* | `style.css`, `[checkers.js]` | **PENDIENTE** | Expansión continua bajo arquitectura desacoplada. |

*(Estados válidos: `COMPLETADO`, `EN PROGRESO`, `PENDIENTE`, `BLOQUEADO`)*

---

### Control de Tareas Detallado:
- [x] Crear directorio `docs/` y archivo maestro `docs/[PLAN].md`.
- [x] Configurar repositorio remoto en GitHub y sincronizar rama principal (`main`).
- [x] Documentar diagnóstico técnico de los archivos actuales y scripts lanzadores.
- [x] Detectar y documentar errores de sintaxis y duplicidades en el código actual.
- [x] Definir reglas estrictas del sistema de diseño editorial monocromático Barlow.
- [x] Agregar etapas detalladas y ordenadas para cada módulo en cola de desarrollo.
- [x] Auditar y verificar funcionamiento de herramientas de análisis (`graphify` / linters / tests).
- [x] Establecer como regla obligatoria la arquitectura desacoplada en tres capas (Presentación, `style.css`, `[checkers.js]`).
- [x] Establecer regla de homogeneidad estricta (reutilización obligatoria de mismos nombres de clases CSS e IDs).
- [x] Establecer regla de ejecución de auditoría técnica antes de cada `git push` por etapa concluida.
- [x] Implementar `index.html` editorial y monocromático.
- [x] Desacoplar módulo piloto en HTML limpio, `style.css` y `[checkers.js]` corrigiendo bugs.
- [x] Conectar módulo piloto con `index.html`.
- [x] Adaptar script lanzador `INICIAR_TESTER.bat`.
- [x] Crear plantilla base `template.html` y formalizar protocolo de nuevos módulos.
- [x] Validar navegación y funcionalidad de pruebas en vivo.
- [x] Desarrollar Etapa 5 ([Proveedor A]).
- [x] Desarrollar Etapa 6 ([Proveedor B]).
- [ ] Desarrollar Etapa 7 ([Proveedor C]).
- [ ] Desarrollar Etapa 8 ([Proveedor D]).
- [ ] Desarrollar Etapa 9 ([Proveedor E]).
- [ ] Desarrollar Etapas posteriores en cola.

---

## Guía de Adaptación para Otros Proyectos

Para reutilizar esta plantilla en un proyecto diferente (backend, microservicios, frontend web, mobile o CLI):

1. **Mantenga intactas las Reglas Fundacionales**:
   - Actualización de Documentación tras cada etapa (Documento Vivo).
   - Sincronización Git atómica por etapa (`git push`).
   - Auditoría técnica o verificación de dependencias previa al push.
   - Cadencia de trabajo controlada (1 módulo/funcionalidad por sesión).
   - Manejo seguro de credenciales con `.env` y `.env.example`.
2. **Defina su Arquitectura Desacoplada**:
   - Para Web: Vistas HTML/Componentes + CSS Central + JS Core.
   - Para Backend API: Routers/Endpoints + Configuración/Middlewares + Controladores/Servicios.
   - Para CLI: Comandos/CLI parser + Configuración global + Módulos de lógica operativa.
3. **Ajuste el Cuadro de Convenciones**:
   - Defina la tipografía, paleta, códigos de estado y nombres estándar de clases/funciones propios de su producto.
4. **Alimente la Bitácora y Hallazgos**:
   - A medida que resuelva problemas de red, cuotas, CORS o dependencias, documente la causa raíz y la solución en la sección 2.
