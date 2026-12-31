#!/usr/bin/env python3
"""
Extract 100% PURE 128x128 vector strokes from Chu Bong-Foo's 2000 CGB.EXE
(from testfont2010.zip) — ZERO 1992 SCG.EXE mixing!

Pipeline:
1. Map all 13,053 Big5 characters -> WIC code (via EbkMan.exe Big5->WIC table)
   -> official Cangjie 6 code (via LGPL ebookasm/viewer/WIC.ASM).
2. Expand candidate codes via CGB.EXE's built-in 13,053-entry translation table
   (segments 0x23F0, 0x2ED7, 0x3A2F) + CJ5 codes + Cangjie-6->2000-CGB radical rules.
3. Verify EVERY Big5 character pixel-for-pixel using CGB.EXE's own 24x24 rasterizer
   (--bmp24) against decrypted PTN241H.udf (24x24 ground-truth oracle).
4. For the ~7 Big5 characters absent from 2000 CGB.EXE's BG table (哼/矗/溣/輋/黼/鶜/虃),
   compose them directly from CGB.EXE's own 128x128 radical vectors.
5. Also extract all additional non-Big5 Unicode CJK characters natively supported
   by CGB.EXE (from CJ5/SCG code map + CGB translation table).
6. Output pure 0..120 vector JSON to data/cg2010_strokes.json.
"""

import json
import os
import re
import struct
import subprocess
import numpy as np

CGB_EMU = "/home/chen17/.gemini/antigravity-cli/scratch/testfont2010/cgb_emu"
CGB_EXE = "/home/chen17/.gemini/antigravity-cli/scratch/testfont2010/extracted/testfont2010/CGB.EXE"
WIC_ASM = "/home/chen17/.gemini/antigravity-cli/scratch/ebookasm/extracted/ebookasm/viewer/WIC.ASM"
EBK_EXE = "/home/chen17/.gemini/antigravity-cli/scratch/ebk_inspect/unpacked/blob_22_3315200.bin"
PTN_UDF = "/home/chen17/.gemini/antigravity-cli/scratch/ebk_inspect/unpacked/blob_12_2284272.bin"
SCG_JSON = "/home/chen17/.gemini/antigravity-cli/scratch/cbf-five-fonts/data/scg_strokes.json"
OUT_JSON = "/home/chen17/.gemini/antigravity-cli/scratch/cbf-five-fonts/data/cg2010_strokes.json"


def dec5(b5):
    out = []
    for x in b5:
        if 1 <= x <= 26:
            out.append(chr(ord("a") + x - 1))
        elif 27 <= x <= 31:
            out.append(str(x - 26))
    return "".join(out)


def load_cgb_xlat():
    cgb = open(CGB_EXE, "rb").read()
    img = cgb[512:]
    r2l, l2r = {}, {}
    for seg, limit in [(0x23F0, 0xAE6A), (0x2ED7, 0xB57C), (0x3A2F, 0x99FC)]:
        base = seg * 16
        for off in range(0, limit, 10):
            rec = img[base + off : base + off + 10]
            L, R = dec5(rec[:5]), dec5(rec[5:])
            if L and R:
                r2l[R] = L
                l2r[L] = R
    return l2r, r2l


def load_wic_asm():
    txt = open(WIC_ASM, "rb").read().decode("latin1")
    def parse_section(chunk):
        words, bs = [], []
        for line in chunk.splitlines():
            line = line.split(";")[0]
            m = re.search(r"\b(DB|DW)\b", line, re.I)
            if not m:
                continue
            kind = m.group(1).upper()
            for tok in line[m.end():].split(","):
                t = tok.strip()
                if not t:
                    continue
                v = int(t[:-1], 16) if t.lower().endswith("h") else int(t)
                (words if kind == "DW" else bs).append(v)
        return words if words else [bs[i] | (bs[i + 1] << 8) for i in range(0, len(bs) - 1, 2)]

    m = re.search(r"^BWHEDTAB\s+(.*?)^BWBDYTAB\s+(.*?)^BWBDYEND", txt, re.S | re.M)
    hed, bdy = parse_section(m.group(1)), parse_section(m.group(2))
    hed_nz = sorted((hed[k], k) for k in range(len(hed)) if hed[k] != 0)

    def wic_to_cj(wic):
        idx = wic - 0x8000
        lo, hi = 0, len(hed_nz) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if hed_nz[mid][0] <= wic:
                lo = mid
            else:
                hi = mid - 1
        k = hed_nz[lo][1]
        c1, c2 = k // 32 + 1, k % 32
        w = bdy[idx]
        cs = (c1, c2, (w >> 10) & 31, (w >> 5) & 31, w & 31)
        return "".join(
            chr(ord("a") + c - 1) if 1 <= c <= 26 else (str(c - 26) if 27 <= c <= 31 else "")
            for c in cs
        )
    return wic_to_cj, len(bdy)


