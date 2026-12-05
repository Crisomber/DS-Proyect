#!/usr/bin/env python3
"""
Genera los recursos individuales del personaje Crisomber a partir de la lámina
de referencia (assets/reference/lamina-referencia.png).

  python3 tools/build_assets.py

Para cada pose:
  1. Recorta la pose de la lámina.
  2. Escala x3 (LANCZOS) y aplica un enfoque suave.
  3. Borra los adornos "pintados" (estrellas, rayas, iconos, textos) para que
     esos elementos los anime el HTML/CSS por separado.
  4. Oscurece el fondo pixelado para que quede negro limpio.
  5. Aplica una máscara alfa con borde suave (PNG con transparencia real).
  6. Si la pose tiene ojos abiertos, genera además el fotograma de parpadeo
     (<pose>-blink.png) cerrando los ojos con la misma línea del dibujo.

Cuando tengas las ilustraciones originales en alta resolución, sustituye los
PNG de assets/character/ conservando los nombres: el resto del sistema no
necesita cambios. Solo depende de Pillow.
"""
import math
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "reference" / "lamina-referencia.png"
OUT = ROOT / "assets" / "character"
SCALE = 3

# Caja de recorte en la lámina original (x0, y0, x1, y1), zonas a borrar
# (en coordenadas del recorte ya escalado x3), forma de la máscara y caja donde
# buscar los ojos para el parpadeo.
POSES = {
    "neutral": {
        "box": (40, 240, 262, 456),
        "erase": [
            [(490, 0), (666, 0), (666, 230), (520, 230), (500, 140)],
            (515, 250, 610, 370),
            (0, 380, 75, 480),
            (560, 440, 666, 648),
            (540, 600, 666, 648),
            (30, 15, 85, 70),
            (440, 10, 500, 65),
            (628, 0, 666, 648),
            (0, 240, 60, 310),
            (0, 480, 110, 580),
            [(470, 648), (540, 572), (566, 572), (566, 648)],
            [(455, 648), (520, 578), (536, 590), (480, 648)],
            (478, 92, 522, 142),
        ],
        "eyes": (230, 280, 480, 420),
    },
    "wave": {
        "box": (520, 225, 742, 456),
        "erase": [
            (0, 0, 46, 693),
            [(530, 0), (666, 0), (666, 160), (540, 125)],
            (555, 135, 666, 215),
            (555, 490, 666, 600),
            (610, 200, 666, 480),
        ],
    },
    "sleep": {
        "box": (30, 580, 262, 757),
        "erase": [
            (475, 10, 696, 215),
            (250, 0, 345, 32),
            [(540, 215), (696, 215), (696, 531), (640, 531), (640, 440), (590, 300)],
            (640, 360, 696, 410),
            (0, 440, 45, 531),
            (528, 262, 622, 328),
            [(526, 318), (622, 318), (622, 400), (586, 400)],
            (430, 25, 480, 70),
        ],
    },
    "surprised": {
        "box": (30, 850, 245, 995),
        "erase": [
            (120, 0, 420, 40),
            (440, 15, 645, 180),
            (0, 85, 70, 160),
            [(440, 435), (645, 250), (645, 435)],
            (0, 300, 95, 435),
            (560, 190, 645, 260),
        ],
    },
    "think": {
        "box": (532, 580, 742, 757),
        "erase": [
            (495, 30, 600, 180),
            (505, 105, 630, 345),
            [(0, 415), (105, 415), (130, 531), (0, 531)],
            (520, 410, 630, 531),
            (560, 0, 630, 110),
        ],
    },
    "thumbs": {
        "box": (286, 580, 510, 757),
        "erase": [
            (545, 80, 620, 150),
            [(560, 185), (672, 160), (672, 360), (612, 368), (565, 330)],
            (612, 362, 672, 425),
            (585, 240, 672, 366),
            (540, 240, 600, 390),
            (35, 430, 110, 510),
            (606, 420, 672, 531),
        ],
        "eyes": (280, 220, 500, 360),
    },
    "peek": {
        "box": (279, 332, 410, 452),
        "erase": [
            (0, 0, 16, 360),
            (300, 175, 396, 255),
            (330, 0, 396, 60),
            (382, 0, 396, 360),
        ],
        "eyes": (120, 190, 300, 290),
        "mask": "peek",
    },
}


def lum(px):
    r, g, b = px[:3]
    return (r * 299 + g * 587 + b * 114) // 1000


def erase(img, shapes):
    d = ImageDraw.Draw(img)
    for s in shapes:
        if isinstance(s, tuple):
            d.rectangle(s, fill=(0, 0, 0))
        else:
            d.polygon(s, fill=(0, 0, 0))


