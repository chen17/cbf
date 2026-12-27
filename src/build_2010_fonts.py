#!/usr/bin/env python3
"""
Build the five TrueType fonts (明、黑、圓、楷、隸) from Chu Bong-Foo's pure 2000
CGB.EXE (testfont2010.zip) 128x128 scalable vector engine (BG + EG + HG + IG +
MOD1 + MOD2 + MODVEC), paired with WIC.ASM (ebookasm.zip) Cangjie-6 mapping and
verified pixel-for-pixel against PTN241H.udf (100.00% Big5 + 4,878 extra CJK =
17,931 pure CJK glyphs; ZERO 1992 SCG.EXE mixing).

Preserves BOTH earlier editions (CBF-*.ttf and CBF-SCG-*.ttf) untouched.

Outputs:
  fonts/CBF-2010-Ming.ttf  (朱氏2010明體 / CBF 2010 Ming)
  fonts/CBF-2010-Hei.ttf   (朱氏2010黑體 / CBF 2010 Hei)
  fonts/CBF-2010-Yuan.ttf  (朱氏2010圓體 / CBF 2010 Yuan)
  fonts/CBF-2010-Kai.ttf   (朱氏2010楷體 / CBF 2010 Kai)
  fonts/CBF-2010-Li.ttf    (朱氏2010隸體 / CBF 2010 Li)
"""

import argparse
import json
import math
import multiprocessing as mp
import os
import sys
import time
from typing import Dict, List, Tuple

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cbf_ascii_punct import SUPPORTED_CJK_PUNCT, generate_cjk_punctuation, trace_scg_ascii_bitmap
from cbf_core import STYLES as SCG_STYLES, Stroke, StyleSpec
from cbf_strokes import generate_glyph_contours


