#!/usr/bin/env python3
"""
Build five TrueType fonts (甲骨文、金文、小篆、草書、手寫楷書) from Chu Bong-Foo's
180-page handwritten 5-script historical manuscript (5type-pdf.zip -> data/5type_glyphs.json).

Outputs (preserving all existing CBF-*.ttf, CBF-SCG-*.ttf, CBF-2010-*.ttf untouched):
  fonts/CBF-5Type-Jiagu.ttf      (朱氏五體甲骨文 / CBF 5Type Jiagu,      741 CJK)
  fonts/CBF-5Type-Jinwen.ttf     (朱氏五體金文   / CBF 5Type Jinwen,   1,005 CJK)
  fonts/CBF-5Type-Xiaozhuan.ttf  (朱氏五體小篆   / CBF 5Type Xiaozhuan,1,230 CJK)
  fonts/CBF-5Type-Caoshu.ttf     (朱氏五體草書   / CBF 5Type Caoshu,   1,231 CJK)
  fonts/CBF-5Type-Kaishu.ttf     (朱氏五體手寫楷書 / CBF 5Type Kaishu, 1,231 CJK)
"""

import argparse
import json
import math
import os
import sys
import time
from typing import Dict, List, Tuple

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cbf_ascii_punct import SUPPORTED_CJK_PUNCT, generate_cjk_punctuation, trace_scg_ascii_bitmap
from cbf_core import STYLES as BASE_STYLES

SCRIPT_SPECS = [
    ("jiagu",     "CBF-5Type-Jiagu.ttf",     "CBF 5Type Jiagu",     "朱氏五體甲骨文",   "CBF5TypeJiagu-Regular",     "Oracle Bone Script (甲骨文)", "kai"),
    ("jinwen",    "CBF-5Type-Jinwen.ttf",    "CBF 5Type Jinwen",    "朱氏五體金文",     "CBF5TypeJinwen-Regular",    "Bronze Script (金文)",        "yuan"),
    ("xiaozhuan", "CBF-5Type-Xiaozhuan.ttf", "CBF 5Type Xiaozhuan", "朱氏五體小篆",     "CBF5TypeXiaozhuan-Regular", "Small Seal Script (小篆)",    "yuan"),
    ("caoshu",    "CBF-5Type-Caoshu.ttf",    "CBF 5Type Caoshu",    "朱氏五體草書",     "CBF5TypeCaoshu-Regular",    "Cursive Script (草書)",              "kai"),
    ("kaishu",    "CBF-5Type-Kaishu.ttf",    "CBF 5Type Kaishu",    "朱氏五體手寫楷書", "CBF5TypeKaishu-Regular",    "Handwritten Regular Script (手寫楷書)", "kai"),
]


def _polygon_to_qcurve_pen(pen: TTGlyphPen, pts: List[List[int]], corner_cos: float = 0.48) -> None:
    """
    Emit a closed contour using TrueType quadratic B-splines:
      - Sharp corners (turn angle > ~61 deg, cos < corner_cos) remain on-curve points.
      - Smooth bends become off-curve quadratic control points so TrueType's
        implicit midpoints produce C1-smooth calligraphic curves with minimal points.
    """
    n = len(pts)
    if n < 3:
        return

    is_on = [True] * n
    for i in range(n):
        x0, y0 = pts[(i - 1) % n]
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx1, dy1 = x1 - x0, y1 - y0
        dx2, dy2 = x2 - x1, y2 - y1
        l1 = math.hypot(dx1, dy1)
        l2 = math.hypot(dx2, dy2)
        if l1 < 1e-6 or l2 < 1e-6:
            is_on[i] = True
            continue
        cos_a = (dx1 * dx2 + dy1 * dy2) / (l1 * l2)
        # Keep sharp tips/corners and long straight edges crisp; curve smooth bends
        if cos_a >= corner_cos and max(l1, l2) <= 130.0:
            is_on[i] = False

    # If every single point is off-curve (pure smooth closed loop), TTGlyphPen handles
    # qCurveTo(..., None) natively as an all-off-curve closed quadratic B-spline!
    if not any(is_on):
        pen.qCurveTo(*[(p[0], p[1]) for p in pts], None)
        pen.closePath()
        return

    # Rotate so we start at an on-curve point
    first_on = is_on.index(True)
    pts_r = pts[first_on:] + pts[:first_on]
    on_r = is_on[first_on:] + is_on[:first_on]

    pen.moveTo((pts_r[0][0], pts_r[0][1]))
    off_buf: List[Tuple[int, int]] = []
    for i in range(1, n):
        pt = (pts_r[i][0], pts_r[i][1])
        if on_r[i]:
            if off_buf:
                pen.qCurveTo(*off_buf, pt)
                off_buf = []
            else:
                pen.lineTo(pt)
        else:
            off_buf.append(pt)
    # Close back to pts_r[0]
    start_pt = (pts_r[0][0], pts_r[0][1])
    if off_buf:
        pen.qCurveTo(*off_buf, start_pt)
    else:
        pen.lineTo(start_pt)
    pen.closePath()


def _contours_to_ttglyph_qcurve(contours: List[List[List[int]]]):
    pen = TTGlyphPen(None)
    for pts in contours:
        if len(pts) >= 3:
            _polygon_to_qcurve_pen(pen, pts)
    g = pen.glyph()
    if g.numberOfContours > 1 and hasattr(g, "flags") and len(g.flags) > 0:
        g.flags[0] |= flagOverlapSimple
    return g


