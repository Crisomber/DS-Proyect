/* ==========================================================================
   CRISOMBER · PERSONAJE ANIMADO
   <div class="mascot" data-pose="neutral" data-poses="neutral,wave,thumbs"></div>

   El personaje se construye con los PNG de cada pose apilados (todos
   precargados, sin parpadeos al cambiar) y varias capas de movimiento:

     .mascot            posición/tamaño (lo decide la escena)
       .mascot__motion  entrar / salir / saltos
         .mascot__breath  respiración (idle, CSS)
           .mascot__sway  balanceo leve de cabeza (idle, CSS)
             .mascot__act   gestos (Web Animations API)
               <img> por pose (+ fotograma de parpadeo)
         .mascot__fx    efectos: líneas de reacción, Zzz, ?, !, estrellas

   Las animaciones sólo usan transform y opacity: no deforman la cara ni
   cambian proporciones, y son baratas para OBS.

   API:  const m = Crisomber.mascot(el)
         m.wave() m.laugh() m.surprise() m.sleep() m.think() m.celebrate()
         m.react() m.blink() m.appear("left") m.disappear("right")
         m.setPose("thumbs")
   ========================================================================== */
(function () {
  "use strict";
  const { CFG, ROOT } = window.Crisomber;
  const C = CFG.character;
  const ICON = window.CRISOMBER_ICONS;
  const EASE_OUT_BACK = "cubic-bezier(.34,1.56,.64,1)";
  const EASE_OUT = "cubic-bezier(.22,1,.36,1)";
  const EASE_IN = "cubic-bezier(.55,0,.75,.2)";

  // Qué pose usa cada gesto (si la escena la tiene cargada).
  const GESTURE_POSE = { wave: "wave", laugh: "wave", surprise: "surprised", sleep: "sleep", think: "think", celebrate: "thumbs" };

  class Mascot {
    constructor(el, opts = {}) {
      this.el = el;
      this.base = opts.pose || el.dataset.pose || "neutral";
      const list = (opts.poses || el.dataset.poses || this.base).split(",").map((s) => s.trim());
      if (!list.includes(this.base)) list.unshift(this.base);
      this.poses = list.filter((p) => C.poses[p]);
      this.current = null;
      this.busy = Promise.resolve();
      this.build();
      this.setPose(this.base);
      if (el.dataset.idle !== "off") el.classList.add("is-idle");
      if (el.dataset.blink !== "off") this.blinkLoop();
    }

    build() {
      const b = C.poses[this.base];
      const bs = b.scale || 1;
      this.el.style.aspectRatio = `${b.w} / ${b.h}`;
      this.el.style.setProperty("--pose-scale", bs); // las escenas lo usan para igualar tamaños
      this.el.innerHTML =
        '<div class="mascot__motion"><div class="mascot__breath"><div class="mascot__sway"><div class="mascot__act"></div></div></div><div class="mascot__fx"></div></div>';
      this.motion = this.el.querySelector(".mascot__motion");
      this.act = this.el.querySelector(".mascot__act");
      this.fx = this.el.querySelector(".mascot__fx");
      this.imgs = {};
      for (const name of this.poses) {
        const p = C.poses[name];
        const frames = [name].concat(p.blink ? [name + "-blink"] : []);
        for (const f of frames) {
          const img = new Image();
          img.src = ROOT + C.path + f + ".png";
          img.alt = "";
          img.draggable = false;
          img.decoding = "async";
          img.dataset.frame = f;
          // Misma escala de cabeza para todas las poses y cabeza alineada.
          const ps = p.scale || 1;
          img.style.width = ((p.w * ps) / (b.w * bs)) * 100 + "%";
          img.style.left = ((b.headX * bs - p.headX * ps) / (b.w * bs)) * 100 + "%";
          this.act.appendChild(img);
          this.imgs[f] = img;
        }
      }
    }

    has(pose) { return !!this.imgs[pose]; }

    setPose(pose, pop = false) {
      if (!this.has(pose) || pose === this.current) return;
      for (const [f, img] of Object.entries(this.imgs)) img.classList.toggle("is-on", f === pose);
      this.current = pose;
      this.el.dataset.current = pose;
      this.clearFx(["zzz", "question"]);
      if (pose === "sleep") this.zzz();
      if (pose === "think") this.question();
      if (pop) this.act.animate([{ transform: "translateY(2.5%)" }, { transform: "none" }], { duration: 260, easing: EASE_OUT_BACK });
    }

    /* ---- Parpadeo ---- */
    blink() {
      const f = this.imgs[this.current + "-blink"];
      if (!f) return;
      const open = this.imgs[this.current];
      f.classList.add("is-on"); open.classList.remove("is-on");
      setTimeout(() => {
        if (this.imgs[this.current] !== open) { f.classList.remove("is-on"); return; }
        f.classList.remove("is-on"); open.classList.add("is-on");
      }, 120);
    }
    blinkLoop() {
      const { minMs, maxMs, doubleChance } = C.blink;
      const next = () => {
        this.blink();
        if (Math.random() < doubleChance) setTimeout(() => this.blink(), 260);
        setTimeout(next, minMs + Math.random() * (maxMs - minMs));
      };
      setTimeout(next, 800 + Math.random() * 1500);
    }

    /* ---- Cola: los gestos no se pisan entre sí ---- */
    queue(fn) {
      this.busy = this.busy.then(fn).catch(() => {});
      return this.busy;
    }

    async gesture(name, body, { stay = false, hold = 0 } = {}) {
      return this.queue(async () => {
        const pose = GESTURE_POSE[name];
        if (pose && this.has(pose)) this.setPose(pose, true);
        await body();
        if (hold) await wait(hold);
        if (!stay) this.setPose(this.base, true);
      });
    }

    wave(o) {
      return this.gesture("wave", () => this.anim(this.act,
        [0, -3, 3, -3, 2.5, -1.5, 0].map((r) => ({ transform: `rotate(${r}deg)` })),
        { duration: 1500, easing: "ease-in-out" }), { hold: 300, ...o });
    }

    laugh(o) {
      this.sparks();
      return this.gesture("laugh", () => this.anim(this.act,
        [0, -3.5, 0, -2.5, 0, -1.5, 0].map((y) => ({ transform: `translateY(${y}%)` })),
        { duration: 1100, easing: "ease-out" }), { hold: 400, ...o });
    }

    surprise(o) {
      return this.gesture("surprise", async () => {
        this.exclaim();
        await this.anim(this.act, [
          { transform: "translateY(0)" }, { transform: "translateY(-7%)", offset: 0.35 }, { transform: "translateY(0)" },
        ], { duration: 520, easing: EASE_OUT });
      }, { hold: 1100, ...o });
    }

    sleep() { return this.queue(async () => this.setPose("sleep", true)); }
    think() { return this.queue(async () => this.setPose("think", true)); }

    celebrate(o) {
      return this.gesture("celebrate", async () => {
        this.burst();
        await this.anim(this.act,
          [0, -6, 0, -4, 0].map((y) => ({ transform: `translateY(${y}%)` })),
          { duration: 900, easing: EASE_OUT });
      }, { hold: 900, ...o });
    }

    /* Reacción corta a una alerta (sirve con cualquier pose, p. ej. "peek"). */
    react() {
      return this.queue(async () => {
        this.sparks();
        await this.anim(this.act, [
          { transform: "translateY(0)" }, { transform: "translateY(-9%)", offset: 0.3 },
          { transform: "translateY(1%)", offset: 0.62 }, { transform: "translateY(0)" },
        ], { duration: 560, easing: EASE_OUT });
        this.blink();
      });
    }

    /* Ejecuta un gesto por nombre (lo usan las alertas). */
    do(name, o) {
      const fn = this[name];
      if (typeof fn !== "function") return this.react();
      const pose = GESTURE_POSE[name];
      if (pose && !this.has(pose)) return this.react(); // sin esa pose → reacción genérica
      return fn.call(this, o);
    }

    /* ---- Entrar / salir ---- */
    appear(from = "bottom", { duration = 700 } = {}) {
      return this.queue(async () => {
        this.el.classList.remove("is-hidden");
        await this.anim(this.motion, [
          { transform: offscreen(from), opacity: 0 },
          { transform: "none", opacity: 1, offset: 0.6 },
          { transform: "none", opacity: 1 },
        ], { duration, easing: EASE_OUT_BACK, fill: "backwards" });
      });
    }
    disappear(to = "bottom", { duration = 450 } = {}) {
      return this.queue(async () => {
        await this.anim(this.motion, [
          { transform: "none", opacity: 1 }, { transform: offscreen(to), opacity: 0 },
        ], { duration, easing: EASE_IN, fill: "forwards" });
        this.el.classList.add("is-hidden");
        this.motion.getAnimations().forEach((a) => a.cancel());
      });
    }

    anim(el, frames, opts) { return el.animate(frames, opts).finished.catch(() => {}); }

    /* ---- Efectos ---- */
    addFx(cls, html, life) {
      const n = document.createElement("div");
      n.className = "fx fx--" + cls;
      n.innerHTML = html;
      this.fx.appendChild(n);
      if (life) setTimeout(() => n.remove(), life);
      return n;
    }
    clearFx(kinds) { kinds.forEach((k) => this.fx.querySelectorAll(".fx--" + k).forEach((n) => n.remove())); }
    sparks() { this.addFx("sparks", "<i></i><i></i><i></i>", 900); }
    exclaim() { this.addFx("exclaim", "!", 1500); }
    zzz() { this.addFx("zzz", "<i>z</i><i>z</i><i>Z</i>"); }
    question() { this.addFx("question", ICON.question); }
    burst() {
      const html = Array.from({ length: 8 }, (_, i) => `<i style="--a:${i * 45 + 20}deg;--r:${i % 2 ? 1 : 0.7}">${ICON.sparkle}</i>`).join("");
      this.addFx("burst", html, 1300);
    }
  }

  function offscreen(side) {
    return { bottom: "translateY(110%)", top: "translateY(-110%)", left: "translateX(-120%)", right: "translateX(120%)" }[side] || "translateY(110%)";
  }
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  window.Crisomber.Mascot = Mascot;
  window.Crisomber.mascot = (el, opts) => (el.__mascot = el.__mascot || new Mascot(el, opts));
  const auto = () => document.querySelectorAll(".mascot[data-pose]").forEach((el) => window.Crisomber.mascot(el));
  // Control remoto desde el panel: {event:"mascot", action:"wave"} → personajes con data-remote.
  window.Crisomber.on("mascot", (d) =>
    document.querySelectorAll(".mascot[data-remote]").forEach((el) => el.__mascot && el.__mascot.do(d.action)));
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", auto);
  else auto();
})();
