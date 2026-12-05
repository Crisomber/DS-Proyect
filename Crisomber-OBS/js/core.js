/* ==========================================================================
   CRISOMBER · NÚCLEO COMÚN
   Escalado del lienzo, textos desde config, decoración, recortes
   transparentes, cuenta atrás y bus de eventos (panel ⇄ escenas).
   ========================================================================== */
(function () {
  "use strict";

  const CFG = window.CRISOMBER_CONFIG;
  const script = document.currentScript;
  // Raíz del proyecto deducida de la ruta de este archivo (…/js/core.js).
  const ROOT = script ? script.src.replace(/js\/core\.js(\?.*)?$/, "") : "../../";
  const params = new URLSearchParams(location.search);

  const get = (path, obj = CFG) =>
    path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);

  const fmt = (tpl, data = {}) =>
    String(tpl == null ? "" : tpl).replace(/\{(\w+)\}/g, (_, k) =>
      data[k] != null ? data[k] : k === "name" ? CFG.channel.name : ""
    );

  /* ---- Generador pseudoaleatorio con semilla: la decoración sale siempre
         igual en la misma escena (nada "salta" al recargar en OBS). ---- */
  function rng(seedStr) {
    let h = 2166136261;
    for (const c of seedStr) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
    return () => {
      h += 0x6d2b79f5;
      let t = h;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* ---- Lienzo fijo (1920×1080 o 1080×1920) escalado a la ventana ---- */
  function fitStage() {
    const stage = document.querySelector(".stage");
    if (!stage) return;
    const w = +stage.dataset.w, h = +stage.dataset.h;
    const s = Math.min(innerWidth / w, innerHeight / h);
    stage.style.transform = `translate(${(innerWidth - w * s) / 2}px, ${(innerHeight - h * s) / 2}px) scale(${s})`;
  }

  /* ---- Textos: data-text="scenes.brb.title" ---- */
  function bindTexts(root = document) {
    root.querySelectorAll("[data-text]").forEach((el) => {
      const v = get(el.dataset.text);
      if (v == null) return;
      const parts = fmt(v).split("|");
      el.textContent = "";
      parts.forEach((t, i) => { if (i) el.appendChild(document.createElement("br")); el.appendChild(document.createTextNode(t)); });
    });
    root.querySelectorAll("[data-socials]").forEach((el) => {
      el.innerHTML = "";
      (CFG.channel.socials || []).forEach((s) => {
        const li = document.createElement("li");
        li.innerHTML = `<b>${s.label}</b><span>${s.text}</span>`;
        el.appendChild(li);
      });
    });
    // Texto con "tracking": cada letra en un span para animaciones por letra.
    root.querySelectorAll("[data-letters]").forEach((el) => {
      const txt = el.textContent;
      el.setAttribute("aria-label", txt);
      el.innerHTML = [...txt]
        .map((c, i) => `<span style="--i:${i}">${c === " " ? "&nbsp;" : c}</span>`)
        .join("");
    });
  }

  /* ---- Decoración: estrellas y píxeles que titilan ----
     <div class="decor" data-stars="10" data-pixels="14" data-avoid="30,20,70,80"></div>
     data-avoid = zona libre en % (x0,y0,x1,y1) para no tapar el contenido. */
  function buildDecor() {
    document.querySelectorAll(".decor").forEach((el, n) => {
      const r = rng(location.pathname + n);
      const avoid = (el.dataset.avoid || "").split(",").map(Number);
      const place = () => {
        for (let k = 0; k < 30; k++) {
          const x = 3 + r() * 94, y = 3 + r() * 94;
          if (avoid.length === 4 && x > avoid[0] && x < avoid[2] && y > avoid[1] && y < avoid[3]) continue;
          return [x, y];
        }
        return [r() * 100, r() * 100];
      };
      const stars = +el.dataset.stars || 0;
      for (let i = 0; i < stars; i++) {
        const [x, y] = place();
        const s = document.createElement("i");
        s.className = "star" + (r() < 0.3 ? " star--big" : "");
        s.innerHTML = window.CRISOMBER_ICONS.sparkle;
        s.style.cssText = `left:${x}%;top:${y}%;--d:${(2.5 + r() * 4).toFixed(2)}s;--delay:-${(r() * 6).toFixed(2)}s;--s:${(0.6 + r() * 0.8).toFixed(2)}`;
        el.appendChild(s);
      }
      const pixels = +el.dataset.pixels || 0;
      for (let i = 0; i < pixels; i++) {
        const [x, y] = place();
        const p = document.createElement("i");
        p.className = "pixel";
        const size = [14, 20, 28, 36][Math.floor(r() * 4)];
        p.style.cssText = `left:${x}%;top:${y}%;width:${size}px;height:${size}px;--d:${(5 + r() * 7).toFixed(2)}s;--delay:-${(r() * 10).toFixed(2)}s;--o:${(0.05 + r() * 0.1).toFixed(2)}`;
        el.appendChild(p);
      }
    });
  }

  /* ---- Fondo opaco con recortes transparentes (.hole) ----
     Para escenas con cámara / gameplay / chat debajo del navegador. */
  function buildBackdrop() {
    const stage = document.querySelector(".stage");
    const bd = document.querySelector(".backdrop");
    if (!stage || !bd) return;
    const w = +stage.dataset.w, h = +stage.dataset.h;
    const holes = [...document.querySelectorAll(".hole")].map((el) => {
      let x = 0, y = 0, e = el;
      while (e && e !== stage) { x += e.offsetLeft; y += e.offsetTop; e = e.offsetParent; }
      const rr = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0;
      return `<rect x="${x}" y="${y}" width="${el.offsetWidth}" height="${el.offsetHeight}" rx="${rr}" fill="#000"/>`;
    });
    bd.innerHTML =
      `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><defs><mask id="holes">` +
      `<rect width="${w}" height="${h}" fill="#fff"/>${holes.join("")}</mask>` +
      `<pattern id="dots" width="10" height="10" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.1" fill="#fff" fill-opacity=".045"/></pattern>` +
      `<radialGradient id="vig" cx="50%" cy="45%" r="75%"><stop offset="0" stop-color="#151515"/><stop offset="1" stop-color="#030303"/></radialGradient></defs>` +
      `<g mask="url(#holes)"><rect width="${w}" height="${h}" fill="url(#vig)"/><rect width="${w}" height="${h}" fill="url(#dots)"/></g></svg>`;
  }

  /* ---- Cuenta atrás mm:ss ---- */
  function countdown(el, minutes, doneText = "¡Ya casi!") {
    if (!el) return;
    const m = params.has("countdown") ? +params.get("countdown") : minutes;
    if (!m) { el.hidden = true; return; }
    const end = Date.now() + m * 60000;
    const tick = () => {
      const left = Math.max(0, end - Date.now());
      const s = Math.ceil(left / 1000);
      el.textContent = left > 0 ? `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : doneText;
      if (left > 0) setTimeout(tick, 1000 - (Date.now() % 1000) + 5);
    };
    tick();
  }

  /* ---- Mensajes rotativos con fundido ---- */
  function rotate(el, list, ms = 4000) {
    if (!el || !list || !list.length) return;
    let i = 0;
    el.textContent = list[0];
    if (list.length < 2) return;
    setInterval(() => {
      el.classList.remove("swap-in");
      el.classList.add("swap-out");
      setTimeout(() => {
        i = (i + 1) % list.length;
        el.textContent = list[i];
        el.classList.remove("swap-out");
        void el.offsetWidth;
        el.classList.add("swap-in");
      }, 380);
    }, ms);
  }

  /* ---- Bus de eventos ----
     Fuentes: BroadcastChannel (panel index.html servido por http://localhost),
     WebSocket opcional (?ws=ws://127.0.0.1:8080/ → Streamer.bot u otro),
     teclado (OBS → Interactuar) y llamadas directas a Crisomber.emit(). */
  const handlers = {};
  const on = (type, fn) => ((handlers[type] = handlers[type] || []).push(fn));
  const dispatch = (msg) => (handlers[msg.event] || []).forEach((fn) => fn(msg));
  let channel = null;
  try { channel = new BroadcastChannel("crisomber"); channel.onmessage = (e) => dispatch(e.data); } catch (_) {}
  const emit = (msg) => { dispatch(msg); try { channel && channel.postMessage(msg); } catch (_) {} };

  function connectWS(url) {
    let ws;
    const open = () => {
      ws = new WebSocket(url);
      ws.onmessage = (e) => {
        try {
          const data = JSON.parse(e.data);
          // Acepta {event:"alert", type, name...} o directamente {type, name...}
          const msg = data.event ? data : { event: "alert", ...data };
          dispatch(msg.data && !msg.type ? { event: msg.event, ...msg.data } : msg);
        } catch (_) {}
      };
      ws.onclose = () => setTimeout(open, 3000);
    };
    open();
  }

  function init() {
    if (params.has("preview")) document.documentElement.classList.add("is-preview");
    if (params.has("guides")) document.documentElement.classList.add("show-guides");
    if (params.has("edit")) document.documentElement.classList.add("show-holes");
    bindTexts();
    buildDecor();
    fitStage();
    buildBackdrop();
    addEventListener("resize", fitStage);
    if (params.get("ws")) connectWS(params.get("ws"));
    // Atajos (útiles con OBS → clic derecho en la fuente → Interactuar).
    const keys = { 1: "follow", 2: "sub", 3: "donation", 4: "cheer", 5: "gift" };
    addEventListener("keydown", (e) => {
      if (keys[e.key]) emit({ event: "alert", type: keys[e.key], name: demoName() });
    });
    // Arranque sin parpadeos: se muestra cuando las fuentes e imágenes están listas.
    const ready = () => { document.documentElement.classList.add("is-ready"); readyResolve(); };
    Promise.all([
      document.fonts ? document.fonts.ready : 0,
      ...[...document.images].map((i) => (i.complete ? 0 : new Promise((r) => (i.onload = i.onerror = r)))),
    ]).then(() => requestAnimationFrame(ready));
    setTimeout(ready, 2500);
  }

  let readyResolve;
  const readyP = new Promise((r) => (readyResolve = r));

  let demoIdx = 0;
  const demoName = () => { const n = CFG.alerts.demoNames; return n[demoIdx++ % n.length]; };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  window.Crisomber = { CFG, ROOT, params, get, fmt, rng, on, emit, countdown, rotate, demoName, wait, fitStage, buildBackdrop, ready: readyP };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
