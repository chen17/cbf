#!/usr/bin/env python3
"""
Dedicated Historical-Script Vector Brush Synthesizer for CBF 5-Type Big5 Fonts.

Replaces modern printed Ming/Hei/Yuan/Kai/Li geometry (`cbf_strokes.py`) when
synthesizing unrepresented leaf components or rare Big5 characters so they
blend seamlessly with Chu Bong-Foo's 5 handwritten historical scripts from
5type-pdf.pdf:

  - jiagu     (甲骨文): Sharp knife-carved bone-incision strokes (spindle taper,
                        ~29 UPM width, angular facets, zero blunt square caps)
  - jinwen    (金文):   Bold cast-bronze strokes (~45 UPM width, plump bulbous
                        rounded terminals, curved bronze-age arches, organic wave)
  - xiaozhuan (小篆):   Uniform-wire sinuous small-seal curves (~44 UPM width,
                        tall slender proportion, smooth circular/Chaikin arches on
                        all chained bends, zero 90° modern corners or flaring na)
  - caoshu    (草書):   Fluid connected cursive (~31 UPM width, sweeping loops,
                        dramatic thick-thin brush pressure, upward-right dynamic
                        tilt, thin hairline ligatures 游絲 connecting strokes)
  - lishu     (手寫隸書): Warm organic hand-brushed clerical (~42 UPM width, wide
                        graceful stance, gentle hand-wobble, soft ink terminals,
                        subtle 蠶頭雁尾 wave on primary horizontal/na stroke)

All output contours are TrueType Y-up polygons with strictly CW outer winding
(signed_area < 0), aligned to the 5type em-box x in [75..925], y in [-45..805].
"""

import hashlib
import math
from typing import List, Tuple

from cbf_core import Stroke

Pt = Tuple[float, float]


# Exact measured median stroke widths of Chu Bong-Foo's native 5type-pdf.pdf glyphs (at 1000 UPM)
TARGET_STROKE_WIDTH = {
    "jiagu":     29.5,
    "jinwen":    44.5,
    "xiaozhuan": 44.5,
    "caoshu":    31.5,
    "kaishu":    42.5,
    "lishu":     42.5,
}


def _hash_float(seed: int, idx: int) -> float:
    """Deterministic pseudo-random float in [-1.0, 1.0]."""
    h = ((seed * 1103515245 + idx * 12345 + 0x9E3779B9) & 0xFFFFFFFF)
    h ^= (h >> 16)
    h = (h * 0x45D9F3B) & 0xFFFFFFFF
    h ^= (h >> 16)
    return (h / 2147483647.5) - 1.0


def _gw_to_ttf(px: float, py: float, x_scale: float, y_scale: float, shear: float = 0.0) -> Pt:
    """Map GlyphWiki 0..200 Y-down -> 5type TrueType 1000 UPM Y-up em-box."""
    # Base 5type em-box: center (500, 380), span 850 x 850
    nx = (px - 100.0) / 100.0  # [-1..1]
    ny = (100.0 - py) / 100.0  # [-1..1] Y-up
    x = 500.0 + nx * 425.0 * x_scale + ny * 425.0 * shear
    y = 380.0 + ny * 425.0 * y_scale
    return (x, y)


def _eval_quad(p0: Pt, p1: Pt, p2: Pt, n: int) -> List[Pt]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        pts.append((
            mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
        ))
    return pts


def _eval_cubic(p0: Pt, p1: Pt, p2: Pt, p3: Pt, n: int) -> List[Pt]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        pts.append((
            mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0],
            mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1],
        ))
    return pts