def _contours_to_ttglyph_poly(contours: List[List[Tuple[int, int]]]):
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


def _make_notdef():
    outer = [(100, 0), (100, 780), (600, 780), (600, 0)]
    inner = [(160, 60), (540, 60), (540, 720), (160, 720)]
    return _contours_to_ttglyph_poly([outer, inner])


def build_script_font(
    script_key: str,
    out_path: str,
    name_en: str,
    name_zh: str,
    ps_name: str,
    label_desc: str,
    punct_style_key: str,
    glyphs_hex: Dict[str, List[List[List[int]]]],
    ascii_bmps: Dict[int, str],
) -> None:
    t0 = time.time()
    pstyle = BASE_STYLES[punct_style_key]

    glyph_order = [".notdef", "space"]
    cmap: Dict[int, str] = {0x0020: "space"}
    glyf_map = {
        ".notdef": _make_notdef(),
        "space": _contours_to_ttglyph_poly([]),
    }
    metrics = {
        ".notdef": (700, 100),
        "space": (500, 0),
    }

    # 1. ASCII (0x21..0x7E)
    for cp in sorted(ascii_bmps.keys()):
        gname = f"uni{cp:04X}"
        glyph_order.append(gname)
        cmap[cp] = gname
        contours = trace_scg_ascii_bitmap(ascii_bmps[cp], pstyle)
        g = _contours_to_ttglyph_poly(contours)
        glyf_map[gname] = g
        if g.numberOfContours > 0:
            g.recalcBounds(None)
            lsb = g.xMin
        else:
            lsb = 0
        metrics[gname] = (500, lsb)

    # 2. CJK punctuation
    for cp in sorted(SUPPORTED_CJK_PUNCT):
        gname = f"uni{cp:04X}"
        glyph_order.append(gname)
        cmap[cp] = gname
        contours = generate_cjk_punctuation(cp, pstyle)
        g = _contours_to_ttglyph_poly(contours)
        glyf_map[gname] = g
        if g.numberOfContours > 0:
            g.recalcBounds(None)
            lsb = g.xMin
        else:
            lsb = 0
        metrics[gname] = (1000, lsb)

    # 3. Authentic handwritten 5-script CJK glyphs from 5type-pdf.pdf
    cjk_count = 0
    for hex_cp, contours in sorted(glyphs_hex.items(), key=lambda kv: int(kv[0], 16)):
        cp = int(hex_cp, 16)
        gname = f"uni{cp:04X}"
        if gname in glyf_map:
            continue
        glyph_order.append(gname)
        cmap[cp] = gname
        g = _contours_to_ttglyph_qcurve(contours)
        glyf_map[gname] = g
        if g.numberOfContours > 0:
            g.recalcBounds(None)
            lsb = g.xMin
        else:
            lsb = 0
        metrics[gname] = (1000, lsb)
        cjk_count += 1

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=880, descent=-120, lineGap=0)

    desc = (
        f"Vectorized {label_desc} TrueType font traced from Chu Bong-Foo's (朱邦復) "
        f"180-page handwritten 5-script historical manuscript (cbflabs.com/downsite/tec/cbflabs/5type-pdf.zip), "
        f"containing {cjk_count} authentic CJK glyphs."
    )
    fb.setupNameTable({
        "familyName": {"en": name_en, "zh-TW": name_zh},
        "styleName": {"en": "Regular", "zh-TW": "標準"},
        "uniqueFontIdentifier": f"1.000;CBF-5Type;{ps_name}",
        "fullName": {"en": f"{name_en} Regular", "zh-TW": name_zh},
        "version": "Version 1.000 (5type-pdf Handwritten Vector)",
        "psName": ps_name,
        "manufacturer": "CBF Five-Script Historical Font Builder",
        "designer": "Based on Chu Bong-Foo (朱邦復) 5type-pdf.zip Handwritten Manuscript",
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
    sz_kb = os.path.getsize(out_path) / 1024.0
    print(f"[{script_key:9s}] {name_zh} -> {out_path} ({cjk_count} CJK, {len(glyph_order)} total glyphs, {sz_kb:.1f} KB, {time.time()-t0:.2f}s)")


def main():
    parser = argparse.ArgumentParser(description="Build 5 historical script TTFs from 5type-pdf.pdf")
    parser.add_argument("--outdir", default=None)
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.path.join(root, "data", "5type_glyphs.json")
    scg_path = os.path.join(root, "data", "scg_strokes.json")
    outdir = args.outdir or os.path.join(root, "fonts")

    with open(db_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    scripts = data["scripts"]

    ascii_bmps: Dict[int, str] = {}
    if os.path.exists(scg_path):
        with open(scg_path, "r", encoding="utf-8") as sf:
            ascii_bmps = {int(k): v for k, v in json.load(sf).get("ascii_bmps", {}).items()}

    for skey, fname, en, zh, ps, desc, pstyle in SCRIPT_SPECS:
        src_key = "lishu" if skey == "kaishu" and "kaishu" not in scripts else skey
        build_script_font(
            skey,
            os.path.join(outdir, fname),
            en, zh, ps, desc, pstyle,
            scripts[src_key],
            ascii_bmps,
        )


if __name__ == "__main__":
    main()
