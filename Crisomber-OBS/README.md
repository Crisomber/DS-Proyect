# Crisomber · Sistema de streaming animado para OBS

Escenas, overlays, alertas y transición animadas para el canal **Crisomber**,
en formato **horizontal (1920×1080)** y **vertical (1080×1920)**.
Usa solo HTML, CSS, JavaScript y PNG con transparencia: sin frameworks ni
dependencias. Cada escena es una página independiente para OBS **Browser Source**.

![Horizontal](previews/horizontal.jpg)
![Vertical](previews/vertical.jpg)

---

## Estructura

```
Crisomber-OBS/
├── index.html               Panel: vista previa, URL para OBS y pruebas de alertas y gestos
├── js/
│   ├── config.js            ← TODO lo editable: textos, redes, alertas, poses, esquina…
│   ├── core.js              escalado, textos, decoración, recortes, cuenta atrás, eventos
│   ├── character.js         personaje animado (poses, parpadeo, gestos)
│   ├── alerts.js            cola de alertas horizontal y vertical
│   └── icons.js             iconos SVG (corazón, estrella, $, diamante, regalo…)
├── css/
│   ├── base.css             tipografía, colores, marco, rayas, estrellas, píxeles
│   ├── animations.css       animaciones adaptadas de Animista
│   ├── character.css        capas del personaje y efectos (Zzz, ?, !, estrellas)
│   ├── alerts.css
│   └── scenes.css           maquetación de cada escena
├── horizontal/              gameplay · starting-soon · just-chatting · brb · ending · pause · no-signal · alerts
├── vertical/                lo mismo en 1080×1920
├── animations/              demostración en bucle de los gestos del personaje
├── videos/                  todas las animaciones en MP4
├── transitions/
│   ├── stinger/             transición en HTML (vista previa)
│   ├── crisomber-stinger-1920x1080.webm   ← Stinger para OBS (con transparencia)
│   └── crisomber-stinger-1080x1920.webm
├── assets/
│   ├── character/           poses PNG con transparencia + fotogramas de parpadeo
│   ├── fonts/               Barlow Condensed (licencia OFL, incluida)
│   └── reference/           lámina de referencia original
├── tools/
│   ├── build_assets.py      regenera las poses desde la lámina (Pillow)
│   ├── capture.js           prueba todas las escenas y guarda capturas (Playwright)
│   ├── render-stinger.js    renderiza la transición a WebM con alfa (Playwright + ffmpeg)
│   └── record-videos.js     graba todas las animaciones en MP4 (Playwright + ffmpeg)
└── previews/                capturas de verificación
```

## Escenas

| Escena | Horizontal | Vertical | Personaje |
|---|---|---|---|
| **Gameplay** | Transparente. **Solo** el pequeño Crisomber asomado en la esquina inferior derecha (190 px). Sin chat, paneles ni marcos | Hueco para el juego (1080×608), hueco para el chat, panel con el personaje, cabecera y alertas grandes | Asoma; parpadea, respira y reacciona a las alertas |
| **Starting Soon** | Logo, «Comenzamos en breve…», cuenta atrás, barra pixelada, mensajes rotativos, redes | Igual, en columna | Entra y saluda cada 14 s |
| **Just Chatting** | Hueco grande para la cámara, hueco para el chat, título, logo y redes | Cámara, título, chat y panel con el personaje | Saluda o se ríe de vez en cuando |
| **BRB** | «Regreso pronto…» (+ cuenta atrás opcional) | ✓ | Dormido, con Zzz y respiración lenta |
| **Ending** | «Gracias por ver» y redes | ✓ | Celebra con el pulgar arriba |
| **Pausa** | «Pausa · Un momento…» | ✓ | Pensando, con «?» flotando |
| **Sin señal** | Icono de aviso, líneas de barrido y glitch leve | ✓ | Sorprendido; reacciona cada 7 s |
| **Transición** | Stinger de 1,6 s | Stinger de 1,6 s | Asoma con el logo |
| **Solo alertas** | Píldoras pequeñas abajo a la derecha | Tarjeta grande | — |

Las escenas **Just Chatting** y **Gameplay vertical** son un fondo opaco con
**huecos transparentes**: la cámara, el juego o el chat se colocan *debajo* de
la fuente de navegador en OBS. Añade `?edit=1` a la URL para ver los huecos marcados.

## El personaje

Las poses salen de tu lámina, recortadas y limpiadas con `tools/build_assets.py`:
`neutral`, `wave` (saluda/ríe), `sleep`, `surprised`, `think`, `thumbs`, `peek` (asomado).
Cada pose es un PNG con transparencia real y borde suave. Para parpadear, se
generaron fotogramas `*-blink.png` cerrando los ojos con el mismo trazo del dibujo.

Las animaciones **solo mueven el personaje entero** (desplazar, girar levemente,
cambiar de pose), así que nunca deforman la cara ni cambian las proporciones:

