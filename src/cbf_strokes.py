#!/usr/bin/env python3
"""
CBF Four-Phase Parametric Brush Engine (起、承、轉、合 筆形產生引擎) — v2 Tuned

Implements the exact stroke anatomy table from Chu Bong-Foo's
《倉頡輸入法與中文字形產生器》 Section 10.6-1 & 10.6-2 for all five styles:
  1. 明體 (Ming)  - 橫細直粗、刀口(鱗)、圓口、撇透鋒、捺頓筆收鋒
  2. 黑體 (Hei)   - 橫直等粗、方筆、平起平收、現代簡潔切口
  3. 圓體 (Yuan)  - 橫直等粗、圓筆、圓起圓收、圓轉角(軟圓角)
  4. 楷體 (Kai)   - 四段筆形、外鬆內緊、藏鋒、橫斜向上頓收、撇捺透鋒
  5. 隸體 (Li)    - 扁方寬博、四段筆形、藏鋒、平波、每字最多一磔(無縫蠶頭雁尾)、撇收鋒
"""

import math
from typing import List, Tuple

from cbf_core import (
    Stroke,
    StyleSpec,
    apply_style_frame_transform,
    compute_density_scale,
    select_li_zhe_stroke,
)

Point = Tuple[float, float]
Contour = List[Point]


