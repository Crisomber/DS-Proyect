#!/usr/bin/env node
/*
  Renderiza la transición HTML a vídeo WebM (VP9) con canal alfa para el
  "Stinger" de OBS. Requiere Playwright y ffmpeg.

    node tools/render-stinger.js

  Fotograma a fotograma (60 fps) controlando el tiempo de las animaciones,
  así el resultado es exacto aunque el equipo vaya lento.
*/
const path = require("path");
const fs = require("fs");
const os = require("os");
const { execFileSync } = require("child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const FPS = 60, DURATION = 1600;

(async () => {
  const browser = await chromium.launch();
  for (const [w, h, q] of [[1920, 1080, ""], [1080, 1920, "?v=1"]]) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "stinger-"));
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    await page.goto("file://" + path.join(ROOT, "transitions/stinger/index.html") + q);
    await page.waitForFunction(() => document.documentElement.classList.contains("is-ready"));
    await page.waitForTimeout(300);
    const frames = Math.round((DURATION / 1000) * FPS);
    for (let f = 0; f <= frames; f++) {
      const t = (f / FPS) * 1000;
      await page.evaluate((t) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = t; }), t);
      await page.screenshot({ path: path.join(dir, `f${String(f).padStart(4, "0")}.png`), omitBackground: true });
    }
    await page.close();
    const out = path.join(ROOT, "transitions", `crisomber-stinger-${w}x${h}.webm`);
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "f%04d.png"),
      "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-row-mt", "1", "-auto-alt-ref", "0", out]);
    fs.rmSync(dir, { recursive: true, force: true });
    console.log("✓", path.relative(ROOT, out), (fs.statSync(out).size / 1024).toFixed(0) + " KB");
  }
  await browser.close();
})();