def _polyline_length(pts: List[Pt]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _resample_polyline(pts: List[Pt], step: float = 16.0, min_pts: int = 5, max_pts: int = 36) -> List[Pt]:
    if len(pts) < 2:
        return pts
    cum = [0.0]
    for i in range(len(pts) - 1):
        cum.append(cum[-1] + math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]))
    total = cum[-1]
    if total < 1e-3:
        return [pts[0], pts[-1]]
    n = max(min_pts, min(max_pts, int(round(total / step)) + 1))
    out = []
    j = 0
    for k in range(n):
        d = (k / (n - 1)) * total
        while j < len(cum) - 2 and cum[j + 1] < d:
            j += 1
        seg = cum[j + 1] - cum[j]
        frac = (d - cum[j]) / seg if seg > 1e-6 else 0.0
        out.append((
            pts[j][0] + frac * (pts[j + 1][0] - pts[j][0]),
            pts[j][1] + frac * (pts[j + 1][1] - pts[j][1]),
        ))
    return out


def _chaikin_open(pts: List[Pt], iterations: int = 2, keep_ends: bool = True) -> List[Pt]:
    """Corner-cutting Chaikin B-spline smoothing on an open polyline."""
    cur = list(pts)
    for _ in range(iterations):
        if len(cur) < 3:
            break
        nxt = [cur[0]] if keep_ends else []
        for i in range(len(cur) - 1):
            p0, p1 = cur[i], cur[i + 1]
            nxt.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            nxt.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        if keep_ends:
            nxt.append(cur[-1])
        cur = nxt
    return cur


