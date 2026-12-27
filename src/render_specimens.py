#!/usr/bin/env python3
"""
Render high-resolution visual specimen sheets directly from the compiled TTF fonts
using Pillow + FreeType so we can inspect real font rasterization across all 5 styles.
"""

import argparse
import os
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cbf_core import STYLES


STYLE_ORDER = ["ming", "hei", "yuan", "kai", "li"]


def render_comparison(font_dir: str, out_png: str, prefix: str = "CBF-", edition_title: str = "SCG.EXE Vector Edition") -> None:
    W, H = 2000, 1720
    img = Image.new("RGB", (W, H), (250, 249, 246))
    draw = ImageDraw.Draw(img)

    # Try loading a system font for crisp labels
    label_font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not os.path.exists(label_font_path):
        label_font_path = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
    lbl_lg = ImageFont.truetype(label_font_path, 26)
    lbl_sm = ImageFont.truetype(label_font_path, 18)

    # Header
    draw.rectangle([0, 0, W, 86], fill=(28, 32, 42))
    draw.text((36, 16), f"CBF Five-Font Generator ({edition_title}) — Ming / Hei / Yuan / Kai / Li", fill=(255, 255, 255), font=lbl_lg)
    draw.text((36, 52), "Chu Bong-Foo Parametric Vector Engine (18,617 CJK chars, 100% Big5) & Book 4-Phase (Qi/Cheng/Zhuan/He) Brush Styles", fill=(185, 195, 215), font=lbl_sm)

    # Load all 5 generated TTF fonts
    fonts_lg = {}
    fonts_md = {}
    fonts_sm = {}
    for skey in STYLE_ORDER:
        p = os.path.join(font_dir, f"{prefix}{skey.capitalize()}.ttf")
        fonts_lg[skey] = ImageFont.truetype(p, 96)
        fonts_md[skey] = ImageFont.truetype(p, 52)
        fonts_sm[skey] = ImageFont.truetype(p, 30)

    # Section 1: Side-by-side large specimen rows (each row = 1 font, showing key characters)
    sample_lg = "永明黑圓楷隸國龍倉頡三木水心戈也"
    sample_md = "中華文字基因產生器：橫直撇捺鉤點磔，起承轉合！ ABCabc123"

    y = 110
    for skey in STYLE_ORDER:
        st = STYLES[skey]
        # Card background
        draw.rounded_rectangle([24, y, W - 24, y + 225], radius=10, fill=(255, 255, 255), outline=(220, 222, 228), width=2)
        # Left badge
        badge_colors = {
            "ming": (45, 70, 120),
            "hei": (40, 40, 46),
            "yuan": (40, 118, 108),
            "kai": (132, 62, 44),
            "li": (98, 56, 118),
        }
        name_tag = f"{prefix.rstrip('-')} {skey.capitalize()}"
        draw.rounded_rectangle([38, y + 14, 325, y + 66], radius=6, fill=badge_colors[skey])
        draw.text((52, y + 25), f"{name_tag}  CL=0x{st.cl_byte:02X}", fill=(255, 255, 255), font=lbl_sm)
        flags = (
            f"b7={'1(Eq)' if st.b7_monoline else '0(Ctr)'} "
            f"b6={'1(4ph)' if st.b6_four_phase else '0(2ph)'} "
            f"b5={'1(Frm)' if st.b5_frame_mod else '0(Fix)'} "
            f"b4={'1(Rnd)' if st.b4_round_brush else '0(Sqr)'}"
        )
        draw.text((342, y + 28), flags, fill=(100, 106, 120), font=lbl_sm)

        # Render large sample line
        draw.text((42, y + 72), sample_lg, fill=(18, 20, 26), font=fonts_lg[skey])
        # Render medium sentence + ASCII
        draw.text((44, y + 178), sample_md, fill=(52, 56, 68), font=fonts_sm[skey])

        y += 242

    # Section 2: Huge zoomed-in stroke-anatomy strip across all 5 styles
    y += 14
    draw.text((36, y), "Zoomed Stroke-Anatomy Comparison (118px) — Ming / Hei / Yuan / Kai / Li", fill=(30, 35, 48), font=lbl_lg)
    y += 42
    draw.rounded_rectangle([24, y, W - 24, H - 24], radius=10, fill=(255, 255, 255), outline=(220, 222, 228), width=2)

    col_w = (W - 80) // 5
    for idx, skey in enumerate(STYLE_ORDER):
        st = STYLES[skey]
        x0 = 40 + idx * col_w
        p = os.path.join(font_dir, f"{prefix}{skey.capitalize()}.ttf")
        fz = ImageFont.truetype(p, 116)
        draw.text((x0 + 10, y + 12), f"{prefix.rstrip('-')} {skey.capitalize()}", fill=(75, 80, 96), font=lbl_sm)
        for ci, ch in enumerate(["永", "三", "木"]):
            draw.text((x0 + 8 + ci * 122, y + 48), ch, fill=(15, 18, 24), font=fz)
        for ci, ch in enumerate(["國", "龍", "心"]):
            draw.text((x0 + 8 + ci * 122, y + 186), ch, fill=(15, 18, 24), font=fz)
        if idx < 4:
            draw.line([(x0 + col_w - 8, y + 14), (x0 + col_w - 8, H - 38)], fill=(230, 232, 238), width=2)

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    img.save(out_png)
    print(f"Saved specimen PNG: {out_png} ({W}x{H})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--prefix", default="CBF-")
    parser.add_argument("--edition", default="SCG.EXE Vector Edition")
    args = parser.parse_args()
    render_comparison(args.font_dir, args.out, prefix=args.prefix, edition_title=args.edition)


if __name__ == "__main__":
    main()