# ---------------------------------------------------------------------------
# Basic 2D Vector & Curve Utilities (0..200 Y-down space)
# ---------------------------------------------------------------------------
def _dist(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _norm(dx: float, dy: float) -> Tuple[float, float]:
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return (1.0, 0.0)
    return (dx / d, dy / d)


def _sample_line(p0: Point, p1: Point, n: int) -> List[Point]:
    return [
        (p0[0] + (p1[0] - p0[0]) * (i / n), p0[1] + (p1[1] - p0[1]) * (i / n))
        for i in range(n + 1)
    ]


def _sample_quad(p0: Point, p1: Point, p2: Point, n: int) -> List[Point]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _sample_cubic(p0: Point, p1: Point, p2: Point, p3: Point, n: int) -> List[Point]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _sample_bend(p0: Point, p1: Point, p2: Point, bend_radius: float,
                 n_leg: int = 4, n_arc: int = 10) -> List[Point]:
    """Smoothly round a folded KAGE type-3 / type-4 stroke (p0 -> p1 -> p2)."""
    d1 = _dist(p0, p1)
    d2 = _dist(p1, p2)
    r = min(bend_radius, d1 * 0.45, d2 * 0.45)
    if r < 1.5:
        return _sample_line(p0, p1, n_leg)[:-1] + _sample_line(p1, p2, n_leg)
    t1x, t1y = _norm(p0[0] - p1[0], p0[1] - p1[1])
    t2x, t2y = _norm(p2[0] - p1[0], p2[1] - p1[1])
    b_in = (p1[0] + t1x * r, p1[1] + t1y * r)
    b_out = (p1[0] + t2x * r, p1[1] + t2y * r)
    leg1 = _sample_line(p0, b_in, n_leg)
    arc = _sample_quad(b_in, p1, b_out, n_arc)
    leg2 = _sample_line(b_out, p2, n_leg)
    return leg1[:-1] + arc[:-1] + leg2


def _sample_type7(p0: Point, p1: Point, p2: Point, p3: Point,
                  n_top: int = 4, n_curve: int = 12) -> List[Point]:
    top = _sample_line(p0, p1, n_top)
    bot = _sample_quad(p1, p2, p3, n_curve)
    return top[:-1] + bot


def _compute_tangents(pts: List[Point]) -> List[Tuple[float, float]]:
    n = len(pts)
    if n < 2:
        return [(1.0, 0.0)] * n
    tans = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx1, dy1 = _norm(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
            dx2, dy2 = _norm(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            dx, dy = dx1 + dx2, dy1 + dy2
            if math.hypot(dx, dy) < 1e-4:
                dx, dy = dx1, dy1
        tans.append(_norm(dx, dy))
    return tans


def _round_cap_arc(center: Point, tx: float, ty: float,
                   wL: float, wR: float, is_end: bool, steps: int = 7) -> List[Point]:
    r_avg = 0.5 * (wL + wR)
    nlx, nly = ty, -tx
    pts: List[Point] = []
    for k in range(1, steps):
        ang = math.pi * (k / steps)
        if is_end:
            c = math.cos(ang)
            s = math.sin(ang)
            r_n = wL if c >= 0 else wR
            px = center[0] + nlx * (c * r_n) + tx * (s * r_avg)
            py = center[1] + nly * (c * r_n) + ty * (s * r_avg)
        else:
            c = -math.cos(ang)
            s = math.sin(ang)
            r_n = wL if c >= 0 else wR
            px = center[0] + nlx * (c * r_n) - tx * (s * r_avg)
            py = center[1] + nly * (c * r_n) - ty * (s * r_avg)
        pts.append((px, py))
    return pts


def _build_ribbon(
    pts: List[Point],
    wL: List[float],
    wR: List[float],
    start_cap: str = "flat",
    end_cap: str = "flat",
    start_extra: List[Point] = None,
    end_extra: List[Point] = None,
) -> Contour:
    n = len(pts)
    if n < 2:
        return []
    tans = _compute_tangents(pts)

    left_side: List[Point] = []
    right_side: List[Point] = []
    for i in range(n):
        tx, ty = tans[i]
        nlx, nly = ty, -tx
        nrx, nry = -ty, tx
        px, py = pts[i]
        left_side.append((px + nlx * wL[i], py + nly * wL[i]))
        right_side.append((px + nrx * wR[i], py + nry * wR[i]))

    contour: List[Point] = []
    contour.extend(left_side)

    if end_extra:
        contour.extend(end_extra)
    elif end_cap == "round" and (wL[-1] + wR[-1]) > 0.6:
        tx, ty = tans[-1]
        contour.extend(_round_cap_arc(pts[-1], tx, ty, wL[-1], wR[-1], is_end=True, steps=7))
    elif end_cap == "point":
        tx, ty = tans[-1]
        ext = max(1.0, 0.45 * (wL[-1] + wR[-1]))
        contour.append((pts[-1][0] + tx * ext, pts[-1][1] + ty * ext))

    contour.extend(reversed(right_side))

    if start_extra:
        contour.extend(start_extra)
    elif start_cap == "round" and (wL[0] + wR[0]) > 0.6:
        tx, ty = tans[0]
        contour.extend(_round_cap_arc(pts[0], tx, ty, wL[0], wR[0], is_end=False, steps=7))
    elif start_cap == "point":
        tx, ty = tans[0]
        ext = max(0.8, 0.35 * (wL[0] + wR[0]))
        contour.append((pts[0][0] - tx * ext, pts[0][1] - ty * ext))

    return contour


def _optical_width_mult(s: Stroke) -> float:
    if s.a1_opt >= 50:
        return 0.58
    if s.a1_opt >= 10:
        return 0.80
    return 1.0


# ---------------------------------------------------------------------------
# 1. 橫 (Horizontal) & 隸書 磔 (Zhe — 蠶頭雁尾)
# ---------------------------------------------------------------------------
def _build_heng(s: Stroke, style: StyleSpec, wH: float, wV: float, is_zhe_li: bool) -> List[Contour]:
    p0, p1 = s.pts[0], s.pts[1]
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1.0:
        return []
    tx, ty = dx / length, dy / length
    nlx, nly = ty, -tx  # UP for rightward horizontal
    nrx, nry = -ty, tx  # DOWN for rightward horizontal
    key = style.key

    # In Yuan, connected box corners keep the stroke tucked inside so the vertical's
    # round cap forms a clean soft rounded corner (圓轉角) without jutting past!
    if key == "yuan":
        ext_start = 0.0
        ext_end = 0.0
    else:
        ext_start = wV * 0.40 if s.a1 in (2, 12, 22, 32) else 0.0
        ext_end = wV * 0.40 if s.a2 in (2, 13, 23, 24, 32) else 0.0

    sp0 = (p0[0] - tx * ext_start, p0[1] - ty * ext_start)
    sp1 = (p1[0] + tx * ext_end, p1[1] + ty * ext_end)

    # ---- 明體 (MING) 橫: 起-下刀口, 承-平, 轉-平, 合-上刀口(鱗) ----
    if key == "ming":
        pts = _sample_line(sp0, sp1, 6)
        wL = [wH] * len(pts)
        wR = [wH] * len(pts)
        start_extra = None
        if s.a1 == 0 and length > 14:
            start_extra = [
                (sp0[0] - tx * (wH * 0.40) + nrx * (wH * 1.12),
                 sp0[1] - ty * (wH * 0.40) + nry * (wH * 1.12)),
                (sp0[0] - tx * (wH * 0.85) + nlx * (wH * 0.40),
                 sp0[1] - ty * (wH * 0.85) + nly * (wH * 0.40)),
            ]
        if s.a2 in (0, 1, 8) and length > 12:
            # Iconic Ming triangular serif (上刀口 / 鱗)
            serif_h = min(wV * 1.48, max(wH * 2.25, length * 0.14))
            serif_w = min(wV * 1.85, length * 0.25)
            peak_x = sp1[0] - tx * (serif_w * 0.42) + nlx * (wH + serif_h)
            peak_y = sp1[1] - ty * (serif_w * 0.42) + nly * (wH + serif_h)
            shoulder_x = sp1[0] - tx * serif_w + nlx * wH
            shoulder_y = sp1[1] - ty * serif_w + nly * wH
            tip_x = sp1[0] + tx * (wH * 1.45) + nlx * (wH * 0.42)
            tip_y = sp1[1] + ty * (wH * 1.45) + nly * (wH * 0.42)
            c = [
                (sp0[0] + nlx * wH, sp0[1] + nly * wH),
                (shoulder_x, shoulder_y),
                (peak_x, peak_y),
                (tip_x, tip_y),
                (sp1[0] + tx * (wH * 1.05) + nrx * wH, sp1[1] + ty * (wH * 1.05) + nry * wH),
                (sp0[0] + nrx * wH, sp0[1] + nry * wH),
            ]
            if start_extra:
                c.extend(start_extra)
            return [c]
        return [_build_ribbon(pts, wL, wR, "flat", "flat", start_extra, None)]

    # ---- 黑體 (HEI) 橫: 起-平起, 承-平, 轉-平, 合-平收 ----
    if key == "hei":
        pts = _sample_line(sp0, sp1, 2)
        return [_build_ribbon(pts, [wH] * 3, [wH] * 3, "flat", "flat")]

    # ---- 圓體 (YUAN) 橫: 起-圓起, 承-平, 轉-平, 合-圓收 ----
    if key == "yuan":
        pts = _sample_line(sp0, sp1, 2)
        # Round BOTH free ends AND connected corner ends so every joint is softly rounded!
        return [_build_ribbon(pts, [wH] * 3, [wH] * 3, "round", "round")]

    # ---- 楷體 (KAI) 橫: 起-藏鋒, 承-斜向上, 轉-斜轉平, 合-頓收 ----
    if key == "kai":
        n = 12
        base = _sample_line(sp0, sp1, n)
        arch = min(2.6, length * 0.022)
        pts, wL, wR = [], [], []
        open_l = s.a1 in (0, 1, 7)
        open_r = s.a2 in (0, 1, 8)
        for i, (px, py) in enumerate(base):
            t = i / n
            bow = math.sin(math.pi * t) * arch
            pts.append((px + nlx * bow, py + nly * bow))
            if t < 0.20:
                u = t / 0.20
                wl = wH * ((1.06 if open_l else 0.90) * (1 - u) + 0.78 * u)
                wr = wH * ((1.22 if open_l else 0.90) * (1 - u) + 0.78 * u)
            elif t < 0.76:
                u = (t - 0.20) / 0.56
                mid = 0.74 + 0.08 * (2 * u - 1) ** 2
                wl = wH * mid
                wr = wH * mid
            else:
                u = (t - 0.76) / 0.24
                el = 1.44 if open_r else 0.96
                er = 1.28 if open_r else 0.96
                wl = wH * (0.82 * (1 - u) + el * u)
                wr = wH * (0.82 * (1 - u) + er * u)
            wL.append(wl)
            wR.append(wr)

        start_extra = None
        end_extra = None
        if open_l:
            start_extra = [
                (pts[0][0] - tx * (wH * 0.78) + nrx * (wH * 0.65),
                 pts[0][1] - ty * (wH * 0.78) + nry * (wH * 0.65)),
                (pts[0][0] - tx * (wH * 1.15) + nlx * (wH * 0.45),
                 pts[0][1] - ty * (wH * 1.15) + nly * (wH * 0.45)),
            ]
        if open_r:
            end_extra = [
                (pts[-1][0] + tx * (wH * 0.95) + nlx * (wH * 0.88),
                 pts[-1][1] + ty * (wH * 0.95) + nly * (wH * 0.88)),
                (pts[-1][0] + tx * (wH * 1.28) + nrx * (wH * 0.45),
                 pts[-1][1] + ty * (wH * 1.28) + nry * (wH * 0.45)),
                (pts[-1][0] + tx * (wH * 0.50) + nrx * (wH * 1.38),
                 pts[-1][1] + ty * (wH * 0.50) + nry * (wH * 1.38)),
            ]
        return [_build_ribbon(pts, wL, wR,
                              "round" if open_l else "flat",
                              "round" if open_r else "flat",
                              start_extra, end_extra)]

    # ---- 隸體 (LI) 橫 & 磔 (無縫蠶頭雁尾 — 每字最多一磔!) ----
    if key == "li":
        open_l = s.a1 in (0, 1, 7)
        open_r = s.a2 in (0, 1, 8)

        if is_zhe_li:
            # Seamless 1-piece 磔: 藏鋒(蠶頭) -> 波形 -> 波轉頓 -> 透鋒磔(雁尾)!
            n = 18
            # Extend right endpoint slightly for soaring wild-goose tail, clamped safely inside em-box
            max_room = max(0.0, 195.0 - sp1[0])
            tail_ext = min(wH * 1.55, length * 0.10, max_room)
            p_end_zhe = (sp1[0] + tx * tail_ext, sp1[1] + ty * tail_ext)
            base = _sample_line(sp0, p_end_zhe, n)
            wave_amp = min(6.2, length * 0.046)
            pts, wL, wR = [], [], []

            for i, (px, py) in enumerate(base):
                t = i / n
                # Centerline dips gently downward (wave trough around t=0.58),
                # then lifts cleanly upward into the soaring 雁尾 tip!
                if t < 0.72:
                    dip = math.sin(math.pi * (t / 0.72)) * wave_amp * 0.85
                else:
                    u = (t - 0.72) / 0.28
                    dip = -((u ** 1.55) * wave_amp * 1.65)
                pts.append((px + nrx * dip, py + nry * dip))

                if t < 0.14:
                    # 蠶頭: plush rounded silkworm head bulging slightly downward
                    u = t / 0.14
                    wl = wH * (1.22 * (1 - u) + 0.88 * u)
                    wr = wH * (1.42 * (1 - u) + 0.88 * u)
                elif t < 0.58:
                    # 波形: steady plump undulating body
                    u = (t - 0.14) / 0.44
                    wl = wH * (0.88 - 0.06 * math.sin(math.pi * u))
                    wr = wH * (0.88 + 0.08 * math.sin(math.pi * u))
                elif t < 0.76:
                    # 波轉頓: heavy downward press belly before flaring upward
                    u = (t - 0.58) / 0.18
                    s_u = u * u * (3 - 2 * u)
                    wl = wH * (0.88 + 0.16 * s_u)
                    wr = wH * (0.92 + 0.82 * s_u)
                else:
                    # 透鋒磔 (雁尾): smooth continuous taper to razor-clean upward tip!
                    u = (t - 0.76) / 0.24
                    wl = wH * (1.04 * (max(0.0, 1.0 - u) ** 0.95) + 0.08)
                    wr = wH * (1.74 * (max(0.0, 1.0 - u) ** 1.05) + 0.08)
                wL.append(wl)
                wR.append(wr)

            # Smooth rounded silkworm-head start cap
            return [_build_ribbon(pts, wL, wR, "round", "point")]
        else:
            # Regular 隸體 橫: 藏鋒 -> 平波 -> 平轉 -> 收鋒
            n = 10
            base = _sample_line(sp0, sp1, n)
            wave_amp = min(2.0, length * 0.016)
            pts, wL, wR = [], [], []
            for i, (px, py) in enumerate(base):
                t = i / n
                dip = math.sin(math.pi * t) * wave_amp
                pts.append((px + nrx * dip, py + nry * dip))
                swell = 1.12 if (t < 0.16 and open_l) or (t > 0.84 and open_r) else 0.88
                wL.append(wH * swell)
                wR.append(wH * swell)
            return [_build_ribbon(pts, wL, wR,
                                  "round" if open_l else "flat",
                                  "round" if open_r else "flat")]

    return []


# ---------------------------------------------------------------------------
# 2. 鉤 (Hooks: a2==4 left-up 豎鉤, a2==5 up/right 上鉤/豎彎鉤/斜鉤)
# ---------------------------------------------------------------------------
def _build_hook_contour(
    end_pt: Point,
    tx: float, ty: float,
    hook_code: int,
    style: StyleSpec,
    wV: float,
    wH: float,
) -> List[Contour]:
    ex, ey = end_pt
    key = style.key

    if hook_code == 4:
        # 豎鉤 (Left-upward hook)
        hlen = max(13.0, wV * 2.75)
        if key == "ming":
            return [[
                (ex + wV * 0.90, ey - wV * 0.55),
                (ex + wV * 0.55, ey + wV * 0.85),
                (ex - wV * 0.45, ey + wV * 1.15),
                (ex - hlen * 1.12, ey - hlen * 0.46),
                (ex - wV * 0.40, ey - wV * 0.45),
            ]]
        elif key == "hei":
            # Sleek modern Gothic hook (slightly tilted upward-left, clean crisp cut)
            hw = wH * 0.80
            p0 = (ex + wV * 0.25, ey + hw * 0.15)
            p1 = (ex - hlen * 0.98, ey - hlen * 0.18)
            pts = _sample_line(p0, p1, 3)
            wL = [hw * (0.95 - 0.18 * (i / 3)) for i in range(4)]
            wR = [hw * (0.95 - 0.18 * (i / 3)) for i in range(4)]
            return [_build_ribbon(pts, wL, wR, "flat", "flat")]
        elif key == "yuan":
            p_start = (ex, ey - wV * 1.2)
            p_corner = (ex, ey + wV * 0.25)
            p_tip = (ex - hlen * 0.95, ey - hlen * 0.26)
            pts = _sample_bend(p_start, p_corner, p_tip, bend_radius=wV * 1.45, n_leg=3, n_arc=7)
            ws = [wV * (0.95 - 0.16 * (i / max(1, len(pts) - 1))) for i in range(len(pts))]
            return [_build_ribbon(pts, ws, ws, "round", "round")]
        elif key == "kai":
            pts = _sample_quad(
                (ex + wV * 0.15, ey - wV * 0.45),
                (ex - wV * 0.28, ey + wV * 0.92),
                (ex - hlen * 1.16, ey - hlen * 0.55),
                9,
            )
            wL = [wV * (1.02 * max(0.0, 1.0 - i / 9) ** 0.72 + 0.08) for i in range(10)]
            wR = [wV * (0.85 * max(0.0, 1.0 - i / 9) ** 0.85 + 0.06) for i in range(10)]
            return [_build_ribbon(pts, wL, wR, "round", "point")]
        elif key == "li":
            # Han Clerical softened rounded hook
            pts = _sample_quad(
                (ex, ey - wV * 0.5),
                (ex - wV * 0.25, ey + wV * 0.75),
                (ex - hlen * 0.85, ey + wV * 0.05),
                8,
            )
            ws = [wV * (0.94 * (1 - 0.40 * (i / 8))) for i in range(9)]
            return [_build_ribbon(pts, ws, ws, "round", "round")]

    elif hook_code == 5:
        # 上鉤 / 豎彎鉤 / 斜鉤 (Upward hook)
        hlen = max(14.0, wV * 2.85)
        hx, hy = _norm(-0.14, -1.0)
        if key == "ming":
            return [[
                (ex - wV * 0.72, ey + wV * 0.78),
                (ex + wV * 0.95, ey + wV * 0.55),
                (ex + wV * 1.05, ey - wV * 0.35),
                (ex + hx * hlen * 1.18 + wV * 0.45, ey + hy * hlen * 1.18),
                (ex - wV * 0.25, ey - wV * 0.35),
            ]]
        elif key == "hei":
            hw = wV * 0.82
            p0 = (ex + hw * 0.15, ey + hw * 0.2)
            p1 = (ex + hx * hlen * 0.98, ey + hy * hlen * 0.98)
            pts = _sample_line(p0, p1, 3)
            ws = [hw * (0.95 - 0.18 * (i / 3)) for i in range(4)]
            return [_build_ribbon(pts, ws, ws, "flat", "flat")]
        elif key == "yuan":
            p_start = (ex - wV * 1.2, ey)
            p_corner = (ex + wV * 0.2, ey)
            p_tip = (ex + hx * hlen * 0.95, ey + hy * hlen * 0.95)
            pts = _sample_bend(p_start, p_corner, p_tip, bend_radius=wV * 1.45, n_leg=3, n_arc=7)
            ws = [wV * (0.94 - 0.15 * (i / max(1, len(pts) - 1))) for i in range(len(pts))]
            return [_build_ribbon(pts, ws, ws, "round", "round")]
        elif key == "kai":
            pts = _sample_quad(
                (ex - wV * 0.3, ey + wV * 0.1),
                (ex + wV * 0.85, ey + wV * 0.35),
                (ex + hx * hlen * 1.18 + wV * 0.3, ey + hy * hlen * 1.18),
                9,
            )
            wL = [wV * (0.96 * max(0.0, 1.0 - i / 9) ** 0.72 + 0.08) for i in range(10)]
            wR = [wV * (0.96 * max(0.0, 1.0 - i / 9) ** 0.80 + 0.06) for i in range(10)]
            return [_build_ribbon(pts, wL, wR, "round", "point")]
        elif key == "li":
            pts = _sample_quad(
                (ex - wV * 0.4, ey),
                (ex + wV * 0.68, ey + wV * 0.15),
                (ex + hx * hlen * 0.85 + wV * 0.45, ey + hy * hlen * 0.85),
                8,
            )
            ws = [wV * (0.92 * (1 - 0.38 * (i / 8))) for i in range(9)]
            return [_build_ribbon(pts, ws, ws, "round", "round")]

    return []


# ---------------------------------------------------------------------------
# 3. 直 (Vertical)
# ---------------------------------------------------------------------------
def _build_shu(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    p0, p1 = s.pts[0], s.pts[1]
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1.0:
        return []
    tx, ty = dx / length, dy / length
    nlx, nly = ty, -tx   # RIGHT for downward vertical
    nrx, nry = -ty, tx   # LEFT for downward vertical
    key = style.key

    if key == "yuan":
        ext_top = 0.0
        ext_bot = wH * 0.25 if s.a2 in (13, 23, 24) else 0.0
    else:
        ext_top = wH * 0.55 if s.a1 in (2, 12, 22, 32) else 0.0
        ext_bot = 0.0
        if s.a2 in (13, 23, 24):
            ext_bot = wH * (1.30 if key in ("ming", "kai", "li") else 0.60)
        elif s.a2 in (2, 32):
            ext_bot = wH * 0.45

    sp0 = (p0[0] - tx * ext_top, p0[1] - ty * ext_top)
    sp1 = (p1[0] + tx * ext_bot, p1[1] + ty * ext_bot)
    out: List[Contour] = []

    if key == "ming":
        pts = _sample_line(sp0, sp1, 6)
        wL = [wV] * len(pts)
        wR = [wV] * len(pts)
        start_extra = None
        if s.a1 == 0 and length > 14:
            start_extra = [
                (sp0[0] + nrx * (wV * 1.15) - tx * (wV * 0.65),
                 sp0[1] + nry * (wV * 1.15) - ty * (wV * 0.65)),
                (sp0[0] + nlx * (wV * 1.28) + tx * (wV * 0.35),
                 sp0[1] + nly * (wV * 1.28) + ty * (wV * 0.35)),
            ]
        elif s.a1 == 22 and length > 10:
            start_extra = [
                (sp0[0] + nrx * wV - tx * (wH * 0.9),
                 sp0[1] + nry * wV - ty * (wH * 0.9)),
                (sp0[0] + nlx * (wV * 0.55) - tx * (wV * 1.05),
                 sp0[1] + nly * (wV * 0.55) - ty * (wV * 1.05)),
                (sp0[0] + nlx * (wV * 1.55) + tx * (wV * 0.25),
                 sp0[1] + nly * (wV * 1.55) + ty * (wV * 0.25)),
            ]
        elif s.a1 == 12:
            start_extra = [
                (sp0[0] + nrx * (wV * 1.06) - tx * (wV * 0.45),
                 sp0[1] + nry * (wV * 1.06) - ty * (wV * 0.45)),
                (sp0[0] + nlx * wV - tx * (wH * 0.5),
                 sp0[1] + nly * wV - ty * (wH * 0.5)),
            ]
        ec = "round" if s.a2 in (0, 1, 13, 23, 24) else "flat"
        out.append(_build_ribbon(pts, wL, wR, "flat", ec, start_extra, None))

    elif key == "hei":
        pts = _sample_line(sp0, sp1, 2)
        out.append(_build_ribbon(pts, [wV] * 3, [wV] * 3, "flat", "flat"))

    elif key == "yuan":
        pts = _sample_line(sp0, sp1, 2)
        # Round both ends for unmistakable soft circular corners (圓起圓收 / 圓轉角)
        out.append(_build_ribbon(pts, [wV] * 3, [wV] * 3, "round", "round"))

    elif key == "kai":
        n = 10
        pts = _sample_line(sp0, sp1, n)
        open_t = s.a1 in (0, 1, 12, 22)
        open_b = s.a2 in (0, 1, 13, 23, 24)
        is_xuanzhen = (s.a1 in (0, 32) and s.a2 == 0 and length > 88 and 75 < p0[0] < 125)
        wL, wR = [], []
        for i in range(n + 1):
            t = i / n
            if t < 0.18:
                u = t / 0.18
                head_r = 1.28 if s.a1 == 22 else (1.18 if open_t else 0.94)
                head_l = 1.08 if open_t else 0.94
                wl = wV * (head_r * (1 - u) + 0.82 * u)
                wr = wV * (head_l * (1 - u) + 0.82 * u)
            elif t < 0.80:
                u = (t - 0.18) / 0.62
                waist = 0.78 + 0.07 * (2 * u - 1) ** 2
                wl = wV * waist
                wr = wV * waist
            else:
                u = (t - 0.80) / 0.20
                if is_xuanzhen:
                    wl = wV * (0.85 * (1 - u) + 0.16 * u)
                    wr = wV * (0.85 * (1 - u) + 0.16 * u)
                elif open_b:
                    wl = wV * (0.85 * (1 - u) + 1.12 * u)
                    wr = wV * (0.85 * (1 - u) + 1.08 * u)
                else:
                    wl = wV * 0.88
                    wr = wV * 0.88
            wL.append(wl)
            wR.append(wr)

        start_extra = None
        if s.a1 == 22:
            start_extra = [
                (sp0[0] + nrx * (wV * 0.95) - tx * (wV * 0.68),
                 sp0[1] + nry * (wV * 0.95) - ty * (wV * 0.68)),
                (sp0[0] + nlx * (wV * 0.35) - tx * (wV * 0.98),
                 sp0[1] + nly * (wV * 0.35) - ty * (wV * 0.98)),
                (sp0[0] + nlx * (wV * 1.44) + tx * (wV * 0.22),
                 sp0[1] + nly * (wV * 1.44) + ty * (wV * 0.22)),
            ]
        elif open_t:
            start_extra = [
                (sp0[0] + nrx * (wV * 1.18) - tx * (wV * 0.76),
                 sp0[1] + nry * (wV * 1.18) - ty * (wV * 0.76)),
                (sp0[0] + nlx * (wV * 0.98) - tx * (wV * 0.25),
                 sp0[1] + nly * (wV * 0.98) - ty * (wV * 0.25)),
            ]
        ec = "point" if is_xuanzhen else ("round" if open_b else "flat")
        out.append(_build_ribbon(pts, wL, wR, "round" if open_t else "flat", ec, start_extra, None))

    elif key == "li":
        n = 8
        pts = _sample_line(sp0, sp1, n)
        open_t = s.a1 in (0, 1, 12, 22)
        open_b = s.a2 in (0, 1, 13, 23, 24)
        wL, wR = [], []
        for i in range(n + 1):
            t = i / n
            swell = 1.08 if (t < 0.16 and open_t) or (t > 0.84 and open_b) else 0.92
            wL.append(wV * swell)
            wR.append(wV * swell)
        out.append(_build_ribbon(pts, wL, wR,
                                 "round" if open_t else "flat",
                                 "round" if open_b else "flat"))

    if s.a2 in (4, 5):
        out.extend(_build_hook_contour(sp1, tx, ty, s.a2, style, wV, wH))

    return out


# ---------------------------------------------------------------------------
# 4. 撇 (Pie / Left-falling, type 2 or type 7 豎撇)
# ---------------------------------------------------------------------------
def _build_pie(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    if s.stype == 7:
        pts = _sample_type7(s.pts[0], s.pts[1], s.pts[2], s.pts[3], n_top=5, n_curve=12)
    elif s.stype == 2:
        pts = _sample_quad(s.pts[0], s.pts[1], s.pts[2], 14)
    elif s.stype == 6:
        pts = _sample_cubic(s.pts[0], s.pts[1], s.pts[2], s.pts[3], 14)
    else:
        pts = _sample_line(s.pts[0], s.pts[-1], 10)

    n = len(pts) - 1
    key = style.key
    tans = _compute_tangents(pts)
    tx0, ty0 = tans[0]
    nlx0, nly0 = ty0, -tx0
    nrx0, nry0 = -ty0, tx0

    wL, wR = [], []
    start_extra = None
    start_cap = "flat"
    end_cap = "point"

    if key == "ming":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.94 * (max(0.0, 1.0 - t) ** 0.72) + 0.05)
            wL.append(w)
            wR.append(w)
        if s.a1 in (0, 22):
            start_extra = [
                (pts[0][0] + nrx0 * (wV * 1.06) - tx0 * (wV * 0.56),
                 pts[0][1] + nry0 * (wV * 1.06) - ty0 * (wV * 0.56)),
                (pts[0][0] + nlx0 * (wV * 1.18) + tx0 * (wV * 0.25),
                 pts[0][1] + nly0 * (wV * 1.18) + ty0 * (wV * 0.25)),
            ]
        end_cap = "point"

    elif key == "hei":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.96 - 0.26 * (t ** 1.3))
            wL.append(w)
            wR.append(w)
        start_cap = "flat"
        end_cap = "flat"

    elif key == "yuan":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.94 - 0.18 * (t ** 1.3))
            wL.append(w)
            wR.append(w)
        start_cap = "round"
        end_cap = "round"

    elif key == "kai":
        for i in range(n + 1):
            t = i / n
            if t < 0.15:
                u = t / 0.15
                w = wV * (1.14 * (1 - u) + 0.88 * u)
            else:
                u = (t - 0.15) / 0.85
                w = wV * (0.88 * (max(0.0, 1.0 - u) ** 0.78) + 0.05)
            wL.append(w)
            wR.append(w)
        start_cap = "round" if s.a1 in (0, 12, 22) else "flat"
        end_cap = "point"

    elif key == "li":
        # 隸體 撇: 藏鋒 -> 左斜 -> 左斜收 -> 收鋒 (plump rounded clerical tip!)
        for i in range(n + 1):
            t = i / n
            if t < 0.16:
                u = t / 0.16
                w = wV * (1.06 * (1 - u) + 0.90 * u)
            elif t < 0.80:
                u = (t - 0.16) / 0.64
                w = wV * (0.90 - 0.14 * u)
            else:
                u = (t - 0.80) / 0.20
                w = wV * (0.76 - 0.08 * u)
            wL.append(w)
            wR.append(w)
        start_cap = "round" if s.a1 in (0, 12, 22) else "flat"
        end_cap = "round"

    return [_build_ribbon(pts, wL, wR, start_cap, end_cap, start_extra, None)]


# ---------------------------------------------------------------------------
# 5. 捺 (Na / Right-falling sweep)
# ---------------------------------------------------------------------------
def _build_na(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    if s.stype == 6:
        pts = _sample_cubic(s.pts[0], s.pts[1], s.pts[2], s.pts[3], 16)
    elif s.stype == 2:
        pts = _sample_quad(s.pts[0], s.pts[1], s.pts[2], 16)
    else:
        pts = _sample_line(s.pts[0], s.pts[-1], 12)

    n = len(pts) - 1
    key = style.key
    wL, wR = [], []
    start_cap = "point"
    end_cap = "point"

    if key == "ming":
        # Seamless Ming 捺: 鋒起 -> 加粗 -> 頓筆 -> horizontal 收鋒
        p_last = pts[-1]
        pts = pts + [(p_last[0] + wV * 1.15, p_last[1] - wV * 0.08),
                     (p_last[0] + wV * 1.95, p_last[1] - wV * 0.16)]
        n = len(pts) - 1
        for i in range(n + 1):
            t = i / n
            if t < 0.72:
                u = t / 0.72
                w = wV * (0.20 + 1.04 * (u ** 1.15))
                wL.append(w * 0.86)
                wR.append(w * 1.14)
            else:
                u = (t - 0.72) / 0.28
                wL.append(wV * (1.07 * (max(0.0, 1.0 - u) ** 0.95) + 0.06))
                wR.append(wV * (1.42 * (max(0.0, 1.0 - u) ** 1.02) + 0.06))
        start_cap = "point"
        end_cap = "point"

    elif key == "hei":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.82 + 0.24 * t)
            wL.append(w)
            wR.append(w)
        start_cap = "flat"
        end_cap = "flat"

    elif key == "yuan":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.84 + 0.18 * t)
            wL.append(w)
            wR.append(w)
        start_cap = "round"
        end_cap = "round"

    elif key == "kai":
        p_last = pts[-1]
        pts = pts + [(p_last[0] + wV * 1.15, p_last[1] - wV * 0.18),
                     (p_last[0] + wV * 2.05, p_last[1] - wV * 0.32)]
        n = len(pts) - 1
        for i in range(n + 1):
            t = i / n
            if t < 0.70:
                u = t / 0.70
                w = wV * (0.24 + 1.10 * (u ** 1.25))
                wL.append(w * 0.88)
                wR.append(w * 1.18)
            else:
                u = (t - 0.70) / 0.30
                wL.append(wV * (1.18 * (max(0.0, 1.0 - u) ** 0.92) + 0.06))
                wR.append(wV * (1.58 * (max(0.0, 1.0 - u) ** 1.05) + 0.06))
        start_cap = "point"
        end_cap = "point"

    elif key == "li":
        # Seamless soaring Han Clerical 捺 (雁尾 — 藏鋒 -> 右斜 -> 右斜頓 -> 透鋒!)
        p_last = pts[-1]
        pts = pts + [(p_last[0] + wV * 1.25, p_last[1] - wV * 0.45),
                     (p_last[0] + wV * 2.35, p_last[1] - wV * 1.30)]
        n = len(pts) - 1
        for i in range(n + 1):
            t = i / n
            if t < 0.68:
                u = t / 0.68
                w = wV * (0.58 + 0.92 * (u ** 1.02))
                wL.append(w * 0.86)
                wR.append(w * 1.22)
            else:
                u = (t - 0.68) / 0.32
                wL.append(wV * (1.29 * (max(0.0, 1.0 - u) ** 0.92) + 0.06))
                wR.append(wV * (1.83 * (max(0.0, 1.0 - u) ** 1.06) + 0.06))
        start_cap = "round"
        end_cap = "point"

    return [_build_ribbon(pts, wL, wR, start_cap, end_cap)]


# ---------------------------------------------------------------------------
# 6. 點 (Dot) & 提 (Rising)
# ---------------------------------------------------------------------------
def _build_dian(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    if s.stype == 2:
        pts = _sample_quad(s.pts[0], s.pts[1], s.pts[2], 10)
    else:
        pts = _sample_line(s.pts[0], s.pts[-1], 8)
    n = len(pts) - 1
    key = style.key
    wL, wR = [], []

    if key == "ming":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.18 + 0.98 * (t ** 0.85))
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "point", "round")]

    elif key == "hei":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.74 + 0.24 * t)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "flat", "flat")]

    elif key == "yuan":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.76 + 0.22 * t)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "round", "round")]

    elif key == "kai":
        for i in range(n + 1):
            t = i / n
            if t < 0.72:
                u = t / 0.72
                w = wV * (0.20 + 1.00 * (u ** 0.88))
            else:
                u = (t - 0.72) / 0.28
                w = wV * (1.20 * (1 - 0.26 * u))
            wL.append(w * 0.90)
            wR.append(w * 1.10)
        return [_build_ribbon(pts, wL, wR, "point", "round")]

    elif key == "li":
        for i in range(n + 1):
            t = i / n
            w = wV * (0.58 + 0.58 * math.sin(math.pi * 0.5 * t))
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "round", "round")]

    return []