def _stroke_to_centerline(s: Stroke, script_key: str, is_subcomponent: bool = False) -> Tuple[List[Pt], str]:
    """Decode a KAGE/CGB Stroke into a TrueType centerline polyline with script proportions."""
    if is_subcomponent:
        # Match _ttf_box_from_gw 1:1 so Tier 3 sub-components align cleanly with handwritten siblings!
        sh = 0.05 if script_key == "caoshu" else 0.0
        xs, ys = 1.0, 1.0
    elif script_key == "jiagu":
        xs, ys, sh = 0.90, 1.00, 0.0
    elif script_key == "jinwen":
        xs, ys, sh = 0.92, 1.00, 0.0
    elif script_key == "xiaozhuan":
        xs, ys, sh = 0.84, 1.05, 0.0
    elif script_key == "caoshu":
        xs, ys, sh = 0.92, 0.98, 0.085
    elif script_key in ("kaishu", "lishu"):
        # Chu Bong-Foo's Col 5 in 5type-pdf.pdf is upright handwritten Kaishu (楷書), NOT flat Han Lishu!
        xs, ys, sh = 0.91, 0.98, 0.015
    else:
        xs, ys, sh = 0.95, 0.96, 0.0

    tpts = [_gw_to_ttf(px, py, xs, ys, sh) for px, py in s.pts]
    if len(tpts) < 2:
        return [], s.kind

    # Script-specific tilt on horizontal strokes (Caoshu dynamic +10.5%, Kaishu subtle +4% 抗肩)
    if script_key == "caoshu" and s.kind == "heng" and len(tpts) == 2:
        dx = tpts[1][0] - tpts[0][0]
        if dx > 35:
            lift = min(46.0, dx * 0.105)
            tpts = [(tpts[0][0], tpts[0][1] - lift * 0.4), (tpts[1][0], tpts[1][1] + lift * 0.6)]
    elif script_key in ("kaishu", "lishu") and s.kind == "heng" and len(tpts) == 2:
        dx = tpts[1][0] - tpts[0][0]
        if dx > 40:
            lift = min(22.0, dx * 0.042)
            tpts = [(tpts[0][0], tpts[0][1] - lift * 0.45), (tpts[1][0], tpts[1][1] + lift * 0.55)]

    # Xiaozhuan: convert modern slanted Kai dots into balanced vertical/curved seal strokes
    if script_key == "xiaozhuan" and len(tpts) <= 3:
        dx0 = tpts[-1][0] - tpts[0][0]
        dy0 = tpts[-1][1] - tpts[0][1]
        if 15.0 < math.hypot(dx0, dy0) < 110.0 and abs(dx0) > 10.0 and abs(dy0) > 10.0:
            mx = 0.5 * (tpts[0][0] + tpts[-1][0])
            tpts = [(mx, tpts[0][1]), (mx, tpts[-1][1])]

    st = s.stype
    if st == 1 or len(tpts) == 2:
        # Straight segment -> 5 points so we can add subtle script curvature/wobble
        p0, p1 = tpts[0], tpts[-1]
        pts = [(p0[0] + (p1[0] - p0[0]) * i / 4.0, p0[1] + (p1[1] - p0[1]) * i / 4.0) for i in range(5)]
    elif st == 3 and len(tpts) >= 3:
        # Bend (折): p0 -> p1 (corner) -> p2
        p0, p1, p2 = tpts[0], tpts[1], tpts[2]
        if script_key in ("xiaozhuan", "jinwen", "caoshu"):
            # Smooth rounded shoulder/arch instead of stiff modern 90° corner!
            d1 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            d2 = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            r = min(d1, d2) * (0.48 if script_key == "xiaozhuan" else (0.42 if script_key == "caoshu" else 0.36))
            if d1 > 1 and d2 > 1 and r > 4:
                q1 = (p1[0] - (p1[0] - p0[0]) * (r / d1), p1[1] - (p1[1] - p0[1]) * (r / d1))
                q2 = (p1[0] + (p2[0] - p1[0]) * (r / d2), p1[1] + (p2[1] - p1[1]) * (r / d2))
                arc = _eval_quad(q1, p1, q2, 7)
                pts = [p0] + arc + [p2]
            else:
                pts = [p0, p1, p2]
        elif script_key in ("kaishu", "lishu"):
            # Crisp slightly softened handwritten Kaishu bend
            d1 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            d2 = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            r = min(d1, d2) * 0.14
            if d1 > 1 and d2 > 1 and r > 3:
                q1 = (p1[0] - (p1[0] - p0[0]) * (r / d1), p1[1] - (p1[1] - p0[1]) * (r / d1))
                q2 = (p1[0] + (p2[0] - p1[0]) * (r / d2), p1[1] + (p2[1] - p1[1]) * (r / d2))
                pts = [p0] + _eval_quad(q1, p1, q2, 3) + [p2]
            else:
                pts = [p0, p1, p2]
        else:  # jiagu: crisp carved angle
            pts = [p0, p1, p2]
    elif st in (2, 4) and len(tpts) >= 3:
        pts = _eval_quad(tpts[0], tpts[1], tpts[2], 10)
    elif st in (6, 7) and len(tpts) >= 4:
        pts = _eval_cubic(tpts[0], tpts[1], tpts[2], tpts[3], 12)
    else:
        pts = tpts

    # Handwritten Kaishu hooks (鉤): add authentic upward/leftward calligraphic flick when a2 indicates a hook!
    if script_key in ("kaishu", "lishu") and len(pts) >= 2 and s.a2 in (4, 5):
        p_end = pts[-1]
        p_prev = pts[-2]
        dx_e, dy_e = p_end[0] - p_prev[0], p_end[1] - p_prev[1]
        if s.a2 == 4 and abs(dy_e) > abs(dx_e) * 0.8 and dy_e < 0:
            # Vertical hook (豎鉤): crisp flick up-left
            pts = list(pts) + [(p_end[0] - 32.0, p_end[1] + 24.0)]
        elif s.a2 == 5 and dx_e > 15:
            # Rightward curved hook (豎彎鉤 / 乚, as in 電/己/也): crisp flick upward!
            pts = list(pts) + [(p_end[0] + 4.0, p_end[1] + 44.0)]

    # For Xiaozhuan: gently straighten overly swoopy na into balanced seal curve
    if script_key == "xiaozhuan" and s.kind == "na" and len(pts) >= 4:
        pts = _chaikin_open(pts, iterations=1)

    return pts, s.kind


