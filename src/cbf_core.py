#!/usr/bin/env python3
"""
CBF Chinese Character Generator Core — SCG.EXE Vector Edition

Drives the five-font generator directly from Chu Bong-Foo's actual 1992 SCG.EXE
(http://cbflabs.com/down/show.php?id=62&down=1) vector strokes extracted via
src/scg_extract.c (18,589 CJK characters, 99.99% Big5 coverage, + 94 SCG ASCII).

Implements the Book 《倉頡輸入法與中文字形產生器》 specifications:
  - Section 10.2: CL 4-bit style register (b7: 橫直等粗, b6: 四段筆形, b5: 外框變, b4: 圓筆)
  - Section 10.6: 6+1 stroke primitives (橫、直、撇、捺、鉤、點 + 隸書每字最多一磔)
  - Section 7.3: Optical stroke-density thinning for high-stroke-count characters
"""

import json
import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class StyleSpec:
    key: str
    name_en: str
    name_zh: str
    ps_name: str
    cl_byte: int
    b7_monoline: bool     # 橫直等粗
    b6_four_phase: bool   # 四段筆形 (起、承、轉、合)
    b5_frame_mod: bool    # 外框變
    b4_round_brush: bool  # 圓筆
    w_vert: float         # Base half-width for vertical strokes (in 0..200 space)
    w_horiz: float        # Base half-width for horizontal strokes (in 0..200 space)
    x_scale: float = 1.0
    y_scale: float = 1.0
    h_tilt_deg: float = 0.0


