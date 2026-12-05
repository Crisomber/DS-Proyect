/* ==========================================================================
   CRISOMBER · ALERTAS
   <div class="alerts" data-orientation="h"></div>     (pequeñas, discretas)
   <div class="alerts" data-orientation="v"></div>     (tarjeta con personaje)

   Cómo lanzar una alerta (cualquiera de estas vías):
     · Crisomber.emit({ event: "alert", type: "follow", name: "Ana" })
     · Panel de control (index.html) → botones de prueba
     · Teclas 1–5 (OBS → clic derecho en la fuente → Interactuar)
     · ?demo=1 en la URL: muestra todas las alertas en bucle
     · ?ws=ws://127.0.0.1:8080/ → mensajes JSON desde Streamer.bot u otro
       {"type":"donation","name":"Ana","amount":"5 €","message":"¡Hola!"}
   Tipos: follow · sub · donation · cheer · gift  (textos en js/config.js)
   ========================================================================== */
(function () {
  "use strict";
  const { CFG, fmt, on, params, wait, mascot } = window.Crisomber;
  const A = CFG.alerts;
  const ICON = window.CRISOMBER_ICONS;
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  class Alerts {
    constructor(el, { reactor = null, swap = false } = {}) {
      this.el = el;
      this.swap = swap; // vertical: el personaje de la escena se esconde mientras sale la tarjeta
      this.v = el.dataset.orientation === "v";
      this.reactor = reactor; // personaje de la escena que reacciona (opcional)
      this.queue = [];
      this.running = false;
    }

    push(data) {
      if (!A.types[data.type]) return;
      this.queue.push(data);
      if (!this.running) this.next();
    }

    async next() {
      const data = this.queue.shift();
      if (!data) { this.running = false; return; }
      this.running = true;
      try { await (this.v ? this.showV(data) : this.showH(data)); } catch (e) { console.error(e); }
      await wait(A.gapMs);
      this.next();
    }

    texts(data) {
      const t = A.types[data.type];
      const vars = { name: esc(data.name || "Alguien"), amount: esc(data.amount || ""), message: esc(data.message || "") };
      return { t, title: fmt(t.title, vars), text: fmt(t.text, vars).replace(/\s·\s$/, ""), message: vars.message };
    }

    playSound(t) {
      if (!t.sound) return;
      try { const a = new Audio(window.Crisomber.ROOT + t.sound); a.volume = t.volume ?? 0.6; a.play().catch(() => {}); } catch (_) {}
    }

    /* ---- Horizontal: píldora pequeña junto al personaje de la esquina ---- */
    async showH(data) {
      const { t, title, text } = this.texts(data);
      const n = document.createElement("div");
      n.className = `alert alert--h alert--${data.type}`;
      n.innerHTML = `
        <div class="alert__icon">${ICON[t.icon] || ""}</div>
        <div class="alert__body">
          <div class="alert__title">${title}</div>
          <div class="alert__name">${text}</div>
        </div>
        ${this.reactor ? "" : '<div class="alert__peek mascot" data-pose="peek" data-idle="off"></div>'}`;
      this.el.appendChild(n);
      const own = n.querySelector(".alert__peek");
      if (own) mascot(own);
      this.playSound(t);
      if (this.reactor) this.reactor.react();
      await wait(this.reactor ? 260 : 0);
      n.classList.add("is-in");
      if (own) { await wait(350); mascot(own).react(); }
      await wait(A.durationMs);
      n.classList.remove("is-in");
      n.classList.add("is-out");
      await wait(520);
      n.remove();
    }

    /* ---- Vertical: tarjeta, el personaje entra por un lateral y saluda ---- */
    async showV(data) {
      const { t, title, text, message } = this.texts(data);
      const n = document.createElement("div");
      n.className = `alert alert--v alert--${data.type}`;
      n.innerHTML = `
        <div class="alert__card">
          <i class="alert__corner alert__corner--tl"></i><i class="alert__corner alert__corner--br"></i>
          <div class="alert__stripes"></div>
          <div class="alert__body">
            <div class="alert__title"><span class="alert__icon">${ICON[t.icon] || ""}</span>${title}</div>
            <div class="alert__name">${text}</div>
            ${message ? `<div class="alert__message">“${message}”</div>` : ""}
          </div>
        </div>
        <div class="alert__mascot mascot" data-pose="neutral" data-poses="neutral,wave,thumbs,surprised"></div>
        <div class="alert__burst">${Array.from({ length: 6 }, (_, i) => `<i style="--i:${i}">${ICON.sparkle}</i>`).join("")}</div>`;
      this.el.appendChild(n);
      const m = mascot(n.querySelector(".alert__mascot"));
      m.el.classList.add("is-hidden");
      this.playSound(t);
      if (this.reactor && this.swap) this.reactor.disappear("bottom", { duration: 380 });
      else if (this.reactor) this.reactor.react();
      n.classList.add("is-in");                // 1. tarjeta
      await wait(180);
      await m.appear("left", { duration: 650 }); // 2. el personaje entra por el lateral
      n.classList.add("show-text");            // 3. texto de bienvenida
      m.do(t.mascot || "wave", { stay: true }); // 4. gesto
      await wait(A.durationVerticalMs);
      m.disappear("left", { duration: 420 });  // 5. todo desaparece suavemente
      n.classList.add("is-out");
      await wait(600);
      n.remove();
      if (this.reactor && this.swap) this.reactor.appear("bottom");
    }
  }

  function demo(sys) {
    const types = Object.keys(A.types);
    let i = 0;
    const amounts = { donation: "5,00 €", cheer: "500" };
    const fire = () => {
      const type = types[i % types.length];
      sys.push({ type, name: A.demoNames[i % A.demoNames.length], amount: amounts[type], message: type === "donation" ? "¡Vamos Crisomber!" : "" });
      i++;
    };
    setTimeout(fire, 1200);
    setInterval(fire, (sys.v ? A.durationVerticalMs : A.durationMs) + 2600);
  }

  window.Crisomber.Alerts = Alerts;
  window.Crisomber.initAlerts = (el, opts) => {
    const sys = new Alerts(el, opts);
    on("alert", (d) => sys.push(d));
    if (params.has("demo")) demo(sys);
    return sys;
  };
})();
