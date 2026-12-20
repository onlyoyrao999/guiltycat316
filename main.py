#!/usr/bin/env python3
"""Caught Red-Handed: The Guilty Cat.

A tiny hand-rolled rasteriser (stdlib only) that paints one 1024x1024
cartoon: an orange tabby sitting bolt upright beside a mug it has just
knocked over, eyes sliding sideways, one paw raised in protest.
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024

# ---------------------------------------------------------------- palette
INK = (58, 32, 22)          # warm near-black for outlines
WALL_TOP = (255, 233, 196)
WALL_BOT = (248, 196, 138)
TILE = (238, 183, 126)
TABLE_TOP = (166, 104, 60)
TABLE_BOT = (122, 70, 38)
TABLE_LINE = (96, 54, 28)
WINDOW = (186, 226, 232)
WINDOW_FRAME = (255, 250, 238)
FUR = (244, 141, 42)
FUR_DARK = (205, 102, 24)
FUR_LIGHT = (255, 176, 84)
CREAM = (255, 240, 214)
PINK = (244, 130, 145)
PINK_DARK = (214, 92, 112)
EYE_WHITE = (255, 253, 246)
PUPIL = (38, 24, 18)
COFFEE = (92, 48, 24)
COFFEE_DARK = (64, 32, 16)
COFFEE_LIGHT = (150, 92, 48)
MUG = (196, 44, 52)
MUG_DARK = (150, 28, 38)
MUG_STRIPE = (255, 226, 170)
SILVER = (205, 212, 218)
SILVER_DARK = (140, 150, 158)
STEAM = (255, 248, 232)
SWEAT = (110, 196, 232)
SHADOW = (146, 86, 46)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(color) * n

    def blend_span(self, y, x0, x1, color, alpha):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        inv = 1.0 - alpha
        for x in range(x0, x1 + 1):
            i = (y * self.w + x) * 3
            self.px[i] = int(self.px[i] * inv + color[0] * alpha)
            self.px[i + 1] = int(self.px[i + 1] * inv + color[1] * alpha)
            self.px[i + 2] = int(self.px[i + 2] * inv + color[2] * alpha)

    def dot(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(color)

    # -- shapes --------------------------------------------------------
    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0), int(y1) + 1):
            self.span(y, x0, x1, color)

    def vgradient(self, y0, y1, top, bottom):
        for y in range(y0, y1 + 1):
            t = (y - y0) / max(1, y1 - y0)
            self.span(y, 0, self.w - 1, lerp(top, bottom, t))

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            if alpha >= 1.0:
                self.span(y, cx - dx, cx + dx, color)
            else:
                self.blend_span(y, cx - dx, cx + dx, color, alpha)

    def ellipse_outlined(self, cx, cy, rx, ry, fill, outline=INK, ow=7):
        self.ellipse(cx, cy, rx, ry, outline)
        self.ellipse(cx, cy, rx - ow, ry - ow, fill)

    def ellipse_rot(self, cx, cy, rx, ry, angle_deg, color):
        a = math.radians(angle_deg)
        ca, sa = math.cos(a), math.sin(a)
        reach = int(math.hypot(rx, ry)) + 2
        for y in range(int(cy - reach), int(cy + reach) + 1):
            run_start = None
            for x in range(int(cx - reach), int(cx + reach) + 1):
                dx, dy = x - cx, y - cy
                u = dx * ca + dy * sa
                v = -dx * sa + dy * ca
                inside = (u / rx) ** 2 + (v / ry) ** 2 <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self.span(y, run_start, x - 1, color)
                    run_start = None
            if run_start is not None:
                self.span(y, run_start, cx + reach, color)

    def rrect(self, x0, y0, x1, y1, r, color):
        for y in range(int(y0), int(y1) + 1):
            if y < y0 + r:
                dy = (y0 + r) - y
                inset = r - math.sqrt(max(0, r * r - dy * dy))
            elif y > y1 - r:
                dy = y - (y1 - r)
                inset = r - math.sqrt(max(0, r * r - dy * dy))
            else:
                inset = 0
            self.span(y, x0 + inset, x1 - inset, color)

    def rrect_outlined(self, x0, y0, x1, y1, r, fill, outline=INK, ow=7):
        self.rrect(x0, y0, x1, y1, r, outline)
        self.rrect(x0 + ow, y0 + ow, x1 - ow, y1 - ow, max(2, r - ow), fill)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, nodes[i], nodes[i + 1], color)

    def line(self, x1, y1, x2, y2, width, color, clip=None):
        """Thick round-capped segment. clip=(cx,cy,rx,ry) keeps it inside
        that ellipse (used for fur stripes)."""
        r = width / 2.0
        minx, maxx = int(min(x1, x2) - r - 1), int(max(x1, x2) + r + 1)
        miny, maxy = int(min(y1, y2) - r - 1), int(max(y1, y2) + r + 1)
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for y in range(miny, maxy + 1):
            run_start = None
            for x in range(minx, maxx + 1):
                t = ((x - x1) * dx + (y - y1) * dy) / length2
                t = max(0.0, min(1.0, t))
                px, py = x1 + t * dx, y1 + t * dy
                inside = (x - px) ** 2 + (y - py) ** 2 <= r * r
                if inside and clip is not None:
                    ccx, ccy, crx, cry = clip
                    inside = ((x - ccx) / crx) ** 2 + ((y - ccy) / cry) ** 2 <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self.span(y, run_start, x - 1, color)
                    run_start = None
            if run_start is not None:
                self.span(y, run_start, maxx, color)

    def polyline(self, pts, width, color, clip=None):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color, clip=clip)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color):
        steps = max(8, int(abs(end_deg - start_deg) / 4))
        pts = []
        for i in range(steps + 1):
            a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color)

    def outlined_line(self, x1, y1, x2, y2, width, fill, outline=INK, ow=12):
        self.line(x1, y1, x2, y2, width + ow, outline)
        self.line(x1, y1, x2, y2, width, fill)


# ------------------------------------------------------------------- text
FONT = {
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000"] * 7,
}


def draw_text(cv, text, cx, y, scale, color):
    char_w = 6 * scale
    total = char_w * len(text) - scale
    x = cx - total // 2
    for ch in text:
        glyph = FONT[ch]
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    # solid blocks that touch, so letters read bold, not dotted
                    cv.rect(x + col_i * scale, y + row_i * scale,
                            x + col_i * scale + scale,
                            y + row_i * scale + scale, color)
        x += char_w


# ------------------------------------------------------------------ scene
def paint(cv):
    # ---- kitchen backdrop: warm tiled wall, window, wooden counter
    cv.vgradient(0, 692, WALL_TOP, WALL_BOT)
    for x in range(0, W + 1, 128):
        cv.rect(x - 2, 0, x + 2, 692, TILE)
    for y in (172, 344, 516):
        cv.rect(0, y - 2, W - 1, y + 2, TILE)

    # window, top right
    cv.rrect_outlined(782, 52, 972, 292, 14, WINDOW, WINDOW_FRAME, 12)
    cv.rect(782, 52, 972, 64, INK)
    cv.rect(782, 280, 972, 292, INK)
    cv.rect(782, 52, 794, 292, INK)
    cv.rect(960, 52, 972, 292, INK)
    cv.rect(871, 64, 883, 280, WINDOW_FRAME)
    cv.rect(794, 166, 960, 178, WINDOW_FRAME)
    cv.ellipse(915, 105, 30, 30, (255, 214, 92))          # little sun
    cv.ellipse(838, 128, 42, 18, (240, 250, 250))         # cloud
    cv.ellipse(872, 118, 34, 20, (240, 250, 250))

    # counter top
    cv.vgradient(692, H - 1, TABLE_TOP, TABLE_BOT)
    cv.rect(0, 686, W - 1, 700, TABLE_LINE)
    for i, y in enumerate((770, 856, 942)):
        cv.rect(0, y, W - 1, y + 5, TABLE_LINE)
    for x in (180, 520, 860):
        cv.line(x, 700, x - 70, H - 1, 5, TABLE_LINE)

    # soft shadow under the cat
    cv.ellipse(470, 938, 330, 62, SHADOW, alpha=0.55)

    # ---- tail, curled round the left side onto the counter
    tail_pts = []
    for i in range(25):
        a = math.radians(150 + i * (205 / 24))
        tail_pts.append((470 + 300 * math.cos(a), 760 + 185 * math.sin(a)))
    cv.polyline(tail_pts, 74, INK)
    cv.polyline(tail_pts, 60, FUR)
    for i in (4, 9, 14, 19):                              # tail stripes
        x, y = tail_pts[i]
        cv.line(x - 6, y - 26, x + 10, y + 26, 15, FUR_DARK)
    cv.ellipse(tail_pts[-1][0], tail_pts[-1][1], 34, 34, FUR_LIGHT)

    # ---- body: sitting bolt upright, far too innocent
    cv.ellipse_outlined(470, 655, 262, 300, FUR, ow=8)
    # body stripes, clipped to the body
    for (x1, y1, x2, y2) in [(268, 560, 330, 590), (262, 660, 326, 682),
                              (672, 560, 612, 590), (678, 660, 616, 682)]:
        cv.line(x1, y1, x2, y2, 20, FUR_DARK, clip=(470, 655, 252, 290))
    # cream belly
    cv.ellipse(470, 725, 158, 205, CREAM)
    # coffee splatter on the chest — evidence!
    for (x, y, r) in [(430, 610, 15), (492, 648, 11), (455, 690, 9),
                      (520, 600, 8), (405, 660, 7)]:
        cv.ellipse(x, y, r, int(r * 1.35), COFFEE)
    cv.line(430, 618, 430, 664, 9, COFFEE)                # a drip

    # feet planted on the counter
    for cx in (322, 618):
        cv.ellipse_outlined(cx, 930, 112, 56, FUR, ow=7)
        for dx in (-42, 0, 42):
            cv.line(cx + dx, 896, cx + dx, 926, 7, INK)

    # ---- raised left paw: "wasn't me!"
    cv.outlined_line(310, 640, 215, 505, 92, FUR)
    cv.line(262, 585, 300, 560, 16, FUR_DARK)
    cv.ellipse_outlined(198, 452, 78, 94, FUR, ow=8)
    for dx in (-38, -13, 13, 38):                         # toe beans, inside the paw
        cv.ellipse(198 + dx, 408, 12, 16, PINK)
    cv.ellipse(198, 474, 34, 30, PINK)                    # main pad
    cv.ellipse(198, 472, 34, 30, PINK_DARK, alpha=0.25)

    # ---- right arm reaching down toward the spill
    cv.outlined_line(625, 650, 642, 818, 92, FUR)
    cv.line(618, 720, 664, 704, 16, FUR_DARK)

    # ---- ears, flattened sideways in guilt
    for pts, inner in [
        ([(318, 218), (112, 312), (292, 378)], [(292, 258), (176, 312), (282, 344)]),
        ([(622, 218), (828, 312), (648, 378)], [(648, 258), (764, 312), (658, 344)]),
    ]:
        cv.polygon(pts, INK)
        cx = sum(p[0] for p in pts) / 3
        cy = sum(p[1] for p in pts) / 3
        shrunk = [(cx + (x - cx) * 0.93, cy + (y - cy) * 0.93) for x, y in pts]
        cv.polygon(shrunk, FUR)
        cv.polygon(inner, PINK)

    # ---- head
    cv.ellipse_outlined(470, 348, 228, 208, FUR, ow=8)
    # forehead stripes
    for (x1, y1, x2, y2) in [(400, 168, 408, 226), (470, 158, 470, 222),
                              (540, 168, 532, 226)]:
        cv.line(x1, y1, x2, y2, 19, FUR_DARK, clip=(470, 348, 218, 198))
    # cheek stripes
    for (x1, y1, x2, y2) in [(262, 400, 322, 414), (268, 452, 326, 456),
                              (678, 400, 618, 414), (672, 452, 614, 456)]:
        cv.line(x1, y1, x2, y2, 15, FUR_DARK, clip=(470, 348, 218, 198))

    # cream muzzle
    cv.ellipse(470, 462, 138, 88, CREAM)

    # huge guilty eyes, pupils slid hard away from the mug (to the left)
    for cx in (382, 558):
        cv.ellipse_outlined(cx, 352, 70, 84, EYE_WHITE, ow=7)
    for cx in (382, 558):
        px, py = cx - 34, 330
        cv.ellipse(px, py, 27, 34, PUPIL)
        cv.ellipse(px - 8, py - 12, 9, 11, (255, 255, 255))
        cv.ellipse(px + 10, py + 14, 5, 6, (255, 255, 255))
    # worried raised brows
    cv.line(318, 262, 432, 240, 15, INK)
    cv.line(508, 240, 622, 262, 15, INK)

    # nose + tiny downturned mouth
    cv.polygon([(442, 432), (498, 432), (470, 464)], PINK_DARK)
    cv.polygon([(448, 436), (492, 436), (470, 460)], PINK)
    cv.line(470, 462, 470, 478, 7, INK)
    # small wobbly downturned mouth — caught, and knows it
    cv.polyline([(428, 492), (448, 482), (470, 490), (492, 482), (512, 492)],
                8, INK)

    # whiskers
    for (x1, y1, x2, y2) in [(360, 448, 218, 420), (362, 472, 224, 478),
                              (580, 448, 722, 420), (578, 472, 716, 478)]:
        cv.line(x1, y1, x2, y2, 6, (255, 252, 240))
    # coffee on one whisker + cheek drip
    cv.ellipse(648, 452, 10, 14, COFFEE)
    cv.line(612, 470, 612, 512, 10, COFFEE)
    cv.ellipse(612, 518, 9, 12, COFFEE)

    # a single sweat drop of pure guilt
    cv.polygon([(712, 196), (688, 248), (736, 248)], SWEAT)
    cv.ellipse(712, 252, 25, 27, SWEAT)
    cv.ellipse(703, 244, 7, 10, (225, 246, 255))

    # ---- the crime scene: coffee spill spreading toward the viewer
    cv.ellipse(720, 932, 310, 72, COFFEE_DARK)
    cv.ellipse(720, 925, 298, 66, COFFEE)
    cv.ellipse(500, 962, 190, 48, COFFEE)
    cv.ellipse(905, 962, 140, 46, COFFEE)
    cv.ellipse(590, 888, 110, 30, COFFEE)
    # glossy highlights on the puddle
    cv.arc(640, 908, 180, 42, 150, 235, 10, COFFEE_LIGHT)
    cv.arc(830, 940, 110, 30, 160, 250, 9, COFFEE_LIGHT)
    cv.ellipse(520, 936, 46, 10, COFFEE_LIGHT)
    cv.ellipse(760, 888, 34, 8, COFFEE_LIGHT)
    # stray droplets
    for (x, y, r) in [(352, 892, 12), (300, 936, 9), (958, 868, 11),
                      (420, 848, 8), (982, 926, 8)]:
        cv.ellipse(x, y, r, int(r * 0.7), COFFEE)

    # coffee paw-print trail leading away from the puddle
    for (x, y, s) in [(352, 838, 1.0), (262, 886, 0.9), (180, 838, 0.8)]:
        cv.ellipse(x, y, int(26 * s), int(20 * s), COFFEE, alpha=0.85)
        for dx, dy in [(-26, -20), (-9, -28), (9, -28), (26, -20)]:
            cv.ellipse(x + int(dx * s), y + int(dy * s),
                       int(9 * s), int(11 * s), COFFEE, alpha=0.85)

    # right paw, caught standing in the spill, clear of the mug
    cv.ellipse_outlined(642, 862, 82, 54, FUR, ow=7)
    for dx in (-42, 0, 42):
        cv.line(642 + dx, 828, 642 + dx, 856, 7, INK)
    cv.ellipse(642, 896, 76, 24, COFFEE, alpha=0.9)       # soaked underside

    # ---- the knocked-over mug, lying on its side, still draining
    # handle sticking up behind the body
    cv.arc(838, 726, 62, 58, 180, 360, 30, INK)
    cv.arc(838, 726, 62, 58, 180, 360, 18, MUG_DARK)
    # body of the mug (a horizontal cylinder)
    cv.rrect_outlined(716, 718, 922, 868, 34, MUG, ow=8)
    cv.rrect(716, 756, 922, 792, 10, MUG_STRIPE)          # cream band
    cv.rrect(716, 756, 922, 766, 6, (255, 240, 200))
    # base end
    cv.ellipse_outlined(918, 793, 30, 75, MUG_DARK, ow=7)
    cv.ellipse(918, 793, 14, 52, MUG)
    # open mouth facing the cat, coffee still inside
    cv.ellipse_outlined(720, 793, 42, 76, MUG_STRIPE, ow=7)
    cv.ellipse(720, 793, 30, 62, COFFEE_DARK)
    cv.ellipse(716, 822, 22, 34, COFFEE)
    cv.ellipse(712, 806, 9, 20, COFFEE_LIGHT)
    # stream dribbling from the lip into the puddle
    cv.line(700, 852, 672, 902, 16, COFFEE)
    cv.ellipse(668, 908, 18, 10, COFFEE)

    # steam curling off the spill and mug
    for base_x, top_y in [(700, 668), (792, 632), (878, 664)]:
        pts = []
        for i in range(21):
            t = i / 20
            pts.append((base_x + 20 * math.sin(t * math.pi * 2.2),
                        856 - t * (856 - top_y)))
        cv.polyline(pts, 10, STEAM)

    # ---- toppled spoon and scattered beans, foreground left
    cv.outlined_line(96, 946, 238, 892, 20, SILVER, ow=8)
    cv.ellipse_rot(272, 884, 52, 34, -24, INK)
    cv.ellipse_rot(272, 884, 44, 27, -24, SILVER)
    cv.ellipse_rot(264, 878, 26, 14, -24, (235, 240, 244))
    for (x, y, a) in [(120, 862, 30), (176, 820, -40), (92, 916, 70),
                      (150, 770, 10), (966, 716, 20)]:
        cv.ellipse_rot(x, y, 24, 16, a, INK)
        cv.ellipse_rot(x, y, 19, 12, a, COFFEE)
        rad = math.radians(a)
        cv.line(x - 13 * math.cos(rad), y - 13 * math.sin(rad),
                x + 13 * math.cos(rad), y + 13 * math.sin(rad),
                5, COFFEE_DARK)

    # ---- speech bubble: the defence rests
    cv.polygon([(300, 118), (392, 196), (408, 118)], INK)
    cv.polygon([(308, 112), (388, 186), (400, 112)], (255, 253, 246))
    cv.rrect_outlined(38, 30, 478, 128, 34, (255, 253, 246), ow=7)
    draw_text(cv, "I WAS FRAMED.", 258, 60, 5, INK)

    # thin warm frame to finish the picture
    for i in range(10):
        cv.rect(0, i, W - 1, i, INK)
        cv.rect(0, H - 1 - i, W - 1, H - 1 - i, INK)
        cv.rect(i, 0, i, H - 1, INK)
        cv.rect(W - 1 - i, 0, W - 1 - i, H - 1, INK)


# -------------------------------------------------------------------- png
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)
        raw += cv.px[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    if len(sys.argv) > 1:
        out = sys.argv[1]
    elif os.environ.get("MAKEFUN_OUTPUT_DIR"):
        out = os.path.join(os.environ["MAKEFUN_OUTPUT_DIR"], "entry.png")
    else:
        out = "/output/entry.png"
    parent = os.path.dirname(os.path.abspath(out))
    os.makedirs(parent, exist_ok=True)
    cv = Canvas(W, H)
    paint(cv)
    size = write_png(cv, out)
    print(f"wrote {out} ({size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