STYLES: Dict[str, StyleSpec] = {
    "ming": StyleSpec(
        key="ming",
        name_en="CBF SCG Ming",
        name_zh="朱氏小字庫明體",
        ps_name="CBFSCGMing-Regular",
        cl_byte=0x03,       # CL=3 中明 (b7=0, b6=0, b5=0, b4=0)
        b7_monoline=False,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=False,
        w_vert=7.5,
        w_horiz=2.75,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "hei": StyleSpec(
        key="hei",
        name_en="CBF SCG Hei",
        name_zh="朱氏小字庫黑體",
        ps_name="CBFSCGHei-Regular",
        cl_byte=0x83,       # CL=131 中黑 (b7=1, b6=0, b5=0, b4=0)
        b7_monoline=True,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=False,
        w_vert=7.4,
        w_horiz=6.55,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "yuan": StyleSpec(
        key="yuan",
        name_en="CBF SCG Yuan",
        name_zh="朱氏小字庫圓體",
        ps_name="CBFSCGYuan-Regular",
        cl_byte=0x95,       # CL=149 中圓 (b7=1, b6=0, b5=0, b4=1)
        b7_monoline=True,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=True,
        w_vert=7.15,
        w_horiz=6.45,
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "kai": StyleSpec(
        key="kai",
        name_en="CBF SCG Kai",
        name_zh="朱氏小字庫楷體",
        ps_name="CBFSCGKai-Regular",
        cl_byte=0x61,       # b7=0, b6=1 (四段筆形), b5=1 (外鬆內緊), b4=0 (中偏鋒)
        b7_monoline=False,
        b6_four_phase=True,
        b5_frame_mod=True,
        b4_round_brush=False,
        w_vert=7.0,
        w_horiz=4.85,
        x_scale=0.98,
        y_scale=1.0,
        h_tilt_deg=4.2,     # 橫畫斜向上 (抗肩)
    ),
    "li": StyleSpec(
        key="li",
        name_en="CBF SCG Li",
        name_zh="朱氏小字庫隸體",
        ps_name="CBFSCGLi-Regular",
        cl_byte=0x72,       # b7=0, b6=1 (四段筆形), b5=1 (扁方寬博), b4=1 (圓隸藏鋒)
        b7_monoline=False,
        b6_four_phase=True,
        b5_frame_mod=True,
        b4_round_brush=True,
        w_vert=7.4,
        w_horiz=6.45,
        x_scale=1.06,       # 扁方寬博
        y_scale=0.83,
        h_tilt_deg=0.0,
    ),
}


@dataclass
class Stroke:
    stype: int                        # 1=line, 2=quad, 3=bend, 6=cubic, 7=vert-pie
    a1: int                           # Start cap: 0=open, 2=conn, 7=point, 12=TL, 22=TR, 32=T-conn
    a2: int                           # End cap: 0=open, 2=conn, 4=L-hook, 5=U-hook, 7=taper, 8=dot, 13=BL, 23=BR
    a1_opt: int                       # Optical thickness hint
    a2_opt: int
    pts: List[Tuple[float, float]]    # Control points in 0..200 space
    kind: str = "other"               # heng, shu, pie, na, dian, ti, bend, curve


# ---------------------------------------------------------------------------
# SCG.EXE 24x24 MO24 CHANGA Stroke Decoder -> Smooth 0..200 Vector Strokes
# ---------------------------------------------------------------------------
def _sx(x: float) -> float:
    return 12.0 + (min(23.0, max(0.0, x)) / 22.0) * 176.0


def _sy(y: float) -> float:
    return 12.0 + (min(23.0, max(0.0, y)) / 23.0) * 176.0


def decode_scg_strokes(raw_recs: List[List[int]]) -> List[Stroke]:
    """
    Convert raw SCG.EXE MO24 CHANGA intercept records
      [ret_ip, x1, y1, x2, y2, dh, parent_ip]
    into clean, continuous 0..200 vector Stroke primitives with exact
    open/connected/corner/hook flags.
    """
    strokes: List[Stroke] = []

    # First pass: collect horizontal spans for automatic box-corner tagging on verticals
    h_spans: List[Tuple[float, float, float]] = []  # (x_left, x_right, y) in SCG coords
    for rec in raw_recs:
        ret_ip, x1, y1, x2, y2, dh, par = rec
        if ret_ip == 0x1F87:  # DTWC horizontal
            xl, xr = (x1, x2) if x1 <= x2 else (x2, x1)
            h_spans.append((float(xl), float(xr), float(y1)))

    def _find_corner_a1(vx: float, vy: float) -> int:
        for xl, xr, hy in h_spans:
            if abs(hy - vy) <= 1.5:
                if abs(xl - vx) <= 1.2:
                    return 12  # Top-left corner
                if abs(xr - vx) <= 1.2:
                    return 22  # Top-right corner
                if xl < vx < xr:
                    return 32  # T-junction from top bar
        return 0

    def _find_corner_a2(vx: float, vy: float) -> int:
        for xl, xr, hy in h_spans:
            if abs(hy - vy) <= 1.5:
                if abs(xl - vx) <= 1.2:
                    return 13  # Bottom-left corner
                if abs(xr - vx) <= 1.2:
                    return 23  # Bottom-right corner
                if xl < vx < xr:
                    return 32  # Stops on bottom bar
        return 0

    for raw_idx, rec in enumerate(raw_recs):
        ret_ip, x1, y1, x2, y2, dh, par = rec
        fx1, fy1, fx2, fy2 = float(x1), float(y1), float(x2), float(y2)

        # ---- 1. DTWC (0x1F87): 橫 (Horizontal) ----
        if ret_ip == 0x1F87:
            xl, xr = (fx1, fx2) if fx1 <= fx2 else (fx2, fx1)
            if xr - xl < 0.5:
                continue
            connected = (dh & 0x02) != 0
            a1 = 2 if connected else 0
            a2 = 2 if connected else 0
            strokes.append(Stroke(
                stype=1, a1=a1, a2=a2, a1_opt=0, a2_opt=0,
                pts=[(_sx(xl), _sy(fy1)), (_sx(xr), _sy(fy1))],
                kind="heng",
            ))

        # ---- 2. JBMM (0x1F06): 直 / 豎鉤 / 豎彎鉤 / 橫折鉤 / 豎提 ----
        elif ret_ip == 0x1F06:
            yt, yb = (fy1, fy2) if fy1 <= fy2 else (fy2, fy1)
            if par == 0x1A1B:
                # ST0502: 豎彎鉤 (Vertical down -> bend right -> upward hook: 心/也/巴/乙/鬼/比)
                xr = max(fx1 + 2.0, fx2)
                a1 = _find_corner_a1(fx1, yt)
                strokes.append(Stroke(
                    stype=3, a1=a1, a2=5, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(yt)), (_sx(fx1), _sy(yb)), (_sx(xr), _sy(yb))],
                    kind="bend",
                ))
            elif par == 0x1B13:
                # CPI: 豎鉤 (Vertical + left-upward hook: 永/月/才/水/手)
                a1 = _find_corner_a1(fx1, yt)
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=4, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(yt)), (_sx(fx1), _sy(yb))],
                    kind="shu",
                ))
            elif par == 0x1AD6:
                # ST0504: 橫折鉤 — JBMM only draws the upper straight stem; recover true bottom y2
                # from the immediately preceding DTWC (0x1F87) or ST0904 (0x1DD3) record!
                a1 = _find_corner_a1(fx1, yt)
                if a1 == 0:
                    a1 = 22
                yb_full = yb
                if raw_idx > 0:
                    prev = raw_recs[raw_idx - 1]
                    if prev[0] in (0x1F87, 0x1DD3) and prev[3] == x1 and float(prev[4]) > yb_full:
                        yb_full = float(prev[4])
                x_bot = max(0.0, fx1 - min(2.2, (yb_full - yt) * 0.16))
                strokes.append(Stroke(
                    stype=2, a1=a1, a2=4, a1_opt=0, a2_opt=0,
                    pts=[
                        (_sx(fx1), _sy(yt)),
                        (_sx(fx1), _sy(yt * 0.42 + yb_full * 0.58)),
                        (_sx(x_bot), _sy(yb_full)),
                    ],
                    kind="curve",
                ))
            elif par == 0x198A:
                # 豎提 (Vertical + upward-right flick: 艮/衣/民/長)
                a1 = _find_corner_a1(fx1, yt)
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=2, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(yt)), (_sx(fx1), _sy(yb))],
                    kind="shu",
                ))
                rx = min(22.0, fx1 + 4.0)
                ry = max(0.0, yb - 2.4)
                strokes.append(Stroke(
                    stype=1, a1=2, a2=7, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(yb)), (_sx(rx), _sy(ry))],
                    kind="ti",
                ))
            else:
                # Normal vertical 直
                if yb - yt < 0.5:
                    continue
                a1 = _find_corner_a1(fx1, yt)
                a2 = _find_corner_a2(fx1, yb)
                strokes.append(Stroke(
                    stype=1, a1=a1, a2=a2, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(yt)), (_sx(fx1), _sy(yb))],
                    kind="shu",
                ))

        # ---- 3. STR900 (0x20D7): 撇 (x1 > x2) or 捺 (x1 < x2) ----
        elif ret_ip == 0x20D7:
            dx = fx2 - fx1
            dy = fy2 - fy1
            if fx1 >= fx2:
                # 撇 or 豎撇 (if tall and steep, like left leg of 月/人/大)
                if dy > abs(dx) * 1.9 and dy >= 10:
                    # 豎撇 (type 7: straight upper stem, sweeping curve below)
                    ymid = fy1 + dy * 0.42
                    strokes.append(Stroke(
                        stype=7, a1=_find_corner_a1(fx1, fy1), a2=7, a1_opt=0, a2_opt=0,
                        pts=[
                            (_sx(fx1), _sy(fy1)),
                            (_sx(fx1), _sy(ymid)),
                            (_sx(fx1 * 0.85 + fx2 * 0.15), _sy(fy1 * 0.25 + fy2 * 0.75)),
                            (_sx(fx2), _sy(fy2)),
                        ],
                        kind="pie",
                    ))
                else:
                    cx = fx1 * 0.70 + fx2 * 0.30
                    cy = fy1 * 0.35 + fy2 * 0.65
                    strokes.append(Stroke(
                        stype=2, a1=_find_corner_a1(fx1, fy1), a2=7, a1_opt=0, a2_opt=0,
                        pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                        kind="pie",
                    ))
            else:
                # 捺
                cx = fx1 * 0.62 + fx2 * 0.38
                cy = fy1 * 0.32 + fy2 * 0.68
                strokes.append(Stroke(
                    stype=2, a1=7, a2=0, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                    kind="na",
                ))

        # ---- 4. NEWQKMF (0x202C) & ST0704 (0x1C51): 捺 (or short 點 when dist<=5.5) ----
        elif ret_ip in (0x202C, 0x1C51):
            dist = math.hypot(fx2 - fx1, fy2 - fy1)
            if dist <= 5.5 and ret_ip == 0x202C:
                # Short dot (e.g. top dot of 永)
                cx = fx1 * 0.45 + fx2 * 0.55
                cy = fy1 * 0.65 + fy2 * 0.35
                strokes.append(Stroke(
                    stype=2, a1=7, a2=8, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                    kind="dian",
                ))
            else:
                cx = fx1 * 0.60 + fx2 * 0.40
                cy = fy1 * 0.28 + fy2 * 0.72
                strokes.append(Stroke(
                    stype=2, a1=7, a2=0, a1_opt=0, a2_opt=0,
                    pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                    kind="na",
                ))

        # ---- 5. RIGT (0x2276): 右點 (Right Dot) ----
        elif ret_ip == 0x2276:
            # Ensure a tiny point still has slight readable drop
            ex = fx2 if (abs(fx2 - fx1) + abs(fy2 - fy1)) >= 1.5 else min(22.0, fx1 + 2.0)
            ey = fy2 if (abs(fx2 - fx1) + abs(fy2 - fy1)) >= 1.5 else min(23.0, fy1 + 2.5)
            cx = fx1 * 0.40 + ex * 0.60
            cy = fy1 * 0.68 + ey * 0.32
            strokes.append(Stroke(
                stype=2, a1=7, a2=8, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(ex), _sy(ey))],
                kind="dian",
            ))

        # ---- 6. LEFTW (0x220A): 左點 (Left-leaning dot: 火/心/黑) ----
        elif ret_ip == 0x220A:
            dy = max(2.0, fy2 - fy1)
            ex = max(0.0, fx1 - min(2.4, dy * 0.35))
            ey = max(fy1 + 2.0, fy2)
            cx = fx1 * 0.65 + ex * 0.35
            cy = fy1 * 0.45 + ey * 0.55
            strokes.append(Stroke(
                stype=2, a1=7, a2=8, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(ex), _sy(ey))],
                kind="dian",
            ))

        # ---- 7. ST0501 (0x19D7) & 0x25DC: 提 / 右上斜橫 (公/國/比/也) ----
        elif ret_ip in (0x19D7, 0x25DC):
            # In MO24 registers, x1 is right end and x2 is left end!
            xl, yl, xr, yr = (fx2, fy2, fx1, fy1) if fx1 >= fx2 else (fx1, fy1, fx2, fy2)
            if abs(yr - yl) <= 1.2 and (xr - xl) >= 6.0 and ret_ip == 0x19D7:
                # Nearly flat bottom bar (e.g. 公 / 國 inner base) -> slanted 提
                strokes.append(Stroke(
                    stype=1, a1=0, a2=7, a1_opt=0, a2_opt=0,
                    pts=[(_sx(xl), _sy(yl)), (_sx(xr), _sy(yr))],
                    kind="ti",
                ))
            else:
                strokes.append(Stroke(
                    stype=1, a1=0, a2=7 if ret_ip == 0x19D7 else 2, a1_opt=0, a2_opt=0,
                    pts=[(_sx(xl), _sy(yl)), (_sx(xr), _sy(yr))],
                    kind="ti" if ret_ip == 0x19D7 else "heng",
                ))

        # ---- 8. ST0702 (0x1BB8): 戈鉤 / 斜鉤 (戈/國/我/成) ----
        elif ret_ip == 0x1BB8:
            cx = fx1 * 0.72 + fx2 * 0.28
            cy = fy1 * 0.30 + fy2 * 0.70
            strokes.append(Stroke(
                stype=2, a1=0, a2=5, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                kind="curve",
            ))

        # ---- 9. ST0904 (0x1DD3): 彎鉤 (豸/豕/犬/子/了) ----
        elif ret_ip == 0x1DD3:
            cx = min(22.0, max(fx1, fx2) + 2.2)
            cy = 0.5 * (fy1 + fy2)
            strokes.append(Stroke(
                stype=2, a1=7, a2=4, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                kind="curve",
            ))

        # ---- 10. Short/flat/vertical Pies (ST0802 0x1CAC, STR999 0x1DAD, STR990 0x1DBA, ST0A01 0x1EA9) ----
        elif ret_ip in (0x1CAC, 0x1DAD, 0x1DBA, 0x1EA9):
            cx = fx1 * 0.65 + fx2 * 0.35
            cy = fy1 * 0.40 + fy2 * 0.60
            strokes.append(Stroke(
                stype=2, a1=_find_corner_a1(fx1, fy1), a2=7, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(fx2), _sy(fy2))],
                kind="pie",
            ))

        # ---- 11. 0x1954: 右端短撇鉤 (皮/也 top-right flick) ----
        elif ret_ip == 0x1954:
            dy = max(2.5, fy2 - fy1)
            ex = max(0.0, fx1 - max(2.2, dy * 0.52))
            cx = fx1 * 0.72 + ex * 0.28
            cy = fy1 * 0.40 + fy2 * 0.60
            strokes.append(Stroke(
                stype=2, a1=22, a2=7, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(cx), _sy(cy)), (_sx(ex), _sy(fy2))],
                kind="pie",
            ))

        # ---- 12. ST0A02 (0x1E66): 巛 Triple Chevron (椔/災/巡/腦) ----
        elif ret_ip == 0x1E66:
            dx = max(2.0, abs(fx1 - fx2))
            ymid = 0.5 * (fy1 + fy2)
            step_x = max(3.0, dx + 0.8)
            for k in range(3):
                xs = min(22.0, fx1 + k * step_x)
                xm = max(0.0, xs - dx)
                strokes.append(Stroke(
                    stype=3, a1=0, a2=8, a1_opt=0, a2_opt=0,
                    pts=[(_sx(xs), _sy(fy1)), (_sx(xm), _sy(ymid)), (_sx(xs), _sy(fy2))],
                    kind="bend",
                ))

        # ---- 13. OUTOS (0x1C10): General slant / 提 / 點 / 撇 ----
        elif ret_ip == 0x1C10:
            dx = fx2 - fx1
            dy = fy2 - fy1
            dist = math.hypot(dx, dy)
            if dist < 0.8:
                continue
            if dx > 0 and dy < 0:
                kind, a1, a2 = "ti", 0, 7
            elif dx < 0 and dy > 0:
                kind, a1, a2 = "pie", 0, 7
            elif dx > 0 and dy > 0:
                kind, a1, a2 = ("dian", 7, 8) if dist <= 6.0 else ("na", 7, 0)
            else:
                kind, a1, a2 = "heng", 0, 0
            strokes.append(Stroke(
                stype=1, a1=a1, a2=a2, a1_opt=0, a2_opt=0,
                pts=[(_sx(fx1), _sy(fy1)), (_sx(fx2), _sy(fy2))],
                kind=kind,
            ))

    return strokes