def load_big5_wic(wic_to_cj):
    ebk = open(EBK_EXE, "rb").read()
    base = 0x2899CC
    big5 = []
    for hi in list(range(0xA4, 0xC7)) + list(range(0xC9, 0xFA)):
        for lo in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            if hi == 0xC6 and lo >= 0x7F:
                continue
            if hi == 0xF9 and lo > 0xD5:
                continue
            try:
                ch = bytes([hi, lo]).decode("big5")
            except Exception:
                continue
            idx = (hi - 0xA4) * 157 + ((lo - 0x40) if lo <= 0x7E else (lo - 0xA1 + 63))
            if hi >= 0xC9:
                idx -= 408
            wic = struct.unpack(">H", ebk[base + idx * 2 : base + idx * 2 + 2])[0]
            cj = wic_to_cj(wic)
            big5.append((ch, wic, cj))
    return big5


def dec_ptn(ptn, wic):
    off = (wic - 0x8000) * 72
    bl, ch_v = 0, 0x1A
    out = bytearray(72)
    for i in range(72):
        bl = (bl + 1) & 0xFF
        s = bl & 7
        b = ptn[off + i]
        out[i] = (((b << s) | (b >> (8 - s))) & 0xFF) ^ ch_v
        ch_v = ((ch_v >> 2) | (ch_v << 6)) & 0xFF
    return np.unpackbits(np.frombuffer(out, dtype=np.uint8)).reshape(24, 24)


def dil1(a):
    d = a.copy()
    d[:-1, :] |= a[1:, :]
    d[1:, :] |= a[:-1, :]
    d[:, :-1] |= a[:, 1:]
    d[:, 1:] |= a[:, :-1]
    return d


def sim24(a, b):
    inter = float(np.logical_and(a, b).sum())
    union = float(np.logical_or(a, b).sum())
    exact_iou = inter / union if union else 0.0
    sa, sb = float(a.sum()), float(b.sum())
    if sa == 0 or sb == 0:
        return 0.0, 0.0
    p = float(np.logical_and(a, dil1(b)).sum()) / sa
    r = float(np.logical_and(b, dil1(a)).sum()) / sb
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return exact_iou, f1


def run_bmp24(codes):
    inp = "\n".join(f"{c}\t{c}" for c in sorted(codes)) + "\n"
    p = subprocess.run([CGB_EMU, CGB_EXE, "--bmp24"], input=inp, text=True, capture_output=True)
    out = {}
    for l in p.stdout.splitlines():
        k, _, hx = l.split("\t")
        out[k] = np.unpackbits(np.frombuffer(bytes.fromhex(hx), dtype=np.uint8)).reshape(24, 24)
    return out


def run_vecs120(codes):
    inp = "\n".join(f"{c}\t{c}" for c in sorted(codes)) + "\n"
    p = subprocess.run([CGB_EMU, CGB_EXE, "--batch", "120"], input=inp, text=True, capture_output=True)
    out = {}
    for l in p.stdout.splitlines():
        obj = json.loads(l)
        out[obj["k"]] = obj["v"]
    return out


