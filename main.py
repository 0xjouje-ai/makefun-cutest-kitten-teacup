#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — make.fun entry.

Produces ONE AI-generated-style picture of a kitten: a tiny ginger kitten
curled in a pastel teacup, gazing up at a butterfly. The image is drawn
procedurally, deterministically, from code alone — no network, no external
files, no assets. Pure Python standard library (zlib PNG encoder included).

Writes /output/entry.png (1024x1024, under the 1 MiB gate).
"""

import math
import os
import random
import struct
import zlib

W = 1024
H = 1024
OUT = os.environ.get("OUT", "/output/entry.png")


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w=W, h=H):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)  # RGB

    def _idx(self, x, y):
        return (y * self.w + x) * 3

    def blend_px(self, x, y, r, g, b, a):
        """Blend an RGBA colour over pixel (x, y). a in 0..1."""
        if a <= 0.0:
            return
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = self._idx(x, y)
        px = self.px
        if a >= 1.0:
            px[i] = r
            px[i + 1] = g
            px[i + 2] = b
            return
        ia = 1.0 - a
        px[i] = int(px[i] * ia + r * a + 0.5)
        px[i + 1] = int(px[i + 1] * ia + g * a + 0.5)
        px[i + 2] = int(px[i + 2] * ia + b * a + 0.5)

    def set_px(self, x, y, r, g, b):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = self._idx(x, y)
            self.px[i] = r
            self.px[i + 1] = g
            self.px[i + 2] = b

    def fill_span(self, y, x0, x1, r, g, b, a=1.0):
        """Fill a horizontal span [x0, x1] (floats) on row y with edge AA."""
        if y < 0 or y >= self.h or a <= 0.0:
            return
        lo = int(math.floor(x0))
        hi = int(math.ceil(x1)) - 1
        if hi < 0 or lo >= self.w:
            return
        lo = max(lo, 0)
        hi = min(hi, self.w - 1)
        # edge coverage from fractional span ends
        cov_l = 1.0 - (x0 - math.floor(x0)) if lo == int(math.floor(x0)) else 1.0
        cov_r = (x1 - math.floor(x1)) if hi == int(math.ceil(x1)) - 1 else 1.0
        if a >= 1.0 and cov_l >= 1.0 and cov_r >= 1.0 and lo == hi:
            self.set_px(lo, y, r, g, b)
            return
        for x in range(lo, hi + 1):
            cov = 1.0
            if x == int(math.floor(x0)):
                cov = min(cov, cov_l)
            if x == int(math.ceil(x1)) - 1:
                cov = min(cov, cov_r)
            self.blend_px(x, y, r, g, b, a * cov)

    def fill_ellipse(self, cx, cy, rx, ry, color, a=1.0):
        """Filled ellipse with anti-aliased edges (scanline)."""
        r, g, b = color
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - dy * dy)
            self.fill_span(y, cx - dx, cx + dx, r, g, b, a)

    def fill_circle(self, cx, cy, rad, color, a=1.0):
        self.fill_ellipse(cx, cy, rad, rad, color, a)

    def radial_disc(self, cx, cy, rad, color, a=1.0, power=1.6):
        """Soft disc: alpha falls off radially (for blush, bokeh, shadows)."""
        r, g, b = color
        x0 = max(0, int(cx - rad))
        x1 = min(self.w - 1, int(cx + rad) + 1)
        y0 = max(0, int(cy - rad))
        y1 = min(self.h - 1, int(cy + rad) + 1)
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / rad
            for x in range(x0, x1 + 1):
                dx = (x + 0.5 - cx) / rad
                d2 = dx * dx + dy * dy
                if d2 >= 1.0:
                    continue
                fall = (1.0 - d2) ** power
                self.blend_px(x, y, r, g, b, a * fall)

    def fill_poly(self, pts, color, a=1.0):
        """Filled polygon (list of (x, y)) with edge AA on span ends."""
        r, g, b = color
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self.fill_span(y, xs[k], xs[k + 1], r, g, b, a)

    def thick_line(self, x0, y0, x1, y1, width, color, a=1.0):
        """A line drawn as a rounded thick segment (polygon + end caps)."""
        dx = x1 - x0
        dy = y1 - y0
        L = math.hypot(dx, dy)
        if L < 1e-6:
            self.fill_circle(x0, y0, width / 2.0, color, a)
            return
        nx = -dy / L * width / 2.0
        ny = dx / L * width / 2.0
        self.fill_poly(
            [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
             (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)],
            color, a)
        self.fill_circle(x0, y0, width / 2.0, color, a)
        self.fill_circle(x1, y1, width / 2.0, color, a)

    def bezier(self, pts, steps=48):
        """Sample a cubic bezier (4 points) into a polyline."""
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
        out = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            x = (mt ** 3 * x0 + 3 * mt * mt * t * x1
                 + 3 * mt * t * t * x2 + t ** 3 * x3)
            y = (mt ** 3 * y0 + 3 * mt * mt * t * y1
                 + 3 * mt * t * t * y2 + t ** 3 * y3)
            out.append((x, y))
        return out

    def curve_line(self, pts, width, color, a=1.0, steps=48):
        """Thick line following a cubic bezier."""
        poly = self.bezier(pts, steps)
        for i in range(len(poly) - 1):
            self.thick_line(poly[i][0], poly[i][1],
                            poly[i + 1][0], poly[i + 1][1],
                            width, color, a)

    def vgrad(self, y_top, y_bot, c_top, c_bot):
        """Vertical gradient over the whole canvas between two rows."""
        for y in range(self.h):
            t = (y - y_top) / max(1.0, (y_bot - y_top))
            t = max(0.0, min(1.0, t))
            r = int(c_top[0] + (c_bot[0] - c_top[0]) * t + 0.5)
            g = int(c_top[1] + (c_bot[1] - c_top[1]) * t + 0.5)
            b = int(c_top[2] + (c_bot[2] - c_top[2]) * t + 0.5)
            base = y * self.w * 3
            row = bytes((r, g, b)) * self.w
            self.px[base:base + self.w * 3] = row


# ---------------------------------------------------------------- PNG output
def _png_chunk(ctype, data):
    chunk = ctype + data
    return struct.pack(">I", len(data)) + chunk + struct.pack(
        ">I", zlib.crc32(chunk) & 0xFFFFFFFF)


def _filter_row(kind, row, prev):
    """Apply a PNG row filter. kind: 0 None, 1 Sub, 2 Up."""
    n = len(row)
    out = bytearray(n)
    if kind == 0:
        out[:] = row
    elif kind == 1:
        for i in range(n):
            left = row[i - 3] if i >= 3 else 0
            out[i] = (row[i] - left) & 0xFF
    else:  # Up
        for i in range(n):
            up = prev[i] if prev else 0
            out[i] = (row[i] - up) & 0xFF
    return bytes(out)


def _filter_score(frow):
    """Heuristic: sum of absolute values of signed filtered bytes."""
    s = 0
    for v in frow:
        s += v if v < 128 else 256 - v
    return s


def write_png(canvas, path):
    w, h = canvas.w, canvas.h
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    prev = None
    stride = w * 3
    for y in range(h):
        row = bytes(canvas.px[y * stride:(y + 1) * stride])
        best = None
        best_score = None
        for kind in (0, 1, 2):
            f = _filter_row(kind, row, prev)
            sc = _filter_score(f)
            if best_score is None or sc < best_score:
                best_score = sc
                best = bytes([kind]) + f
        raw += best
        prev = row
    data = (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _png_chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


# ---------------------------------------------------------------- palette
CREAM = (255, 244, 230)
PEACH_TOP = (255, 233, 214)
PEACH_MID = (255, 214, 186)
WOOD_TOP = (226, 178, 128)
WOOD_BOT = (198, 138, 82)
GINGER = (242, 166, 90)
GINGER_DARK = (224, 138, 58)
GINGER_LIGHT = (250, 196, 130)
CREAM_FUR = (255, 236, 205)
PINK_EAR = (244, 164, 170)
PINK_NOSE = (232, 122, 138)
SAGE = (168, 195, 160)
SAGE_DARK = (138, 168, 132)
SAUCER = (255, 246, 232)
AMBER_RIM = (138, 90, 30)
AMBER_MID = (232, 163, 61)
AMBER_LT = (246, 196, 83)
BUTTERFLY_A = (196, 164, 232)
BUTTERFLY_B = (244, 170, 205)


# ---------------------------------------------------------------- scene
def draw_background(cv, rng):
    # warm cream -> peach gradient, then a wooden table at the bottom
    cv.vgrad(0, H, PEACH_TOP, PEACH_MID)
    # table surface (soft top edge)
    for y in range(760, H):
        t = (y - 760) / (H - 760)
        r = int(WOOD_TOP[0] + (WOOD_BOT[0] - WOOD_TOP[0]) * t)
        g = int(WOOD_TOP[1] + (WOOD_BOT[1] - WOOD_TOP[1]) * t)
        b = int(WOOD_TOP[2] + (WOOD_BOT[2] - WOOD_TOP[2]) * t)
        base = y * cv.w * 3
        cv.px[base:base + cv.w * 3] = bytes((r, g, b)) * cv.w
    # soft horizon shadow where wall meets table
    for y in range(748, 800):
        a = 0.10 * (1.0 - (y - 748) / 52.0)
        base = y * cv.w * 3
        for x in range(cv.w):
            i = base + x * 3
            cv.px[i] = int(cv.px[i] * (1 - a))
            cv.px[i + 1] = int(cv.px[i + 1] * (1 - a))
            cv.px[i + 2] = int(cv.px[i + 2] * (1 - a))
    # soft bokeh dots, upper half
    bokeh = [
        (150, 150, 70, (255, 240, 200), 0.20),
        (880, 120, 55, (255, 220, 210), 0.18),
        (700, 210, 38, (255, 245, 220), 0.22),
        (240, 330, 46, (255, 230, 200), 0.16),
        (930, 330, 80, (255, 235, 205), 0.14),
        (90, 480, 40, (255, 240, 215), 0.18),
        (620, 90, 30, (255, 225, 205), 0.20),
        (420, 170, 26, (255, 250, 230), 0.20),
        (820, 470, 34, (255, 228, 200), 0.15),
        (330, 60, 22, (255, 245, 225), 0.22),
    ]
    for (x, y, rad, col, a) in bokeh:
        cv.radial_disc(x, y, rad, col, a, power=1.2)


def draw_shadow_under_cup(cv):
    cv.radial_disc(512, 862, 330, (120, 70, 30), 0.20, power=1.4)
    cv.radial_disc(512, 858, 250, (120, 70, 30), 0.16, power=1.4)


def draw_saucer(cv):
    # saucer: wide flat ellipse with a rim ring
    cv.fill_ellipse(512, 838, 305, 62, (214, 178, 140), 0.9)
    cv.fill_ellipse(512, 830, 305, 62, SAUCER, 1.0)
    cv.fill_ellipse(512, 828, 262, 48, (238, 214, 186), 1.0)
    cv.fill_ellipse(512, 826, 250, 44, SAUCER, 1.0)


def draw_cup_back(cv):
    # cup body: tapered sides, rounded bottom, sage green
    body = [(330, 600), (694, 600), (668, 800), (640, 838),
            (384, 838), (356, 800)]
    cv.fill_poly(body, SAGE, 1.0)
    # gentle vertical shading: darker left edge, lighter centre-right
    cv.fill_poly([(330, 600), (392, 600), (392, 838), (384, 838),
                  (356, 800)], (150, 178, 144), 0.55)
    cv.fill_poly([(560, 600), (640, 600), (668, 800), (640, 838),
                  (600, 838), (600, 600)], (186, 208, 176), 0.5)
    # rim band (cream) and dark interior behind the kitten
    cv.fill_ellipse(512, 602, 184, 34, CREAM, 1.0)
    cv.fill_ellipse(512, 602, 168, 26, (122, 82, 44), 1.0)


def draw_cup_front(cv):
    # front wall of the cup: top edge is the front arc of the rim ellipse,
    # drawn OVER the kitten's lower body so the kitten sits inside the cup
    top = []
    for i in range(33):
        th = math.pi * i / 32.0
        top.append((512 + 184 * math.cos(th), 602 + 34 * math.sin(th)))
    wall = top + [(668, 800), (640, 838), (384, 838), (356, 800)]
    cv.fill_poly(wall, SAGE, 1.0)
    cv.fill_poly([(330, 606), (392, 612), (392, 838), (384, 838),
                  (356, 800)], (150, 178, 144), 0.5)
    cv.fill_poly([(560, 612), (640, 606), (668, 800), (640, 838),
                  (600, 838), (600, 612)], (186, 208, 176), 0.45)
    # handle on the right: thick arc
    cv.curve_line([(688, 640), (758, 640), (762, 720), (692, 730)],
                  26, SAGE_DARK, 1.0)
    cv.curve_line([(688, 640), (758, 640), (762, 720), (692, 730)],
                  14, SAGE, 1.0)
    # small pink heart on the cup front
    heart(cv, 512, 742, 26, (244, 150, 165), 0.95)
    # cup foot
    cv.fill_ellipse(512, 840, 118, 16, SAGE_DARK, 1.0)


def heart(cv, cx, cy, s, color, a=1.0):
    """A small heart centred at (cx, cy), size s (half-width)."""
    # two lobes + bottom point, drawn as circles + triangle
    cv.fill_circle(cx - s * 0.45, cy - s * 0.25, s * 0.52, color, a)
    cv.fill_circle(cx + s * 0.45, cy - s * 0.25, s * 0.52, color, a)
    cv.fill_poly([(cx - s * 0.95, cy - s * 0.05),
                  (cx + s * 0.95, cy - s * 0.05),
                  (cx, cy + s * 0.95)], color, a)


def draw_ear(cv, cx, cy, mirror):
    """One pointed ear, slightly tilted. mirror=+1 right ear, -1 left."""
    tip_x = cx + mirror * 58
    tip_y = cy - 118
    base_l = (cx - 78, cy + 30)
    base_r = (cx + 78, cy + 30)
    outer = [(tip_x, tip_y), base_r, base_l] if mirror > 0 else \
            [(tip_x, tip_y), base_l, base_r]
    cv.fill_poly(outer, GINGER, 1.0)
    # inner ear, pink, inset toward the tip
    in_tip = (tip_x - mirror * 12, tip_y + 34)
    in_l = (cx - 42, cy + 22)
    in_r = (cx + 42, cy + 22)
    inner = [in_tip, in_r, in_l] if mirror > 0 else [in_tip, in_l, in_r]
    cv.fill_poly(inner, PINK_EAR, 1.0)


def draw_eye(cv, cx, cy, gaze_dx=6, gaze_dy=-8):
    """One big amber eye with catchlights, gazing slightly up-right."""
    # white of the eye
    cv.fill_ellipse(cx, cy, 54, 60, (255, 255, 255), 1.0)
    # iris: dark rim, amber middle, light centre (layered discs)
    ix, iy = cx + gaze_dx, cy + gaze_dy
    cv.fill_ellipse(ix, iy, 43, 47, AMBER_RIM, 1.0)
    cv.fill_ellipse(ix, iy, 38, 42, AMBER_MID, 1.0)
    cv.fill_ellipse(ix, iy - 4, 28, 30, AMBER_LT, 1.0)
    cv.fill_ellipse(ix, iy - 8, 16, 17, (250, 214, 120), 1.0)
    # vertical slit pupil
    cv.fill_ellipse(ix, iy, 15, 34, (20, 12, 8), 1.0)
    # catchlights
    cv.fill_circle(ix - 16, iy - 20, 11, (255, 255, 255), 0.95)
    cv.fill_circle(ix + 14, iy + 16, 5, (255, 255, 255), 0.85)
    # upper lash line
    cv.curve_line([(cx - 52, cy - 34), (cx - 20, cy - 56),
                   (cx + 22, cy - 56), (cx + 52, cy - 32)],
                  6, GINGER_DARK, 0.9)


def draw_kitten(cv, rng):
    hx, hy = 512, 478  # head centre
    # --- ears (behind head)
    draw_ear(cv, 388, 386, -1)
    draw_ear(cv, 636, 386, +1)
    # --- head: big round ginger shape
    cv.fill_ellipse(hx, hy, 196, 178, GINGER, 1.0)
    # cheek fluff: little tufts along the lower head edge
    for (tx, ty, s, ang) in [
            (330, 566, 26, -0.5), (356, 606, 24, -0.3),
            (694, 566, 26, 0.5), (668, 606, 24, 0.3),
            (322, 506, 22, -0.7), (702, 506, 22, 0.7)]:
        dx = math.cos(ang) * s
        dy = math.sin(ang) * s
        cv.fill_poly([(tx - s * 0.7, ty), (tx + dx, ty + dy - s * 0.4),
                      (tx + s * 0.7, ty)], GINGER, 1.0)
    # --- cream muzzle + chest patch
    cv.fill_ellipse(hx, 562, 118, 74, CREAM_FUR, 1.0)
    cv.fill_ellipse(hx, 606, 92, 52, CREAM_FUR, 1.0)
    # --- forehead tabby stripes
    for (sx, sy, ex, ey) in [
            (470, 322, 462, 364), (512, 314, 512, 358),
            (554, 322, 562, 364)]:
        cv.thick_line(sx, sy, ex, ey, 13, GINGER_DARK, 0.55)
    # --- blush
    cv.radial_disc(366, 532, 44, (244, 150, 150), 0.38, power=1.5)
    cv.radial_disc(658, 532, 44, (244, 150, 150), 0.38, power=1.5)
    # --- eyes
    draw_eye(cv, 428, 464)
    draw_eye(cv, 596, 464)
    # --- nose: tiny rounded pink triangle
    cv.fill_poly([(496, 542), (528, 542), (512, 562)], PINK_NOSE, 1.0)
    cv.fill_ellipse(512, 546, 17, 9, PINK_NOSE, 1.0)
    # --- mouth: little omega curve + tiny tongue
    cv.curve_line([(512, 562), (500, 578), (488, 578), (482, 566)],
                  5, (146, 84, 60), 0.9)
    cv.curve_line([(512, 562), (524, 578), (536, 578), (542, 566)],
                  5, (146, 84, 60), 0.9)
    cv.fill_ellipse(512, 588, 13, 12, (240, 130, 140), 1.0)
    # --- whiskers: three per side, thin white curves (kept above the paws)
    for (y0, bend, length) in [(522, -14, 100), (540, 0, 108), (556, 14, 100)]:
        cv.curve_line([(398, y0), (360, y0 + bend), (330, y0 + bend * 2),
                       (398 - length, y0 + bend * 2 + 4)],
                      3, (255, 255, 255), 0.75)
        cv.curve_line([(626, y0), (664, y0 + bend), (694, y0 + bend * 2),
                       (626 + length, y0 + bend * 2 + 4)],
                      3, (255, 255, 255), 0.75)
    # --- fur texture: short strokes just inside the head rim and cheeks
    for _ in range(120):
        ang = rng.uniform(0, 2 * math.pi)
        rr = rng.uniform(0.90, 0.99)
        px = hx + math.cos(ang) * 196 * rr
        py = hy + math.sin(ang) * 178 * rr
        ln = rng.uniform(6, 12)
        a2 = ang + rng.uniform(-0.5, 0.5)
        col = GINGER_LIGHT if rng.random() < 0.5 else GINGER_DARK
        cv.thick_line(px, py, px + math.cos(a2) * ln,
                      py + math.sin(a2) * ln, 2.5, col, 0.22)
    # a few strokes on the forehead between the stripes
    for _ in range(30):
        px = hx + rng.uniform(-90, 90)
        py = hy - rng.uniform(110, 150)
        cv.thick_line(px, py, px + rng.uniform(-6, 6), py + 10,
                      2.5, GINGER_DARK, 0.22)


def draw_paws(cv):
    # front paws draped over the cup rim (drawn after the front wall)
    for (px, py, mirror) in [(398, 602, -1), (626, 602, 1)]:
        cv.fill_ellipse(px, py, 52, 34, CREAM_FUR, 1.0)
        cv.fill_ellipse(px, py - 6, 46, 26, (255, 246, 224), 1.0)
        # toe lines
        for k in (-1, 0, 1):
            cv.thick_line(px + k * 18, py + 8, px + k * 18, py + 26,
                          3, (214, 178, 150), 0.7)


def draw_butterfly(cv):
    bx, by = 770, 296
    # wings: upper pair lavender, lower pair pink, with darker rims
    cv.fill_ellipse(bx - 34, by - 26, 34, 26, BUTTERFLY_A, 1.0)
    cv.fill_ellipse(bx + 34, by - 26, 34, 26, BUTTERFLY_A, 1.0)
    cv.fill_ellipse(bx - 26, by + 18, 24, 18, BUTTERFLY_B, 1.0)
    cv.fill_ellipse(bx + 26, by + 18, 24, 18, BUTTERFLY_B, 1.0)
    # wing spots
    cv.fill_circle(bx - 34, by - 26, 10, (255, 255, 255), 0.75)
    cv.fill_circle(bx + 34, by - 26, 10, (255, 255, 255), 0.75)
    cv.fill_circle(bx - 26, by + 18, 6, (255, 255, 255), 0.7)
    cv.fill_circle(bx + 26, by + 18, 6, (255, 255, 255), 0.7)
    # body + antennae
    cv.fill_ellipse(bx, by, 7, 22, (90, 70, 110), 1.0)
    cv.curve_line([(bx - 3, by - 20), (bx - 14, by - 34),
                   (bx - 20, by - 40), (bx - 24, by - 46)],
                  3, (90, 70, 110), 1.0)
    cv.curve_line([(bx + 3, by - 20), (bx + 14, by - 34),
                   (bx + 20, by - 40), (bx + 24, by - 46)],
                  3, (90, 70, 110), 1.0)
    # tiny hearts floating near the butterfly
    heart(cv, 872, 220, 13, (244, 170, 185), 0.9)
    heart(cv, 668, 208, 10, (244, 170, 185), 0.8)


def vignette(cv):
    cx, cy = W / 2, H / 2
    maxd = math.hypot(cx, cy)
    for y in range(H):
        for x in range(W):
            d = math.hypot(x - cx, y - cy) / maxd
            if d > 0.72:
                a = (d - 0.72) / 0.28 * 0.10
                i = (y * W + x) * 3
                cv.px[i] = int(cv.px[i] * (1 - a))
                cv.px[i + 1] = int(cv.px[i + 1] * (1 - a))
                cv.px[i + 2] = int(cv.px[i + 2] * (1 - a))


def main():
    rng = random.Random(7)  # fixed seed: byte-identical output every run
    cv = Canvas()
    draw_background(cv, rng)
    draw_shadow_under_cup(cv)
    draw_saucer(cv)
    draw_cup_back(cv)
    draw_kitten(cv, rng)
    draw_cup_front(cv)
    draw_paws(cv)
    draw_butterfly(cv)
    vignette(cv)
    size = write_png(cv, OUT)
    print(f"wrote {OUT} ({size} bytes, {W}x{H})")
    assert size <= 1_048_576, "output exceeds the 1 MiB gate"


if __name__ == "__main__":
    main()
