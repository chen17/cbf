#!/usr/bin/env python3
"""
CBF Chinese Character Generator Interactive CLI — SCG.EXE Vector Edition

Generates single-character bitmaps directly from Chu Bong-Foo's SCG.EXE
Cangjie vector database (data/scg_strokes.json) in all five styles (ming/hei/yuan/kai/li),
with optional BX=4 hollow (空心體) and BX=5 italic (斜體 X + Y/8).
"""

import argparse
import os
import sys
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cbf_core import STYLES, SCGDatabase
from cbf_strokes import generate_glyph_contours


def render_char_image(db: SCGDatabase, ch_or_code: str, is_cangjie: bool,
                      style_key: str, size: int = 128, hollow: bool = False,
                      italic: bool = False, weight: float = 1.0) -> Image.Image:
    style = STYLES[style_key]
    strokes = db.get_cangjie_strokes(ch_or_code) if is_cangjie else db.get_char_strokes(ord(ch_or_code[0]))
    contours = generate_glyph_contours(
        strokes, style, is_cjk=True, is_ascii=False, weight_scale=weight, italic=italic,
    )
    scale = size / 1000.0
    img = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(img)
    for c in contours:
        poly = [(x * scale, (880.0 - y) * scale) for x, y in c]
        if len(poly) >= 3:
            draw.polygon(poly, fill=0)

    if hollow:
        px = img.load()
        out = Image.new("L", (size, size), 255)
        opx = out.load()
        for y in range(size):
            for x in range(size):
                if px[x, y] == 0:
                    edge = (
                        x == 0 or y == 0 or x == size - 1 or y == size - 1
                        or px[x - 1, y] > 0 or px[x + 1, y] > 0
                        or px[x, y - 1] > 0 or px[x, y + 1] > 0
                    )
                    if edge:
                        opx[x, y] = 0
        return out
    return img


def main():
    parser = argparse.ArgumentParser(description="CBF Cangjie Character Generator CLI (SCG.EXE)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--cangjie", "-c", help="Cangjie code in SCG.EXE (e.g. ab, wgf, wrbc, dppa, dfle)")
    group.add_argument("--char", "-u", help="Unicode character (e.g. 明)")
    parser.add_argument("--style", "-s", default="ming", choices=list(STYLES.keys()))
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--hollow", action="store_true", help="BX=4 空心體")
    parser.add_argument("--italic", action="store_true", help="BX=5 斜體 (X + Y/8)")
    parser.add_argument("--weight", type=float, default=1.0)
    parser.add_argument("--out", "-o", help="Output PNG path")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db = SCGDatabase(os.path.join(root, "data", "scg_strokes.json"))

    if args.cangjie:
        chars = db.lookup_cangjie(args.cangjie)
        print(f"SCG Cangjie '{args.cangjie}' -> matches: {''.join(chars[:10]) or '(raw SCG code)'}")
        img = render_char_image(db, args.cangjie, True, args.style, args.size, args.hollow, args.italic, args.weight)
    else:
        ch = args.char[0]
        cj = db.char_to_code.get(ord(ch), "?")
        print(f"Char '{ch}' (U+{ord(ch):04X}, SCG Cangjie: {cj})")
        img = render_char_image(db, ch, False, args.style, args.size, args.hollow, args.italic, args.weight)

    if args.out:
        img.save(args.out)
        print(f"Saved {args.style} bitmap ({args.size}x{args.size}) -> {args.out}")
    else:
        small = img.resize((32, 32))
        px = small.load()
        for y in range(32):
            print("".join("##" if px[x, y] < 160 else "  " for x in range(32)))


if __name__ == "__main__":
    main()
