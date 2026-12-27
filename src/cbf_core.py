#!/usr/bin/env python3
"""
CBF Chinese Character Generator Core (倉頡輸入法與中文字形產生器核心)

Implements the three-layer hierarchical architecture from Chu Bong-Foo's book
《倉頡輸入法與中文字形產生器》 (gif_cg.zip):
  - Layer 1: Cangjie 5 index (字首 + 字身) and Unicode mapping
  - Layer 2: Recursive component composition (結合處理) with proportional bounding boxes,
             KAGE transform directives, and optical stroke-density scaling
  - Layer 3: Decomposition into the 6+1 stroke primitives (橫、直、撇、捺、鉤、點 + 隸書磔)
             and CL 4-bit style flags (b7: 橫直等粗, b6: 四段筆形, b5: 外框變, b4: 圓筆)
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
    cl_byte: int          # Book CL register value (Section 10.2)
    b7_monoline: bool     # 橫直等粗
    b6_four_phase: bool   # 四段筆形 (起、承、轉、合)
    b5_frame_mod: bool    # 外框變
    b4_round_brush: bool  # 圓筆
    w_vert: float         # Base half-width for vertical strokes (in 0..200 space)
    w_horiz: float        # Base half-width for horizontal strokes (in 0..200 space)
    x_scale: float = 1.0  # Frame X scale
    y_scale: float = 1.0  # Frame Y scale
    h_tilt_deg: float = 0.0  # Horizontal upward tilt in degrees (Kai 抗肩)


STYLES: Dict[str, StyleSpec] = {
    "ming": StyleSpec(
        key="ming",
        name_en="CBF Ming",
        name_zh="朱氏明體",
        ps_name="CBFMing-Regular",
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
        name_en="CBF Hei",
        name_zh="朱氏黑體",
        ps_name="CBFHei-Regular",
        cl_byte=0x83,       # CL=131 中黑 (b7=1, b6=0, b5=0, b4=0)
        b7_monoline=True,
        b6_four_phase=False,
        b5_frame_mod=False,
        b4_round_brush=False,
        w_vert=7.4,
        w_horiz=6.55,       # Optical horizontal weight balance
        x_scale=1.0,
        y_scale=1.0,
        h_tilt_deg=0.0,
    ),
    "yuan": StyleSpec(
        key="yuan",
        name_en="CBF Yuan",
        name_zh="朱氏圓體",
        ps_name="CBFYuan-Regular",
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
        name_en="CBF Kai",
        name_zh="朱氏楷體",
        ps_name="CBFKai-Regular",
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
        name_en="CBF Li",
        name_zh="朱氏隸體",
        ps_name="CBFLi-Regular",
        cl_byte=0x72,       # b7=0, b6=1 (四段筆形), b5=1 (扁方寬博), b4=1 (圓隸藏鋒)
        b7_monoline=False,
        b6_four_phase=True,
        b5_frame_mod=True,
        b4_round_brush=True,
        w_vert=7.4,
        w_horiz=6.45,       # Plump Han Clerical horizontals
        x_scale=1.06,       # 扁方寬博: wide horizontal stance
        y_scale=0.83,       # Flattened vertical stature
        h_tilt_deg=0.0,     # Level with wave (平波/波形)
    ),
}


@dataclass
class Stroke:
    stype: int                        # Base KAGE type: 1, 2, 3, 4, 6, 7
    a1: int                           # Start cap code (a1 % 100)
    a2: int                           # End cap code (a2 % 100)
    a1_opt: int                       # Optical thickness hint (a1 // 100)
    a2_opt: int                       # Optical end hint (a2 // 100)
    pts: List[Tuple[float, float]]    # Control points in 0..200 space
    kind: str = "other"               # Classified CBF primitive:
                                      # heng, shu, pie, na, dian, ti, bend, curve


def _apply_kage_transform(strokes: List[Stroke], op_type: int, op_arg: int,
                          bx1: float, by1: float, bx2: float, by2: float) -> None:
    """Apply KAGE 0:97 (flip X), 0:98 (flip Y), 0:99:1/2/3 (rotate 90/180/270) in-place."""
    cx = 0.5 * (bx1 + bx2)
    cy = 0.5 * (by1 + by2)
    for s in strokes:
        new_pts = []
        for x, y in s.pts:
            if op_type == 97:
                nx, ny = 2.0 * cx - x, y
            elif op_type == 98:
                nx, ny = x, 2.0 * cy - y
            elif op_type == 99:
                dx, dy = x - cx, y - cy
                if op_arg == 1:      # 90 deg CW
                    nx, ny = cx - dy, cy + dx
                elif op_arg == 2:    # 180 deg
                    nx, ny = cx - dx, cy - dy
                elif op_arg == 3:    # 270 deg CW
                    nx, ny = cx + dy, cy - dx
                else:
                    nx, ny = x, y
            else:
                nx, ny = x, y
            new_pts.append((nx, ny))
        s.pts = new_pts


class GlyphDatabase:
    """Hierarchical component & Cangjie 5 glyph database."""

    def __init__(self, cache_path: str, cj5_path: Optional[str] = None):
        with open(cache_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.targets: Dict[int, str] = {int(k): v for k, v in raw["targets"].items()}
        self.glyphs: Dict[str, str] = raw["glyphs"]

        self.cj_to_chars: Dict[str, List[str]] = {}
        self.char_to_cj: Dict[str, str] = {}
        if cj5_path and os.path.exists(cj5_path):
            self._load_cangjie5(cj5_path)

    def _load_cangjie5(self, path: str) -> None:
        in_body = False
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line == "...":
                    in_body = True
                    continue
                if not in_body or not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 2:
                    ch, code = parts[0], parts[1].lower()
                    if len(ch) == 1:
                        self.cj_to_chars.setdefault(code, []).append(ch)
                        self.char_to_cj.setdefault(ch, code)

    def lookup_cangjie(self, code: str) -> List[str]:
        return self.cj_to_chars.get(code.lower(), [])

    def _get_glyph_data(self, name: str) -> Optional[str]:
        d = self.glyphs.get(name)
        if d is not None:
            return d
        if "@" in name:
            return self.glyphs.get(name.split("@")[0])
        return None

    def expand_glyph(self, name: str,
                     x1: float = 0.0, y1: float = 0.0,
                     x2: float = 200.0, y2: float = 200.0,
                     depth: int = 0) -> List[Stroke]:
        """Layer 2: Recursively expand hierarchical components into atomic strokes."""
        if depth > 14:
            return []
        data = self._get_glyph_data(name)
        if not data:
            return []
        strokes: List[Stroke] = []
        w = x2 - x1
        h = y2 - y1
        for seg in data.split("$"):
            if not seg:
                continue
            cols = seg.split(":")
            if not cols or not cols[0]:
                continue
            try:
                t_raw = int(cols[0])
            except ValueError:
                continue
            if t_raw == 0:
                # KAGE geometric transform directive (flip/rotate accumulated strokes)
                if len(cols) >= 7:
                    try:
                        op_type = int(cols[1])
                        op_arg = int(cols[2])
                        if op_type in (97, 98, 99):
                            bx1 = x1 + (float(cols[3]) / 200.0) * w
                            by1 = y1 + (float(cols[4]) / 200.0) * h
                            bx2 = x1 + (float(cols[5]) / 200.0) * w
                            by2 = y1 + (float(cols[6]) / 200.0) * h
                            _apply_kage_transform(strokes, op_type, op_arg, bx1, by1, bx2, by2)
                    except ValueError:
                        pass
                continue
            if t_raw == 99:
                if len(cols) < 8:
                    continue
                try:
                    bx1 = float(cols[3])
                    by1 = float(cols[4])
                    bx2 = float(cols[5])
                    by2 = float(cols[6])
                except ValueError:
                    continue
                nx1 = x1 + (bx1 / 200.0) * w
                ny1 = y1 + (by1 / 200.0) * h
                nx2 = x1 + (bx2 / 200.0) * w
                ny2 = y1 + (by2 / 200.0) * h
                strokes.extend(self.expand_glyph(cols[7], nx1, ny1, nx2, ny2, depth + 1))
            else:
                t = t_raw % 100
                if t not in (1, 2, 3, 4, 6, 7):
                    continue
                try:
                    a1_raw = int(cols[1])
                    a2_raw = int(cols[2])
                    coords = [float(v) for v in cols[3:]]
                except (ValueError, IndexError):
                    continue
                need_pts = 2 if t == 1 else (3 if t in (2, 3, 4) else 4)
                if len(coords) < need_pts * 2:
                    continue
                pts = [
                    (x1 + (coords[i] / 200.0) * w, y1 + (coords[i + 1] / 200.0) * h)
                    for i in range(0, need_pts * 2, 2)
                ]
                strokes.append(Stroke(
                    stype=t,
                    a1=a1_raw % 100,
                    a2=a2_raw % 100,
                    a1_opt=a1_raw // 100,
                    a2_opt=a2_raw // 100,
                    pts=pts,
                ))
        return strokes

    def get_char_strokes(self, cp: int) -> List[Stroke]:
        gname = self.targets.get(cp)
        if not gname:
            return []
        strokes = self.expand_glyph(gname)
        classify_strokes(strokes)
        return strokes


# ---------------------------------------------------------------------------
# Layer 3: Classification into Chu Bong-Foo's 6+1 Primitives
# ---------------------------------------------------------------------------
def classify_strokes(strokes: List[Stroke]) -> None:
    """Classify each atomic stroke into heng / shu / pie / na / dian / ti / bend / curve."""
    for s in strokes:
        p0, pe = s.pts[0], s.pts[-1]
        dx = pe[0] - p0[0]
        dy = pe[1] - p0[1]
        dist = math.hypot(dx, dy)

        if s.stype == 1:
            if abs(dx) >= abs(dy) * 0.95:
                if dy < -abs(dx) * 0.28 and s.a2 == 7:
                    s.kind = "ti"
                else:
                    s.kind = "heng"
            else:
                s.kind = "shu"
        elif s.stype == 2:
            if s.a1 == 7 and s.a2 == 8:
                s.kind = "dian"
            elif s.a2 == 7:
                if dx > 0 and dy < 0:
                    s.kind = "ti"
                else:
                    s.kind = "pie"
            elif s.a1 == 7 and s.a2 in (0, 1) and dx > 12 and dy > 6:
                s.kind = "na"
            elif s.a2 in (4, 5):
                s.kind = "curve"
            elif dist < 48 and dy > 0 and s.a2 == 8:
                s.kind = "dian"
            elif dx < -4 and dy > 8:
                s.kind = "pie"
            elif dx > 12 and dy > 8:
                s.kind = "na"
            else:
                s.kind = "curve"
        elif s.stype == 7:
            s.kind = "pie"
        elif s.stype in (3, 4):
            s.kind = "bend"
        elif s.stype == 6:
            if s.a1 == 7 and s.a2 in (0, 1) and dx > 35 and dy >= 0:
                s.kind = "na"
            else:
                s.kind = "curve"


def select_li_zhe_stroke(strokes: List[Stroke]) -> Optional[int]:
    """
    Book Section 10.6 (隸體): 「每字最多一磔」 (At most ONE 磔 per character).
    Follows Han Clerical '燕不雙飛': if a character already features a prominent
    sweeping 捺 (na), that 捺 carries the soaring 雁尾; otherwise promote the
    single most prominent open horizontal stroke to 磔 (蠶頭雁尾).
    """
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
    """
    Optical stroke-density thinning so dense characters stay crisp and legible
    without colliding, echoing Book Section 7.3.
    """
    if is_ascii:
        return 0.86
    n = len(strokes)
    if n <= 8:
        return 1.0
    if n <= 14:
        return 1.0 - (n - 8) * 0.024
    if n <= 22:
        return 0.856 - (n - 14) * 0.022
    if n <= 34:
        return 0.68 - (n - 22) * 0.014
    return max(0.46, 0.512 - (n - 34) * 0.004)


def apply_style_frame_transform(strokes: List[Stroke], style: StyleSpec,
                                is_cjk: bool = True) -> List[Stroke]:
    """
    Applies the book's b5 「外框變」:
      - Kai (楷體): 外鬆內緊 + 抗肩 (upward horizontal slant with welded corners!)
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
                # 外鬆內緊: tighten inner core subtly, breathe outer strokes outward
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
            return (int(round(pt[0] * 0.5)), int(round(pt[1] * 0.5)))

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