def _chain_connected_paths(
    paths: List[Tuple[List[Pt], str]],
    snap_dist: float,
    max_chain: int = 3,
) -> List[Tuple[List[Pt], str]]:
    """
    Merge strokes whose endpoints meet (e.g. top-bar + right-stem of 囗/冂/广/口/日)
    so Xiaozhuan/Jinwen/Caoshu/Lishu can smoothly round corners into authentic arches!
    """
    used = [False] * len(paths)
    chained: List[Tuple[List[Pt], str]] = []
    for i in range(len(paths)):
        if used[i]:
            continue
        pts_i, kind_i = paths[i]
        if len(pts_i) < 2:
            used[i] = True
            continue
        cur = list(pts_i)
        used[i] = True
        chain_cnt = 1
        while chain_cnt < max_chain:
            end_pt = cur[-1]
            best_j = -1
            best_d = snap_dist
            for j in range(len(paths)):
                if used[j] or len(paths[j][0]) < 2:
                    continue
                d = math.hypot(paths[j][0][0][0] - end_pt[0], paths[j][0][0][1] - end_pt[1])
                if d < best_d:
                    best_d = d
                    best_j = j
            if best_j < 0:
                break
            used[best_j] = True
            cur.extend(paths[best_j][0][1:])
            chain_cnt += 1
        chained.append((cur, kind_i))
    return chained


def _apply_organic_wobble(pts: List[Pt], amp: float, seed: int) -> List[Pt]:
    """Apply smooth low-frequency deterministic hand-drawn wobble along a centerline."""
    if amp <= 0.1 or len(pts) < 3:
        return pts
    out = []
    phase = _hash_float(seed, 1) * math.pi
    freq = 1.4 + 0.6 * abs(_hash_float(seed, 2))
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        t = i / (n - 1)
        # Tangent normal
        p_prev = pts[max(0, i - 1)]
        p_next = pts[min(n - 1, i + 1)]
        dx, dy = p_next[0] - p_prev[0], p_next[1] - p_prev[1]
        l = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / l, dx / l
        # Envelope gently zero at endpoints or tiny at ends
        w = amp * math.sin(math.pi * t * freq + phase) * (0.35 + 0.65 * math.sin(math.pi * t))
        out.append((x + nx * w, y + ny * w))
    return out


