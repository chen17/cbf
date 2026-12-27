#!/usr/bin/env python3
"""
Minimal 16-bit OMF (.OBJ) linker for Chu Bong-Foo's fontdata2010 core modules
(MODINIT + MOD2 + MODVEC + MODXY + STUB).

Links CG ('ROM') and RG ('RAM') into flat segment binaries + exports
cg2010_syms.json with exact (seg_name, offset) for every PUBLIC symbol.
"""

import json
import os
import struct
import sys


def parse_idx(buf, pos):
    b = buf[pos]
    if b & 0x80:
        return (((b & 0x7F) << 8) | buf[pos + 1]), pos + 2
    return b, pos + 1


def parse_omf(path):
    d = open(path, "rb").read()
    pos = 0
    lnames = [None]       # 1-based
    segs = [None]         # 1-based: dict(name, cls, align, length, data)
    extdefs = [None]      # 1-based: name
    pubdefs = []          # (seg_idx, name, off)
    fixups = []           # (seg_idx, ledata_off, rec_bytes)
    last_ledata = None

    while pos < len(d):
        rt = d[pos]
        rl = struct.unpack_from("<H", d, pos + 1)[0]
        body = d[pos + 3 : pos + 3 + rl - 1]
        pos += 3 + rl

        if rt == 0x96:  # LNAMES
            p = 0
            while p < len(body):
                nl = body[p]; p += 1
                lnames.append(body[p : p + nl].decode("ascii", errors="replace"))
                p += nl
        elif rt == 0x98:  # SEGDEF
            attr = body[0]
            align = (attr >> 5) & 7
            p = 1
            if align == 0:
                p += 3
            slen = struct.unpack_from("<H", body, p)[0]; p += 2
            sni, p = parse_idx(body, p)
            cni, p = parse_idx(body, p)
            segs.append({
                "name": lnames[sni],
                "cls": lnames[cni],
                "align": align,
                "length": slen,
                "data": bytearray(slen),
            })
        elif rt == 0x8C:  # EXTDEF
            p = 0
            while p < len(body):
                nl = body[p]; p += 1
                nm = body[p : p + nl].decode("ascii", errors="replace"); p += nl
                _, p = parse_idx(body, p)
                extdefs.append(nm)
        elif rt == 0x90:  # PUBDEF
            p = 0
            _, p = parse_idx(body, p)  # base group
            bseg, p = parse_idx(body, p)
            if bseg == 0:
                p += 2
            while p < len(body):
                nl = body[p]; p += 1
                nm = body[p : p + nl].decode("ascii", errors="replace"); p += nl
                off = struct.unpack_from("<H", body, p)[0]; p += 2
                _, p = parse_idx(body, p)
                pubdefs.append((bseg, nm, off))
        elif rt == 0xA0:  # LEDATA
            p = 0
            sidx, p = parse_idx(body, p)
            off = struct.unpack_from("<H", body, p)[0]; p += 2
            payload = body[p:]
            seg = segs[sidx]
            if off + len(payload) > len(seg["data"]):
                seg["data"].extend(b"\x00" * (off + len(payload) - len(seg["data"])))
                seg["length"] = len(seg["data"])
            seg["data"][off : off + len(payload)] = payload
            last_ledata = (sidx, off)
        elif rt == 0xA2:  # LIDATA
            p = 0
            sidx, p = parse_idx(body, p)
            off = struct.unpack_from("<H", body, p)[0]; p += 2
            def expand_lidata(buf, pp):
                out = bytearray()
                while pp < len(buf):
                    rep = struct.unpack_from("<H", buf, pp)[0]; pp += 2
                    blk = struct.unpack_from("<H", buf, pp)[0]; pp += 2
                    if blk == 0:
                        cnt = buf[pp]; pp += 1
                        chunk = buf[pp : pp + cnt]; pp += cnt
                    else:
                        sub = bytearray()
                        for _ in range(blk):
                            # Recursive single block
                            r2 = struct.unpack_from("<H", buf, pp)[0]; pp += 2
                            b2 = struct.unpack_from("<H", buf, pp)[0]; pp += 2
                            assert b2 == 0, "Deep LIDATA not expected"
                            c2 = buf[pp]; pp += 1
                            sub.extend(buf[pp : pp + c2] * r2); pp += c2
                        chunk = bytes(sub)
                    out.extend(chunk * rep)
                return bytes(out)
            payload = expand_lidata(body, p)
            seg = segs[sidx]
            if off + len(payload) > len(seg["data"]):
                seg["data"].extend(b"\x00" * (off + len(payload) - len(seg["data"])))
                seg["length"] = len(seg["data"])
            seg["data"][off : off + len(payload)] = payload
            last_ledata = (sidx, off)
        elif rt == 0x9C:  # FIXUPP
            assert last_ledata is not None
            fixups.append((last_ledata[0], last_ledata[1], body))
        elif rt == 0x8A:  # MODEND
            break
    return {"path": path, "segs": segs, "extdefs": extdefs, "pubdefs": pubdefs, "fixups": fixups}