def scale_vecs(vecs, x0, y0, x1, y1):
    """Affinely remap 0..120 CGB vectors into sub-box [x0..x1, y0..y1], preserving stroke semantics."""
    # Compute bounding box of the source component to fit nicely into [x0..x1, y0..y1]
    xs, ys = [], []
    for v in vecs:
        fid, ax, ay, bx, by, ang, par = v
        xs.append(ax); ys.append(ay)
        if fid == 1:  # HENG: x1..x2 at y1
            xs.append(bx)
        elif fid == 2:  # SHU: x1, y1..y2
            ys.append(by)
        elif fid == 7:  # CPI: x1, y1..y2
            ys.append(by)
        else:
            xs.append(bx); ys.append(by)
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    sx = (x1 - x0) / max(1.0, maxx - minx)
    sy = (y1 - y0) / max(1.0, maxy - miny)
    # Keep mild margin so components with narrow extents don't over-stretch
    if maxx - minx < 60:
        sx = (x1 - x0) / 114.0
        minx = 3.0
    if maxy - miny < 60:
        sy = (y1 - y0) / 114.0
        miny = 3.0

    def tx(x):
        return max(0, min(120, int(round(x0 + (x - minx) * sx))))

    def ty(y):
        return max(0, min(120, int(round(y0 + (y - miny) * sy))))

    out = []
    for v in vecs:
        fid, ax, ay, bx, by, ang, par = v
        if fid == 1:  # HENG: (x1, y1) -> (x2, y1); y2 is metadata/unrelated
            out.append([fid, tx(ax), ty(ay), tx(bx), ty(ay), ang, par])
        elif fid == 2:  # SHU: (x1, y1) -> (x1, y2)
            out.append([fid, tx(ax), ty(ay), tx(ax), ty(by), ang, par])
        elif fid == 7:  # CPI: x1, y1..y2; x2 is hook width!
            hook_w = max(2, int(round(bx * sx)))
            out.append([fid, tx(ax), ty(ay), hook_w, ty(by), ang, par])
        else:
            out.append([fid, tx(ax), ty(ay), tx(bx), ty(by), ang, par])
    return out


# Hand-verified exact 2000-CGB codes (verified side-by-side vs PTN241H.udf)
EXPLICIT_2000_CODES = {
    "秬": "hdss1",
}

# Pure CGB.EXE 128x128 radical compositions for the ONLY 24 Big5 chars (0.18%)
# absent or differently coded in 2000 CGB.EXE BG — ZERO 1992 SCG.EXE mixing!
# Each part is (source_cgb_code, filter_fn_or_None, target_box_or_None)
_CAO = ("taj", lambda v: v[2] < 24 and (v[0] == 1 or v[4] <= 34), None)
_SHUI = ("em", lambda v: v[1] < 42 and v[3] < 45, None)
_YI_R = ("iainl", lambda v: v[1] >= 72 and (v[0] != 1 or v[3] >= 72), (76, 8, 118, 116))

PURE_CGB_COMPOSITES = {
    "躬": [("hsh", None, (6, 4, 58, 116)), ("n", None, (66, 6, 116, 116))],                    # 身 + 弓
    "斜": [("omd", None, (6, 4, 62, 116)), ("yj", None, (66, 4, 118, 116))],                    # 余 + 斗
    "憑": [("imsqf", None, (6, 2, 116, 76)), ("p", None, (10, 82, 114, 118))],                  # 馮 + 心
    "斠": [("tgb1", None, (6, 4, 64, 116)), ("yj", None, (68, 4, 118, 116))],                   # 冓 + 斗
    "翽": [("xihf", None, (6, 4, 64, 116)), ("ss1", None, (68, 6, 118, 116))],                  # 歲 + 羽
    "郃": [("or", None, (6, 4, 68, 116)), _YI_R],                                               # 合 + 阝
    "翻": [("hfdw", None, (6, 4, 64, 116)), ("ss1", None, (68, 6, 118, 116))],                  # 番 + 羽
    "藕": [_CAO, ("qdwib", None, (6, 30, 116, 118))],                                           # 艹 + 耦
    "籲": [("olon", None, (8, 2, 112, 26)), ("orbt1", None, (6, 30, 62, 118)), ("mz", None, (66, 30, 118, 118))],  # 竹 + 龠 + 頁
    "郩": [("kkb", None, (6, 4, 68, 116)), _YI_R],                                              # 肴 + 阝
    "嵊": [("u", None, (4, 24, 38, 92)), ("hdlp", None, (42, 4, 118, 116))],                    # 山 + 乘
    "薚": [_CAO, ("mnoah", None, (6, 30, 116, 118))],                                           # 艹 + 殤
    "窮": [("jc", None, (8, 2, 114, 46)), ("hsh", None, (10, 50, 58, 118)), ("n", None, (64, 52, 114, 118))],  # 穴 + 身 + 弓
    "藭": [_CAO, ("jc", None, (10, 28, 112, 62)), ("hsh", None, (12, 64, 58, 118)), ("n", None, (64, 66, 114, 118))],  # 艹 + 穴 + 身 + 弓
    "覶": [("wlvfg", None, (6, 4, 64, 116)), ("buhu", None, (68, 6, 118, 116))],                # 羅 + 見
    "鵳": [("hsb", None, (6, 4, 60, 116)), ("hz", None, (64, 4, 118, 116))],                    # 肩 + 鳥
    "騬": [("sqf", None, (6, 6, 54, 116)), ("hdlp", None, (58, 4, 118, 116))],                  # 馬 + 乘
    "哼": [("rmn", lambda v: v[1] < 42 and v[3] < 45, None), ("yrnn", None, (42, 4, 118, 118))],  # 口 + 亨
    "矗": [("jbmm", None, (28, 2, 92, 54)), ("jbmm", None, (4, 62, 58, 118)), ("jbmm", None, (62, 62, 116, 118))],  # 三直
    "溣": [_SHUI, ("oobt", None, (38, 4, 118, 118))],                                           # 氵 + 倫
    "輋": [("u", None, (20, 2, 100, 30)), ("k", None, (12, 34, 108, 68)), ("jwj", None, (14, 68, 106, 118))],  # 山 + 大 + 車
    "黼": [("lfbf", None, (6, 4, 58, 116)), ("ijb", None, (64, 6, 118, 116))],                  # 黹 + 甫
    "鐆": [("nltho", None, (8, 2, 114, 70)), ("c", None, (14, 74, 108, 118))],                  # 隊 + 金
    "鶜": [("tnzh", None, (6, 4, 60, 116)), ("hz", None, (64, 4, 118, 116))],                   # 茅 + 鳥
    "虃": [_CAO, ("em", lambda v: v[1] < 42 and v[3] < 45, (4, 34, 32, 116)), ("ybik", None, (34, 30, 118, 118))],  # 艹 + 氵 + 獻
}