def _build_ti(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    if s.stype == 2:
        pts = _sample_quad(s.pts[0], s.pts[1], s.pts[2], 10)
    else:
        pts = _sample_line(s.pts[0], s.pts[-1], 8)
    n = len(pts) - 1
    key = style.key
    wL, wR = [], []
    if key in ("ming", "kai"):
        for i in range(n + 1):
            t = i / n
            w = wV * (1.00 * (max(0.0, 1.0 - t) ** 0.82) + 0.08)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "round", "point")]
    elif key == "hei":
        for i in range(n + 1):
            t = i / n
            w = wH * (1.02 - 0.22 * t)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "flat", "flat")]
    elif key == "yuan":
        for i in range(n + 1):
            t = i / n
            w = wH * (0.98 - 0.16 * t)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "round", "round")]
    else:
        for i in range(n + 1):
            t = i / n
            w = wV * (0.96 - 0.34 * t)
            wL.append(w)
            wR.append(w)
        return [_build_ribbon(pts, wL, wR, "round", "round")]


# ---------------------------------------------------------------------------
# 7. Folded / Bent / Cubic Curves (type 3, 4, 6, 2)
# ---------------------------------------------------------------------------
def _build_bend_or_curve(s: Stroke, style: StyleSpec, wH: float, wV: float) -> List[Contour]:
    key = style.key
    if s.stype == 3:
        bend_r = 30.0 if key in ("yuan", "kai", "li") else 24.0
        pts = _sample_bend(s.pts[0], s.pts[1], s.pts[2], bend_radius=bend_r, n_leg=5, n_arc=10)
    elif s.stype == 4:
        pts = _sample_bend(s.pts[0], s.pts[1], s.pts[2], bend_radius=40.0, n_leg=4, n_arc=12)
    elif s.stype == 6:
        pts = _sample_cubic(s.pts[0], s.pts[1], s.pts[2], s.pts[3], 14)
    elif s.stype == 2:
        pts = _sample_quad(s.pts[0], s.pts[1], s.pts[2], 12)
    else:
        pts = _sample_line(s.pts[0], s.pts[-1], 8)

    n = len(pts) - 1
    tans = _compute_tangents(pts)
    wL, wR = [], []

    for i in range(n + 1):
        t = i / n
        tx, ty = tans[i]
        vert_blend = abs(ty) ** 1.4
        base_w = wH * (1.0 - vert_blend) + wV * vert_blend
        if key == "ming":
            if s.stype in (3, 4) or s.a2 == 5:
                base_w = max(base_w, wH * 1.50)
        elif key == "kai":
            base_w *= (0.92 + 0.16 * abs(2 * t - 1))
        elif key == "li":
            base_w *= (0.95 + 0.10 * abs(2 * t - 1))

        if s.a1 == 7 and t < 0.25:
            base_w *= (0.25 + 0.75 * (t / 0.25))
        if s.a2 == 7 and t > 0.45:
            u = (t - 0.45) / 0.55
            if key in ("ming", "kai"):
                base_w *= (max(0.0, 1.0 - u) ** 0.75 + 0.08)
            elif key == "li":
                base_w *= (1.0 - 0.30 * u)
            else:
                base_w *= (1.0 - 0.20 * u)

        wL.append(base_w)
        wR.append(base_w)

    if key == "yuan":
        sc, ec = "round", "round"
    elif key == "hei":
        sc, ec = "flat", "flat"
    elif key == "li":
        sc = "round" if s.a1 in (0, 1, 12, 22) else "flat"
        ec = "round" if s.a2 in (0, 1, 7, 8) else "flat"
    else:
        sc = "point" if s.a1 == 7 else ("round" if key == "kai" and s.a1 in (0, 12, 22) else "flat")
        ec = "point" if s.a2 == 7 else ("round" if s.a2 in (0, 8) else "flat")

    out = [_build_ribbon(pts, wL, wR, sc, ec)]

    if key == "ming" and s.a1 == 22:
        p0 = pts[0]
        out.append([
            (p0[0] - wV * 0.6, p0[1] - wH * 0.8),
            (p0[0] + wV * 0.45, p0[1] - wV * 0.95),
            (p0[0] + wV * 1.45, p0[1] + wV * 0.25),
            (p0[0] + wV * 0.5, p0[1] + wV * 0.75),
        ])

    if s.a2 in (4, 5):
        tx_e, ty_e = tans[-1]
        out.extend(_build_hook_contour(pts[-1], tx_e, ty_e, s.a2, style, wV, wH))

    return out