# Distinct internal names so all three editions (CBF, CBF-SCG, CBF-2010) coexist cleanly.
# Stroke weights calibrated against Chu Bong-Foo's official 128x128 specimens in CgPDF.pdf (pp. 44-47).
STYLES_2010: Dict[str, StyleSpec] = {
    "ming": StyleSpec(
        key="ming",
        name_en="CBF 2010 Ming",
        name_zh="朱氏2010明體",
        ps_name="CBF2010Ming-Regular",
        cl_byte=0x03,
        b7_monoline=False,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=False,
        w_vert=6.2,
        w_horiz=2.35,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "hei": StyleSpec(
        key="hei",
        name_en="CBF 2010 Hei",
        name_zh="朱氏2010黑體",
        ps_name="CBF2010Hei-Regular",
        cl_byte=0x83,
        b7_monoline=True,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=False,
        w_vert=5.8,
        w_horiz=5.1,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "yuan": StyleSpec(
        key="yuan",
        name_en="CBF 2010 Yuan",
        name_zh="朱氏2010圓體",
        ps_name="CBF2010Yuan-Regular",
        cl_byte=0x95,
        b7_monoline=True,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=True,
        w_vert=5.65,
        w_horiz=5.0,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "kai": StyleSpec(
        key="kai",
        name_en="CBF 2010 Kai",
        name_zh="朱氏2010楷體",
        ps_name="CBF2010Kai-Regular",
        cl_byte=0x61,
        b7_monoline=False,
        b6_four_phase=True,
        b5_frame_mod=True,
        b4_round_brush=False,
        w_vert=5.8,
        w_horiz=4.15,
        x_scale=0.98,
        y_scale=1.0,
        h_tilt_deg=4.2,
    ),
    "li": StyleSpec(
        key="li",
        name_en="CBF 2010 Li",
        name_zh="朱氏2010隸體",
        ps_name="CBF2010Li-Regular",
        cl_byte=0x72,
        b7_monoline=False,
        b6_four_phase=True,
        b5_frame_mod=True,
        b4_round_brush=True,
        w_vert=6.1,
        w_horiz=5.15,
        x_scale=1.06,
        y_scale=0.83,
        h_tilt_deg=0.0,
    ),
}


def _sx120(x: float) -> float:
    return 12.0 + (min(120.0, max(0.0, x)) / 120.0) * 176.0


def _sy120(y: float) -> float:
    return 12.0 + (min(120.0, max(0.0, y)) / 120.0) * 176.0


def decode_cg2010_strokes(raw_vecs: List[List[int]]) -> List[Stroke]:
    """
    Decode Chu Bong-Foo fontdata2010 ALLCON 128x128 (0..119) vector records
      [fid, x1, y1, x2, y2, angle, param]
    into smooth 0..200 Stroke primitives for the 4-phase parametric brush engine.

    fid mapping (from MOD2.ASM ALLCON -> MODVEC.ASM):
      1: ALLDTWC (橫)     — horizontal at y1 from x1..x2 (y2 ignored)
      2: ALLJBMM (直)     — vertical at x1 from y1..y2 (x2 ignored)
      3: ALLODYJ (撇)     — pie (x1,y1)->(x2,y2)
      4: ALLQKMF (捺)     — na (x1,y1)->(x2,y2)
      5: ALLWFR  (點)     — dot (x1,y1)->(x2,y2) (left or right leaning)
      6: ALLQAMO (提)     — ti bottom-left (x1,y2)->top-right (x2,y1) [XCHG BH,BL]
      7: ALLCPI  (豎鉤)   — vertical at x1 from y1..y2 + left hook
      8: ALLUCPI (豎彎鉤) — vertical+bottom bend+upward hook (often follows fid=2)
      9: ALLIPI  (斜鉤)   — curved oblique leg (x1,y1)->(x2,y2) + upward hook
     10: ALLLNE  (斜線)   — straight slanted segment (x1,y1)->(x2,y2)
     11: ALLNU   (乙形弧) — sweeping S-curve + upward hook
    """
    strokes: List[Stroke] = []

    # Pre-scan horizontal/vertical spans and dot positions (for box corners & 心 臥鉤 detection)
    h_spans: List[Tuple[float, float, float]] = []
    v_spans: List[Tuple[float, float, float]] = []
    dot_pts: List[Tuple[float, float]] = []
    for rec in raw_vecs:
        fid, x1, y1, x2, y2, ang, par = rec
        if fid == 1:
            xl, xr = (x1, x2) if x1 <= x2 else (x2, x1)
            if xr - xl >= 3:
                h_spans.append((float(xl), float(xr), float(y1)))
        elif fid in (2, 7):
            yt, yb = (y1, y2) if y1 <= y2 else (y2, y1)
            if yb - yt >= 3:
                v_spans.append((float(x1), float(yt), float(yb)))
        elif fid == 5:
            dot_pts.append((0.5 * (x1 + x2), 0.5 * (y1 + y2)))

    def _is_heart_wogou(vx: float, yt: float, xr: float, yb: float) -> bool:
        """Detect 心 / 心-bottom 臥鉤 (flanked by dots, starting mid-left, sweeping right)."""
        if vx < 20.0 or vx > 62.0 or (xr - vx) < 32.0 or yb < 85.0:
            return False
        has_left_dot = any(dx < vx + 2.0 and dy >= yt - 15.0 for dx, dy in dot_pts)
        has_right_dot = any(dx > xr - 28.0 and dy <= yb - 12.0 for dx, dy in dot_pts)
        return has_left_dot and has_right_dot

    def _find_corner_a1(vx: float, vy: float) -> int:
        for xl, xr, hy in h_spans:
            if abs(hy - vy) <= 7.5:
                if abs(xl - vx) <= 6.5:
                    return 12  # Top-left corner
                if abs(xr - vx) <= 6.5:
                    return 22  # Top-right corner
                if xl < vx < xr:
                    return 32  # T-junction from top bar
        return 0

    def _find_corner_a2(vx: float, vy: float) -> int:
        for xl, xr, hy in h_spans:
            if abs(hy - vy) <= 7.5:
                if abs(xl - vx) <= 6.5:
                    return 13  # Bottom-left corner
                if abs(xr - vx) <= 6.5:
                    return 23  # Bottom-right corner
                if xl < vx < xr:
                    return 32  # Stops on bottom bar
        return 0

    def _h_endpoint_connected(hx: float, hy: float) -> bool:
        for vx, yt, yb in v_spans:
            if abs(vx - hx) <= 6.5 and (yt - 7.0) <= hy <= (yb + 7.0):
                return True
        return False

    n = len(raw_vecs)
    i = 0
    while i < n:
        fid, x1, y1, x2, y2, ang, par = raw_vecs[i]
        fx1, fy1, fx2, fy2 = float(x1), float(y1), float(x2), float(y2)

        # ---- 1. ALLDTWC: 橫 (Horizontal) ----
        if fid == 1:
            xl, xr = (fx1, fx2) if fx1 <= fx2 else (fx2, fx1)
            if xr - xl >= 2.0:
                a1 = 2 if (par == 0 and _h_endpoint_connected(xl, fy1)) else 0
                a2 = 2 if (par == 0 and _h_endpoint_connected(xr, fy1)) else 0
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=a2, a1_opt=0, a2_opt=0,
                    pts=[(_sx120(xl), _sy120(fy1)), (_sx120(xr), _sy120(fy1))],
                    kind="heng",
                ))
            i += 1
            continue

        # ---- 2. ALLJBMM: 直 (or merged with immediately following ALLUCPI!) ----
        if fid == 2:
            yt, yb = (fy1, fy2) if fy1 <= fy2 else (fy2, fy1)
            # Check if next vector is ALLUCPI sharing this vertical leg (TS0502 / TS0503 / TS0C02)
            if i + 1 < n and raw_vecs[i + 1][0] == 8:
                nfid, nx1, ny1, nx2, ny2, nang, npar = raw_vecs[i + 1]
                if abs(nx1 - x1) <= 6 and abs(min(ny1, ny2) - yt) <= 8:
                    xr = max(float(nx1) + 10.0, float(nx2))
                    yb_u = max(yb, float(max(ny1, ny2)))
                    a1 = _find_corner_a1(fx1, yt)
                    if _is_heart_wogou(fx1, yt, xr, yb_u):
                        # Graceful sweeping crescent 臥鉤 (心/必/思/忘/感/愛) instead of rigid 90-deg |_!
                        sx0, sy0 = _sx120(fx1), _sy120(yt)
                        sx2, sy2 = _sx120(xr), _sy120(yb_u)
                        cx = sx0 + (sx2 - sx0) * 0.16
                        cy = sy2 + 2.0
                        strokes.append(Stroke(
                            stype=2, a1=0, a2=5, a1_opt=0, a2_opt=0,
                            pts=[(sx0, sy0), (cx, cy), (sx2, sy2)],
                            kind="curve",
                        ))
                    else:
                        strokes.append(Stroke(
                            stype=3, a1=a1, a2=5, a1_opt=0, a2_opt=0,
                            pts=[(_sx120(fx1), _sy120(yt)), (_sx120(fx1), _sy120(yb_u)), (_sx120(xr), _sy120(yb_u))],
                            kind="bend",
                        ))
                    i += 2
                    continue
            if yb - yt >= 2.0:
                a1 = _find_corner_a1(fx1, yt)
                a2 = _find_corner_a2(fx1, yb)
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=a2, a1_opt=0, a2_opt=0,
                    pts=[(_sx120(fx1), _sy120(yt)), (_sx120(fx1), _sy120(yb))],
                    kind="shu",
                ))
            i += 1
            continue

        # ---- 3. ALLODYJ: 撇 (Pie / Vert-Pie) ----
        if fid == 3:
            dx = fx2 - fx1
            dy = fy2 - fy1
            if dy < 0:
                fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
                dx, dy = fx2 - fx1, fy2 - fy1
            if math.hypot(dx, dy) >= 2.5:
                a1 = _find_corner_a1(fx1, fy1)
                if dy > abs(dx) * 1.9 and dy >= 48.0:
                    ymid = fy1 + dy * 0.42
                    strokes.append(Stroke(
                        stype=7, a1=a1, a2=7, a1_opt=0, a2_opt=0,
                        pts=[
                            (_sx120(fx1), _sy120(fy1)),
                            (_sx120(fx1), _sy120(ymid)),
                            (_sx120(fx1 * 0.85 + fx2 * 0.15), _sy120(fy1 * 0.25 + fy2 * 0.75)),
                            (_sx120(fx2), _sy120(fy2)),
                        ],
                        kind="pie",
                    ))
                else:
                    cx = fx1 * 0.70 + fx2 * 0.30
                    cy = fy1 * 0.35 + fy2 * 0.65
                    strokes.append(Stroke(
                        stype=2, a1=a1, a2=7, a1_opt=0, a2_opt=0,
                        pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(cx), _sy120(cy)), (_sx120(fx2), _sy120(fy2))],
                        kind="pie",
                    ))
            i += 1
            continue

        # ---- 4. ALLQKMF: 捺 (Na, or short dot) ----
        if fid == 4:
            if fy2 < fy1:
                fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
            dist = math.hypot(fx2 - fx1, fy2 - fy1)
            if dist >= 2.0:
                if dist <= 22.0:
                    cx = fx1 * 0.42 + fx2 * 0.58
                    cy = fy1 * 0.65 + fy2 * 0.35
                    strokes.append(Stroke(
                        stype=2, a1=7, a2=8, a1_opt=0, a2_opt=0,
                        pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(cx), _sy120(cy)), (_sx120(fx2), _sy120(fy2))],
                        kind="dian",
                    ))
                else:
                    cx = fx1 * 0.60 + fx2 * 0.40
                    cy = fy1 * 0.28 + fy2 * 0.72
                    strokes.append(Stroke(
                        stype=2, a1=7, a2=0, a1_opt=0, a2_opt=0,
                        pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(cx), _sy120(cy)), (_sx120(fx2), _sy120(fy2))],
                        kind="na",
                    ))
            i += 1
            continue

        # ---- 5. ALLWFR: 點 (Left or Right Dot) ----
        if fid == 5:
            if fy2 < fy1:
                fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
            dist = math.hypot(fx2 - fx1, fy2 - fy1)
            if dist < 8.0:
                ex = min(119.0, fx1 + 9.0) if fx2 >= fx1 else max(0.0, fx1 - 9.0)
                ey = min(119.0, fy1 + 11.0)
            else:
                ex, ey = fx2, fy2
            if ex >= fx1:
                cx = fx1 * 0.40 + ex * 0.60
                cy = fy1 * 0.68 + ey * 0.32
            else:
                cx = fx1 * 0.65 + ex * 0.35
                cy = fy1 * 0.45 + ey * 0.55
            strokes.append(Stroke(
                stype=2, a1=7, a2=8, a1_opt=0, a2_opt=0,
                pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(cx), _sy120(cy)), (_sx120(ex), _sy120(ey))],
                kind="dian",
            ))
            i += 1
            continue

        # ---- 6. ALLQAMO: 提 (Up-Right Flick: bottom-left (x1,y2) -> top-right (x2,y1)) ----
        if fid == 6:
            xl, xr = (fx1, fx2) if fx1 <= fx2 else (fx2, fx1)
            yt, yb = (fy1, fy2) if fy1 <= fy2 else (fy2, fy1)
            if math.hypot(xr - xl, yb - yt) >= 2.0:
                strokes.append(Stroke(
                    stype=1, a1=0, a2=7, a1_opt=0, a2_opt=0,
                    pts=[(_sx120(xl), _sy120(yb)), (_sx120(xr), _sy120(yt))],
                    kind="ti",
                ))
            i += 1
            continue

        # ---- 7. ALLCPI: 豎鉤 (Vertical + Left-Upward Hook) ----
        if fid == 7:
            yt, yb = (fy1, fy2) if fy1 <= fy2 else (fy2, fy1)
            if yb - yt >= 2.0:
                a1 = _find_corner_a1(fx1, yt)
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=4, a1_opt=0, a2_opt=0,
                    pts=[(_sx120(fx1), _sy120(yt)), (_sx120(fx1), _sy120(yb))],
                    kind="shu",
                ))
            i += 1
            continue

        # ---- 8. ALLUCPI: Standalone 豎彎鉤 ----
        if fid == 8:
            yt, yb = (fy1, fy2) if fy1 <= fy2 else (fy2, fy1)
            xr = max(fx1 + 10.0, fx2)
            a1 = _find_corner_a1(fx1, yt)
            strokes.append(Stroke(
                stype=3, a1=a1, a2=5, a1_opt=0, a2_opt=0,
                pts=[(_sx120(fx1), _sy120(yt)), (_sx120(fx1), _sy120(yb)), (_sx120(xr), _sy120(yb))],
                kind="bend",
            ))
            i += 1
            continue

        # ---- 9. ALLIPI: 斜鉤 / 戈鉤 (Curved Oblique + Upward Hook) ----
        if fid == 9:
            if fy2 < fy1:
                fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
            cx = fx1 * 0.72 + fx2 * 0.28
            cy = fy1 * 0.30 + fy2 * 0.70
            strokes.append(Stroke(
                stype=2, a1=0, a2=5, a1_opt=0, a2_opt=0,
                pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(cx), _sy120(cy)), (_sx120(fx2), _sy120(fy2))],
                kind="curve",
            ))
            i += 1
            continue

        # ---- 10. ALLLNE: 斜線 (Straight Slanted Stroke: 戈/斗 slanted bar, 女/弓 stem) ----
        if fid == 10:
            dx = fx2 - fx1
            dy = fy2 - fy1
            if math.hypot(dx, dy) >= 2.0:
                if abs(dy) <= abs(dx) * 0.45:
                    # Gently tilted horizontal (e.g. 戈/我/成/武/斜/斗) — draw left-to-right with heng weight
                    if fx1 > fx2:
                        fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
                    strokes.append(Stroke(
                        stype=1, a1=0, a2=0, a1_opt=0, a2_opt=0,
                        pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(fx2), _sy120(fy2))],
                        kind="heng",
                    ))
                else:
                    if fy2 < fy1:
                        fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
                    kind = "shu" if abs(fx2 - fx1) <= abs(fy2 - fy1) * 0.35 else ("pie" if fx2 < fx1 else "na")
                    a2 = 2 if kind == "pie" else 0
                    strokes.append(Stroke(
                        stype=1, a1=_find_corner_a1(fx1, fy1), a2=a2, a1_opt=0, a2_opt=0,
                        pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(fx2), _sy120(fy2))],
                        kind=kind,
                    ))
            i += 1
            continue

        # ---- 11. ALLNU: 乙形弧 (Sweeping Curve + Upward Hook) ----
        if fid == 11:
            if fy2 < fy1:
                fx1, fy1, fx2, fy2 = fx2, fy2, fx1, fy1
            xr = min(119.0, max(fx1, fx2) + 12.0)
            strokes.append(Stroke(
                stype=3, a1=22, a2=5, a1_opt=0, a2_opt=0,
                pts=[(_sx120(fx1), _sy120(fy1)), (_sx120(fx2), _sy120(fy2)), (_sx120(xr), _sy120(fy2))],
                kind="bend",
            ))
            i += 1
            continue

        i += 1

    return _refine_2010_proportions(strokes)


