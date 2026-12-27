#!/usr/bin/env python3
"""
CBF Chinese Character Generator Interactive CLI (倉頡碼字形產生器指令列工具)

Demonstrates the exact parameter interface from Chu Bong-Foo's book
《倉頡輸入法與中文字形產生器》 Section 10.2 & 10.3:
  - Input by Cangjie 5 code (e.g. 'ab' -> 明, 'wgf' -> 黑) or Unicode character
  - Style selection via name (ming/hei/yuan/kai/li) or book CL register
  - BX=4 空心體 (hollow outline), BX=5 斜體 (italic X + Y/8), weight scaling
  - Outputs PNG image or ASCII 128x128 / 32x32 bitmap matrix
"""

import argparse
import os
import sys
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cbf_core import STYLES, GlyphDatabase
from cbf_strokes import generate_glyph_contours


def render_char_image(db: GlyphDatabase, ch: str, style_key: str,
                      size: int = 128, hollow: bool = False,
                      italic: bool = False, weight: float = 1.0) -> Image.Image:
    style = STYLES[style_key]
    cp = ord(ch)
    strokes = db.get_char_strokes(cp)
    contours = generate_glyph_contours(
        strokes, style,
        is_cjk=(0x3100 <= cp <= 0x9FFF),
        is_ascii=(0x0021 <= cp <= 0x007E),
        weight_scale=weight,
        italic=italic,
    )
    scale = size / 1000.0
    img = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(img)
    for c in contours:
        poly = [(x * scale, (880.0 - y) * scale) for x, y in c]
        if len(poly) >= 3:
            draw.polygon(poly, fill=0)

    if hollow:
        # Book Section 10.7 OUTLINE (空心體): XOR shifted bitmap to extract 1px outline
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
    parser = argparse.ArgumentParser(description="CBF Cangjie Character Generator CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--cangjie", "-c", help="Cangjie 5 code (e.g. ab, wgf, dppa)")
    group.add_argument("--char", "-u", help="Unicode character (e.g. 明)")
    parser.add_argument("--style", "-s", default="ming", choices=list(STYLES.keys()))
    parser.add_argument("--size", type=int, default=128, help="Bitmap size (book default <=128)")
    parser.add_argument("--hollow", action="store_true", help="BX=4 空心體")
    parser.add_argument("--italic", action="store_true", help="BX=5 斜體 (X + Y/8)")
    parser.add_argument("--weight", type=float, default=1.0, help="BX=7/8 stroke weight multiplier")
    parser.add_argument("--out", "-o", help="Output PNG path (prints ASCII preview if omitted)")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db = GlyphDatabase(
        os.path.join(root, "data", "gw_cache.json"),
        os.path.join(root, "data", "cangjie5.base.dict.yaml"),
    )

    if args.cangjie:
        chars = db.lookup_cangjie(args.cangjie)
        if not chars:
            print(f"No character found for Cangjie code: {args.cangjie}")
            sys.exit(1)
        ch = chars[0]
        print(f"Cangjie '{args.cangjie}' -> {ch} (all matches: {''.join(chars[:10])})")
    else:
        ch = args.char[0]
        cj = db.char_to_cj.get(ch, "?")
        print(f"Char '{ch}' (U+{ord(ch):04X}, Cangjie 5: {cj})")

    img = render_char_image(db, ch, args.style, size=args.size,
                            hollow=args.hollow, italic=args.italic, weight=args.weight)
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