def _sweep_ribbon_cw(
    pts: List[Pt],
    hw_fn,
    cap_style: str = "round",
) -> List[List[float]]:
    """
    Sweep an open centerline polyline `pts` into a clean, non-self-intersecting
    TrueType Y-up CW closed polygon (signed_area < 0).
    `cap_style`: "round" (semicircular caps), "pointed" (sharp knife tips for Jiagu),
                 "soft" (blunt-rounded organic brush tip).
    """
    # Deduplicate near-identical points
    clean = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) >= 2.5:
            clean.append(p)
    if len(clean) < 2:
        # Very short dot -> organic pebble/oval
        cx, cy = pts[0]
        r = max(6.0, hw_fn(0.5))
        poly = []
        n_ang = 10
        # CW in Y-up => decreasing angle
        for k in range(n_ang):
            ang = -2.0 * math.pi * k / n_ang
            poly.append([cx + r * 1.12 * math.cos(ang), cy + r * 0.92 * math.sin(ang)])
        return poly

    n = len(clean)
    # Cumulative arc fraction t in [0..1]
    cum = [0.0]
    for i in range(n - 1):
        cum.append(cum[-1] + math.hypot(clean[i + 1][0] - clean[i][0], clean[i + 1][1] - clean[i][1]))
    total = max(1.0, cum[-1])
    ts = [c / total for c in cum]

    left_pts: List[Pt] = []
    right_pts: List[Pt] = []
    for i in range(n):
        if i == 0:
            dx, dy = clean[1][0] - clean[0][0], clean[1][1] - clean[0][1]
        elif i == n - 1:
            dx, dy = clean[-1][0] - clean[-2][0], clean[-1][1] - clean[-2][1]
        else:
            dx1, dy1 = clean[i][0] - clean[i - 1][0], clean[i][1] - clean[i - 1][1]
            l1 = math.hypot(dx1, dy1) or 1.0
            dx2, dy2 = clean[i + 1][0] - clean[i][0], clean[i + 1][1] - clean[i][1]
            l2 = math.hypot(dx2, dy2) or 1.0
            dx, dy = dx1 / l1 + dx2 / l2, dy1 / l1 + dy2 / l2
        l = math.hypot(dx, dy)
        if l < 1e-4:
            dx, dy = clean[min(n - 1, i + 1)][0] - clean[max(0, i - 1)][0], clean[min(n - 1, i + 1)][1] - clean[max(0, i - 1)][1]
            l = math.hypot(dx, dy) or 1.0
        tx, ty = dx / l, dy / l
        # Left normal (CCW 90° from tangent): (-ty, tx); Right normal: (ty, -tx)
        nx, ny = -ty, tx
        hw = max(2.2, hw_fn(ts[i]))
        left_pts.append((clean[i][0] + nx * hw, clean[i][1] + ny * hw))
        right_pts.append((clean[i][0] - nx * hw, clean[i][1] - ny * hw))

    # Build CW polygon in Y-up:
    # Going forward along LEFT side, rounding around END cap (left -> tip -> right),
    # going backward along RIGHT side, rounding around START cap (right -> tip -> left)
    # Wait: check orientation! If stroke goes +X (tx=1, ty=0), left is +Y (top), right is -Y (bottom).
    # Top going right -> End cap going down -> Bottom going left -> Start cap going up == CLOCKWISE (area < 0)!!
    poly: List[List[float]] = []

    # Start cap (from right_pts[0] around start tip to left_pts[0])
    tx0 = clean[1][0] - clean[0][0]
    ty0 = clean[1][1] - clean[0][1]
    l0 = math.hypot(tx0, ty0) or 1.0
    tx0 /= l0; ty0 /= l0
    hw0 = max(2.2, hw_fn(0.0))
    if cap_style == "pointed":
        tip_ext = hw0 * 1.35
        poly.append([clean[0][0] - tx0 * tip_ext, clean[0][1] - ty0 * tip_ext])
    else:
        ang0 = math.atan2(-tx0, ty0)  # angle of right normal (ty0, -tx0)
        steps = 4 if cap_style == "round" else 3
        for k in range(1, steps):
            a = ang0 - math.pi * k / steps  # sweep CW through back (-tx0, -ty0) to left (-ty0, tx0)
            poly.append([clean[0][0] + hw0 * math.cos(a), clean[0][1] + hw0 * math.sin(a)])

    # Forward along left side
    for p in left_pts:
        poly.append([p[0], p[1]])

    # End cap (from left_pts[-1] around end tip to right_pts[-1])
    tx1 = clean[-1][0] - clean[-2][0]
    ty1 = clean[-1][1] - clean[-2][1]
    l1 = math.hypot(tx1, ty1) or 1.0
    tx1 /= l1; ty1 /= l1
    hw1 = max(2.2, hw_fn(1.0))
    if cap_style == "pointed":
        tip_ext = hw1 * 1.45
        poly.append([clean[-1][0] + tx1 * tip_ext, clean[-1][1] + ty1 * tip_ext])
    else:
        ang1 = math.atan2(tx1, -ty1)  # angle of left normal (-ty1, tx1)
        steps = 4 if cap_style == "round" else 3
        for k in range(1, steps):
            a = ang1 - math.pi * k / steps  # sweep CW through front (+tx1, +ty1) to right
            poly.append([clean[-1][0] + hw1 * math.cos(a), clean[-1][1] + hw1 * math.sin(a)])

    # Backward along right side
    for p in reversed(right_pts):
        poly.append([p[0], p[1]])

    # Ensure strictly CW (signed_area < 0)
    area = 0.0
    m = len(poly)
    for i in range(m):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % m]
        area += x1 * y2 - x2 * y1
    if area > 0:
        poly.reverse()
    return poly


def _find_primary_lishu_bozhe(paths: List[Tuple[List[Pt], str]]) -> int:
    """Select at most ONE primary wide horizontal or na stroke for 蠶頭雁尾 in Lishu."""
    best_idx = -1
    best_score = 0.0
    for i, (pts, kind) in enumerate(paths):
        if len(pts) < 2:
            continue
        dx = pts[-1][0] - pts[0][0]
        dy = pts[-1][1] - pts[0][1]
        length = _polyline_length(pts)
        if kind == "na" and dx > 120 and dy < -80:
            score = length * 1.35
        elif kind == "heng" and dx > 200 and abs(dy) < 70:
            score = length
        else:
            continue
        if score > best_score:
            best_score = score
            best_idx = i
    return best_idx


