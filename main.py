#!/usr/bin/env python3
"""Aurorafall: a cliff city where every waterfall pours upward.

Pure standard library. Renders a 1024x1024 painterly scene with a small
software rasterizer (soft shapes, gradients, glow) and writes a PNG to
/output/entry.png (falling back to ./entry.png when /output is absent).
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
buf = bytearray(W * H * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def blend(x, y, color, alpha):
    if 0 <= x < W and 0 <= y < H and alpha > 0:
        i = (y * W + x) * 3
        a = alpha if alpha < 1 else 1
        buf[i] = clamp(buf[i] * (1 - a) + color[0] * a)
        buf[i + 1] = clamp(buf[i + 1] * (1 - a) + color[1] * a)
        buf[i + 2] = clamp(buf[i + 2] * (1 - a) + color[2] * a)


def lerp(c1, c2, t):
    return tuple(c1[i] + (c2[i] - c1[i]) * t for i in range(3))


def sky():
    stops = [(0.0, (38, 48, 96)), (0.32, (96, 110, 168)), (0.55, (214, 150, 150)),
             (0.72, (248, 190, 130)), (0.88, (252, 222, 170)), (1.0, (240, 205, 165))]
    for y in range(H):
        t = y / H
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                col = lerp(c0, c1, (t - t0) / (t1 - t0))
                break
        # warm glow around the low sun behind the cliff (right of centre)
        for x in range(W):
            dx = (x - 700) / 620.0
            dy = (y - 640) / 520.0
            g = max(0.0, 1.0 - (dx * dx + dy * dy)) ** 2
            i = (y * W + x) * 3
            buf[i] = clamp(col[0] + 60 * g)
            buf[i + 1] = clamp(col[1] + 38 * g)
            buf[i + 2] = clamp(col[2] + 8 * g)


def soft_ellipse(cx, cy, rx, ry, color, alpha, power=1.6):
    x0, x1 = int(cx - rx), int(cx + rx)
    y0, y1 = int(cy - ry), int(cy + ry)
    for y in range(max(0, y0), min(H, y1)):
        for x in range(max(0, x0), min(W, x1)):
            d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
            if d < 1:
                blend(x, y, color, alpha * (1 - d) ** power)


def poly(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
        nodes = []
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        for a, b in zip(nodes[::2], nodes[1::2]):
            for x in range(max(0, int(a)), min(W, int(b))):
                blend(x, y, color, alpha)


def rect(x0, y0, x1, y1, color, alpha=1.0):
    for y in range(max(0, int(y0)), min(H, int(y1))):
        for x in range(max(0, int(x0)), min(W, int(x1))):
            blend(x, y, color, alpha)


def line(x1, y1, x2, y2, color, alpha, width=1.5):
    steps = int(max(abs(x2 - x1), abs(y2 - y1)) * 2) + 1
    r = width / 2
    for s in range(steps + 1):
        t = s / steps
        cx, cy = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        soft_ellipse(cx, cy, r + 1, r + 1, color, alpha, power=0.8)


def stars_and_aurora(rng):
    for _ in range(260):
        x, y = rng.uniform(0, W), rng.uniform(0, 430)
        a = rng.uniform(0.25, 0.9) * (1 - y / 480)
        soft_ellipse(x, y, rng.uniform(0.8, 2.0), rng.uniform(0.8, 2.0),
                     (255, 246, 225), a, power=1.0)
    # aurora ribbons sweeping the upper sky
    for band, (col, amp, base, ph) in enumerate([
            ((110, 235, 190), 46, 120, 0.0), ((140, 200, 255), 60, 175, 1.7),
            ((190, 150, 255), 38, 82, 3.4)]):
        for x in range(0, W, 3):
            cy = base + amp * math.sin(x / 210.0 + ph) + 26 * math.sin(x / 83.0 + ph * 2)
            thick = 34 + 20 * math.sin(x / 150.0 + ph)
            soft_ellipse(x, cy, 26, thick, col, 0.055, power=1.8)


def distant_peaks(rng):
    for layer, (base, col, alpha) in enumerate([
            (760, (88, 96, 140), 0.55), (830, (66, 76, 118), 0.75)]):
        pts = [(0, H)]
        x = 0
        while x < W:
            pts.append((x, base - rng.uniform(30, 190) - layer * -20))
            x += rng.uniform(70, 150)
        pts += [(W, base - 60), (W, H)]
        poly(pts, col, alpha)


def cloud_sea(rng):
    for _ in range(90):
        cx, cy = rng.uniform(-80, W + 80), rng.uniform(800, 1030)
        rx, ry = rng.uniform(90, 260), rng.uniform(16, 42)
        shade = rng.uniform(0, 1)
        col = lerp((196, 178, 196), (255, 232, 205), shade)
        soft_ellipse(cx, cy, rx, ry, col, rng.uniform(0.10, 0.30), power=1.7)


def waterfall(x_base, y_base, height, width, rng, strength=1.0):
    """A ribbon of water rising from (x_base, y_base) into the sky."""
    lean = rng.uniform(-46, 46)
    for s in range(160):
        t = s / 159
        cy = y_base - height * t
        cx = x_base + lean * t * t + 9 * math.sin(t * 7 + x_base)
        wdt = width * (1 - 0.55 * t) + 2
        # golden core, cool rim, dissolving into mist at the top
        a = strength * (0.5 if t < 0.75 else 0.5 * (1 - (t - 0.75) / 0.25))
        soft_ellipse(cx, cy, wdt * 2.1, 15, (150, 205, 235), a * 0.35, power=1.6)
        soft_ellipse(cx, cy, wdt, 13, (255, 214, 150), a, power=1.3)
        soft_ellipse(cx, cy, wdt * 0.42, 11, (255, 246, 220), a * 0.9, power=1.2)
    for _ in range(int(90 * strength)):
        t = rng.random() ** 0.6
        cx = x_base + lean * t * t + rng.gauss(0, width * (1 + t * 2.4))
        cy = y_base - height * t + rng.gauss(0, 16)
        soft_ellipse(cx, cy, rng.uniform(1, 3.4), rng.uniform(1, 3.4),
                     (255, 240, 205), rng.uniform(0.3, 0.95) * strength, power=1.0)


def cliff_city(rng):
    # the great cliff: a diagonal mass from lower-left to upper-right
    cliff = [(120, 1024), (210, 700), (330, 470), (470, 330), (620, 300),
             (760, 380), (830, 560), (880, 1024)]
    poly(cliff, (146, 118, 96))
    # sunlit face vs violet shadow face
    poly([(470, 330), (620, 300), (760, 380), (830, 560), (880, 1024),
          (640, 1024), (560, 620)], (196, 152, 104))
    poly([(120, 1024), (210, 700), (330, 470), (470, 330), (560, 620),
          (640, 1024)], (104, 92, 104))
    # rock strata
    for i in range(26):
        y = 350 + i * 27 + rng.uniform(-6, 6)
        x0 = 470 - (y - 330) * 0.55 if y < 700 else 265 - (y - 700) * 0.28
        x1 = 760 + (y - 380) * 0.39 if y < 560 else 830 + (y - 560) * 0.11
        line(x0, y, x1, y + rng.uniform(-14, 14),
             (90, 74, 78) if i % 2 else (222, 178, 128), 0.16, width=5)

    terraces = []
    for row in range(9):
        y = 372 + row * 66
        x_start = 300 + row * 34
        x_end = 800 - row * 6
        terraces.append((x_start, x_end, y))
        # terrace ledge with a gilded rim
        rect(x_start - 8, y, x_end + 8, y + 13, (88, 72, 76))
        rect(x_start - 8, y, x_end + 8, y + 4, (255, 206, 140))
        # houses along the ledge
        x = x_start
        while x < x_end - 30:
            wdt = rng.uniform(30, 58)
            hgt = rng.uniform(26, 52)
            wall = lerp((238, 220, 192), (206, 178, 150), rng.random())
            if rng.random() < 0.4:
                wall = lerp(wall, (150, 130, 140), 0.45)  # in shadow
            rect(x, y - hgt, x + wdt, y, wall)
            rect(x, y - hgt, x + 5, y, lerp(wall, (255, 224, 170), 0.6))
            if rng.random() < 0.45:  # verdigris dome
                soft_ellipse(x + wdt / 2, y - hgt, wdt * 0.46, wdt * 0.36,
                             (84, 160, 148), 0.98, power=0.35)
                line(x + wdt / 2, y - hgt - wdt * 0.42, x + wdt / 2,
                     y - hgt - wdt * 0.42 - 12, (60, 110, 104), 0.9, 2)
            else:  # tiled roof
                poly([(x - 4, y - hgt), (x + wdt / 2, y - hgt - 16),
                      (x + wdt + 4, y - hgt)], (150, 84, 70))
            # lit windows
            for _ in range(rng.randint(1, 4)):
                wx = rng.uniform(x + 5, x + wdt - 8)
                wy = rng.uniform(y - hgt + 7, y - 10)
                soft_ellipse(wx, wy, 4.5, 5.5, (255, 196, 110), 0.85, power=0.7)
                rect(wx - 1.6, wy - 2.4, wx + 1.6, wy + 2.4, (255, 226, 160))
            # hanging garden spilling over the ledge
            if rng.random() < 0.7:
                gx = rng.uniform(x, x + wdt)
                for _ in range(14):
                    soft_ellipse(gx + rng.gauss(0, 9), y + rng.uniform(2, 30),
                                 rng.uniform(4, 10), rng.uniform(5, 13),
                                 lerp((70, 130, 86), (140, 180, 110), rng.random()),
                                 0.5, power=1.2)
            x += wdt + rng.uniform(7, 22)
    return terraces


def birds(rng):
    for _ in range(26):
        cx = rng.uniform(120, 920)
        cy = rng.uniform(150, 560) - abs(cx - 560) * 0.12
        s = rng.uniform(5, 13)
        col = (52, 52, 78)
        a = rng.uniform(0.55, 0.95)
        for t in range(21):
            u = t / 20
            # two arcs meeting at the body: a gull silhouette
            for side in (-1, 1):
                px = cx + side * u * s
                py = cy - math.sin(u * math.pi) * s * 0.42 + u * s * 0.18
                soft_ellipse(px, py, 2.2, 1.6, col, a, power=0.8)


def foreground_balcony(rng):
    # dark stone balcony, lower-left, two tiny watchers
    poly([(0, 1024), (0, 900), (150, 872), (300, 896), (330, 1024)],
         (44, 42, 62))
    rect(0, 894, 318, 906, (70, 64, 84))
    rect(0, 894, 318, 898, (255, 205, 145), 0.55)
    for x in range(18, 310, 26):  # balusters
        rect(x, 906, x + 7, 952, (36, 34, 54))
    rect(0, 950, 318, 962, (40, 38, 58))
    for cx, hgt in [(196, 58), (238, 50)]:
        soft_ellipse(cx, 894 - hgt, 8, 9, (30, 28, 46), 1.0, power=0.6)
        poly([(cx - 11, 894), (cx - 6, 894 - hgt + 8), (cx + 6, 894 - hgt + 8),
              (cx + 12, 894)], (30, 28, 46))
        line(cx - 8, 894 - hgt + 6, cx - 9, 894, (255, 205, 145), 0.5, 1.6)
    # a lantern between them
    soft_ellipse(217, 862, 26, 26, (255, 190, 110), 0.35, power=1.8)
    rect(212, 852, 222, 868, (255, 220, 160))


def mist(rng):
    for _ in range(46):
        cx, cy = rng.uniform(0, W), rng.uniform(430, 900)
        soft_ellipse(cx, cy, rng.uniform(120, 320), rng.uniform(14, 40),
                     (255, 236, 214), rng.uniform(0.05, 0.16), power=1.9)


def vignette():
    for y in range(H):
        for x in range(W):
            dx, dy = (x - 512) / 760.0, (y - 512) / 760.0
            d = dx * dx + dy * dy
            if d > 0.55:
                f = 1 - 0.34 * min(1.0, (d - 0.55) / 0.8)
                i = (y * W + x) * 3
                buf[i] = clamp(buf[i] * f)
                buf[i + 1] = clamp(buf[i + 1] * f)
                buf[i + 2] = clamp(buf[i + 2] * f)


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rng = random.Random(20261219)
    sky()
    stars_and_aurora(rng)
    # the moon, high left
    soft_ellipse(178, 148, 64, 64, (255, 244, 214), 0.30, power=1.9)
    soft_ellipse(178, 148, 34, 34, (252, 240, 212), 0.95, power=0.35)
    soft_ellipse(196, 138, 30, 30, (86, 102, 162), 0.55, power=0.5)
    distant_peaks(rng)
    terraces = cliff_city(rng)
    # rising waterfalls from terrace lips; the great central one first
    waterfall(560, 700, 560, 17, rng, strength=1.0)
    for (x0, x1, y) in terraces[::2]:
        waterfall(rng.uniform(x0 + 30, x1 - 30), y + 6,
                  rng.uniform(240, 430), rng.uniform(5, 9), rng, strength=0.8)
    waterfall(330, 880, 420, 8, rng, strength=0.75)
    waterfall(800, 860, 380, 7, rng, strength=0.7)
    birds(rng)
    mist(rng)
    cloud_sea(rng)
    foreground_balcony(rng)
    vignette()
    out = "/output/entry.png" if os.path.isdir("/output") else "entry.png"
    size = write_png(out)
    print(f"wrote {out} ({size} bytes)")


if __name__ == "__main__":
    main()