| Gesto | Qué hace |
|---|---|
| Parpadear | fotograma de ojos cerrados durante 120 ms, a intervalos aleatorios (a veces doble) |
| Respirar / cabeza | desplazamiento vertical de 1 % y giro de ±1° (en reposo) |
| Saludar | pose `wave` + balanceo |
| Reír | pose `wave` + pequeños saltos + líneas de reacción |
| Sorprenderse | pose `surprised` + salto + «!» |
| Dormirse | pose `sleep` + «Zzz» en bucle |
| Pensar | pose `think` + inclinación lenta + «?» |
| Celebrar | pose `thumbs` + saltos + estallido de estrellas |
| Reaccionar a una alerta | salto corto + líneas de reacción (sirve con cualquier pose) |
| Aparecer / desaparecer | entra o sale por abajo, la izquierda o la derecha |

Si una escena no tiene cargada la pose que pide un gesto, el personaje hace la
reacción genérica en lugar de cambiar de diseño.

**Imágenes en alta resolución:** la lámina tiene poca resolución, así que las
poses se escalaron ×3. Cuando tengas las ilustraciones originales, sustituye los
PNG de `assets/character/` conservando los nombres y actualiza `w`, `h` y `headX`
de cada pose en `js/config.js`.

## Alertas

Tipos: **follow** (seguidor), **sub** (suscripción), **donation** (donación),
**cheer** (bits), **gift** (regalo). Los textos se editan en `js/config.js`
(`alerts.types`) con las variables `{name}`, `{amount}` y `{message}`.

- **Horizontal (pequeñas):** el personaje de la esquina da un salto y aparece una
  píldora a su lado con icono, título y nombre (con efecto *tracking-in*). Se va
  a los 5 s. Si hay varias alertas seguidas, se ponen en cola.
- **Vertical (grandes):** 1) la tarjeta se despliega, 2) el personaje entra por
  la izquierda, 3) aparece el texto de bienvenida, 4) el personaje hace un gesto
  (saludo, celebración, sorpresa o risa según el tipo) con estrellas, 5) todo se
  desvanece.

Cómo lanzar alertas:

1. **Panel** `index.html` → botones «Probar alertas» (ver *Panel de control*).
2. **`?demo=1`** en la URL: todas las alertas en bucle (para ensayar).
3. **Teclas 1–5** sobre la fuente (OBS → clic derecho → *Interactuar*).
4. **WebSocket** `?ws=ws://127.0.0.1:8080/` para conectarlo con Streamer.bot u
   otra herramienta que envíe JSON:
   `{"type":"follow","name":"Ana"}` · `{"type":"donation","name":"Ana","amount":"5 €","message":"¡Hola!"}`
5. **Desde código:** `Crisomber.emit({ event: "alert", type: "sub", name: "Ana" })`.

Para añadir un sonido, pon `sound: "assets/alerts/follow.mp3"` (y opcionalmente
`volume: 0.5`) en el tipo de alerta y marca *Controlar audio mediante OBS* en la fuente.

## Animaciones (Animista)