def link_modules(obj_paths, out_dir):
    mods = [parse_omf(p) for p in obj_paths]

    # Combine segments by name (CG, RG)
    comb_data = {}      # seg_name -> bytearray
    mod_seg_base = {}   # (mod_idx, local_seg_idx) -> (seg_name, base_off)

    for mi, m in enumerate(mods):
        for si in range(1, len(m["segs"])):
            s = m["segs"][si]
            sname = s["name"]
            buf = comb_data.setdefault(sname, bytearray())
            # Align WORD (align==2) or PARA (align==3)
            if s["align"] == 2 and (len(buf) & 1):
                buf.append(0)
            elif s["align"] == 3 and (len(buf) & 15):
                buf.extend(b"\x00" * (16 - (len(buf) & 15)))
            base = len(buf)
            buf.extend(s["data"])
            mod_seg_base[(mi, si)] = (sname, base)

    # Assign 16-bit real-mode paragraph segments
    # CG at 0x0100, RG right after CG (paragraph aligned)
    seg_order = ["CG", "RG"] + [k for k in comb_data if k not in ("CG", "RG")]
    seg_para = {}
    cur_para = 0x0100
    for sn in seg_order:
        if sn not in comb_data:
            continue
        seg_para[sn] = cur_para
        paras = (len(comb_data[sn]) + 15) // 16
        cur_para += paras
        print(f"Segment {sn:4s}: para=0x{seg_para[sn]:04X}, size=0x{len(comb_data[sn]):04X} ({len(comb_data[sn])} bytes)")

    # Build global symbol table
    globals_sym = {}  # name -> (seg_name, offset)
    for mi, m in enumerate(mods):
        for bseg, nm, off in m["pubdefs"]:
            sname, base = mod_seg_base[(mi, bseg)]
            globals_sym[nm] = (sname, base + off)
    print(f"Total global symbols: {len(globals_sym)}")

    # Apply OMF FIXUPP records
    fix_count = 0
    for mi, m in enumerate(mods):
        threads_t = {}
        threads_f = {}
        for sidx, led_off, body in m["fixups"]:
            loc_sname, loc_base = mod_seg_base[(mi, sidx)]
            buf = comb_data[loc_sname]
            p = 0
            while p < len(body):
                b0 = body[p]
                if not (b0 & 0x80):
                    # THREAD subrecord
                    d_flag = (b0 >> 6) & 1
                    method = (b0 >> 2) & 7
                    thred = b0 & 3
                    p += 1
                    idx = 0
                    if d_flag == 0 or method < 4:
                        idx, p = parse_idx(body, p)
                    if d_flag == 0:
                        threads_t[thred] = (method, idx)
                    else:
                        threads_f[thred] = (method, idx)
                else:
                    # FIXUP subrecord
                    b1 = body[p + 1]; p += 2
                    m_mode = (b0 >> 6) & 1      # 1=seg-relative, 0=self-relative
                    loc = (b0 >> 2) & 0xF       # 1=16-bit offset, 2=16-bit base(seg), 3=32-bit far ptr
                    data_off = ((b0 & 3) << 8) | b1

                    fd = body[p]; p += 1
                    f_bit = (fd >> 7) & 1
                    f_meth = (fd >> 4) & 7
                    t_bit = (fd >> 3) & 1
                    p_bit = (fd >> 2) & 1
                    t_meth = fd & 3

                    if f_bit == 0:
                        if f_meth < 4:
                            _, p = parse_idx(body, p)
                    if t_bit == 0:
                        t_idx, p = parse_idx(body, p)
                        eff_t_meth = t_meth | (0 if p_bit else 0)
                    else:
                        eff_t_meth, t_idx = threads_t[t_meth]
                    disp = 0
                    if p_bit == 0:
                        disp = struct.unpack_from("<H", body, p)[0]; p += 2

                    # Resolve target (seg_name, offset)
                    if eff_t_meth == 0:  # SEGDEF
                        t_sname, t_base = mod_seg_base[(mi, t_idx)]
                        t_off = t_base + disp
                    elif eff_t_meth == 2:  # EXTDEF
                        enm = m["extdefs"][t_idx]
                        if enm not in globals_sym:
                            raise KeyError(f"Unresolved external: {enm} in {m['path']}")
                        t_sname, sym_off = globals_sym[enm]
                        t_off = sym_off + disp
                    else:
                        raise NotImplementedError(f"Target method {eff_t_meth} in {m['path']}")

                    patch_off = loc_base + led_off + data_off
                    if m_mode == 0:
                        # Self-relative (CALL/JMP rel16 or rel8)
                        if loc == 1:
                            cur_v = struct.unpack_from("<h", buf, patch_off)[0]
                            rel = (t_off - (patch_off + 2) + cur_v) & 0xFFFF
                            struct.pack_into("<H", buf, patch_off, rel)
                        elif loc == 0:
                            rel = (t_off - (patch_off + 1)) & 0xFF
                            buf[patch_off] = rel
                        else:
                            raise NotImplementedError(f"Self-rel loc {loc}")
                    else:
                        # Segment-relative
                        if loc == 1:  # 16-bit offset
                            cur_v = struct.unpack_from("<H", buf, patch_off)[0]
                            struct.pack_into("<H", buf, patch_off, (cur_v + t_off) & 0xFFFF)
                        elif loc == 2:  # 16-bit segment
                            struct.pack_into("<H", buf, patch_off, seg_para[t_sname])
                        elif loc == 3:  # 16:16 far pointer
                            cur_v = struct.unpack_from("<H", buf, patch_off)[0]
                            struct.pack_into("<H", buf, patch_off, (cur_v + t_off) & 0xFFFF)
                            struct.pack_into("<H", buf, patch_off + 2, seg_para[t_sname])
                        else:
                            raise NotImplementedError(f"Seg-rel loc {loc}")
                    fix_count += 1

    print(f"Applied {fix_count} OMF fixups cleanly!")

    # Write flat memory image starting at 0x0100:0000
    os.makedirs(out_dir, exist_ok=True)
    total_bytes = (cur_para - 0x0100) * 16
    img = bytearray(total_bytes)
    for sn in seg_order:
        if sn not in comb_data:
            continue
        off = (seg_para[sn] - 0x0100) * 16
        img[off : off + len(comb_data[sn])] = comb_data[sn]
    open(os.path.join(out_dir, "cg2010.bin"), "wb").write(img)

    meta = {
        "base_seg": 0x0100,
        "segments": {sn: {"para": seg_para[sn], "size": len(comb_data[sn])} for sn in seg_order if sn in comb_data},
        "symbols": {k: {"seg": v[0], "para": seg_para[v[0]], "off": v[1]} for k, v in sorted(globals_sym.items())},
    }
    open(os.path.join(out_dir, "cg2010_syms.json"), "w").write(json.dumps(meta, indent=2))
    print(f"Wrote {out_dir}/cg2010.bin ({len(img)} bytes) and cg2010_syms.json")


if __name__ == "__main__":
    link_modules(sys.argv[1:-1], sys.argv[-1])