def generate_historical_contours(
    strokes: List[Stroke],
    script_key: str,
    density_scale: float = 1.0,
    is_subcomponent: bool = False,
) -> List[List[List[float]]]:
    """
    Render a list of KAGE/CGB Strokes (in 0..200 space) directly in authentic
    historical calligraphy/paleography style for `script_key`:
      'jiagu' | 'jinwen' | 'xiaozhuan' | 'caoshu' | 'kaishu'
    Returns list of CW outer contours in 5type TrueType 1000 UPM Y-up space.
    """
    if not strokes:
        return []

    # Density thinning for very dense glyphs (15+ strokes) so strokes don't merge into black blocks
    n_s = len(strokes)
    d_mult = density_scale * (1.0 if n_s <= 10 else max(0.68, 1.0 - (n_s - 10) * 0.018))

    # 1. Decode strokes to script-proportioned centerlines
    raw_paths: List[Tuple[List[Pt], str]] = []
    for s in strokes:
        pts, kind = _stroke_to_centerline(s, script_key, is_subcomponent=is_subcomponent)
        if len(pts) >= 2:
            raw_paths.append((pts, kind))
    if not raw_paths:
        return []

    # 2. Chain connected corners (囗 / 广 / 冂 / 口 / 日 / 目) for rounded-arch scripts
    if script_key == "xiaozhuan":
        paths = _chain_connected_paths(raw_paths, snap_dist=38.0, max_chain=4)
    elif script_key == "jinwen":
        paths = _chain_connected_paths(raw_paths, snap_dist=32.0, max_chain=3)
    elif script_key == "caoshu":
        paths = _chain_connected_paths(raw_paths, snap_dist=42.0, max_chain=4)
    elif script_key in ("kaishu", "lishu"):
        paths = raw_paths  # Keep open-cornered handwritten Kaishu stroke separation!
    else:  # jiagu: keep crisp carved separate cuts
        paths = raw_paths

    contours: List[List[List[float]]] = []

    # 3. Render each path with script-authentic geometry & brush pressure
    for idx, (pts, kind) in enumerate(paths):
        seed = int(round(pts[0][0] * 13 + pts[0][1] * 31 + pts[-1][0] * 7 + idx * 97))
        length = _polyline_length(pts)

        if script_key == "jiagu":
            # Crisp bone-knife carving: slender pointed spindle taper, slight carved angularity
            base_hw = 14.8 * d_mult
            # Keep crisp angular bone cuts (3-6 segments), slight organic chisel deviation
            rpts = _resample_polyline(pts, step=55.0, min_pts=4, max_pts=10)
            rpts = _apply_organic_wobble(rpts, amp=min(5.0, length * 0.025), seed=seed)
            if length < 55.0:
                hw_fn = lambda t, b=base_hw: b * (0.45 + 0.55 * math.sin(math.pi * t))
            else:
                hw_fn = lambda t, b=base_hw: b * (0.30 + 0.78 * (math.sin(math.pi * t) ** 0.55))
            contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="pointed"))

        elif script_key == "jinwen":
            # Cast bronze: plump rounded terminals, curved organic bends, warm heavy body
            base_hw = 23.2 * d_mult
            rpts = _chaikin_open(pts, iterations=2) if len(pts) >= 3 else pts
            rpts = _resample_polyline(rpts, step=28.0, min_pts=5, max_pts=22)
            rpts = _apply_organic_wobble(rpts, amp=min(7.5, length * 0.032), seed=seed)
            if length < 65.0:
                # Plump bronze teardrop/dot
                hw_fn = lambda t, b=base_hw: b * (0.85 + 0.32 * math.sin(math.pi * t))
            else:
                # Slightly bulbous cast-bronze terminals (肥筆)
                hw_fn = lambda t, b=base_hw: b * (1.10 - 0.14 * math.sin(math.pi * t))
            contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="round"))

        elif script_key == "xiaozhuan":
            # Small Seal (玉筋篆): uniform sinuous iron-wire curves, heavily rounded arches!
            base_hw = 22.8 * d_mult
            rpts = _chaikin_open(pts, iterations=3) if len(pts) >= 3 else pts
            rpts = _resample_polyline(rpts, step=24.0, min_pts=6, max_pts=26)
            rpts = _apply_organic_wobble(rpts, amp=min(4.0, length * 0.018), seed=seed)
            hw_fn = lambda t, b=base_hw: b * (0.98 + 0.05 * math.sin(2.0 * math.pi * t))
            contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="round"))

        elif script_key == "caoshu":
            # Cursive: sweeping loops, expressive brush pressure, fluid connected ligatures!
            base_hw = 16.5 * d_mult
            rpts = _chaikin_open(pts, iterations=3) if len(pts) >= 3 else pts
            rpts = _resample_polyline(rpts, step=22.0, min_pts=5, max_pts=24)
            rpts = _apply_organic_wobble(rpts, amp=min(12.5, length * 0.052), seed=seed)
            # Expressive thick entry/turns, swift calligraphic release
            hw_fn = lambda t, b=base_hw: b * (1.38 * ((1.0 - t) ** 0.55) + 0.48 * t + 0.22 * math.sin(2.5 * math.pi * t))
            contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="round"))

            # Cursive hairline ligature (游絲連筆) to next stroke when naturally close!
            if idx + 1 < len(paths):
                p_end = rpts[-1]
                p_nxt = paths[idx + 1][0][0]
                dist = math.hypot(p_nxt[0] - p_end[0], p_nxt[1] - p_end[1])
                if 16.0 < dist < 340.0:
                    mx = 0.5 * (p_end[0] + p_nxt[0]) + 0.16 * (p_nxt[1] - p_end[1])
                    my = 0.5 * (p_end[1] + p_nxt[1]) - 0.16 * (p_nxt[0] - p_end[0])
                    lig_pts = _eval_quad(p_end, (mx, my), p_nxt, 7)
                    lig_hw = max(3.8, 6.8 * d_mult * (1.0 - dist / 520.0))
                    contours.append(_sweep_ribbon_cw(
                        lig_pts,
                        lambda t, b=lig_hw: b * (1.18 - 0.38 * math.sin(math.pi * t)),
                        cap_style="round",
                    ))

        else:  # kaishu (Col 5 of 5type-pdf.pdf): upright handwritten brush Kaishu
            base_hw = 19.8 * d_mult
            rpts = _resample_polyline(pts, step=26.0, min_pts=5, max_pts=22)
            rpts = _apply_organic_wobble(rpts, amp=min(3.8, length * 0.018), seed=seed)
            if kind == "pie":
                # Handwritten Kaishu pie: brush press at start, crisp tapered exit
                hw_fn = lambda t, b=base_hw: b * (1.16 - 0.72 * (t ** 1.25))
                contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="pointed"))
            elif kind == "na":
                # Handwritten Kaishu na: slender entry, press at foot, tapered exit
                hw_fn = lambda t, b=base_hw: b * (0.58 + 0.72 * math.exp(-((t - 0.76) / 0.22) ** 2) * (1.0 - 0.55 * max(0.0, (t - 0.85) / 0.15)))
                contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="pointed"))
            elif kind == "heng":
                # Handwritten Kaishu horizontal: slightly slimmer than vertical, slight press at start/end
                hw_fn = lambda t, b=base_hw: b * 0.88 * (1.08 - 0.14 * math.sin(math.pi * t))
                contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="round"))
            else:
                # Upright Kaishu vertical / bend: crisp press at entry, natural brush body
                hw_fn = lambda t, b=base_hw: b * (1.14 - 0.18 * t)
                contours.append(_sweep_ribbon_cw(rpts, hw_fn, cap_style="round"))

    return contours
