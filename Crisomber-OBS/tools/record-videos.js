#!/usr/bin/env node
/*
  Graba en MP4 todas las escenas animadas, las alertas y los gestos del
  personaje (videos/). Requiere Playwright y ffmpeg.

    node tools/record-videos.js            # todos
    node tools/record-videos.js v-         # sólo los que contengan "v-"

  Para que el vídeo salga fluido aunque el equipo vaya justo, la página se
  ralentiza (×5): animaciones CSS/Web Animations y temporizadores JS a la vez,
  así todo sigue sincronizado. Luego se reconstruye a 30 fps en tiempo real.
*/
const path = require("path");
const fs = require("fs");
const os = require("os");
const { execFileSync } = require("child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "videos");
const FPS = 30;
const RATE = 0.2; // velocidad de la página durante la grabación
const filter = process.argv[2] || "";

const alert = (t, type, name, extra = {}) =>
  `setTimeout(() => Crisomber.emit(${JSON.stringify({ event: "alert", type, name, ...extra })}), ${t});`;

// nombre, ruta, query, duración (s), script tras cargar
const CLIPS = [
  ["h-starting-soon", "horizontal/starting-soon", "", 11],
  ["h-gameplay", "horizontal/gameplay", "?preview=1", 15, alert(2000, "follow", "PixelNova") + alert(2100, "donation", "LunaGG", { amount: "5,00 €" })],
  ["h-just-chatting", "horizontal/just-chatting", "?preview=1", 9],
  ["h-brb", "horizontal/brb", "", 8],
  ["h-ending", "horizontal/ending", "", 9],
  ["h-pause", "horizontal/pause", "", 8],
  ["h-no-signal", "horizontal/no-signal", "", 9],
  ["h-alerts", "horizontal/alerts", "?preview=1", 14, alert(800, "sub", "Kaito_92") + alert(900, "cheer", "Monoxide", { amount: "500" })],
  ["v-starting-soon", "vertical/starting-soon", "", 11],
  ["v-gameplay", "vertical/gameplay", "?preview=1", 18, alert(2200, "follow", "PixelNova") + alert(2300, "donation", "LunaGG", { amount: "5,00 €", message: "¡Vamos Crisomber!" })],
  ["v-just-chatting", "vertical/just-chatting", "?preview=1", 9],
  ["v-brb", "vertical/brb", "", 8],
  ["v-ending", "vertical/ending", "", 9],
  ["v-pause", "vertical/pause", "", 8],
  ["v-no-signal", "vertical/no-signal", "", 9],
  ["v-alerts", "vertical/alerts", "?preview=1", 10, alert(800, "gift", "ZeroBit")],
  ["personaje-animaciones", "animations", "?once=1", 0], // dura hasta terminar la demo
];

// Ralentiza temporizadores y relojes de la página en la misma proporción.
function slowTime(R) {
  const st = window.setTimeout.bind(window), si = window.setInterval.bind(window);
  const pn = performance.now.bind(performance), dn = Date.now;
  const p0 = pn(), d0 = dn();
  performance.now = () => p0 + (pn() - p0) * R;
  Date.now = () => d0 + (dn() - d0) * R;
  window.setTimeout = (f, ms = 0, ...a) => st(f, ms / R, ...a);
  window.setInterval = (f, ms = 0, ...a) => si(f, ms / R, ...a);
}

async function record(browser, [name, rel, q, seconds, script]) {
  const v = rel.startsWith("vertical");
  const size = v ? { width: 1080, height: 1920 } : { width: 1920, height: 1080 };
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rec-"));
  const page = await browser.newPage({ viewport: size });
  await page.addInitScript(slowTime, RATE);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Animation.enable");
  await cdp.send("Animation.setPlaybackRate", { playbackRate: RATE });

  const frames = []; // [segundos reales, archivo]
  cdp.on("Page.screencastFrame", ({ data, metadata, sessionId }) => {
    const file = path.join(dir, `raw${frames.length}.jpg`);
    fs.writeFileSync(file, Buffer.from(data, "base64"));
    frames.push([Date.now() / 1000, file]);
    cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 92, maxWidth: size.width, maxHeight: size.height, everyNthFrame: 1 });

  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("file://" + path.join(ROOT, rel, "index.html") + q);
  await page.waitForFunction(() => document.documentElement.classList.contains("is-ready"), null, { polling: 20 });
  const t0 = Date.now() / 1000;
  if (script) await page.evaluate(script);
  if (seconds) await page.waitForTimeout((seconds / RATE) * 1000);
  else {
    await page.waitForFunction(() => window.showcaseDone, null, { timeout: 400000, polling: 100 });
    seconds = (Date.now() / 1000 - t0) * RATE + 0.3;
    await page.waitForTimeout((0.3 / RATE) * 1000);
  }
  await cdp.send("Page.stopScreencast");
  await page.close();

  // Reconstruir a FPS constantes en tiempo "virtual".
  const seq = path.join(dir, "seq");
  fs.mkdirSync(seq);
  const n = Math.round(seconds * FPS);
  let k = 0, used = new Set();
  for (let i = 0; i < n; i++) {
    const T = i / FPS;
    while (k + 1 < frames.length && (frames[k + 1][0] - t0) * RATE <= T) k++;
    fs.symlinkSync(frames[k][1], path.join(seq, String(i).padStart(5, "0") + ".jpg"));
    used.add(k);
  }
  const out = path.join(OUT, name + ".mp4");
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(seq, "%05d.jpg"),
    "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]);
  fs.rmSync(dir, { recursive: true, force: true });
  const fpsEff = (used.size / seconds).toFixed(0);
  console.log(`${errors.length ? "✗" : "✓"} ${name}.mp4  ${seconds.toFixed(1)} s  ${(fs.statSync(out).size / 1048576).toFixed(1)} MB  (~${fpsEff} fotogramas distintos/s)` +
    (errors.length ? "\n   " + errors.join("\n   ") : ""));
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const clip of CLIPS) if (!filter || clip[0].includes(filter)) await record(browser, clip);
  await browser.close();
})();