# ---------------------------------------------------------------------------
# Coordinate Conversion (0..200 Y-down -> 1000 UPM Y-up CW TrueType Contours)
# ---------------------------------------------------------------------------
def _signed_area(pts: List[Tuple[int, int]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _clean_and_orient_contour(contour: Contour, x_offset: float = 0.0) -> List[Tuple[int, int]]:
    if len(contour) < 3:
        return []
    ipts: List[Tuple[int, int]] = []
    for x, y in contour:
        ix = int(round(x * 5.0 + x_offset))
        iy = int(round(880.0 - y * 5.0))
        if not ipts or (ix != ipts[-1][0] or iy != ipts[-1][1]):
            ipts.append((ix, iy))
    if len(ipts) >= 2 and ipts[0] == ipts[-1]:
        ipts.pop()
    if len(ipts) < 3:
        return []

    cleaned: List[Tuple[int, int]] = []
    m = len(ipts)
    for i in range(m):
        p_prev = ipts[(i - 1) % m]
        p_curr = ipts[i]
        p_next = ipts[(i + 1) % m]
        cross = (p_curr[0] - p_prev[0]) * (p_next[1] - p_curr[1]) - (p_curr[1] - p_prev[1]) * (p_next[0] - p_curr[0])
        if cross != 0:
            cleaned.append(p_curr)
    if len(cleaned) < 3:
        return []

    area = _signed_area(cleaned)
    if abs(area) < 10.0:
        return []
    if area > 0:
        cleaned.reverse()
    return cleaned


def _compute_local_gap_scales(strokes: List[Stroke], base_wH: float, base_wV: float) -> Tuple[float, float]:
    """Measure tightest parallel horizontal and vertical counter gaps to prevent dense strokes from merging."""
    hengs = []
    shus = []
    for s in strokes:
        if len(s.pts) < 2:
            continue
        p0, pe = s.pts[0], s.pts[-1]
        if s.kind == "heng":
            xl, xr = (p0[0], pe[0]) if p0[0] <= pe[0] else (pe[0], p0[0])
            ym = 0.5 * (p0[1] + pe[1])
            if xr - xl >= 14.0:
                hengs.append((xl, xr, ym))
        elif s.kind == "shu":
            yt, yb = (p0[1], pe[1]) if p0[1] <= pe[1] else (pe[1], p0[1])
            xm = 0.5 * (p0[0] + pe[0])
            if yb - yt >= 14.0:
                shus.append((yt, yb, xm))

    min_h_gap = 999.0
    for i in range(len(hengs)):
        xl1, xr1, y1 = hengs[i]
        for j in range(i + 1, len(hengs)):
            xl2, xr2, y2 = hengs[j]
            ov = min(xr1, xr2) - max(xl1, xl2)
            if ov >= 10.0:
                dy = abs(y2 - y1)
                if dy >= 4.0 and dy < min_h_gap:
                    min_h_gap = dy

    min_v_gap = 999.0
    for i in range(len(shus)):
        yt1, yb1, x1 = shus[i]
        for j in range(i + 1, len(shus)):
            yt2, yb2, x2 = shus[j]
            ov = min(yb1, yb2) - max(yt1, yt2)
            if ov >= 10.0:
                dx = abs(x2 - x1)
                if dx >= 4.0 and dx < min_v_gap:
                    min_v_gap = dx

    h_scale = 1.0
    if min_h_gap < 999.0 and base_wH > 0.1:
        max_wh = 0.27 * min_h_gap
        if base_wH > max_wh:
            h_scale = max(0.54, max_wh / base_wH)

    v_scale = 1.0
    if min_v_gap < 999.0 and base_wV > 0.1:
        max_wv = 0.28 * min_v_gap
        if base_wV > max_wv:
            v_scale = max(0.58, max_wv / base_wV)

    return h_scale, v_scale


def generate_glyph_contours(
    raw_strokes: List[Stroke],
    style: StyleSpec,
    is_cjk: bool = True,
    is_ascii: bool = False,
    weight_scale: float = 1.0,
    italic: bool = False,
    anti_collide: bool = False,
) -> List[List[Tuple[int, int]]]:
    if not raw_strokes:
        return []

    strokes = apply_style_frame_transform(raw_strokes, style, is_cjk=is_cjk)
    density = compute_density_scale(strokes, is_ascii=is_ascii) * weight_scale
    zhe_idx = select_li_zhe_stroke(strokes) if (style.key == "li" and is_cjk) else None

    h_gap_scale, v_gap_scale = (
        _compute_local_gap_scales(strokes, style.w_horiz * density, style.w_vert * density)
        if (anti_collide and is_cjk)
        else (1.0, 1.0)
    )

    contours_raw: List[Contour] = []
    for idx, s in enumerate(strokes):
        opt = _optical_width_mult(s)
        wV = max(1.4, style.w_vert * density * opt * v_gap_scale)
        wH = max(1.2, style.w_horiz * density * opt * h_gap_scale)

        if s.kind == "heng":
            cs = _build_heng(s, style, wH, wV, is_zhe_li=(idx == zhe_idx))
        elif s.kind == "shu":
            cs = _build_shu(s, style, wH, wV)
        elif s.kind == "pie":
            cs = _build_pie(s, style, wH, wV)
        elif s.kind == "na":
            cs = _build_na(s, style, wH, wV)
        elif s.kind == "dian":
            cs = _build_dian(s, style, wH, wV)
        elif s.kind == "ti":
            cs = _build_ti(s, style, wH, wV)
        else:
            cs = _build_bend_or_curve(s, style, wH, wV)
        contours_raw.extend(cs)

    if italic:
        contours_raw = [[(x + (100.0 - y) / 8.0, y) for x, y in c] for c in contours_raw]

    ttf_contours: List[List[Tuple[int, int]]] = []
    for c in contours_raw:
        clean = _clean_and_orient_contour(c)
        if clean:
            ttf_contours.append(clean)
    return ttf_contours