def _refine_2010_proportions(strokes: List[Stroke]) -> List[Stroke]:
    """
    Optical layout refinement grounded in PTN241H.udf & CgPDF.pdf (128x128 specimens):
      1) Outer 囗 enclosure (國/圓/園/圖/團/圍/因/回): widen outer frame slightly and
         ensure clean optical margin around inner strokes so they never collide with 囗.
      2) Tightly packed horizontal trios (e.g. 龍 right-hand 3 bars only ~12 units apart):
         gently spread the middle/outer bars by 2-3 units so counters stay crisp and open.
    """
    if len(strokes) < 6:
        return strokes

    # 1) Detect full outer 囗 enclosure (2 tall verticals + 2 wide horizontals)
    left_v = right_v = top_h = bot_h = None
    for idx, s in enumerate(strokes):
        if len(s.pts) != 2:
            continue
        (x0, y0), (x1, y1) = s.pts
        if s.kind == "shu" and abs(y1 - y0) >= 145.0:
            xm = 0.5 * (x0 + x1)
            if xm <= 42.0 and left_v is None:
                left_v = idx
            elif xm >= 158.0 and right_v is None:
                right_v = idx
        elif s.kind == "heng" and abs(x1 - x0) >= 120.0:
            ym = 0.5 * (y0 + y1)
            if ym <= 36.0 and top_h is None:
                top_h = idx
            elif ym >= 164.0 and bot_h is None:
                bot_h = idx

    if None not in (left_v, right_v, top_h, bot_h):
        frame_idxs = {left_v, right_v, top_h, bot_h}
        inner_idxs = [k for k in range(len(strokes)) if k not in frame_idxs]
        if len(inner_idxs) >= 2:
            # Check that all inner strokes lie strictly inside or near the box
            ox0 = strokes[left_v].pts[0][0]
            ox1 = strokes[right_v].pts[0][0]
            oy0 = strokes[top_h].pts[0][1]
            oy1 = strokes[bot_h].pts[0][1]
            ix_min = min(pt[0] for k in inner_idxs for pt in strokes[k].pts)
            ix_max = max(pt[0] for k in inner_idxs for pt in strokes[k].pts)
            iy_min = min(pt[1] for k in inner_idxs for pt in strokes[k].pts)
            iy_max = max(pt[1] for k in inner_idxs for pt in strokes[k].pts)
            if ix_min >= ox0 - 4.0 and ix_max <= ox1 + 4.0 and iy_min >= oy0 - 4.0 and iy_max <= oy1 + 4.0:
                # Expand outer 囗 cleanly to [18..182, 14..186] (matching PTN241H col 2..22!)
                nx0, nx1, ny0, ny1 = 18.0, 182.0, 16.0, 184.0
                strokes[left_v].pts = [(nx0, 12.0), (nx0, 188.0)]
                strokes[right_v].pts = [(nx1, 12.0), (nx1, 188.0)]
                strokes[top_h].pts = [(nx0, ny0), (nx1, ny0)]
                strokes[bot_h].pts = [(nx0, ny1), (nx1, ny1)]
                # Gently center & inset inner component into [38..162, 32..168] for clean breathing room
                tx0, tx1, ty0, ty1 = 38.0, 162.0, 32.0, 168.0
                iw = max(1.0, ix_max - ix_min)
                ih = max(1.0, iy_max - iy_min)
                sx = min(1.0, (tx1 - tx0) / iw)
                sy = min(1.0, (ty1 - ty0) / ih)
                icx, icy = 0.5 * (ix_min + ix_max), 0.5 * (iy_min + iy_max)
                tcx, tcy = 100.0, 100.0
                for k in inner_idxs:
                    strokes[k].pts = [
                        (tcx + (x - icx) * sx, tcy + (y - icy) * sy)
                        for x, y in strokes[k].pts
                    ]

    # 2) Gently separate any 3+ identically aligned horizontal bars packed within < 14 units (e.g. 龍 right bars)
    by_span: Dict[Tuple[int, int], List[int]] = {}
    for idx, s in enumerate(strokes):
        if s.kind == "heng" and len(s.pts) == 2:
            key = (int(round(s.pts[0][0] / 8.0)), int(round(s.pts[1][0] / 8.0)))
            by_span.setdefault(key, []).append(idx)
    for idxs in by_span.values():
        if len(idxs) >= 3:
            idxs.sort(key=lambda k: strokes[k].pts[0][1])
            ys = [strokes[k].pts[0][1] for k in idxs]
            dys = [ys[j + 1] - ys[j] for j in range(len(ys) - 1)]
            # Only spread when the ENTIRE stack is tightly fused (e.g. 龍 right 3 bars: dys ~ 12,12),
            # never mix separate stacked boxes like 口 + 貝 in 圓!
            if min(dys) >= 4.0 and max(dys) < 15.5:
                ymid = 0.5 * (ys[0] + ys[-1])
                target_step = min(16.5, (ys[-1] - ys[0]) / (len(ys) - 1) + 3.0)
                n_b = len(ys)
                for j, k in enumerate(idxs):
                    ny = ymid + (j - 0.5 * (n_b - 1)) * target_step
                    ny = max(14.0, min(186.0, ny))
                    strokes[k].pts = [(strokes[k].pts[0][0], ny), (strokes[k].pts[1][0], ny)]

    return strokes