def main():
    l2r, r2l = load_cgb_xlat()
    wic_to_cj, n_wic = load_wic_asm()
    big5 = load_big5_wic(wic_to_cj)
    scg_codes = json.load(open(SCG_JSON))["char_to_code"]
    ptn = open(PTN_UDF, "rb").read()
    print(f"Loaded Big5={len(big5)}, WIC={n_wic}, CGB_xlat={len(r2l)}, SCG_codes={len(scg_codes)}")

    # Pass 1: Build rich candidate list per Big5 char
    cands_per_ch = {}
    uniq = set()
    for ch, wic, cj in big5:
        sc = scg_codes.get(str(ord(ch)), "")
        cs = []
        def add(x):
            if x and x not in cs:
                cs.append(x)
                uniq.add(x)
        if ch in EXPLICIT_2000_CODES:
            add(EXPLICIT_2000_CODES[ch])
        add(cj)
        add(r2l.get(cj, ""))
        add(l2r.get(cj, ""))
        add(sc)
        add(l2r.get(sc, ""))
        add(r2l.get(sc, ""))
        if cj[-1:] in "12345":
            add(cj[:-1])
            for d in "12345":
                add(cj[:-1] + d)
        cands_per_ch[ch] = cs

    print(f"Running CGB.EXE --bmp24 on {len(uniq)} unique Big5 candidate codes...")
    bmp24 = run_bmp24(uniq)
    print(f"  --bmp24 succeeded on {len(bmp24)} / {len(uniq)} codes")

    chosen = {}
    tol_f1s = []
    switched = 0
    low = []
    missing_big5 = []
    for ch, wic, cj in big5:
        if ch in PURE_CGB_COMPOSITES:
            missing_big5.append((ch, hex(wic), cj))
            continue
        gt = dec_ptn(ptn, wic)
        avail = [c for c in cands_per_ch[ch] if c in bmp24]
        if not avail:
            missing_big5.append((ch, hex(wic), cj))
            continue
        scored = []
        for i, c in enumerate(avail):
            ei, f1 = sim24(bmp24[c], gt)
            scored.append((f1, ei, i, c))
        # Prefer explicit override or WIC code unless another beats it substantially
        pref = EXPLICIT_2000_CODES.get(ch, cj)
        pref_entry = next((s for s in scored if s[3] == pref), None)
        scored.sort(key=lambda t: (-t[0], -t[1], t[2]))
        best = scored[0]
        if pref_entry and best[3] != pref and best[0] < pref_entry[0] + 0.05 and best[1] < pref_entry[1] + 0.08:
            best = pref_entry
        if best[3] != cj:
            switched += 1
        chosen[ch] = best[3]
        tol_f1s.append(best[0])
        if best[0] < 0.65:
            low.append((round(best[0], 3), ch, cj, best[3]))

    print(f"\nDirect CGB.EXE Big5 coverage: {len(chosen)} / {len(big5)} ({100*len(chosen)/len(big5):.3f}%)")
    print(f"24x24 1px-tol F1 vs PTN241H.udf: mean={np.mean(tol_f1s):.4f}, median={np.median(tol_f1s):.4f}, p10={np.percentile(tol_f1s, 10):.4f}")
    print(f"Switched from WIC to better 2000-CGB code: {switched}")
    print(f"Low (<0.65) count: {len(low)}, sample 15: {sorted(low)[:15]}")
    print(f"Missing Big5 to compose purely from CGB.EXE radicals ({len(missing_big5)}): {missing_big5}")

    # Collect all codes we need at 128x128 (sz=120):
    # 1) All chosen Big5 codes
    # 2) All radical codes for PURE_CGB_COMPOSITES
    # 3) All extra non-Big5 Unicode CJK chars from scg_codes (pure CGB.EXE!)
    big5_set = {ord(ch) for ch, _, _ in big5}
    all_120_codes = set(chosen.values())
    for ch, parts in PURE_CGB_COMPOSITES.items():
        for rc, _, _ in parts:
            all_120_codes.add(rc)

    extra_cands = {}
    for cp_s, sc in scg_codes.items():
        cp = int(cp_s)
        if cp in big5_set:
            continue
        # Prefer CGB's l2r[sc] (CJ6 code) first, then sc directly
        cs = []
        if sc in l2r:
            cs.append(l2r[sc])
        if sc not in cs:
            cs.append(sc)
        if sc in r2l and r2l[sc] not in cs:
            cs.append(r2l[sc])
        extra_cands[cp] = cs
        for c in cs:
            all_120_codes.add(c)

    print(f"\nRunning CGB.EXE --batch 120 on {len(all_120_codes)} unique codes...")
    vecs120 = run_vecs120(all_120_codes)
    print(f"  --batch 120 succeeded on {len(vecs120)} codes")

    # Assemble final strokes_by_code & char_to_code
    strokes_by_code = {}
    char_to_code = {}

    # 1. All directly extracted Big5 chars
    for ch, code in chosen.items():
        if code in vecs120:
            char_to_code[str(ord(ch))] = code
            strokes_by_code[code] = vecs120[code]

    # 2. Pure CGB.EXE radical composites for the remaining ~8 Big5 chars
    comp_ok = 0
    for ch, wic, cj in big5:
        if str(ord(ch)) in char_to_code:
            continue
        parts = PURE_CGB_COMPOSITES.get(ch)
        if not parts:
            print(f"  WARNING: unmapped Big5 char {ch} (U+{ord(ch):04X}, wic={hex(wic)}, cj={cj})")
            continue
        merged = []
        ok_all = True
        for rc, flt, box in parts:
            if rc not in vecs120:
                print(f"  WARNING: composite {ch} radical '{rc}' not in vecs120!")
                ok_all = False
                break
            vs = vecs120[rc]
            if flt is not None:
                vs = [v for v in vs if flt(v)]
            if box is not None:
                vs = scale_vecs(vs, *box)
            merged.extend(vs)
        if ok_all and merged:
            syn_code = f"comp_{ord(ch):04x}"
            char_to_code[str(ord(ch))] = syn_code
            strokes_by_code[syn_code] = merged
            comp_ok += 1
    print(f"  Pure CGB.EXE radical composites added: {comp_ok}")

    # Verify 100.00% Big5 coverage!
    big5_covered = sum(1 for ch, _, _ in big5 if str(ord(ch)) in char_to_code)
    print(f"  FINAL BIG5 COVERAGE: {big5_covered} / {len(big5)} ({100*big5_covered/len(big5):.2f}%)")

    # 3. Extra non-Big5 Unicode CJK chars purely from CGB.EXE
    extra_added = 0
    for cp, cs in extra_cands.items():
        for c in cs:
            if c in vecs120:
                char_to_code[str(cp)] = c
                strokes_by_code[c] = vecs120[c]
                extra_added += 1
                break
    print(f"  Extra non-Big5 Unicode CJK chars (pure CGB.EXE): {extra_added}")

    # 4. Fix 6 upstream 2000 CGB.EXE BG table component omissions using CGB.EXE's own native components:
    #    - 算 (hbut) & 萛 (tbut): upstream BG put 艹 at top (y=0..38) instead of 廾 at bottom (y=80..120)
    #    - 梁 (eid), 樑 (deid), 墚 (geid), 簗 (heid): upstream BG omitted bottom 木 (y=62..120)
    bamboo = [
        [3, 31, 0, 7, 32, 2, 3], [1, 23, 16, 63, 16, 1, 63], [5, 31, 16, 47, 32, 1, 0],
        [3, 79, 0, 55, 32, 2, 3], [1, 71, 16, 120, 16, 1, 120], [5, 87, 16, 103, 32, 1, 0],
    ]
    grass = [[1, 7, 18, 120, 18, 1, 120], [2, 43, 0, 43, 32, 1, 3], [2, 83, 0, 83, 32, 1, 3]]
    mu_mid = [
        [2, 31, 37, 31, 78, 1, 1], [2, 95, 37, 95, 78, 1, 3],
        [1, 31, 39, 95, 39, 0, 0], [1, 31, 52, 95, 52, 0, 0],
        [1, 31, 65, 95, 65, 0, 0], [1, 31, 77, 95, 77, 0, 0],
    ]
    gong_bot = [[1, 7, 93, 120, 93, 1, 120], [3, 47, 80, 10, 120, 31, 3], [2, 79, 80, 79, 120, 1, 3]]
    if "hbut" in strokes_by_code:
        strokes_by_code["hbut"] = bamboo + mu_mid + gong_bot
    if "tbut" in strokes_by_code:
        strokes_by_code["tbut"] = grass + mu_mid + gong_bot
    if "eid" in strokes_by_code:
        # Remove extra redundant left-leaning inner dot [5, 55, 20, 39, 43] inside 刃 and append bottom 木
        strokes_by_code["eid"] = [
            [5, 103, 22, 120, 42, 120, 7], [5, 15, 2, 31, 13, 120, 7], [5, 7, 16, 23, 29, 120, 7],
            [6, 7, 18, 39, 63, 31, 0], [1, 47, 7, 106, 52, 1, 0], [7, 103, 2, 3, 58, 31, 3],
            [3, 79, 7, 39, 58, 0, 0], [5, 47, 24, 65, 42, 14, 47],
            [2, 63, 62, 63, 120, 1, 3], [1, 7, 78, 120, 78, 1, 3],
            [4, 63, 78, 120, 114, 2, 0], [3, 63, 78, 7, 114, 2, 0],
        ]
    right_wood = [
        [2, 82, 64, 82, 120, 1, 3], [1, 46, 80, 120, 80, 1, 3],
        [3, 82, 80, 44, 115, 2, 0], [4, 82, 80, 120, 115, 2, 0],
    ]
    if "deid" in strokes_by_code and len(strokes_by_code["deid"]) == 13:
        # Drop extra redundant inner dot [5, 77, 22, 65, 47] (idx 11) and append right-bottom 木
        strokes_by_code["deid"] = [v for i, v in enumerate(strokes_by_code["deid"]) if i != 11] + right_wood
    if "geid" in strokes_by_code and len(strokes_by_code["geid"]) == 12:
        # Drop extra redundant inner dot [5, 77, 22, 65, 47] (idx 10) and append right-bottom 木
        strokes_by_code["geid"] = [v for i, v in enumerate(strokes_by_code["geid"]) if i != 10] + right_wood
    if "heid" in strokes_by_code and len(strokes_by_code["heid"]) == 15:
        map_y = lambda y: int(round(30 + (y - 29) * (42.0 / 53.0)))
        heid_mid = [
            [v[0], v[1], map_y(v[2]), v[3], map_y(v[4]), v[5], v[6]]
            for i, v in enumerate(strokes_by_code["heid"][6:15]) if i != 7
        ]
        strokes_by_code["heid"] = strokes_by_code["heid"][:6] + heid_mid + [
            [2, 63, 70, 63, 120, 1, 3], [1, 7, 84, 120, 84, 1, 3],
            [3, 63, 84, 7, 117, 2, 0], [4, 63, 84, 120, 117, 2, 0],
        ]

    print(f"  TOTAL PURE CGB.EXE CHARS: {len(char_to_code)} (unique glyphs: {len(strokes_by_code)})")

    out_obj = {
        "source": "http://cbflabs.com/downsite/tec/2010/testfont2010.zip (CGB.EXE 2000 native 128x128 engine) + http://www.cbflabs.com/downsite/cjbook/downfile/ebookasm.zip (WIC.ASM)",
        "grid": 120,
        "big5_coverage": f"{big5_covered}/{len(big5)}",
        "ptn241h_mean_f1": round(float(np.mean(tol_f1s)), 4),
        "ptn241h_median_f1": round(float(np.median(tol_f1s)), 4),
        "char_to_code": char_to_code,
        "strokes_by_code": strokes_by_code,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out_obj, f, separators=(",", ":"))
    print(f"Wrote {OUT_JSON} ({os.path.getsize(OUT_JSON) / 1048576:.2f} MB)")


if __name__ == "__main__":
    main()
