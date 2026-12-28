#!/usr/bin/env python3
"""
Build compact gzipped stroke databases for the browser web app (docs/data/).

Reads:
  data/scg_strokes.json    (1992 SCG.EXE 24x24 CHANGA strokes + 94 ASCII bitmaps)
  data/cg2010_strokes.json (2000 CGB.EXE 128x128 ALLCON semantic vectors)

Writes:
  docs/data/scg_web.json.gz
  docs/data/cgb_web.json.gz
"""

import gzip
import json
import os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT_DIR = os.path.join(ROOT, "docs", "data")


def build_scg_bundle() -> None:
    src_path = os.path.join(DATA_DIR, "scg_strokes.json")
    with open(src_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    # Group characters by Cangjie code (preserves exact cp -> code mapping)
    code_to_chars = defaultdict(list)
    for cp_str, code in raw["char_to_code"].items():
        code_to_chars[code].append(int(cp_str))

    chars_packed = {}
    for code, cps in code_to_chars.items():
        cps.sort()
        chars_packed[code] = "".join(chr(cp) for cp in cps)

    # Keep all codes that have strokes (18,589+ chars)
    bundle = {
        "v": 1,
        "engine": "scg1992",
        "grid": 24,
        "chars": chars_packed,
        "s": raw["code_strokes"],
        "a": raw["ascii_bmps"],
    }

    out_path = os.path.join(OUT_DIR, "scg_web.json.gz")
    payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(out_path, "wb", compresslevel=9) as gz:
        gz.write(payload)

    sz_kb = os.path.getsize(out_path) / 1024
    print(f"Wrote {out_path}: {len(chars_packed)} codes, {len(raw['char_to_code'])} chars, "
          f"{len(raw['code_strokes'])} stroke sets, {sz_kb:.1f} KB gz")


def build_cgb_bundle() -> None:
    src_path = os.path.join(DATA_DIR, "cg2010_strokes.json")
    with open(src_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    code_to_chars = defaultdict(list)
    for cp_str, code in raw["char_to_code"].items():
        code_to_chars[code].append(int(cp_str))

    chars_packed = {}
    for code, cps in code_to_chars.items():
        cps.sort()
        chars_packed[code] = "".join(chr(cp) for cp in cps)

    bundle = {
        "v": 1,
        "engine": "cgb2000",
        "grid": raw.get("grid", 120),
        "chars": chars_packed,
        "s": raw["strokes_by_code"],
    }

    out_path = os.path.join(OUT_DIR, "cgb_web.json.gz")
    payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(out_path, "wb", compresslevel=9) as gz:
        gz.write(payload)

    sz_kb = os.path.getsize(out_path) / 1024
    print(f"Wrote {out_path}: {len(chars_packed)} codes, {len(raw['char_to_code'])} chars, "
          f"{len(raw['strokes_by_code'])} stroke sets, {sz_kb:.1f} KB gz")


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    build_scg_bundle()
    build_cgb_bundle()


if __name__ == "__main__":
    main()
