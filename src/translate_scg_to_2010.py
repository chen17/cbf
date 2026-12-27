import json, subprocess, time
import numpy as np
from collections import defaultdict

CG2010_BIN = "/home/chen17/.gemini/antigravity-cli/scratch/fontdata2010/cg2010_emu"
CG2010_IMG = "/home/chen17/.gemini/antigravity-cli/scratch/fontdata2010/linked/cg2010.bin"

def clamp(v):
    return max(0, min(15, int(round(v))))

def clamp_x(v):
    return max(1, min(15, int(round(v))))

def pt(x, y):
    return (clamp_x(x) << 4) | clamp(y)

def emit_op(out, op, x1, y1, x2, y2):
    # Isolate every translated MOD2 macro opcode with a single 0x00 separator so no preceding
    # opcode (CKSI0E/CKSI0F/BBINST+1) can ever swallow or corrupt the next opcode!
    if out and out[-1] != 0x00:
        out.append(0x00)
    out.append(op)
    out.append(pt(x1, y1))
    out.append(pt(x2, y2))

def emit_direct(out, x1, y1, x2, y2):
    out.append(pt(x1, y1))
    out.append(pt(x2, y2))

def emit_ts_q(out, op, q, xmin, ymin, xmax, ymax):
    # Ensure strict inequality so MOD2 STRINS hits exact quadrant q (1..4)
    if xmin == xmax:
        if xmax < 15: xmax += 1
        else: xmin -= 1
    if ymin == ymax:
        if ymax < 15: ymax += 1
        else: ymin -= 1
    if q == 1:   emit_op(out, op, xmin, ymax, xmax, ymin)  # x1<x2, y1>y2 -> TSxx01
    elif q == 2: emit_op(out, op, xmax, ymax, xmin, ymin)  # x1>x2, y1>y2 -> TSxx02
    elif q == 3: emit_op(out, op, xmax, ymin, xmin, ymax)  # x1>x2, y1<y2 -> TSxx03
    elif q == 4: emit_op(out, op, xmin, ymin, xmax, ymax)  # x1<x2, y1<y2 -> TSxx04

def emit_lz_q(out, op, q, x1, y1, x2, y2):
    # 2010 STRINS LZ quadrants:
    # LZxx01: x1==x2, y1<y2
    # LZxx02: x1==x2, y1>y2
    # LZxx03: x1<x2, y1==y2
    # LZxx04: x1>x2, y1==y2
    if q == 1:
        y1, y2 = min(y1, y2), max(y1, y2)
        if y1 == y2: y2 = min(15, y1 + 1)
        emit_op(out, op, x1, y1, x1, y2)
    elif q == 2:
        y1, y2 = min(y1, y2), max(y1, y2)
        if y1 == y2: y2 = min(15, y1 + 1)
        emit_op(out, op, x1, y2, x1, y1)
    elif q == 3:
        x1, x2 = min(x1, x2), max(x1, x2)
        if x1 == x2: x2 = min(15, x1 + 1)
        emit_op(out, op, x1, y1, x2, y1)
    elif q == 4:
        x1, x2 = min(x1, x2), max(x1, x2)
        if x1 == x2: x2 = min(15, x1 + 1)
        emit_op(out, op, x2, y1, x1, y1)

def emit_sym_loop(out, bs, i, x_mid):
    # Translate SCG STR0EK symmetric trailing bytes (>=0x10) into explicit strokes!
    while i < len(bs) and bs[i] >= 0x10:
        b = bs[i]
        x, y = b >> 4, b & 0xF
        if x <= x_mid:
            xr = clamp(2 * x_mid - x)
            if x < xr:
                emit_direct(out, x, y, xr, y)
            else:
                emit_direct(out, x, y, min(15, x + 1), y)
        else:
            # STR0E2: symmetric dot pair (STR02S: x1 > x2, y1 == y2)
            xl = clamp(2 * x_mid - x)
            if x > xl:
                emit_direct(out, x, y, xl, y)
        i += 1
    return i

