/* ==========================================================================
   CRISOMBER · CONFIGURACIÓN
   Todo lo que quieras personalizar está aquí: textos, redes, alertas,
   tiempos y poses del personaje. No hace falta tocar el resto de archivos.
   Guarda y pulsa "Actualizar" en la fuente de navegador de OBS.
   ========================================================================== */
window.CRISOMBER_CONFIG = {
  channel: {
    name: "Crisomber",
    handle: "@crisomber",
    // Se muestran en Starting Soon y Ending. Deja [] para ocultarlas.
    socials: [
      { label: "twitch", text: "/crisomber" },
      { label: "youtube", text: "@crisomber" },
      { label: "tiktok", text: "@crisomber" },
    ],
  },

  /* Textos de cada escena. {name} se sustituye por channel.name.
     Usa | para forzar un salto de línea en los títulos. */
  scenes: {
    "starting-soon": {
      title: "Comenzamos|en breve...",
      // Mensajes que van rotando debajo del título.
      messages: ["Prepara tu bebida", "Ponte cómodo", "Saluda en el chat", "Hoy toca jugar"],
      countdownMinutes: 5, // 0 = sin cuenta atrás. También: ?countdown=10 en la URL
      waveEverySeconds: 14,
    },
    "just-chatting": {
      title: "Just|Chatting",
      subtitle: "Charlando con el chat",
    },
    brb: {
      title: "Regreso|pronto...",
      subtitle: "Vuelvo en unos minutos",
      countdownMinutes: 0,
    },
    ending: {
      title: "Gracias|por ver",
      subtitle: "Nos vemos en el próximo directo",
    },
    pause: {
      title: "Pausa",
      subtitle: "Un momento...",
    },
    "no-signal": {
      title: "Sin señal",
      subtitle: "Revisa tu conexión...",
    },
    gameplay: {
      // Etiqueta pequeña del formato vertical.
      tag: "En directo",
    },
  },

  /* Alertas. Variables disponibles: {name} {amount} {message}. */
  alerts: {
    durationMs: 5200, // tiempo en pantalla (horizontal)
    durationVerticalMs: 6200,
    gapMs: 600, // pausa entre alertas en cola
    types: {
      follow: { icon: "heart", title: "¡Nuevo seguidor!", text: "{name}", mascot: "wave" },
      sub: { icon: "star", title: "¡Nueva suscripción!", text: "{name}", mascot: "celebrate" },
      donation: { icon: "dollar", title: "¡Nueva donación!", text: "{name} · {amount}", mascot: "surprise" },
      cheer: { icon: "diamond", title: "¡Nuevo cheer!", text: "{name} · {amount} bits", mascot: "laugh" },
      gift: { icon: "gift", title: "¡Nuevo regalo!", text: "{name}", mascot: "celebrate" },
    },
    // Nombres de prueba para ?demo=1 y para el panel.
    demoNames: ["PixelNova", "LunaGG", "Kaito_92", "Monoxide", "ZeroBit"],
  },

  /* Personaje. Los PNG viven en assets/character/.
     w/h = tamaño del PNG; headX = centro de la cabeza en ese PNG (para que el
     personaje no "salte" al cambiar de pose); scale = corrige el tamaño del
     dibujo para que la cabeza mida lo mismo en todas las poses (neutral = 1).
     Si sustituyes los PNG por versiones en alta resolución, actualiza w/h/headX. */
  character: {
    path: "assets/character/",
    poses: {
      neutral: { w: 666, h: 648, headX: 333, blink: true },
      wave: { w: 666, h: 693, headX: 380, scale: 1.17 },
      sleep: { w: 696, h: 531, headX: 250, scale: 1.24 },
      surprised: { w: 645, h: 435, headX: 270, scale: 1.45 },
      think: { w: 630, h: 531, headX: 300, scale: 1.2 },
      thumbs: { w: 672, h: 531, headX: 330, scale: 1.2, blink: true },
      peek: { w: 393, h: 360, headX: 200, scale: 1.67, blink: true },
    },
    blink: { minMs: 2400, maxMs: 6000, doubleChance: 0.2 },
  },

  /* Overlay horizontal de gameplay. */
  gameplay: {
    corner: "bottom-right", // bottom-right | bottom-left
    mascotWidth: 190, // px sobre 1920 de ancho. Discreto: 150–230
    margin: 0, // separación del borde
  },
};