class SCGDatabase:
    """Native Chu Bong-Foo SCG.EXE vector stroke & Cangjie database."""

    def __init__(self, db_path: str):
        with open(db_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.char_to_code: Dict[int, str] = {int(k): v for k, v in raw["char_to_code"].items()}
        self.code_strokes: Dict[str, List[List[int]]] = raw["code_strokes"]
        self.ascii_bmps: Dict[int, str] = {int(k): v for k, v in raw["ascii_bmps"].items()}

        self.code_to_chars: Dict[str, List[str]] = {}
        for cp, code in self.char_to_code.items():
            self.code_to_chars.setdefault(code, []).append(chr(cp))

    def lookup_cangjie(self, code: str) -> List[str]:
        return self.code_to_chars.get(code.lower(), [])

    def get_char_strokes(self, cp: int) -> List[Stroke]:
        code = self.char_to_code.get(cp)
        if not code:
            return []
        recs = self.code_strokes.get(code)
        if not recs:
            return []
        return decode_scg_strokes(recs)

    def get_cangjie_strokes(self, code: str) -> List[Stroke]:
        recs = self.code_strokes.get(code.lower())
        if not recs:
            return []
        return decode_scg_strokes(recs)


# ---------------------------------------------------------------------------
# Book Section 10.6 (隸體): 「每字最多一磔」
# ---------------------------------------------------------------------------
def select_li_zhe_stroke(strokes: List[Stroke]) -> Optional[int]:
    """Select at most ONE primary open horizontal stroke for Clerical 蠶頭雁尾 (磔)."""
    for s in strokes:
        if s.kind == "na":
            p0, pe = s.pts[0], s.pts[-1]
            if math.hypot(pe[0] - p0[0], pe[1] - p0[1]) >= 58.0:
                return None

    best_idx = None
    best_score = -1.0
    for idx, s in enumerate(strokes):
        if s.kind != "heng":
            continue
        if s.a2 not in (0, 1, 8):
            continue
        p0, pe = s.pts[0], s.pts[-1]
        dx = pe[0] - p0[0]
        dy = abs(pe[1] - p0[1])
        if dx < 58.0 or dy > dx * 0.22:
            continue
        open_left_bonus = 24.0 if s.a1 in (0, 1) else 0.0
        y_mid = 0.5 * (p0[1] + pe[1])
        score = dx * 1.15 + y_mid * 0.42 + open_left_bonus
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def compute_density_scale(strokes: List[Stroke], is_ascii: bool = False) -> float:
    if is_ascii:
        return 0.86
    n = len(strokes)
    if n <= 8:
        return 1.0
    if n <= 14:
        return 1.0 - (n - 8) * 0.025
    if n <= 22:
        return 0.85 - (n - 14) * 0.022
    if n <= 34:
        return 0.674 - (n - 22) * 0.014
    return max(0.45, 0.506 - (n - 34) * 0.004)


def apply_style_frame_transform(strokes: List[Stroke], style: StyleSpec,
                                is_cjk: bool = True) -> List[Stroke]:
    """
    Book Section 10.2 b5 「外框變」:
      - Kai (楷體): 外鬆內緊 + 抗肩 (upward horizontal slant with welded corners)
      - Li (隸體): 扁方寬博 (1.06x width, 0.83x height)
      - Ming / Hei / Yuan: 外框不變
    """
    if not is_cjk:
        return [Stroke(s.stype, s.a1, s.a2, s.a1_opt, s.a2_opt, list(s.pts), s.kind) for s in strokes]

    cx, cy = 100.0, 100.0
    out: List[Stroke] = []
    for s in strokes:
        npts = []
        for x, y in s.pts:
            nx = cx + (x - cx) * style.x_scale
            ny = cy + (y - cy) * style.y_scale
            if style.key == "kai":
                rx = (nx - cx) / 100.0
                ry = (ny - cy) / 100.0
                r = math.hypot(rx, ry)
                if r > 1e-4:
                    factor = 0.945 + 0.075 * (r ** 1.55)
                    nx = cx + (nx - cx) * factor
                    ny = cy + (ny - cy) * factor
            npts.append((nx, ny))
        out.append(Stroke(s.stype, s.a1, s.a2, s.a1_opt, s.a2_opt, npts, s.kind))

    if style.key == "kai" and style.h_tilt_deg > 0.0:
        slope = math.tan(math.radians(style.h_tilt_deg))
        shifts: Dict[Tuple[int, int], Tuple[float, float]] = {}

        def vkey(pt: Tuple[float, float]) -> Tuple[int, int]:
            return (int(round(pt[0] * 0.25)), int(round(pt[1] * 0.25)))

        for s in out:
            if s.kind == "heng" and len(s.pts) == 2:
                (x0, y0), (x1, y1) = s.pts
                dx = x1 - x0
                if dx > 12.0:
                    dy_half = min(4.8, 0.5 * dx * slope)
                    k0 = vkey((x0, y0))
                    k1 = vkey((x1, y1))
                    shifts.setdefault(k0, (0.0, +dy_half * 0.55))
                    shifts.setdefault(k1, (0.0, -dy_half * 0.90))
                    s.pts = [(x0, y0 + dy_half * 0.55), (x1, y1 - dy_half * 0.90)]

        if shifts:
            for s in out:
                if s.kind == "heng":
                    continue
                new_pts = list(s.pts)
                for idx in (0, len(new_pts) - 1):
                    pt = new_pts[idx]
                    k = vkey(pt)
                    found = shifts.get(k)
                    if found is None:
                        for ox in (-1, 0, 1):
                            for oy in (-1, 0, 1):
                                found = shifts.get((k[0] + ox, k[1] + oy))
                                if found is not None:
                                    break
                            if found is not None:
                                break
                    if found is not None:
                        new_pts[idx] = (pt[0] + found[0], pt[1] + found[1])
                s.pts = new_pts

    return out