def translate_scg_bufdat(hex_str):
    bs = bytes.fromhex(hex_str)
    out = []
    i = 0
    while i < len(bs):
        al = bs[i]
        if al == 0:
            break
        if al < 0x10:
            if al >= 0x0D:
                # 0x0D = SCG component separator -> single 0x00 separator in MOD2 (resets BFSFLG & BBINST+1!)
                if al == 0x0D and out and out[-1] != 0x00:
                    out.append(0x00)
                i += 1
                continue
            if i + 2 >= len(bs):
                break
            p1, p2 = bs[i+1], bs[i+2]
            i += 3
            x1, y1 = p1 >> 4, p1 & 0xF
            x2, y2 = p2 >> 4, p2 & 0xF
            xmin, xmax = min(x1, x2), max(x1, x2)
            ymin, ymax = min(y1, y2), max(y1, y2)

            # Determine SCG quadrant
            if x1 < x2:
                if y1 > y2:   q = ("ST", al, 1)
                elif y1 == y2: q = ("LZ", al, 2)
                else:         q = ("ST", al, 4)
            elif x1 > x2:
                if y1 > y2:   q = ("ST", al, 2)
                elif y1 == y2: q = ("LZ", al, 3)
                else:         q = ("ST", al, 3)
            else:
                if y1 < y2:   q = ("LZ", al, 1)
                else:         q = ("LZ", al, 4)

            kind, op, quad = q
            if kind == "ST":
                # --- ST01..ST04: mostly 1:1 identical with TS01..TS04! ---
                if op == 1:
                    if quad == 4:
                        emit_ts_q(out, 1, 4, xmin, ymin, clamp_x(2 * xmax - xmin), ymax)
                    else:
                        emit_ts_q(out, 1, quad, xmin, ymin, xmax, ymax)
                elif op == 2:
                    emit_ts_q(out, 2, quad, xmin, ymin, xmax, ymax)
                elif op == 3:
                    if quad == 2:
                        # ST0302 (且/隹): top+bot + 2 middle bars -> 4 horizontals
                        emit_direct(out, xmin, ymin, xmax, ymin)
                        emit_direct(out, xmin, ymax, xmax, ymax)
                        dy = ymax - ymin
                        emit_direct(out, xmin, clamp(ymin + dy/3.0), xmax, clamp(ymin + dy/3.0))
                        emit_direct(out, xmin, clamp(ymin + 2*dy/3.0), xmax, clamp(ymin + 2*dy/3.0))
                    else:
                        emit_ts_q(out, 3, quad, xmin, ymin, xmax, ymax)
                elif op == 4:
                    emit_ts_q(out, 4, quad, xmin, ymin, xmax, ymax)
                elif op == 5:
                    if quad == 1:
                        # ST0501: 提 (TS0501)
                        emit_ts_q(out, 5, 1, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0502: 乚 (TS0502 孔右形)
                        emit_ts_q(out, 5, 2, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0503: 厶 (TS0701), SCG uses CENTAL half-box (xmin=left, xmax=mid)!
                        emit_ts_q(out, 7, 1, xmin, ymin, clamp_x(2 * xmax - xmin), ymax)
                    elif quad == 4:
                        # ST0504: 𠃌 (TS0504 司外形)
                        emit_ts_q(out, 5, 4, xmin, ymin, xmax, ymax)
                elif op == 6:
                    if quad == 1:
                        # ST0601: 幺 (TS0B01 么形)
                        emit_ts_q(out, 0x0B, 1, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0602: 人 top half-box (x1=right, x2=mid, y1=bot, y2=top) -> TS0902 full-box!
                        xl = clamp(2 * x2 - x1)
                        emit_ts_q(out, 9, 2, xl, ymin, x1, ymax)
                    elif quad == 3:
                        # ST0603: 直斜 pie (TS0603)
                        emit_ts_q(out, 6, 3, xmin, ymin, xmax, ymax)
                    elif quad == 4:
                        # ST0604: diagonal right stroke (Na / Dot: TS0C04 or direct Na)
                        emit_direct(out, xmin, ymin, xmax, ymax)
                elif op == 7:
                    if quad == 1:
                        # ST0701: ┐ (TS0A02)
                        emit_ts_q(out, 0x0A, 2, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0702: 弋/戈 (TS0702 戈中形)
                        emit_ts_q(out, 7, 2, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0703: 乂 (TS0802 乂形)
                        emit_ts_q(out, 8, 2, xmin, ymin, xmax, ymax)
                    elif quad == 4:
                        # ST0704: 又 (TS0903 又形)
                        emit_ts_q(out, 9, 3, xmin, ymin, xmax, ymax)
                elif op == 8:
                    if quad == 1:
                        # ST0801: 肀/ヨ (尹/君/事/妻) -> コ (TS0404) + wide middle horizontal!
                        dx = xmax - xmin
                        pad = max(1, dx // 4)
                        emit_ts_q(out, 4, 4, xmin + pad, ymin, xmax - pad, ymax)
                        ym = (ymin + ymax) // 2
                        emit_direct(out, xmin, ym, xmax, ym)
                    elif quad == 2:
                        # ST0802: 丷 羊頭 (TS0704)
                        emit_ts_q(out, 7, 4, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0803: 木 half-box (x1=mid, y1=top, x2=left, y2=bot) -> TS0904 full-box!
                        xr = clamp(2 * x1 - x2)
                        emit_ts_q(out, 9, 4, x2, ymin, xr, ymax)
                    elif quad == 4:
                        # ST0804: 三 (TS0B02)
                        emit_ts_q(out, 0x0B, 2, xmin, ymin, xmax, ymax)
                elif op == 9:
                    if quad == 1:
                        # ST0901: two inner horizontals (乍/耳)
                        dy = ymax - ymin
                        emit_direct(out, xmin, clamp(ymin + dy/3.0), xmax, clamp(ymin + dy/3.0))
                        emit_direct(out, xmin, clamp(ymin + 2*dy/3.0), xmax, clamp(ymin + 2*dy/3.0))
                    elif quad == 2:
                        # ST0902: two inner verticals (冊/血/襾) -> TS0102
                        emit_ts_q(out, 1, 2, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0903: 八 (TS0703)
                        emit_ts_q(out, 7, 3, xmin, ymin, xmax, ymax)
                    elif quad == 4:
                        # ST0904: 犭/阝 curved hook (diagonal + hook -> TS0804 豕中形 or L+CPI)
                        emit_ts_q(out, 8, 4, xmin, ymin, xmax, ymax)
                elif op == 0x0A:
                    if quad == 1:
                        # ST0A01: slanted pie (TS0603 直斜, NOT TS0D03 月外形!)
                        emit_ts_q(out, 0x06, 3, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0A02: 巛 (3 bent pies)
                        w = max(1, (xmax - xmin) / 3.0)
                        ym = (ymin + ymax) // 2
                        for k in range(3):
                            xb = clamp(xmin + (k + 0.5) * w)
                            xl = clamp(xmin + k * w)
                            emit_direct(out, xb, ymin, xl, ym)
                            emit_direct(out, xl, ym, xb, ymax)
                    elif quad == 3:
                        # ST0A03: 人 (TS0902)
                        emit_ts_q(out, 9, 2, xmin, ymin, xmax, ymax)
                    elif quad == 4:
                        # ST0A04: 女 (TS0A04)
                        emit_ts_q(out, 0x0A, 4, xmin, ymin, xmax, ymax)
                elif op == 0x0B:
                    if quad == 1:
                        # ST0B01: 虫底形 (TS0601)
                        emit_ts_q(out, 6, 1, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0B02: 乚 (TS0502)
                        emit_ts_q(out, 5, 2, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0B03: long curved pie (TS0603)
                        emit_ts_q(out, 6, 3, xmin, ymin, xmax, ymax)
                    elif quad == 4:
                        # ST0B04: 口 (TS0103)
                        emit_ts_q(out, 1, 3, xmin, ymin, xmax, ymax)
                elif op == 0x0C:
                    if quad == 1:
                        # ST0C01: 立 (TS0C01)
                        emit_ts_q(out, 0x0C, 1, xmin, ymin, xmax, ymax)
                    elif quad == 2:
                        # ST0C02: ∟ (TS0D02)
                        emit_ts_q(out, 0x0D, 2, xmin, ymin, xmax, ymax)
                    elif quad == 3:
                        # ST0C03: 日 (TS0203), SCG uses CENTAM half-box (xmin=left, xmax=mid)!
                        emit_ts_q(out, 2, 3, xmin, ymin, clamp_x(2 * xmax - xmin), ymax)
                    elif quad == 4:
                        # ST0C04: 目 (TS0303)
                        emit_ts_q(out, 3, 3, xmin, ymin, xmax, ymax)
            else:
                # --- LZ01..LZ09 ---
                if op == 1 and quad in (1, 4):
                    emit_direct(out, x1, ymin, x1, ymax)
                elif op == 1 and quad == 2:
                    # LZ0102: flat 口 (y1..y1+2)
                    emit_ts_q(out, 1, 3, xmin, y1, xmax, clamp(y1 + 2))
                elif op == 1 and quad == 3:
                    # LZ0103: flat 口 (y1..y1+3)
                    emit_ts_q(out, 1, 3, xmin, y1, xmax, clamp(y1 + 3))
                elif op == 2 and quad == 1:
                    # LZ0201: 亅 vertical hook (2010 LZ0102)
                    emit_lz_q(out, 1, 2, x1, ymin, x1, ymax)
                elif op == 2 and quad == 2:
                    # LZ0202: horizontal
                    emit_direct(out, xmin, y1, xmax, y1)
                elif op == 2 and quad == 3:
                    # LZ0203: 乛 (horizontal + short hook down-left)
                    emit_direct(out, xmin, y1, xmax, y1)
                    emit_direct(out, xmax, y1, max(0, xmax - 1), clamp(y1 + 2))
                elif op == 2 and quad == 4:
                    # LZ0204: 亅 + STR0EK symmetric loop!
                    emit_lz_q(out, 1, 2, x1, ymin, x1, ymax)
                    i = emit_sym_loop(out, bs, i, x1)
                elif op == 3 and quad == 1:
                    # LZ0301: 豎提 (vertical + 提 right)
                    emit_direct(out, x1, ymin, x1, ymax)
                    emit_ts_q(out, 5, 1, x1, max(0, ymax - 2), min(15, x1 + 3), ymax)
                elif op == 3 and quad == 2:
                    # LZ0302: 乛 (horizontal + medium hook down-left)
                    emit_direct(out, xmin, y1, xmax, y1)
                    emit_direct(out, xmax, y1, max(0, xmax - 1), clamp(y1 + 3))
                elif op == 3 and quad == 3:
                    # LZ0303: flat top pie (手/斤/毛/戶/壬)
                    emit_direct(out, xmax, y1, xmin, clamp(y1 + 1))
                elif op == 3 and quad == 4:
                    # LZ0304: tall left-curving pie (仄/反/戶/戊/皮)
                    emit_direct(out, x1, ymin, max(0, x1 - 2), ymax)
                elif op == 4 and quad == 1:
                    # LZ0401: vertical (headless)
                    emit_lz_q(out, 2, 2, x1, ymin, x1, ymax)
                elif op == 4 and quad in (2, 3):
                    # LZ0402 / LZ0403: horizontal
                    emit_direct(out, xmin, y1, xmax, y1)
                elif op == 4 and quad == 4:
                    # LZ0404: vertical + STR0EK symmetric loop!
                    emit_direct(out, x1, ymin, x1, ymax)
                    i = emit_sym_loop(out, bs, i, x1)
                elif op == 5 and quad == 1:
                    # LZ0501: 亅 vertical hook (2010 LZ0102)
                    emit_lz_q(out, 1, 2, x1, ymin, x1, ymax)
                elif op == 5 and quad == 2:
                    # LZ0502: 提 (y1+1 -> y1-1)
                    emit_ts_q(out, 5, 1, xmin, max(0, y1 - 1), xmax, min(15, y1 + 1))
                elif op == 5 and quad == 3:
                    # LZ0503: right dot (卜/下/丸/凡/勺) -> TS0F01
                    dy = max(1, xmax - xmin)
                    emit_ts_q(out, 0x0F, 1, xmin, y1, xmax, clamp(y1 + dy))
                elif op == 5 and quad == 4:
                    # LZ0504: 亅 + STR0EK symmetric loop (丁/于/子/手)
                    emit_lz_q(out, 1, 2, x1, ymin, x1, ymax)
                    i = emit_sym_loop(out, bs, i, x1)
                elif op == 6 and quad == 1:
                    # LZ0601: left dot (火/之/心) -> TS0A01
                    emit_ts_q(out, 0x0A, 1, max(0, x1 - 1), ymin, min(15, x1 + 1), ymax)
                elif op == 6 and quad == 2:
                    # LZ0602: flat 日 (y1..y1+3)
                    emit_ts_q(out, 2, 3, xmin, y1, xmax, clamp(y1 + 3))
                elif op == 6 and quad == 3:
                    # LZ0603: horizontal
                    emit_direct(out, xmin, y1, xmax, y1)
                elif op == 6 and quad == 4:
                    # LZ0604: vertical
                    emit_direct(out, x1, ymin, x1, ymax)
                elif op == 7 and quad == 1:
                    emit_direct(out, x1, ymin, x1, ymax)
                elif op == 7 and quad == 2:
                    emit_ts_q(out, 1, 3, xmin, clamp(y1 + 1), xmax, clamp(y1 + 3))
                elif op == 7 and quad == 4:
                    emit_ts_q(out, 0x0A, 2, max(0, x1 - 2), ymin, x1, ymax)
                elif op == 8 and quad == 1:
                    emit_direct(out, x1, ymin, x1, ymax)
                    emit_direct(out, x1, ymax, min(15, x1 + 2), ymax)
                elif op == 8 and quad == 4:
                    emit_direct(out, x1, ymin, x1, ymax)
                elif op == 9 and quad == 1:
                    emit_ts_q(out, 5, 4, max(0, x1 - 3), ymin, x1, ymax)
                elif op == 9 and quad == 2:
                    # LZ0902: 辶 top dot/bar
                    emit_direct(out, xmin, y1, xmax, y1)
                else:
                    # rare/no-op LZ
                    pass
        else:
            # Direct stroke (al >= 0x10)
            if i + 1 >= len(bs):
                # Single trailing dot
                emit_ts_q(out, 0x0F, 1, max(0, (al>>4)-1), al&0xF, min(15, (al>>4)+1), min(15, (al&0xF)+1))
                break
            p2 = bs[i+1]
            if p2 < 0x10:
                # STROMF: single-byte dot!
                x, y = al >> 4, al & 0xF
                emit_ts_q(out, 0x0F, 1, x, y, min(15, x + 1), min(15, y + 1))
                i += 1
            else:
                x1, y1 = al >> 4, al & 0xF
                x2, y2 = p2 >> 4, p2 & 0xF
                i += 2
                if y1 > y2 and x1 == x2:
                    # STR0E: vertical + symmetric horizontal loop!
                    emit_direct(out, x1, y2, x1, y1)
                    i = emit_sym_loop(out, bs, i, x1)
                else:
                    emit_direct(out, x1, y1, x2, y2)
    while out and out[-1] == 0x00:
        out.pop()
    return bytes(out).hex()

def hex_to_bmp24(h):
    bs = bytes.fromhex(h)
    arr = np.zeros((24, 24), dtype=np.uint8)
    for y in range(24):
        for b in range(3):
            v = bs[y*3 + b]
            for bit in range(8):
                if v & (0x80 >> bit):
                    arr[y, b*8 + bit] = 1
    return arr

def vecs_to_bmp24(vecs):
    arr = np.zeros((24, 24), dtype=np.uint8)
    for v in vecs:
        fid, x1, y1, x2, y2, ang, par = v
        if fid == 1: y2 = y1           # ALLDTWC (HENG)
        elif fid in (2, 7): x2 = x1    # ALLJBMM / ALLCPI (SHU / hook)
        elif fid == 6:                 # ALLQAMO (TI): (x1, y2) -> (x2, y1)
            y1, y2 = y2, y1
        elif fid == 8:                 # ALLUCPI: horizontal base (x1,y2)->(x2,y2) + short hook up
            y1 = y2
        fx1, fy1 = x1 * 23.0 / 119.0, y1 * 23.0 / 119.0
        fx2, fy2 = x2 * 23.0 / 119.0, y2 * 23.0 / 119.0
        steps = max(2, int(max(abs(fx2-fx1), abs(fy2-fy1)) * 2.5) + 2)
        for s in range(steps + 1):
            t = s / steps
            px = int(round(fx1 + (fx2 - fx1) * t))
            py = int(round(fy1 + (fy2 - fy1) * t))
            if 0 <= px < 24 and 0 <= py < 24:
                arr[py, px] = 1
    return arr

def dilate1(a):
    out = a.copy()
    out[1:, :] |= a[:-1, :]
    out[:-1, :] |= a[1:, :]
    out[:, 1:] |= a[:, :-1]
    out[:, :-1] |= a[:, 1:]
    return out

def score_pair(a, b):
    if a.sum() == 0 or b.sum() == 0:
        return 0.0
    da, db = dilate1(a), dilate1(b)
    r1 = (a & db).sum() / a.sum()
    r2 = (b & da).sum() / b.sum()
    return 2 * r1 * r2 / (r1 + r2 + 1e-9)

if __name__ == "__main__":
    t0 = time.time()
    rows = [l.strip().split("\t") for l in open("/home/chen17/.gemini/antigravity-cli/scratch/fontdata2010/scg_all_bufdat.tsv")]
    batch_in = []
    gt_bmps = {}
    orig_hex = {}
    for cp_str, cj, hex_s, bmp_s in rows:
        t_hex = translate_scg_bufdat(hex_s)
        batch_in.append(f"{cp_str}\t{t_hex}\n")
        gt_bmps[cp_str] = bmp_s
        orig_hex[cp_str] = (cj, hex_s, t_hex)

    proc = subprocess.run([CG2010_BIN, CG2010_IMG, "--batch", "0"], input="".join(batch_in), text=True, capture_output=True)
    out_vecs = {}
    for line in proc.stdout.splitlines():
        obj = json.loads(line)
        out_vecs[obj["k"]] = obj["v"]
    t1 = time.time()
    print(f"Translated & ran cg2010_emu on {len(out_vecs)}/{len(rows)} chars in {t1-t0:.2f}s!")

    # Score a 1500-char sample + our 25 showcase chars!
    showcase = "明黑圓楷隸永國龍倉頡三木水火土心戈也女鬼面鳳橫龜廣"
    print("\n=== Showcase 25 chars ===")
    for ch in showcase:
        k = str(ord(ch))
        if k in out_vecs:
            sc = score_pair(hex_to_bmp24(gt_bmps[k]), vecs_to_bmp24(out_vecs[k]))
            print(f"  {ch} (U+{ord(ch):04X}): score={sc:.3f}, strokes={len(out_vecs[k])}, scg={orig_hex[k][1]} -> 2010={orig_hex[k][2]}")
        else:
            print(f"  {ch}: MISSING!")

    # Sample 2000 evenly spaced chars to check distribution & find lowest-scoring chars!
    scores = []
    lows = []
    for idx in range(0, len(rows), 9):
        k = rows[idx][0]
        if k not in out_vecs:
            scores.append(0.0)
            lows.append((0.0, chr(int(k)), k, orig_hex[k][1], orig_hex[k][2]))
            continue
        sc = score_pair(hex_to_bmp24(gt_bmps[k]), vecs_to_bmp24(out_vecs[k]))
        scores.append(sc)
        if sc < 0.78:
            lows.append((sc, chr(int(k)), k, orig_hex[k][1], orig_hex[k][2]))
    arr = np.array(scores)
    print(f"\n=== 2000-char Oracle Audit ===")
    print(f"Mean={arr.mean():.4f}, Median={np.median(arr):.4f}, >=0.85: {(arr>=0.85).mean()*100:.1f}%, >=0.80: {(arr>=0.80).mean()*100:.1f}%, <0.75: {(arr<0.75).mean()*100:.1f}%")
    lows.sort()
    print("Lowest 25 chars:")
    for sc, ch, k, sh, th in lows[:25]:
        print(f"  {sc:.3f} {ch} (cj={orig_hex[k][0]:5s}) scg={sh} -> 2010={th}")