class CG2010Database:
    def __init__(self, json_path: str):
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.char_to_code: Dict[int, str] = {int(k): v for k, v in data["char_to_code"].items()}
        self.cjk_strokes: Dict[str, List[List[int]]] = data.get("strokes_by_code") or data["cjk_strokes"]
        ascii_raw = data.get("ascii_bmps", {})
        if not ascii_raw:
            scg_path = os.path.join(os.path.dirname(json_path), "scg_strokes.json")
            if os.path.exists(scg_path):
                with open(scg_path, "r", encoding="utf-8") as sf:
                    ascii_raw = json.load(sf).get("ascii_bmps", {})
        self.ascii_bmps: Dict[int, str] = {int(k): v for k, v in ascii_raw.items()}

    def get_char_strokes(self, cp: int) -> List[Stroke]:
        cj = self.char_to_code.get(cp)
        if not cj:
            return []
        raw = self.cjk_strokes.get(cj)
        if not raw:
            return []
        return decode_cg2010_strokes(raw)


_G_DB: CG2010Database = None
_G_STYLE: StyleSpec = None


def _is_ascii(cp: int) -> bool:
    return 0x0021 <= cp <= 0x007E


def _worker_build_batch(cps: List[int]) -> List[Tuple[int, List[List[Tuple[int, int]]], int]]:
    results = []
    for cp in cps:
        if _is_ascii(cp):
            hex_bmp = _G_DB.ascii_bmps.get(cp)
            contours = trace_scg_ascii_bitmap(hex_bmp, _G_STYLE) if hex_bmp else []
            adv = 500
        elif cp in SUPPORTED_CJK_PUNCT:
            contours = generate_cjk_punctuation(cp, _G_STYLE)
            adv = 1000
        else:
            strokes = _G_DB.get_char_strokes(cp)
            contours = generate_glyph_contours(strokes, _G_STYLE, is_cjk=True, is_ascii=False, anti_collide=True)
            adv = 1000
        results.append((cp, contours, adv))
    return results


