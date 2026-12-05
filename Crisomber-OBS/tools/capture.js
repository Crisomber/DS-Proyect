#!/usr/bin/env node
/*
  Prueba todas las escenas en su resolución real con Chromium (el mismo motor
  que OBS Browser Source), guarda capturas en previews/ e informa de errores.

    node tools/capture.js            # todas
    node tools/capture.js brb        # sólo las que contengan "brb"

  Requiere Playwright (npm i -D playwright). Opcional: no hace falta para OBS.
*/
const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "previews");
const filter = process.argv[2] || "";

// [ruta, query, espera ms, nombre de salida, acción opcional]
const SCENES = [
  ["horizontal/gameplay", "?preview=1", 2500, "h-gameplay"],
  ["horizontal/gameplay", "?preview=1", 2500, "h-gameplay-alert", (p) => p.evaluate(() => Crisomber.emit({ event: "alert", type: "follow", name: "PixelNova" })), 1500],
  ["horizontal/starting-soon", "", 3500, "h-starting-soon"],
  ["horizontal/just-chatting", "?preview=1", 3000, "h-just-chatting"],
  ["horizontal/brb", "", 3500, "h-brb"],
  ["horizontal/ending", "", 3500, "h-ending"],
  ["horizontal/pause", "", 3500, "h-pause"],
  ["horizontal/no-signal", "", 3500, "h-no-signal"],
  ["horizontal/alerts", "?preview=1", 500, "h-alerts", (p) => p.evaluate(() => Crisomber.emit({ event: "alert", type: "donation", name: "LunaGG", amount: "5,00 €" })), 1500],
  ["vertical/gameplay", "?preview=1", 3000, "v-gameplay"],
  ["vertical/gameplay", "?preview=1", 2500, "v-gameplay-alert", (p) => p.evaluate(() => Crisomber.emit({ event: "alert", type: "sub", name: "Kaito_92" })), 2600],
  ["vertical/gameplay", "?preview=1&guides=1", 3000, "v-gameplay-guides"],
  ["vertical/starting-soon", "", 3500, "v-starting-soon"],
  ["vertical/just-chatting", "?preview=1", 3000, "v-just-chatting"],
  ["vertical/brb", "", 3500, "v-brb"],
  ["vertical/ending", "", 3500, "v-ending"],
  ["vertical/pause", "", 3500, "v-pause"],
  ["vertical/no-signal", "", 3500, "v-no-signal"],
  ["vertical/alerts", "?preview=1", 500, "v-alerts", (p) => p.evaluate(() => Crisomber.emit({ event: "alert", type: "donation", name: "ZeroBit", amount: "10 €", message: "¡Vamos Crisomber!" })), 2600],
];

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  let problems = 0;
  for (const [rel, q, waitMs, name, action, afterMs] of SCENES) {
    if (filter && !name.includes(filter)) continue;
    const v = rel.startsWith("vertical");
    const page = await browser.newPage({ viewport: v ? { width: 1080, height: 1920 } : { width: 1920, height: 1080 } });
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("requestfailed", (r) => errors.push("404 " + r.url()));
    await page.goto("file://" + path.join(ROOT, rel, "index.html") + q);
    await page.waitForTimeout(waitMs);
    if (action) { await action(page); await page.waitForTimeout(afterMs || 1000); }
    await page.screenshot({ path: path.join(OUT, name + ".png"), omitBackground: !q.includes("preview") && rel.includes("gameplay") });
    console.log((errors.length ? "✗ " : "✓ ") + name + (errors.length ? "\n   " + errors.join("\n   ") : ""));
    problems += errors.length;
    await page.close();
  }
  await browser.close();
  process.exit(problems ? 1 : 0);
})();