def crush_background(img, cut=42):
    """Lleva a negro los grises muy oscuros del fondo pixelado."""
    lut = [0 if v < cut else int((v - cut) * 255 / (255 - cut)) for v in range(256)]
    return img.point(lut * 3)


def soft_mask(size, kind):
    w, h = size
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    if kind == "peek":
        # Asoma por un borde inferior: sólido abajo, se desvanece arriba y a los lados.
        d.rounded_rectangle((int(w * .04), int(h * .02), int(w * .96), h + 60), radius=int(w * .3), fill=255)
        blur = w * .035
    else:
        # Busto: sólido en la base, se desvanece arriba y en los laterales.
        d.ellipse((int(w * .02), int(h * .02), int(w * .98), int(h * 1.55)), fill=255)
        d.rectangle((int(w * .08), int(h * .6), int(w * .92), h), fill=255)
        blur = w * .04
    return m.filter(ImageFilter.GaussianBlur(blur))


def components(img, box, thresh=70):
    """Busca manchas oscuras (ojos) dentro de una caja. Devuelve bboxes por tamaño."""
    x0, y0, x1, y1 = box
    px = img.load()
    seen = set()
    blobs = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if (x, y) in seen or lum(px[x, y]) >= thresh:
                continue
            q = deque([(x, y)])
            seen.add((x, y))
            pts = []
            while q:
                cx, cy = q.popleft()
                pts.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if x0 <= nx < x1 and y0 <= ny < y1 and (nx, ny) not in seen and lum(px[nx, ny]) < thresh:
                        seen.add((nx, ny))
                        q.append((nx, ny))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            bw, bh = max(xs) - min(xs), max(ys) - min(ys)
            touches = min(xs) == x0 or max(xs) == x1 - 1 or min(ys) == y0 or max(ys) == y1 - 1
            if not touches and bh > bw * 1.05 and len(pts) > 200:
                blobs.append((len(pts), (min(xs), min(ys), max(xs), max(ys))))
    blobs.sort(reverse=True)
    return [b for _, b in blobs[:2]]


def make_blink(img, box):
    eyes = components(img, box)
    if len(eyes) != 2:
        raise SystemExit(f"No encontré 2 ojos en {box}: {eyes}")
    out = img.copy()
    px = img.load()
    for (x0, y0, x1, y1) in eyes:
        w, h = x1 - x0, y1 - y0
        # Color de piel: media de un anillo claro alrededor del ojo.
        ring = []
        for k in range(48):
            a = k / 48 * 2 * math.pi
            sx = int((x0 + x1) / 2 + math.cos(a) * (w / 2 + 14))
            sy = int((y0 + y1) / 2 + math.sin(a) * (h / 2 + 14))
            if 0 <= sx < img.width and 0 <= sy < img.height and lum(px[sx, sy]) > 170:
                ring.append(px[sx, sy])
        ring.sort(key=lum)
        ring = ring[len(ring) // 4:] or [(240, 240, 240)]
        skin = tuple(sum(c[i] for c in ring) // len(ring) for i in range(3))
        # Parche de piel con borde difuminado para que no se note el corte.
        pad = 9
        patch = Image.new("RGB", img.size, skin)
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).ellipse((x0 - pad, y0 - pad, x1 + pad, y1 + pad), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(4))
        out.paste(patch, (0, 0), m)
        d = ImageDraw.Draw(out)
        t = max(5, int(w * .16))
        cy = y0 + h * .62
        # Ojo cerrado: arco suave hacia abajo (como en la pose "dormido").
        d.arc((x0 - 2, cy - w * .45, x1 + 2, cy + w * .35), start=15, end=165, fill=(12, 12, 12), width=t)
    return out, eyes


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sheet = Image.open(SRC).convert("RGB")
    report = []
    for name, cfg in POSES.items():
        c = sheet.crop(cfg["box"])
        c = c.resize((c.width * SCALE, c.height * SCALE), Image.LANCZOS)
        c = c.filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=2))
        erase(c, cfg["erase"] + [(0, c.height - 6, c.width, c.height)])
        c = crush_background(c)
        mask = soft_mask(c.size, cfg.get("mask", "bust"))
        frames = {name: c}
        if "eyes" in cfg:
            blink, eyes = make_blink(c, cfg["eyes"])
            frames[f"{name}-blink"] = blink
            report.append(f"{name}: ojos {eyes}")
        for fname, im in frames.items():
            rgba = im.convert("RGBA")
            rgba.putalpha(mask)
            rgba.save(OUT / f"{fname}.png", optimize=True)
        report.append(f"{name}: {c.size[0]}x{c.size[1]}")
    print("\n".join(report))


if __name__ == "__main__":
    main()