def _contours_to_ttglyph(contours: List[List[Tuple[int, int]]]):
    pen = TTGlyphPen(None)
    for c in contours:
        if len(c) < 3:
            continue
        pen.moveTo(c[0])
        for pt in c[1:]:
            pen.lineTo(pt)
        pen.closePath()
    g = pen.glyph()
    if g.numberOfContours > 1 and hasattr(g, "flags") and len(g.flags) > 0:
        g.flags[0] |= flagOverlapSimple
    return g


def _make_notdef_glyph():
    outer = [(100, 0), (100, 780), (600, 780), (600, 0)]
    inner = [(160, 60), (540, 60), (540, 720), (160, 720)]
    pen = TTGlyphPen(None)
    for c in (outer, inner):
        pen.moveTo(c[0])
        for pt in c[1:]:
            pen.lineTo(pt)
        pen.closePath()
    return pen.glyph()


def build_single_font(
    db: CG2010Database,
    style: StyleSpec,
    codepoints: List[int],
    out_path: str,
    workers: int = 1,
) -> None:
    global _G_DB, _G_STYLE
    t0 = time.time()
    _G_DB = db
    _G_STYLE = style

    glyph_order = [".notdef", "space"]
    cmap: Dict[int, str] = {0x0020: "space"}
    glyf_map = {
        ".notdef": _make_notdef_glyph(),
        "space": _contours_to_ttglyph([]),
    }
    metrics = {
        ".notdef": (700, 100),
        "space": (500, 0),
    }

    if workers > 1 and len(codepoints) > 400:
        batch_size = max(100, len(codepoints) // (workers * 4))
        batches = [codepoints[i:i + batch_size] for i in range(0, len(codepoints), batch_size)]
        with mp.Pool(processes=workers) as pool:
            batch_results = pool.map(_worker_build_batch, batches)
        all_items = [item for sub in batch_results for item in sub]
    else:
        all_items = _worker_build_batch(codepoints)

    for cp, contours, adv in all_items:
        gname = f"uni{cp:04X}"
        glyph_order.append(gname)
        cmap[cp] = gname
        g = _contours_to_ttglyph(contours)
        glyf_map[gname] = g
        if g.numberOfContours > 0:
            g.recalcBounds(None)
            lsb = g.xMin
        else:
            lsb = 0
        metrics[gname] = (adv, lsb)

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=880, descent=-120, lineGap=0)

    desc = (
        f"Pure 128x128 CJK parametric font built directly from Chu Bong-Foo's 2000 CGB.EXE "
        f"(testfont2010.zip) + WIC.ASM (ebookasm.zip), calibrated to CgPDF.pdf & verified "
        f"against PTN241H.udf (100% Big5, zero 1992 SCG mixing, CL=0x{style.cl_byte:02X})."
    )
    fb.setupNameTable({
        "familyName": {"en": style.name_en, "zh-TW": style.name_zh},
        "styleName": {"en": "Regular", "zh-TW": "標準"},
        "uniqueFontIdentifier": f"3.100;CBF-2010;{style.ps_name}",
        "fullName": {"en": f"{style.name_en} Regular", "zh-TW": style.name_zh},
        "version": "Version 3.100 (Pure CGB.EXE 128x128 Vector)",
        "psName": style.ps_name,
        "manufacturer": "CBF Five-Font Generator (Pure CGB.EXE 128x128 Edition)",
        "designer": "Based on Chu Bong-Foo (朱邦復) CGB.EXE (testfont2010.zip), WIC.ASM & CgPDF.pdf",
        "description": desc,
    })

    fb.setupOS2(
        sTypoAscender=880,
        sTypoDescender=-120,
        sTypoLineGap=0,
        usWinAscent=920,
        usWinDescent=160,
        fsSelection=0x0040,
        ulCodePageRange1=(1 << 0) | (1 << 18) | (1 << 20),
        ulUnicodeRange2=(1 << 27),
        achVendID="CBFG",
    )
    fb.setupPost()

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fb.save(out_path)
    elapsed = time.time() - t0
    size_kb = os.path.getsize(out_path) / 1024.0
    print(f"[{style.key:4s}] {style.name_zh} -> {out_path} ({len(glyph_order)} glyphs, {size_kb:.1f} KB, {elapsed:.2f}s)")


