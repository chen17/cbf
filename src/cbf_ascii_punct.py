#!/usr/bin/env python3
"""
SCG.EXE ASCII Vector Tracer + Parametric CJK Punctuation Generator

1. Traces SCG.EXE's own built-in 24x24 ASCC/NASCD ASCII bitmaps (0x21..0x7E)
   into smooth TrueType vector outlines (preserving outer/inner hole winding
   for O, B, P, 0, 8, etc. via exact directed pixel-edge loops + Chaikin smoothing!).
2. Generates crisp, style-matched CJK punctuation (，。、！？：；「」『』（ ）—…《》)
   using the active CBF StyleSpec.
"""

import math
from typing import Dict, List, Tuple

from cbf_core import StyleSpec

TTContour = List[Tuple[int, int]]


def _signed_area(pts: List[Tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return 0.5 * a


def _chaikin_smooth(pts: List[Tuple[float, float]], iters: int = 2) -> List[Tuple[float, float]]:
    cur = pts
    for _ in range(iters):
        nxt = []
        n = len(cur)
        for i in range(n):
            x0, y0 = cur[i]
            x1, y1 = cur[(i + 1) % n]
            nxt.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
            nxt.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
        cur = nxt
    return cur


def trace_scg_ascii_bitmap(hex_bmp: str, style: StyleSpec) -> List[TTContour]:
    """
    Convert a 24x24 SCG.EXE ASCC bitmap (72 bytes hex, 3 bytes/row) into
    smooth TrueType outlines (CW for filled exteriors, CCW for holes!).
    """
    raw = bytes.fromhex(hex_bmp)
    grid = [[0] * 16 for _ in range(24)]
    for y in range(24):
        row_val = (raw[y * 3] << 16) | (raw[y * 3 + 1] << 8) | raw[y * 3 + 2]
        for x in range(16):
            if row_val & (0x800000 >> x):
                grid[y][x] = 1

    # Collect directed boundary edges around filled pixels in Y-down grid coordinates.
    # For each filled pixel (x, y), emit CW edges in Y-down (which become CCW in Y-up,
    # wait: let's keep explicit orientation: filled interior is to the RIGHT of edge in Y-down ->
    # top edge (x,y)->(x+1,y), right (x+1,y)->(x+1,y+1), bottom (x+1,y+1)->(x,y+1), left (x,y+1)->(x,y)).
    # In Y-up (after flipping Y), that puts filled interior to the LEFT -> CCW outer, CW hole!
    # Reversing every traced loop gives exact TrueType: CW outer, CCW hole!
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    def add_edge(a, b):
        adj.setdefault(a, []).append(b)

    for y in range(24):
        for x in range(16):
            if not grid[y][x]:
                continue
            if y == 0 or not grid[y - 1][x]:
                add_edge((x, y), (x + 1, y))
            if x == 15 or not grid[y][x + 1]:
                add_edge((x + 1, y), (x + 1, y + 1))
            if y == 23 or not grid[y + 1][x]:
                add_edge((x + 1, y + 1), (x, y + 1))
            if x == 0 or not grid[y][x - 1]:
                add_edge((x, y + 1), (x, y))

    # Trace closed loops, preferring right-turn at figure-8 vertices so loops never cross
    used = set()
    loops: List[List[Tuple[int, int]]] = []
    for start, nbrs in adj.items():
        for nxt in nbrs:
            if (start, nxt) in used:
                continue
            loop = [start]
            prev, curr = start, nxt
            used.add((prev, curr))
            while curr != start:
                loop.append(curr)
                cands = [v for v in adj.get(curr, []) if (curr, v) not in used]
                if not cands:
                    break
                if len(cands) == 1:
                    chosen = cands[0]
                else:
                    # Pick sharpest right turn in Y-down
                    dx, dy = curr[0] - prev[0], curr[1] - prev[1]
                    best = cands[0]
                    best_score = -999
                    for v in cands:
                        vx, vy = v[0] - curr[0], v[1] - curr[1]
                        cross = dx * vy - dy * vx  # +1 = right turn in Y-down
                        dot = dx * vx + dy * vy
                        sc = cross * 2 + (0 if dot == 0 else (-1 if dot < 0 else 1))
                        if sc > best_score:
                            best_score = sc
                            best = v
                    chosen = best
                used.add((curr, chosen))
                prev, curr = curr, chosen
            if len(loop) >= 4:
                loops.append(loop)

    # Smooth & map to 500-wide halfwidth ASCII UPM box (ascent=880, baseline=0, descent=-120)
    # SCG ASCC glyphs occupy x in ~0..12, y in ~3..20 (baseline around y=20)
    smooth_iters = 2 if style.key in ("yuan", "kai", "li") else 1
    out: List[TTContour] = []
    for loop in loops:
        # Remove collinear grid vertices before Chaikin so straight stems stay crisp!
        simp: List[Tuple[float, float]] = []
        m = len(loop)
        for i in range(m):
            p0 = loop[(i - 1) % m]
            p1 = loop[i]
            p2 = loop[(i + 1) % m]
            if (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0]) != 0:
                simp.append((float(p1[0]), float(p1[1])))
        if len(simp) < 3:
            continue
        sm = _chaikin_smooth(simp, iters=smooth_iters)
        # Scale nicely into halfwidth (advance=500): x*36 + 34, y_ttf = (20 - y)*39
        x_sc = 37.5 * (1.03 if style.key == "li" else 1.0)
        y_sc = 39.0 * (0.90 if style.key == "li" else 1.0)
        y_base = 20.0
        ipts: List[Tuple[int, int]] = []
        for x, y in reversed(sm):  # Reverse -> exact TrueType CW outer / CCW hole!
            ix = int(round(32.0 + x * x_sc))
            iy = int(round((y_base - y) * y_sc))
            if not ipts or (ix != ipts[-1][0] or iy != ipts[-1][1]):
                ipts.append((ix, iy))
        if len(ipts) >= 2 and ipts[0] == ipts[-1]:
            ipts.pop()
        if len(ipts) >= 3:
            out.append(ipts)
    return out


# ---------------------------------------------------------------------------
# Clean Parametric Fullwidth CJK Punctuation (1000 UPM, tailored to all 5 styles)
# ---------------------------------------------------------------------------
def _cw(pts: List[Tuple[float, float]]) -> TTContour:
    ipts = [(int(round(x)), int(round(y))) for x, y in pts]
    if len(ipts) < 3:
        return []
    if _signed_area([(float(x), float(y)) for x, y in ipts]) > 0:
        ipts.reverse()
    return ipts


def _ccw(pts: List[Tuple[float, float]]) -> TTContour:
    ipts = [(int(round(x)), int(round(y))) for x, y in pts]
    if len(ipts) < 3:
        return []
    if _signed_area([(float(x), float(y)) for x, y in ipts]) < 0:
        ipts.reverse()
    return ipts


def _circle(cx: float, cy: float, r: float, steps: int = 20, cw: bool = True) -> TTContour:
    pts = [(cx + r * math.cos(2 * math.pi * i / steps),
            cy + r * math.sin(2 * math.pi * i / steps)) for i in range(steps)]
    return _cw(pts) if cw else _ccw(pts)


def _rect(x1: float, y1: float, x2: float, y2: float) -> TTContour:
    return _cw([(x1, y1), (x1, y2), (x2, y2), (x2, y1)])


def _ring(cx: float, cy: float, r_out: float, r_in: float) -> List[TTContour]:
    return [_circle(cx, cy, r_out, 24, cw=True), _circle(cx, cy, r_in, 24, cw=False)]


def generate_cjk_punctuation(cp: int, style: StyleSpec) -> List[TTContour]:
    """Generate crisp style-matched CJK punctuation & fullwidth symbols."""
    w = max(24.0, style.w_vert * 5.2)  # Stroke thickness in 1000 UPM
    half = w * 0.5

    if cp == 0x3001:  # 、 Ideographic comma
        return [_cw([(170, 210), (245, 245), (345, 130), (290, 75), (185, 165)])]
    if cp == 0x3002:  # 。 Ideographic full stop
        return _ring(250, 135, 118, 118 - w * 0.85)
    if cp == 0xFF0C:  # ， Fullwidth comma
        return [
            _circle(235, 150, 68, 16, cw=True),
            _cw([(275, 165), (300, 120), (255, 15), (185, -35), (165, -8), (225, 55), (235, 125)]),
        ]
    if cp == 0xFF1A:  # ： Fullwidth colon
        return [_circle(500, 520, 56, 16), _circle(500, 150, 56, 16)]
    if cp == 0xFF1B:  # ； Fullwidth semicolon
        return [
            _circle(500, 520, 56, 16),
            _circle(500, 170, 56, 16),
            _cw([(535, 175), (555, 130), (505, 35), (440, -15), (425, 15), (480, 70), (495, 145)]),
        ]
    if cp == 0xFF01:  # ！ Fullwidth exclamation
        return [
            _cw([(462, 780), (538, 780), (522, 265), (478, 265)]),
            _circle(500, 125, 56, 16),
        ]
    if cp == 0xFF1F:  # ？ Fullwidth question mark
        # Clean curved top hook + stem + dot
        pts = []
        for i in range(13):
            ang = math.radians(175 - i * 18)
            pts.append((500 + 175 * math.cos(ang), 605 + 165 * math.sin(ang)))
        out = []
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            d = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / d * half, dx / d * half
            out.append(_cw([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]))
        out.append(_cw([(468, 455), (532, 455), (524, 265), (476, 265)]))
        out.append(_circle(500, 125, 56, 16))
        return out
    if cp == 0x300C:  # 「 Left corner bracket
        return [_rect(420, 410, 420 + w, 820), _rect(420, 820 - w, 860, 820)]
    if cp == 0x300D:  # 」 Right corner bracket
        return [_rect(580 - w, -40, 580, 370), _rect(140, -40, 580, -40 + w)]
    if cp == 0x300E:  # 『 White left corner bracket
        return [
            _rect(370, 360, 370 + w * 0.7, 830),
            _rect(370, 830 - w * 0.7, 870, 830),
            _rect(470, 360, 470 + w * 0.7, 730),
            _rect(470, 730 - w * 0.7, 870, 730),
            _rect(370, 360, 470 + w * 0.7, 360 + w * 0.7),
            _rect(870 - w * 0.7, 730 - w * 0.7, 870, 830),
        ]
    if cp == 0x300F:  # 』 White right corner bracket
        return [
            _rect(630 - w * 0.7, -50, 630, 420),
            _rect(130, -50, 630, -50 + w * 0.7),
            _rect(530 - w * 0.7, 50, 530, 420),
            _rect(130, 50, 530, 50 + w * 0.7),
            _rect(530 - w * 0.7, 420 - w * 0.7, 630, 420),
            _rect(130, -50, 130 + w * 0.7, 50 + w * 0.7),
        ]
    if cp == 0xFF08:  # （ Left fullwidth paren
        pts_o, pts_i = [], []
        for i in range(15):
            t = i / 14.0
            y = -60 + t * 900
            bow = math.sin(math.pi * t)
            x = 760 - bow * 210
            pts_o.append((x - half, y))
            pts_i.append((x + half, y))
        return [_cw(pts_o + list(reversed(pts_i)))]
    if cp == 0xFF09:  # ） Right fullwidth paren
        pts_o, pts_i = [], []
        for i in range(15):
            t = i / 14.0
            y = -60 + t * 900
            bow = math.sin(math.pi * t)
            x = 240 + bow * 210
            pts_o.append((x - half, y))
            pts_i.append((x + half, y))
        return [_cw(pts_o + list(reversed(pts_i)))]
    if cp == 0x300A:  # 《 Left double angle bracket
        return [
            _cw([(650, 770), (705, 770), (425, 390), (705, 10), (650, 10), (365, 390)]),
            _cw([(830, 770), (885, 770), (605, 390), (885, 10), (830, 10), (545, 390)]),
        ]
    if cp == 0x300B:  # 》 Right double angle bracket
        return [
            _cw([(350, 770), (295, 770), (575, 390), (295, 10), (350, 10), (635, 390)]),
            _cw([(170, 770), (115, 770), (395, 390), (115, 10), (170, 10), (455, 390)]),
        ]
    if cp in (0x2014, 0x2015, 0xFF0D):  # — ― － Em dash
        return [_rect(0, 390 - half * 0.85, 1000, 390 + half * 0.85)]
    if cp == 0x2026:  # … Ellipsis
        return [_circle(180, 390, 48, 16), _circle(500, 390, 48, 16), _circle(820, 390, 48, 16)]
    if cp == 0x3000:  # Ideographic space
        return []
    return []


SUPPORTED_CJK_PUNCT = [
    0x2014, 0x2015, 0x2026,
    0x3000, 0x3001, 0x3002, 0x300A, 0x300B, 0x300C, 0x300D, 0x300E, 0x300F,
    0xFF01, 0xFF08, 0xFF09, 0xFF0C, 0xFF0D, 0xFF1A, 0xFF1B, 0xFF1F,
]
