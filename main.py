#!/usr/bin/env python3
"""Cutest Cat Picture Showdown entry.

Paints one 1024x1024 picture of an orange tabby kitten, as endearing as
a hand-drawn program can make it, and writes it to entry.png in the
output directory the grader provides (MAKEFUN_OUTPUT_DIR, /output).

The picture is drawn from scratch with only the Python standard library:
a small span-based rasterizer (ellipses, convex polygons, bead curves)
paints the scene into an RGB canvas, and a tiny PNG encoder writes it
out. There is no randomness, no clock, no network and no third-party
library, so two runs produce byte-identical files.

Scene, back to front: a warm peach gradient sky with a soft golden
glow, two little paws peeking in at the bottom edge, a big round-headed
orange kitten filling most of the frame (pointy ears with pink inners,
forehead and cheek stripes, huge amber eyes with big highlights, a pink
nose, a smiling mouth with a tiny tongue out, blush cheeks, whiskers),
a coral yarn ball with a loose thread at the lower right, and three
small floating hearts.
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024

# Palette: warm, soft, high-key, so the cat reads instantly at a glance.
SKY_TOP = (255, 233, 214)
SKY_BOTTOM = (255, 212, 190)
GLOW = (255, 216, 145)
FUR = (246, 168, 92)
FUR_DARK = (224, 123, 57)
CREAM = (255, 227, 194)
INNER_EAR = (255, 171, 181)
EYE_WHITE = (255, 255, 255)
IRIS = (201, 123, 45)
PUPIL = (43, 26, 18)
NOSE = (242, 125, 141)
TONGUE = (245, 140, 155)
BLUSH = (244, 130, 140)
WHISKER = (96, 58, 42)
MOUTH = (120, 70, 50)
YARN = (232, 90, 110)
YARN_DARK = (198, 60, 85)
HEART = (244, 130, 150)
SHADOW = (214, 130, 80)


class Canvas:
    """An RGB canvas with span fills and edge anti-aliasing."""

    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.px = bytearray(width * height * 3)

    def _blend_pixel(self, base, r, g, b, alpha):
        inv = 255 - alpha
        self.px[base] = (r * alpha + self.px[base] * inv) // 255
        self.px[base + 1] = (g * alpha + self.px[base + 1] * inv) // 255
        self.px[base + 2] = (b * alpha + self.px[base + 2] * inv) // 255

    def span(self, y, fx0, fx1, rgb, alpha=255):
        """Fill the horizontal span [fx0, fx1) on row y, with coverage AA."""
        if y < 0 or y >= self.h or alpha <= 0 or fx1 <= fx0:
            return
        x0 = max(fx0, 0.0)
        x1 = min(fx1, float(self.w))
        if x1 <= x0:
            return
        r, g, b = rgb
        first = int(math.floor(x0))
        last = int(math.ceil(x1)) - 1
        base0 = y * self.w * 3
        if alpha >= 255:
            solid = bytes((r, g, b))
            if first == last:
                cov = x1 - x0
                if cov >= 0.999:
                    o = base0 + first * 3
                    self.px[o:o + 3] = solid
                else:
                    self._blend_pixel(base0 + first * 3, r, g, b,
                                      int(255 * cov))
                return
            # Left edge pixel, partial coverage.
            cov = min(x1, first + 1.0) - x0
            if cov >= 0.999:
                o = base0 + first * 3
                self.px[o:o + 3] = solid
            elif cov > 0.001:
                self._blend_pixel(base0 + first * 3, r, g, b,
                                  int(255 * cov))
            # Right edge pixel, partial coverage.
            cov = x1 - last
            if cov >= 0.999:
                o = base0 + last * 3
                self.px[o:o + 3] = solid
            elif cov > 0.001:
                self._blend_pixel(base0 + last * 3, r, g, b,
                                  int(255 * cov))
            # Solid interior, one fast slice fill.
            lo = first + 1
            hi = last
            if hi > lo:
                o = base0 + lo * 3
                self.px[o:o + (hi - lo) * 3] = solid * (hi - lo)
            return
        for x in range(first, last + 1):
            cov = min(x1, x + 1.0) - max(x0, float(x))
            if cov <= 0.001:
                continue
            self._blend_pixel(base0 + x * 3, r, g, b,
                              int(alpha * cov))

    def ellipse(self, cx, cy, rx, ry, rgb, alpha=255):
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / ry
            if dy <= -1.0 or dy >= 1.0:
                continue
            hw = rx * math.sqrt(1.0 - dy * dy)
            self.span(y, cx - hw, cx + hw, rgb, alpha)

    def circle(self, cx, cy, r, rgb, alpha=255):
        self.ellipse(cx, cy, r, r, rgb, alpha)

    def poly(self, pts, rgb, alpha=255):
        """Fill a convex polygon (triangle or quad) row by row."""
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1v = pts[i]
                x2, y2v = pts[(i + 1) % n]
                if (y1v <= yc < y2v) or (y2v <= yc < y1v):
                    t = (yc - y1v) / (y2v - y1v)
                    xs.append(x1 + t * (x2 - x1))
            if len(xs) >= 2:
                self.span(y, min(xs), max(xs), rgb, alpha)

    def beads(self, points, radius, rgb, alpha=255):
        """Draw a smooth thick curve through sampled points."""
        for (x, y) in points:
            self.circle(x, y, radius, rgb, alpha)

    def line(self, x1, y1, x2, y2, radius, rgb, alpha=255):
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / 1.5) + 1)
        pts = [(x1 + (x2 - x1) * i / steps,
                y1 + (y2 - y1) * i / steps) for i in range(steps + 1)]
        self.beads(pts, radius, rgb, alpha)

    def quad_bezier(self, p0, p1, p2, radius, rgb, alpha=255):
        steps = 48
        pts = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            pts.append((x, y))
        self.beads(pts, radius, rgb, alpha)

    def arc(self, cx, cy, r, a0, a1, radius, rgb, alpha=255):
        steps = max(8, int(abs(a1 - a0) * r / 1.5) + 1)
        pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / steps),
                cy + r * math.sin(a0 + (a1 - a0) * i / steps))
               for i in range(steps + 1)]
        self.beads(pts, radius, rgb, alpha)

    def heart(self, cx, cy, s, rgb, alpha=255):
        self.circle(cx - s * 0.36, cy - s * 0.18, s * 0.36, rgb, alpha)
        self.circle(cx + s * 0.36, cy - s * 0.18, s * 0.36, rgb, alpha)
        self.poly([(cx - s * 0.68, cy + s * 0.05),
                   (cx + s * 0.68, cy + s * 0.05),
                   (cx, cy + s * 0.85)], rgb, alpha)


def paint():
    img = Canvas(W, H)
    # Sky: vertical gradient, one fast span per row.
    for y in range(H):
        t = y / (H - 1)
        r = int(SKY_TOP[0] + (SKY_BOTTOM[0] - SKY_TOP[0]) * t)
        g = int(SKY_TOP[1] + (SKY_BOTTOM[1] - SKY_TOP[1]) * t)
        b = int(SKY_TOP[2] + (SKY_BOTTOM[2] - SKY_TOP[2]) * t)
        img.span(y, 0.0, float(W), (r, g, b))
    # Soft golden glow behind the cat, and faint bokeh dots.
    img.ellipse(512, 520, 440, 410, GLOW, 64)
    img.ellipse(512, 500, 340, 320, (255, 226, 160), 56)
    for (x, y, r) in [(140, 180, 14), (880, 150, 11), (920, 620, 16),
                      (110, 700, 12), (700, 130, 9), (330, 120, 8)]:
        img.circle(x, y, r, (255, 255, 255), 70)
    # Ground shadow, then the two paws peeking in at the bottom edge.
    img.ellipse(512, 918, 330, 52, SHADOW, 55)
    for cx in (375, 649):
        img.ellipse(cx, 992, 100, 76, CREAM)
        for dx in (-34, 0, 34):
            img.line(cx + dx, 968, cx + dx, 996, 3, FUR_DARK, 150)
    # Ears, outer then pink inner, with a rounded tip each.
    img.poly([(255, 350), (295, 135), (455, 290)], FUR)
    img.poly([(769, 350), (729, 135), (569, 290)], FUR)
    img.circle(295, 135, 14, FUR)
    img.circle(729, 135, 14, FUR)
    img.poly([(292, 320), (312, 190), (415, 275)], INNER_EAR)
    img.poly([(732, 320), (712, 190), (609, 275)], INNER_EAR)
    # Head and cream muzzle.
    img.ellipse(512, 560, 320, 295, FUR)
    img.ellipse(512, 688, 185, 118, CREAM)
    # Forehead stripes and cheek stripes.
    img.poly([(498, 305), (526, 305), (520, 395), (504, 395)], FUR_DARK)
    img.poly([(440, 310), (466, 318), (446, 398), (420, 388)], FUR_DARK)
    img.poly([(584, 310), (558, 318), (578, 398), (604, 388)], FUR_DARK)
    img.poly([(225, 500), (275, 512), (268, 536), (220, 524)], FUR_DARK)
    img.poly([(228, 560), (276, 572), (268, 594), (222, 582)], FUR_DARK)
    img.poly([(799, 500), (749, 512), (756, 536), (804, 524)], FUR_DARK)
    img.poly([(796, 560), (748, 572), (756, 594), (802, 582)], FUR_DARK)
    # Blush cheeks, under the eyes so the eyes stay crisp.
    img.ellipse(318, 652, 56, 32, BLUSH, 95)
    img.ellipse(706, 652, 56, 32, BLUSH, 95)
    # Huge amber eyes: white, iris, tall pupil, two highlights each.
    for cx in (395, 629):
        img.ellipse(cx, 520, 82, 88, EYE_WHITE)
        img.circle(cx, 522, 54, IRIS)
        img.circle(cx, 522, 54, (150, 88, 28), 60)
        img.ellipse(cx, 524, 24, 40, PUPIL)
        img.circle(cx - 20, 496, 19, EYE_WHITE)
        img.circle(cx + 18, 544, 8, EYE_WHITE)
    # Pink nose with a shine dot, smiling mouth, tiny tongue out.
    img.poly([(482, 632), (542, 632), (512, 668)], NOSE)
    img.circle(482, 632, 9, NOSE)
    img.circle(542, 632, 9, NOSE)
    img.circle(512, 668, 9, NOSE)
    img.circle(500, 640, 7, (255, 255, 255), 200)
    img.ellipse(512, 712, 26, 20, TONGUE)
    img.quad_bezier((512, 668), (490, 700), (468, 700), 3, MOUTH)
    img.quad_bezier((512, 668), (534, 700), (556, 700), 3, MOUTH)
    # Whiskers, three fanning out on each cheek.
    for (x1, y1, x2, y2) in [(332, 628, 168, 588), (330, 648, 162, 646),
                             (334, 668, 176, 700)]:
        img.line(x1, y1, x2, y2, 2.5, WHISKER, 175)
    for (x1, y1, x2, y2) in [(692, 628, 856, 588), (694, 648, 862, 646),
                             (690, 668, 848, 700)]:
        img.line(x1, y1, x2, y2, 2.5, WHISKER, 175)
    # Coral yarn ball with wound stripes, a loose thread, a shine dot.
    img.circle(835, 865, 80, YARN)
    img.arc(835, 865, 62, 0.3, 2.4, 5, YARN_DARK)
    img.arc(835, 865, 40, 2.6, 5.2, 5, YARN_DARK)
    img.arc(835, 865, 76, 3.6, 5.6, 4, YARN_DARK, 200)
    img.circle(808, 838, 17, (255, 255, 255), 120)
    img.quad_bezier((772, 912), (720, 950), (664, 946), 4, YARN_DARK)
    # Three small floating hearts for freshness.
    img.heart(178, 218, 34, HEART, 235)
    img.heart(858, 236, 28, HEART, 235)
    img.heart(912, 470, 22, HEART, 210)
    return img


def _chunk(kind, data):
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def write_png(path, img):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += img.px[y * stride:(y + 1) * stride]
    blob = b"\x89PNG\r\n\x1a\n"
    blob += _chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    blob += _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    blob += _chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(blob)


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    img = paint()
    path = os.path.join(outdir, "entry.png")
    write_png(path, img)
    size = os.path.getsize(path)
    print("wrote %s: %dx%d, %d bytes" % (path, W, H, size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