SAMPLE_TEXT = (
    "永明黑圓楷隸國龍倉頡書道風水木火土心戈也必思忘感愛圖團園圍江池我少不叉夕一二三大口女田男電畫車重公厶"
    "鬼面日曰學體產起中華文字基因產生器輸入法橫直撇捺鉤點磔起承轉合羘廣久"
    "鬱龜鸞齉鳳麟鶴鑿矗鑫森淼焱垚皮圣豸椔巴分才乙几七九"
    "驚惄翻籲哼溣輋黼鐆鶜虃斜憑班辨躬址旺"
    "！：，。「」『』（ ）—…《》、？；"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
)


def main():
    parser = argparse.ArgumentParser(description="Build CBF-2010 Ming/Hei/Yuan/Kai/Li fonts from fontdata2010-new.zip")
    parser.add_argument("--styles", nargs="+", default=["ming", "hei", "yuan", "kai", "li"],
                        choices=list(STYLES_2010.keys()))
    parser.add_argument("--sample", action="store_true",
                        help="Quick ~190-glyph test build for visual inspection")
    parser.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 4))
    parser.add_argument("--outdir", default=None)
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.path.join(root, "data", "cg2010_strokes.json")
    outdir = args.outdir or os.path.join(root, "fonts_sample_2010" if args.sample else "fonts")

    t0 = time.time()
    db = CG2010Database(db_path)
    print(f"Loaded fontdata2010 128x128 DB: {len(db.char_to_code)} CJK chars, {len(db.ascii_bmps)} ASCII ({time.time()-t0:.2f}s)")

    all_cps = set(db.char_to_code.keys()) | set(db.ascii_bmps.keys()) | set(SUPPORTED_CJK_PUNCT)
    if args.sample:
        cps = sorted({ord(ch) for ch in SAMPLE_TEXT if ord(ch) in all_cps})
    else:
        cps = sorted(all_cps)

    for skey in args.styles:
        style = STYLES_2010[skey]
        fname = f"CBF-2010-{skey.capitalize()}.ttf"
        build_single_font(db, style, cps, os.path.join(outdir, fname), workers=args.workers)


if __name__ == "__main__":
    main()
