#!/usr/bin/env python3
"""
Build the five TrueType fonts (明、黑、圓、楷、隸) directly from Chu Bong-Foo's
SCG.EXE vector database (data/scg_strokes.json).

Outputs:
  fonts/CBF-Ming.ttf  (朱氏明體)
  fonts/CBF-Hei.ttf   (朱氏黑體)
  fonts/CBF-Yuan.ttf  (朱氏圓體)
  fonts/CBF-Kai.ttf   (朱氏楷體)
  fonts/CBF-Li.ttf    (朱氏隸體)
"""

import argparse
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
from cbf_core import STYLES, SCGDatabase, StyleSpec
from cbf_strokes import generate_glyph_contours


_G_DB: SCGDatabase = None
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
            contours = generate_glyph_contours(strokes, _G_STYLE, is_cjk=True, is_ascii=False)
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
    db: SCGDatabase,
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
        f"Parametric CJK font built directly from Chu Bong-Foo's SCG.EXE "
        f"(cbflabs.com/down/show.php?id=62&down=1) and 《倉頡輸入法與中文字形產生器》 "
        f"(CL=0x{style.cl_byte:02X})."
    )
    fb.setupNameTable({
        "familyName": {"en": style.name_en, "zh-TW": style.name_zh},
        "styleName": {"en": "Regular", "zh-TW": "標準"},
        "uniqueFontIdentifier": f"2.000;CBF-SCG;{style.ps_name}",
        "fullName": {"en": f"{style.name_en} Regular", "zh-TW": style.name_zh},
        "version": "Version 2.000 (SCG.EXE Vector)",
        "psName": style.ps_name,
        "manufacturer": "CBF Five-Font Generator (SCG.EXE Edition)",
        "designer": "Based on Chu Bong-Foo (朱邦復) SCG.EXE & 《倉頡輸入法與中文字形產生器》",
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
    "永明黑圓楷隸國龍倉頡書道風水木火土心戈也一二三大口女"
    "鬼面日曰學體產起中華文字基因產生器輸入法橫直撇捺鉤點磔起承轉合"
    "鬱龜鸞齉鳳麟鶴鑿矗鑫森淼焱垚皮公圣豸椔巴分才"
    "！：，。「」『』（ ）—…《》、？；"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
)


def main():
    parser = argparse.ArgumentParser(description="Build CBF Ming/Hei/Yuan/Kai/Li fonts from SCG.EXE")
    parser.add_argument("--styles", nargs="+", default=["ming", "hei", "yuan", "kai", "li"],
                        choices=list(STYLES.keys()))
    parser.add_argument("--sample", action="store_true",
                        help="Quick ~180-glyph test build for visual inspection")
    parser.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 4))
    parser.add_argument("--outdir", default=None)
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.path.join(root, "data", "scg_strokes.json")
    outdir = args.outdir or os.path.join(root, "fonts_sample" if args.sample else "fonts")

    t0 = time.time()
    db = SCGDatabase(db_path)
    print(f"Loaded SCG.EXE vector DB: {len(db.char_to_code)} CJK chars, {len(db.ascii_bmps)} ASCII ({time.time()-t0:.2f}s)")

    all_cps = set(db.char_to_code.keys()) | set(db.ascii_bmps.keys()) | set(SUPPORTED_CJK_PUNCT)
    if args.sample:
        cps = sorted({ord(ch) for ch in SAMPLE_TEXT if ord(ch) in all_cps})
    else:
        cps = sorted(all_cps)

    for skey in args.styles:
        style = STYLES[skey]
        fname = f"CBF-SCG-{skey.capitalize()}.ttf"
        build_single_font(db, style, cps, os.path.join(outdir, fname), workers=args.workers)


if __name__ == "__main__":
    main()