`css/animations.css` adapta una selección de [Animista](https://animista.net):
**tracking-in-contract**, **tracking-in-expand**, **fade-in / fade-out**,
**slide-in / slide-out**, **scale-in-center**, **scale-in-hor-left**,
**flicker-in-1**, **heartbeat** y **pulsate**. Se quitaron los desenfoques
(`filter: blur`) porque son caros en OBS; todo anima `transform` y `opacity`,
salvo el espaciado de letras en entradas puntuales. Uso:

```html
<h1 class="title a-tracking-in-contract" style="--delay:.5s">Hola</h1>
```

---

## Instalación en OBS Studio

Requiere OBS 28 o posterior.

### 1. Elegir cómo cargar los archivos

- **Opción A, archivos locales (lo más simple):** en cada fuente marca
  *Archivo local* y elige el `index.html` de la escena.
- **Opción B, servidor local (recomendado si quieres usar el panel):**
  abre una terminal en `Crisomber-OBS/` y ejecuta `python3 -m http.server 8080`.
  En las fuentes usa URL como `http://localhost:8080/horizontal/gameplay/index.html`.
  Así los botones del panel llegan a todas las fuentes de OBS.

### 2. Crear las escenas horizontales (lienzo 1920×1080)

*Ajustes → Vídeo → Resolución base: 1920×1080.*

Para cada escena: **Fuentes → + → Navegador** con:

| Ajuste | Valor |
|---|---|
| Archivo local / URL | `horizontal/<escena>/index.html` |
| Ancho × Alto | **1920 × 1080** |
| FPS personalizados | 60 (o 30 para ahorrar recursos) |
| CSS personalizado | **déjalo vacío** (borra el que trae OBS por defecto) |
| Apagar la fuente cuando no esté visible | ✓ |
| Actualizar el navegador cuando la escena se active | ✓ (las animaciones de entrada empiezan desde cero) |

Escenas recomendadas:

- **Gameplay:** captura de juego a pantalla completa y, **encima**, la fuente
  `horizontal/gameplay/`. No hace falta añadir alertas aparte: ya las trae.
- **Starting Soon / BRB / Ending / Pausa / Sin señal:** solo la fuente de la escena.
  Si quieres alertas en ellas, añade encima `horizontal/alerts/`.
- **Just Chatting:** cámara y chat **debajo** de la fuente
  `horizontal/just-chatting/`, alineados con los huecos (abre la URL con
  `?edit=1` para ver los recuadros mientras colocas las fuentes).

> El personaje de la esquina se configura en `js/config.js → gameplay`
> (`corner: "bottom-left"` para cambiar de lado y `mascotWidth` para el tamaño).

### 3. Crear las escenas verticales (1080×1920)

Usa una **colección de escenas o un perfil aparte** con resolución base
1080×1920, o el plugin *Aitum Vertical* para emitir los dos formatos a la vez.
Las fuentes se crean igual, con tamaño **1080 × 1920** y la ruta `vertical/<escena>/`.

- **Gameplay vertical:** captura de juego recortada a **1080×608** en la
  posición `x 0, y 232`, y chat en `x 436, y 946` (494×508), ambos **debajo**
  de la fuente `vertical/gameplay/`. Ya incluye las alertas grandes.
- Añade `?guides=1` a la URL para ver las zonas que tapan TikTok, Reels y
  Shorts. Ningún texto ni elemento importante cae en ellas.

### 4. Transición (Stinger)

*Transiciones de escena → + → Stinger:*

| Ajuste | Valor |
|---|---|
| Archivo de vídeo | `transitions/crisomber-stinger-1920x1080.webm` (vertical: `…-1080x1920.webm`) |
| Tipo de punto de transición | Tiempo (milisegundos) |
| Punto de transición | **700 ms** |

El vídeo es VP9 con canal alfa: los bordes se ven sobre la escena saliente y
la entrante. Para modificarla, edita `transitions/stinger/index.html` y
vuelve a renderizar con `node tools/render-stinger.js`.

### 5. Panel de control

Abre `index.html` en el navegador (o `http://localhost:8080/` con la opción B):

- vista previa de cada escena con fondo de prueba y zonas seguras,
- botón **Copiar URL para OBS**,
- **Probar alertas** y **Gestos del personaje** (saludar, reír, sorprenderse,
  pensar, dormirse, celebrar, reaccionar, parpadear, aparecer, desaparecer).

Con la opción B los botones actúan también sobre las fuentes que estén abiertas
en OBS. También puedes añadir el panel como **dock**: *Docks → Docks de
navegador personalizados*, con la URL `http://localhost:8080/`.

---

## Personalizar

Todo está en **`js/config.js`**. Guarda y pulsa *Actualizar* en la fuente.

- Nombre, usuario y redes sociales → `channel`
- Títulos y subtítulos de cada escena → `scenes` (usa `|` para forzar un salto de línea)
- Cuenta atrás → `scenes["starting-soon"].countdownMinutes` o `?countdown=10` en la URL
- Textos, iconos, gestos y duración de las alertas → `alerts`
- Poses y parpadeo → `character`
- Esquina y tamaño del personaje en gameplay → `gameplay`

Parámetros de URL: `?preview=1` (fondo de prueba), `?demo=1` (alertas en bucle),
`?guides=1` (zonas seguras), `?edit=1` (marcar huecos), `?countdown=N`,
`?ws=ws://…` (alertas por WebSocket).

## Rendimiento

- Lienzo de tamaño fijo escalado por CSS: la composición es idéntica a
  cualquier tamaño de fuente.
- Solo se animan `transform` y `opacity`, sin filtros en bucle.
- La decoración usa pocas piezas (unas 30) y se coloca siempre igual en cada
  escena: nada salta al recargar.
- La escena permanece oculta hasta que las fuentes e imágenes han cargado, y
  así se evitan los parpadeos y los saltos de tipografía al cambiar de escena.
- Todas las poses se precargan; cambiar de pose no vuelve a pedir imágenes.

## Verificación

`node tools/capture.js` abre las 16 páginas en Chromium (el motor de OBS
Browser Source) a su resolución real, lanza alertas de prueba, guarda capturas
en `previews/` e informa de cualquier error de consola o archivo que falte.
Última ejecución: 19/19 capturas sin errores.

## Vídeos

`videos/` contiene cada animación grabada en MP4 (H.264, 30 fps, resolución
real): todas las escenas en horizontal y vertical, las alertas, la demostración
de gestos del personaje (`personaje-animaciones.mp4`) y la transición sobre un
cambio de escena (`h-transicion.mp4`, `v-transicion.mp4`). Los overlays se ven
sobre un fondo de gameplay de prueba.

Para regenerarlos después de cambiar algo: `node tools/record-videos.js`.
La página `animations/index.html` muestra los gestos del personaje en bucle.

## Créditos

- Personaje e identidad: Crisomber.
- Animaciones de referencia: [Animista](https://animista.net) (Ana Travas).
- Tipografía: Barlow Condensed (SIL Open Font License, `assets/fonts/`).
