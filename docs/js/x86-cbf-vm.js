/**
 * Pure JavaScript 16-bit 8086/80186 Real-Mode CPU Micro-VM
 * for Chu Bong-Foo's DOS Chinese Character Generators:
 *   1) 1992 SCG.EXE  (scg.zip  — 15x15 / 15x16 / 22x24 / 24x24 + MO24 CHANGA strokes)
 *   2) 2000 CGB.EXE  (testfont2010.zip — 128x128 scalable vector + ALLCON 11-class strokes)
 *
 * Ported directly from src/scg_extract.c and src/cgb_emu.c.
 * Runs entirely client-side in the browser (or Node.js) with zero dependencies.
 */

const MEM_SIZE = 1024 * 1024; // 1 MB real-mode address space

// General-purpose register indices
const AX = 0, CX = 1, DX = 2, BX = 3, SP = 4, BP = 5, SI = 6, DI = 7;
// Segment register indices
const ES = 0, CS = 1, SS = 2, DS = 3;

// FLAGS bits
const FL_CF = 0x0001;
const FL_PF = 0x0004;
const FL_AF = 0x0010;
const FL_ZF = 0x0040;
const FL_SF = 0x0080;
const FL_DF = 0x0400;
const FL_OF = 0x0800;

// Parity lookup table for 8-bit values (1 = even parity)
const PARITY8 = new Uint8Array(256);
for (let i = 0; i < 256; i++) {
  let v = i;
  v ^= v >> 4;
  v ^= v >> 2;
  v ^= v >> 1;
  PARITY8[i] = (v & 1) === 0 ? 1 : 0;
}

function s8(v) { return (v << 24) >> 24; }
function s16(v) { return (v << 16) >> 16; }

export class CPU80186 {
  constructor(writeProtectFn = null) {
    this.mem = new Uint8Array(MEM_SIZE);
    this.r = new Uint16Array(8);
    this.s = new Uint16Array(4);
    this.ip = 0;
    this.flags = 0;
    this.writeProtectFn = writeProtectFn;
    this.steps = 0;
    this.lastError = null;
  }

  resetRegs() {
    this.r.fill(0);
    this.s.fill(0);
    this.ip = 0;
    this.flags = 0;
    this.steps = 0;
    this.lastError = null;
  }

  addr(seg, off) {
    return (((seg & 0xFFFF) << 4) + (off & 0xFFFF)) & 0xFFFFF;
  }

  rb(seg, off) {
    return this.mem[this.addr(seg, off)];
  }

  rw(seg, off) {
    const a = this.addr(seg, off);
    return this.mem[a] | (this.mem[(a + 1) & 0xFFFFF] << 8);
  }

  wb(seg, off, v) {
    const a = this.addr(seg, off);
    if (!this.writeProtectFn || this.writeProtectFn(a)) {
      this.mem[a] = v & 0xFF;
    }
  }

  ww(seg, off, v) {
    const a = this.addr(seg, off);
    if (!this.writeProtectFn || this.writeProtectFn(a)) {
      this.mem[a] = v & 0xFF;
      const a1 = (a + 1) & 0xFFFFF;
      if (!this.writeProtectFn || this.writeProtectFn(a1)) {
        this.mem[a1] = (v >> 8) & 0xFF;
      }
    }
  }

  getR8(idx) {
    return (idx & 4) ? ((this.r[idx & 3] >> 8) & 0xFF) : (this.r[idx & 3] & 0xFF);
  }

  setR8(idx, v) {
    v &= 0xFF;
    if (idx & 4) {
      this.r[idx & 3] = (this.r[idx & 3] & 0x00FF) | (v << 8);
    } else {
      this.r[idx & 3] = (this.r[idx & 3] & 0xFF00) | v;
    }
  }

  fetch8() {
    const v = this.rb(this.s[CS], this.ip);
    this.ip = (this.ip + 1) & 0xFFFF;
    return v;
  }

  fetch16() {
    const v = this.rw(this.s[CS], this.ip);
    this.ip = (this.ip + 2) & 0xFFFF;
    return v;
  }

  push16(v) {
    this.r[SP] = (this.r[SP] - 2) & 0xFFFF;
    this.ww(this.s[SS], this.r[SP], v & 0xFFFF);
  }

  pop16() {
    const v = this.rw(this.s[SS], this.r[SP]);
    this.r[SP] = (this.r[SP] + 2) & 0xFFFF;
    return v;
  }

  setSzp8(v) {
    v &= 0xFF;
    let f = this.flags & ~(FL_ZF | FL_SF | FL_PF);
    if (v === 0) f |= FL_ZF;
    if (v & 0x80) f |= FL_SF;
    if (PARITY8[v]) f |= FL_PF;
    this.flags = f;
  }

  setSzp16(v) {
    v &= 0xFFFF;
    let f = this.flags & ~(FL_ZF | FL_SF | FL_PF);
    if (v === 0) f |= FL_ZF;
    if (v & 0x8000) f |= FL_SF;
    if (PARITY8[v & 0xFF]) f |= FL_PF;
    this.flags = f;
  }

  alu8(op, a, b) {
    a &= 0xFF;
    b &= 0xFF;
    let res = 0;
    const cf = (this.flags & FL_CF) ? 1 : 0;
    switch (op) {
      case 0: // ADD
        res = a + b;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (res > 0xFF) this.flags |= FL_CF;
        if (((a ^ res) & (b ^ res)) & 0x80) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp8(res);
        return res & 0xFF;
      case 1: // OR
        res = (a | b) & 0xFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp8(res);
        return res;
      case 2: // ADC
        res = a + b + cf;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (res > 0xFF) this.flags |= FL_CF;
        if (((a ^ res) & (b ^ res)) & 0x80) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp8(res);
        return res & 0xFF;
      case 3: // SBB
        res = (a - b - cf) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (a - b - cf < 0) this.flags |= FL_CF;
        if (((a ^ b) & (a ^ res)) & 0x80) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp8(res);
        return res & 0xFF;
      case 4: // AND
        res = (a & b) & 0xFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp8(res);
        return res;
      case 5: // SUB
      case 7: // CMP
        res = (a - b) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (a < b) this.flags |= FL_CF;
        if (((a ^ b) & (a ^ res)) & 0x80) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp8(res);
        return op === 7 ? a : (res & 0xFF);
      case 6: // XOR
        res = (a ^ b) & 0xFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp8(res);
        return res;
      default:
        return a;
    }
  }

  alu16(op, a, b) {
    a &= 0xFFFF;
    b &= 0xFFFF;
    let res = 0;
    const cf = (this.flags & FL_CF) ? 1 : 0;
    switch (op) {
      case 0: // ADD
        res = a + b;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (res > 0xFFFF) this.flags |= FL_CF;
        if (((a ^ res) & (b ^ res)) & 0x8000) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp16(res);
        return res & 0xFFFF;
      case 1: // OR
        res = (a | b) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp16(res);
        return res;
      case 2: // ADC
        res = a + b + cf;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (res > 0xFFFF) this.flags |= FL_CF;
        if (((a ^ res) & (b ^ res)) & 0x8000) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp16(res);
        return res & 0xFFFF;
      case 3: // SBB
        res = (a - b - cf) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (a - b - cf < 0) this.flags |= FL_CF;
        if (((a ^ b) & (a ^ res)) & 0x8000) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp16(res);
        return res & 0xFFFF;
      case 4: // AND
        res = (a & b) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp16(res);
        return res;
      case 5: // SUB
      case 7: // CMP
        res = (a - b) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF | FL_AF);
        if (a < b) this.flags |= FL_CF;
        if (((a ^ b) & (a ^ res)) & 0x8000) this.flags |= FL_OF;
        if ((a ^ b ^ res) & 0x10) this.flags |= FL_AF;
        this.setSzp16(res);
        return op === 7 ? a : (res & 0xFFFF);
      case 6: // XOR
        res = (a ^ b) & 0xFFFF;
        this.flags &= ~(FL_CF | FL_OF);
        this.setSzp16(res);
        return res;
      default:
        return a;
    }
  }

  shift8(op, v, cnt) {
    v &= 0xFF;
    if (cnt === 0) return v;
    for (let i = 0; i < cnt; i++) {
      const cf = (this.flags & FL_CF) ? 1 : 0;
      let b;
      switch (op) {
        case 0: b = (v >> 7) & 1; v = ((v << 1) | b) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 1: b = v & 1; v = ((v >> 1) | (b << 7)) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 2: b = (v >> 7) & 1; v = ((v << 1) | cf) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 3: b = v & 1; v = ((v >> 1) | (cf << 7)) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 4: case 6: b = (v >> 7) & 1; v = (v << 1) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp8(v); break;
        case 5: b = v & 1; v = (v >> 1) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp8(v); break;
        case 7: b = v & 1; v = (s8(v) >> 1) & 0xFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp8(v); break;
      }
    }
    return v;
  }

  shift16(op, v, cnt) {
    v &= 0xFFFF;
    if (cnt === 0) return v;
    for (let i = 0; i < cnt; i++) {
      const cf = (this.flags & FL_CF) ? 1 : 0;
      let b;
      switch (op) {
        case 0: b = (v >> 15) & 1; v = ((v << 1) | b) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 1: b = v & 1; v = ((v >> 1) | (b << 15)) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 2: b = (v >> 15) & 1; v = ((v << 1) | cf) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 3: b = v & 1; v = ((v >> 1) | (cf << 15)) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); break;
        case 4: case 6: b = (v >> 15) & 1; v = (v << 1) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp16(v); break;
        case 5: b = v & 1; v = (v >> 1) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp16(v); break;
        case 7: b = v & 1; v = (s16(v) >> 1) & 0xFFFF; this.flags = (this.flags & ~FL_CF) | (b ? FL_CF : 0); this.setSzp16(v); break;
      }
    }
    return v;
  }

  decodeModRM(modrm, segOv) {
    const mod = (modrm >> 6) & 3;
    const rm = modrm & 7;
    if (mod === 3) {
      return { isReg: true, reg: rm, seg: 0, off: 0 };
    }
    let defSeg = DS;
    let off = 0;
    if (mod === 0 && rm === 6) {
      off = this.fetch16();
    } else {
      switch (rm) {
        case 0: off = (this.r[BX] + this.r[SI]) & 0xFFFF; break;
        case 1: off = (this.r[BX] + this.r[DI]) & 0xFFFF; break;
        case 2: off = (this.r[BP] + this.r[SI]) & 0xFFFF; defSeg = SS; break;
        case 3: off = (this.r[BP] + this.r[DI]) & 0xFFFF; defSeg = SS; break;
        case 4: off = this.r[SI]; break;
        case 5: off = this.r[DI]; break;
        case 6: off = this.r[BP]; defSeg = SS; break;
        case 7: off = this.r[BX]; break;
      }
      if (mod === 1) off = (off + s8(this.fetch8())) & 0xFFFF;
      else if (mod === 2) off = (off + this.fetch16()) & 0xFFFF;
    }
    return { isReg: false, reg: 0, seg: this.s[segOv >= 0 ? segOv : defSeg], off };
  }

  readEA8(ea) { return ea.isReg ? this.getR8(ea.reg) : this.rb(ea.seg, ea.off); }
  writeEA8(ea, v) { if (ea.isReg) this.setR8(ea.reg, v); else this.wb(ea.seg, ea.off, v); }
  readEA16(ea) { return ea.isReg ? this.r[ea.reg] : this.rw(ea.seg, ea.off); }
  writeEA16(ea, v) { if (ea.isReg) this.r[ea.reg] = v & 0xFFFF; else this.ww(ea.seg, ea.off, v); }

  condMet(cc) {
    const f = this.flags;
    const cf = (f & FL_CF) !== 0;
    const pf = (f & FL_PF) !== 0;
    const zf = (f & FL_ZF) !== 0;
    const sf = (f & FL_SF) !== 0;
    const of = (f & FL_OF) !== 0;
    switch (cc & 15) {
      case 0: return of; case 1: return !of;
      case 2: return cf; case 3: return !cf;
      case 4: return zf; case 5: return !zf;
      case 6: return cf || zf; case 7: return !(cf || zf);
      case 8: return sf; case 9: return !sf;
      case 10: return pf; case 11: return !pf;
      case 12: return sf !== of; case 13: return sf === of;
      case 14: return zf || (sf !== of); case 15: return !zf && (sf === of);
    }
    return false;
  }

  step() {
    this.steps++;
    let segOv = -1;
    let rep = 0;
    let op;
    for (;;) {
      op = this.fetch8();
      if (op === 0x26) segOv = ES;
      else if (op === 0x2E) segOv = CS;
      else if (op === 0x36) segOv = SS;
      else if (op === 0x3E) segOv = DS;
      else if (op === 0xF2) rep = 2;
      else if (op === 0xF3) rep = 3;
      else if (op === 0xF0) { /* LOCK */ }
      else break;
    }

    const dseg = this.s[segOv >= 0 ? segOv : DS];
    const df = (this.flags & FL_DF) ? -1 : 1;

    // ALU reg/rm
    if ((op & 0xC4) === 0x00) {
      const aop = (op >> 3) & 7;
      const w = op & 1;
      const dir = (op >> 1) & 1;
      if ((op & 4) === 0) {
        const m = this.fetch8();
        const reg = (m >> 3) & 7;
        const ea = this.decodeModRM(m, segOv);
        if (!w) {
          const a = dir ? this.getR8(reg) : this.readEA8(ea);
          const b = dir ? this.readEA8(ea) : this.getR8(reg);
          const r = this.alu8(aop, a, b);
          if (aop !== 7) { if (dir) this.setR8(reg, r); else this.writeEA8(ea, r); }
        } else {
          const a = dir ? this.r[reg] : this.readEA16(ea);
          const b = dir ? this.readEA16(ea) : this.r[reg];
          const r = this.alu16(aop, a, b);
          if (aop !== 7) { if (dir) this.r[reg] = r; else this.writeEA16(ea, r); }
        }
        return 1;
      }
    }
    if ((op & 0xC7) === 0x04) {
      const aop = (op >> 3) & 7;
      const r = this.alu8(aop, this.r[AX] & 0xFF, this.fetch8());
      if (aop !== 7) this.setR8(0, r);
      return 1;
    }
    if ((op & 0xC7) === 0x05) {
      const aop = (op >> 3) & 7;
      const r = this.alu16(aop, this.r[AX], this.fetch16());
      if (aop !== 7) this.r[AX] = r;
      return 1;
    }

    switch (op) {
      case 0x06: this.push16(this.s[ES]); return 1;
      case 0x07: this.s[ES] = this.pop16(); return 1;
      case 0x0E: this.push16(this.s[CS]); return 1;
      case 0x16: this.push16(this.s[SS]); return 1;
      case 0x17: this.s[SS] = this.pop16(); return 1;
      case 0x1E: this.push16(this.s[DS]); return 1;
      case 0x1F: this.s[DS] = this.pop16(); return 1;

      // INC r16
      case 0x40: case 0x41: case 0x42: case 0x43:
      case 0x44: case 0x45: case 0x46: case 0x47: {
        const rg = op & 7;
        const a = this.r[rg];
        const r = (a + 1) & 0xFFFF;
        this.flags &= ~(FL_OF | FL_AF);
        if (a === 0x7FFF) this.flags |= FL_OF;
        if ((a & 0xF) === 0xF) this.flags |= FL_AF;
        this.r[rg] = r;
        this.setSzp16(r);
        return 1;
      }
      // DEC r16
      case 0x48: case 0x49: case 0x4A: case 0x4B:
      case 0x4C: case 0x4D: case 0x4E: case 0x4F: {
        const rg = op & 7;
        const a = this.r[rg];
        const r = (a - 1) & 0xFFFF;
        this.flags &= ~(FL_OF | FL_AF);
        if (a === 0x8000) this.flags |= FL_OF;
        if ((a & 0xF) === 0) this.flags |= FL_AF;
        this.r[rg] = r;
        this.setSzp16(r);
        return 1;
      }
      // PUSH r16
      case 0x50: case 0x51: case 0x52: case 0x53:
      case 0x54: case 0x55: case 0x56: case 0x57:
        this.push16(this.r[op & 7]); return 1;
      // POP r16
      case 0x58: case 0x59: case 0x5A: case 0x5B:
      case 0x5C: case 0x5D: case 0x5E: case 0x5F:
        this.r[op & 7] = this.pop16(); return 1;

      // 80186 PUSHA / POPA / PUSH imm / IMUL imm
      case 0x60: {
        const sp0 = this.r[SP];
        this.push16(this.r[AX]); this.push16(this.r[CX]); this.push16(this.r[DX]); this.push16(this.r[BX]);
        this.push16(sp0); this.push16(this.r[BP]); this.push16(this.r[SI]); this.push16(this.r[DI]);
        return 1;
      }
      case 0x61: {
        this.r[DI] = this.pop16(); this.r[SI] = this.pop16(); this.r[BP] = this.pop16(); this.pop16();
        this.r[BX] = this.pop16(); this.r[DX] = this.pop16(); this.r[CX] = this.pop16(); this.r[AX] = this.pop16();
        return 1;
      }
      case 0x68: this.push16(this.fetch16()); return 1;
      case 0x6A: this.push16(s8(this.fetch8()) & 0xFFFF); return 1;
      case 0x69: case 0x6B: {
        const m = this.fetch8();
        const reg = (m >> 3) & 7;
        const ea = this.decodeModRM(m, segOv);
        const a = s16(this.readEA16(ea));
        const b = op === 0x69 ? s16(this.fetch16()) : s8(this.fetch8());
        const res = a * b;
        this.r[reg] = res & 0xFFFF;
        if (res === s16(res)) this.flags &= ~(FL_CF | FL_OF);
        else this.flags |= (FL_CF | FL_OF);
        return 1;
      }

      // Jcc rel8
      case 0x70: case 0x71: case 0x72: case 0x73:
      case 0x74: case 0x75: case 0x76: case 0x77:
      case 0x78: case 0x79: case 0x7A: case 0x7B:
      case 0x7C: case 0x7D: case 0x7E: case 0x7F: {
        const rel = s8(this.fetch8());
        if (this.condMet(op & 15)) this.ip = (this.ip + rel) & 0xFFFF;
        return 1;
      }

      // ALU rm, imm
      case 0x80: case 0x82: {
        const m = this.fetch8(); const aop = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv);
        const r = this.alu8(aop, this.readEA8(ea), this.fetch8());
        if (aop !== 7) this.writeEA8(ea, r);
        return 1;
      }
      case 0x81: {
        const m = this.fetch8(); const aop = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv);
        const r = this.alu16(aop, this.readEA16(ea), this.fetch16());
        if (aop !== 7) this.writeEA16(ea, r);
        return 1;
      }
      case 0x83: {
        const m = this.fetch8(); const aop = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv);
        const b = s8(this.fetch8()) & 0xFFFF;
        const r = this.alu16(aop, this.readEA16(ea), b);
        if (aop !== 7) this.writeEA16(ea, r);
        return 1;
      }
      case 0x84: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.alu8(4, this.readEA8(ea), this.getR8((m >> 3) & 7)); return 1; }
      case 0x85: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.alu16(4, this.readEA16(ea), this.r[(m >> 3) & 7]); return 1; }
      case 0x86: { const m = this.fetch8(); const rg = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const a = this.getR8(rg), b = this.readEA8(ea); this.setR8(rg, b); this.writeEA8(ea, a); return 1; }
      case 0x87: { const m = this.fetch8(); const rg = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const a = this.r[rg], b = this.readEA16(ea); this.r[rg] = b; this.writeEA16(ea, a); return 1; }
      case 0x88: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA8(ea, this.getR8((m >> 3) & 7)); return 1; }
      case 0x89: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA16(ea, this.r[(m >> 3) & 7]); return 1; }
      case 0x8A: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.setR8((m >> 3) & 7, this.readEA8(ea)); return 1; }
      case 0x8B: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.r[(m >> 3) & 7] = this.readEA16(ea); return 1; }
      case 0x8C: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA16(ea, this.s[(m >> 3) & 3]); return 1; }
      case 0x8D: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.r[(m >> 3) & 7] = ea.off; return 1; }
      case 0x8E: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.s[(m >> 3) & 3] = this.readEA16(ea); return 1; }
      case 0x8F: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA16(ea, this.pop16()); return 1; }

      case 0x90: return 1; // NOP
      case 0x91: case 0x92: case 0x93: case 0x94: case 0x95: case 0x96: case 0x97: {
        const rg = op & 7;
        const t = this.r[AX]; this.r[AX] = this.r[rg]; this.r[rg] = t;
        return 1;
      }
      case 0x98: this.r[AX] = s8(this.r[AX] & 0xFF) & 0xFFFF; return 1; // CBW
      case 0x99: this.r[DX] = (this.r[AX] & 0x8000) ? 0xFFFF : 0; return 1; // CWD
      case 0x9C: this.push16(this.flags); return 1;
      case 0x9D: this.flags = this.pop16(); return 1;
      case 0x9E: this.flags = (this.flags & 0xFF00) | ((this.r[AX] >> 8) & 0xFF); return 1;
      case 0x9F: this.r[AX] = (this.r[AX] & 0x00FF) | ((this.flags & 0xFF) << 8); return 1;

      case 0xA0: this.setR8(0, this.rb(dseg, this.fetch16())); return 1;
      case 0xA1: this.r[AX] = this.rw(dseg, this.fetch16()); return 1;
      case 0xA2: this.wb(dseg, this.fetch16(), this.getR8(0)); return 1;
      case 0xA3: this.ww(dseg, this.fetch16(), this.r[AX]); return 1;

      // String ops
      case 0xA4: // MOVSB
        if (rep) {
          while (this.r[CX]) {
            this.wb(this.s[ES], this.r[DI], this.rb(dseg, this.r[SI]));
            this.r[SI] = (this.r[SI] + df) & 0xFFFF;
            this.r[DI] = (this.r[DI] + df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.wb(this.s[ES], this.r[DI], this.rb(dseg, this.r[SI]));
          this.r[SI] = (this.r[SI] + df) & 0xFFFF;
          this.r[DI] = (this.r[DI] + df) & 0xFFFF;
        }
        return 1;
      case 0xA5: // MOVSW
        if (rep) {
          while (this.r[CX]) {
            this.ww(this.s[ES], this.r[DI], this.rw(dseg, this.r[SI]));
            this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
            this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.ww(this.s[ES], this.r[DI], this.rw(dseg, this.r[SI]));
          this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
          this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
        }
        return 1;
      case 0xA6: // CMPSB
        if (rep) {
          while (this.r[CX]) {
            this.alu8(7, this.rb(dseg, this.r[SI]), this.rb(this.s[ES], this.r[DI]));
            this.r[SI] = (this.r[SI] + df) & 0xFFFF;
            this.r[DI] = (this.r[DI] + df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
            const z = (this.flags & FL_ZF) !== 0;
            if ((rep === 3 && !z) || (rep === 2 && z)) break;
          }
        } else {
          this.alu8(7, this.rb(dseg, this.r[SI]), this.rb(this.s[ES], this.r[DI]));
          this.r[SI] = (this.r[SI] + df) & 0xFFFF;
          this.r[DI] = (this.r[DI] + df) & 0xFFFF;
        }
        return 1;
      case 0xA7: // CMPSW
        if (rep) {
          while (this.r[CX]) {
            this.alu16(7, this.rw(dseg, this.r[SI]), this.rw(this.s[ES], this.r[DI]));
            this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
            this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
            const z = (this.flags & FL_ZF) !== 0;
            if ((rep === 3 && !z) || (rep === 2 && z)) break;
          }
        } else {
          this.alu16(7, this.rw(dseg, this.r[SI]), this.rw(this.s[ES], this.r[DI]));
          this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
          this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
        }
        return 1;
      case 0xA8: this.alu8(4, this.r[AX] & 0xFF, this.fetch8()); return 1;
      case 0xA9: this.alu16(4, this.r[AX], this.fetch16()); return 1;
      case 0xAA: // STOSB
        if (rep) {
          while (this.r[CX]) {
            this.wb(this.s[ES], this.r[DI], this.r[AX] & 0xFF);
            this.r[DI] = (this.r[DI] + df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.wb(this.s[ES], this.r[DI], this.r[AX] & 0xFF);
          this.r[DI] = (this.r[DI] + df) & 0xFFFF;
        }
        return 1;
      case 0xAB: // STOSW
        if (rep) {
          while (this.r[CX]) {
            this.ww(this.s[ES], this.r[DI], this.r[AX]);
            this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.ww(this.s[ES], this.r[DI], this.r[AX]);
          this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
        }
        return 1;
      case 0xAC: // LODSB
        if (rep) {
          while (this.r[CX]) {
            this.setR8(0, this.rb(dseg, this.r[SI]));
            this.r[SI] = (this.r[SI] + df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.setR8(0, this.rb(dseg, this.r[SI]));
          this.r[SI] = (this.r[SI] + df) & 0xFFFF;
        }
        return 1;
      case 0xAD: // LODSW
        if (rep) {
          while (this.r[CX]) {
            this.r[AX] = this.rw(dseg, this.r[SI]);
            this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
          }
        } else {
          this.r[AX] = this.rw(dseg, this.r[SI]);
          this.r[SI] = (this.r[SI] + 2 * df) & 0xFFFF;
        }
        return 1;
      case 0xAE: // SCASB
        if (rep) {
          while (this.r[CX]) {
            this.alu8(7, this.r[AX] & 0xFF, this.rb(this.s[ES], this.r[DI]));
            this.r[DI] = (this.r[DI] + df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
            const z = (this.flags & FL_ZF) !== 0;
            if ((rep === 3 && !z) || (rep === 2 && z)) break;
          }
        } else {
          this.alu8(7, this.r[AX] & 0xFF, this.rb(this.s[ES], this.r[DI]));
          this.r[DI] = (this.r[DI] + df) & 0xFFFF;
        }
        return 1;
      case 0xAF: // SCASW
        if (rep) {
          while (this.r[CX]) {
            this.alu16(7, this.r[AX], this.rw(this.s[ES], this.r[DI]));
            this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
            this.r[CX] = (this.r[CX] - 1) & 0xFFFF;
            const z = (this.flags & FL_ZF) !== 0;
            if ((rep === 3 && !z) || (rep === 2 && z)) break;
          }
        } else {
          this.alu16(7, this.r[AX], this.rw(this.s[ES], this.r[DI]));
          this.r[DI] = (this.r[DI] + 2 * df) & 0xFFFF;
        }
        return 1;

      // MOV r8, imm8 / r16, imm16
      case 0xB0: case 0xB1: case 0xB2: case 0xB3:
      case 0xB4: case 0xB5: case 0xB6: case 0xB7:
        this.setR8(op & 7, this.fetch8()); return 1;
      case 0xB8: case 0xB9: case 0xBA: case 0xBB:
      case 0xBC: case 0xBD: case 0xBE: case 0xBF:
        this.r[op & 7] = this.fetch16(); return 1;

      // 80186 shift imm8
      case 0xC0: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); const cnt = this.fetch8() & 0x1F; this.writeEA8(ea, this.shift8((m >> 3) & 7, this.readEA8(ea), cnt)); return 1; }
      case 0xC1: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); const cnt = this.fetch8() & 0x1F; this.writeEA16(ea, this.shift16((m >> 3) & 7, this.readEA16(ea), cnt)); return 1; }
      case 0xC2: { const imm = this.fetch16(); this.ip = this.pop16(); this.r[SP] = (this.r[SP] + imm) & 0xFFFF; return 1; }
      case 0xC3: this.ip = this.pop16(); return 1;
      case 0xC4: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.r[(m >> 3) & 7] = this.rw(ea.seg, ea.off); this.s[ES] = this.rw(ea.seg, (ea.off + 2) & 0xFFFF); return 1; }
      case 0xC5: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.r[(m >> 3) & 7] = this.rw(ea.seg, ea.off); this.s[DS] = this.rw(ea.seg, (ea.off + 2) & 0xFFFF); return 1; }
      case 0xC6: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA8(ea, this.fetch8()); return 1; }
      case 0xC7: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); this.writeEA16(ea, this.fetch16()); return 1; }
      case 0xCA: { const imm = this.fetch16(); this.ip = this.pop16(); this.s[CS] = this.pop16(); this.r[SP] = (this.r[SP] + imm) & 0xFFFF; return 1; }
      case 0xCB: { this.ip = this.pop16(); this.s[CS] = this.pop16(); return 1; }

      case 0xD0: case 0xD2: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); const cnt = op === 0xD0 ? 1 : (this.r[CX] & 0x1F); this.writeEA8(ea, this.shift8((m >> 3) & 7, this.readEA8(ea), cnt)); return 1; }
      case 0xD1: case 0xD3: { const m = this.fetch8(); const ea = this.decodeModRM(m, segOv); const cnt = op === 0xD1 ? 1 : (this.r[CX] & 0x1F); this.writeEA16(ea, this.shift16((m >> 3) & 7, this.readEA16(ea), cnt)); return 1; }
      case 0xD4: { const base = this.fetch8(); const al = this.r[AX] & 0xFF; this.r[AX] = (((Math.floor(al / base) & 0xFF) << 8) | ((al % base) & 0xFF)) & 0xFFFF; this.setSzp8(this.r[AX] & 0xFF); return 1; }
      case 0xD5: { const base = this.fetch8(); const al = (((this.r[AX] >> 8) * base + (this.r[AX] & 0xFF)) & 0xFF); this.r[AX] = al; this.setSzp8(al); return 1; }
      case 0xD7: this.setR8(0, this.rb(dseg, (this.r[BX] + (this.r[AX] & 0xFF)) & 0xFFFF)); return 1;

      case 0xE0: { const rel = s8(this.fetch8()); this.r[CX] = (this.r[CX] - 1) & 0xFFFF; if (this.r[CX] && !(this.flags & FL_ZF)) this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xE1: { const rel = s8(this.fetch8()); this.r[CX] = (this.r[CX] - 1) & 0xFFFF; if (this.r[CX] && (this.flags & FL_ZF)) this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xE2: { const rel = s8(this.fetch8()); this.r[CX] = (this.r[CX] - 1) & 0xFFFF; if (this.r[CX]) this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xE3: { const rel = s8(this.fetch8()); if (this.r[CX] === 0) this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xE8: { const rel = s16(this.fetch16()); this.push16(this.ip); this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xE9: { const rel = s16(this.fetch16()); this.ip = (this.ip + rel) & 0xFFFF; return 1; }
      case 0xEA: { const nip = this.fetch16(); const ncs = this.fetch16(); this.ip = nip; this.s[CS] = ncs; return 1; }
      case 0xEB: { const rel = s8(this.fetch8()); this.ip = (this.ip + rel) & 0xFFFF; return 1; }

      case 0xF4: return 0; // HLT
      case 0xF5: this.flags ^= FL_CF; return 1;
      case 0xF6: {
        const m = this.fetch8(); const g = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const v = this.readEA8(ea);
        switch (g) {
          case 0: case 1: this.alu8(4, v, this.fetch8()); break;
          case 2: this.writeEA8(ea, (~v) & 0xFF); break;
          case 3: {
            const r = (-v) & 0xFF;
            this.flags &= ~(FL_CF | FL_OF | FL_AF);
            if (v) this.flags |= FL_CF;
            if (v === 0x80) this.flags |= FL_OF;
            if (v & 0xF) this.flags |= FL_AF;
            this.setSzp8(r);
            this.writeEA8(ea, r);
            break;
          }
          case 4: {
            const p = ((this.r[AX] & 0xFF) * v) & 0xFFFF;
            this.r[AX] = p;
            if (p >> 8) this.flags |= (FL_CF | FL_OF); else this.flags &= ~(FL_CF | FL_OF);
            break;
          }
          case 5: {
            const p = s8(this.r[AX] & 0xFF) * s8(v);
            this.r[AX] = p & 0xFFFF;
            if (p === s8(p)) this.flags &= ~(FL_CF | FL_OF); else this.flags |= (FL_CF | FL_OF);
            break;
          }
          case 6: {
            if (v === 0) { this.lastError = 'DIV0 (8-bit)'; return -1; }
            const q = Math.floor(this.r[AX] / v) & 0xFF;
            const rm = (this.r[AX] % v) & 0xFF;
            this.r[AX] = (rm << 8) | q;
            break;
          }
          case 7: {
            if (v === 0) { this.lastError = 'IDIV0 (8-bit)'; return -1; }
            const num = s16(this.r[AX]), den = s8(v);
            const q = Math.trunc(num / den) & 0xFF;
            const rm = (num % den) & 0xFF;
            this.r[AX] = (rm << 8) | q;
            break;
          }
        }
        return 1;
      }
      case 0xF7: {
        const m = this.fetch8(); const g = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const v = this.readEA16(ea);
        switch (g) {
          case 0: case 1: this.alu16(4, v, this.fetch16()); break;
          case 2: this.writeEA16(ea, (~v) & 0xFFFF); break;
          case 3: {
            const r = (-v) & 0xFFFF;
            this.flags &= ~(FL_CF | FL_OF | FL_AF);
            if (v) this.flags |= FL_CF;
            if (v === 0x8000) this.flags |= FL_OF;
            if (v & 0xF) this.flags |= FL_AF;
            this.setSzp16(r);
            this.writeEA16(ea, r);
            break;
          }
          case 4: {
            const p = this.r[AX] * v;
            this.r[AX] = p & 0xFFFF;
            this.r[DX] = (p >>> 16) & 0xFFFF;
            if (this.r[DX]) this.flags |= (FL_CF | FL_OF); else this.flags &= ~(FL_CF | FL_OF);
            break;
          }
          case 5: {
            const p = s16(this.r[AX]) * s16(v);
            this.r[AX] = p & 0xFFFF;
            this.r[DX] = (p >> 16) & 0xFFFF;
            if (p === s16(p)) this.flags &= ~(FL_CF | FL_OF); else this.flags |= (FL_CF | FL_OF);
            break;
          }
          case 6: {
            if (v === 0) { this.lastError = 'DIV0 (16-bit)'; return -1; }
            const n = ((this.r[DX] * 65536) + this.r[AX]);
            this.r[AX] = Math.floor(n / v) & 0xFFFF;
            this.r[DX] = (n % v) & 0xFFFF;
            break;
          }
          case 7: {
            if (v === 0) { this.lastError = 'IDIV0 (16-bit)'; return -1; }
            const n = ((this.r[DX] << 16) | this.r[AX]);
            const den = s16(v);
            this.r[AX] = Math.trunc(n / den) & 0xFFFF;
            this.r[DX] = (n % den) & 0xFFFF;
            break;
          }
        }
        return 1;
      }

      case 0xF8: this.flags &= ~FL_CF; return 1;
      case 0xF9: this.flags |= FL_CF; return 1;
      case 0xFA: return 1; // CLI
      case 0xFB: return 1; // STI
      case 0xFC: this.flags &= ~FL_DF; return 1;
      case 0xFD: this.flags |= FL_DF; return 1;

      case 0xFE: {
        const m = this.fetch8(); const g = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const a = this.readEA8(ea);
        if (g === 0) {
          const r = (a + 1) & 0xFF;
          this.flags &= ~(FL_OF | FL_AF);
          if (a === 0x7F) this.flags |= FL_OF;
          if ((a & 0xF) === 0xF) this.flags |= FL_AF;
          this.setSzp8(r); this.writeEA8(ea, r);
        } else if (g === 1) {
          const r = (a - 1) & 0xFF;
          this.flags &= ~(FL_OF | FL_AF);
          if (a === 0x80) this.flags |= FL_OF;
          if ((a & 0xF) === 0) this.flags |= FL_AF;
          this.setSzp8(r); this.writeEA8(ea, r);
        } else {
          this.lastError = `Unimplemented 0xFE /${g}`;
          return -1;
        }
        return 1;
      }

      case 0xFF: {
        const m = this.fetch8(); const g = (m >> 3) & 7; const ea = this.decodeModRM(m, segOv); const a = this.readEA16(ea);
        switch (g) {
          case 0: {
            const r = (a + 1) & 0xFFFF;
            this.flags &= ~(FL_OF | FL_AF);
            if (a === 0x7FFF) this.flags |= FL_OF;
            if ((a & 0xF) === 0xF) this.flags |= FL_AF;
            this.setSzp16(r); this.writeEA16(ea, r);
            break;
          }
          case 1: {
            const r = (a - 1) & 0xFFFF;
            this.flags &= ~(FL_OF | FL_AF);
            if (a === 0x8000) this.flags |= FL_OF;
            if ((a & 0xF) === 0) this.flags |= FL_AF;
            this.setSzp16(r); this.writeEA16(ea, r);
            break;
          }
          case 2: this.push16(this.ip); this.ip = a; break;
          case 3: {
            const nip = this.rw(ea.seg, ea.off), ncs = this.rw(ea.seg, (ea.off + 2) & 0xFFFF);
            this.push16(this.s[CS]); this.push16(this.ip);
            this.ip = nip; this.s[CS] = ncs;
            break;
          }
          case 4: this.ip = a; break;
          case 5: {
            this.ip = this.rw(ea.seg, ea.off);
            this.s[CS] = this.rw(ea.seg, (ea.off + 2) & 0xFFFF);
            break;
          }
          case 6: this.push16(a); break;
          default: this.lastError = `Unimplemented 0xFF /${g}`; return -1;
        }
        return 1;
      }

      default:
        this.lastError = `Unimplemented opcode 0x${op.toString(16).padStart(2, '0')} at ${this.s[CS].toString(16)}:${((this.ip - 1) & 0xFFFF).toString(16)}`;
        return -1;
    }
  }

  getTelemetry() {
    return {
      steps: this.steps,
      ax: this.r[AX], bx: this.r[BX], cx: this.r[CX], dx: this.r[DX],
      si: this.r[SI], di: this.r[DI], sp: this.r[SP], bp: this.r[BP],
      cs: this.s[CS], ds: this.s[DS], es: this.s[ES], ss: this.s[SS],
      ip: this.ip, flags: this.flags,
    };
  }
}

function encodeCangjieBytes(codeStr, allowDigits = false) {
  const out = new Uint8Array(5);
  if (!codeStr) return out;
  if (codeStr.startsWith('=')) {
    out[0] = parseInt(codeStr.slice(1), 10) & 0xFF;
    return out;
  }
  const s = codeStr.toLowerCase();
  for (let i = 0; i < 5 && i < s.length; i++) {
    const ch = s.charCodeAt(i);
    if (ch >= 97 && ch <= 122) out[i] = ch - 96; // a..z -> 1..26
    else if (allowDigits && ch >= 49 && ch <= 53) out[i] = 26 + (ch - 48); // 1..5 -> 27..31
  }
  return out;
}

/**
 * Auto-detect whether an ArrayBuffer is 1992 SCG.EXE or 2000 CGB.EXE.
 */
export function detectCBFExecutable(arrayBuffer) {
  const buf = new Uint8Array(arrayBuffer);
  if (buf.length < 512 || buf[0] !== 0x4D || buf[1] !== 0x5A) {
    return { kind: 'unknown', reason: '非 DOS MZ 可執行檔（缺少 MZ 檔頭）' };
  }
  const hdrBytes = (buf[8] | (buf[9] << 8)) * 16;
  const imgLen = buf.length - hdrBytes;
  // CGB.EXE (2000 testfont2010.zip) image is ~240KB-270KB, has CG_SEG at +0x1EDA0
  // SCG.EXE (1992 scg.zip) image is ~110KB-155KB, has CHANGA at 0x2438
  if (imgLen > 180000 && imgLen < 320000) {
    // Verify CALL SI (FF D6) at CG_SEG:0x15EF => image offset 0x1EDA0 + 0x15EF = 0x2038F
    const off = hdrBytes + 0x1EDA0 + 0x15EF;
    if (off + 1 < buf.length && buf[off] === 0xFF && buf[off + 1] === 0xD6) {
      return { kind: 'cgb2000', name: 'CGB.EXE (2000 128×128 向量引擎)', imgLen };
    }
  }
  if (imgLen > 60000 && imgLen < 180000) {
    // Check SCG.EXE entry point region
    return { kind: 'scg1992', name: 'SCG.EXE (1992 24×24 小字庫引擎)', imgLen };
  }
  return { kind: 'unknown', reason: `未知的 DOS EXE（大小 ${buf.length} bytes）` };
}

/**
 * 1992 SCG.EXE Real-Mode Runner
 * Supports all 4 original SCG font modes (0:15x15, 1:15x16, 2:22x24, 3:24x24),
 * captures bit-exact NBUFOUT bitmaps, per-stroke bitmap snapshots, and CHANGA vectors!
 */
export const SCG_SIZE_SPECS = {
  0: { id: 0, label: '15×15', width: 15, height: 15, strideBytes: 4, nbufsw: 16 },
  1: { id: 1, label: '15×16', width: 15, height: 16, strideBytes: 4, nbufsw: 16 },
  2: { id: 2, label: '22×24', width: 22, height: 24, strideBytes: 4, nbufsw: 24 },
  3: { id: 3, label: '24×24', width: 24, height: 24, strideBytes: 4, nbufsw: 24 },
};

export class SCGRunner {
  constructor(arrayBuffer) {
    this.BASE_SEG = 0x0100;
    this.EG_SEG = this.BASE_SEG + 0x1409;
    this.SCRATCH_SEG = 0x3000;
    this.cpu = new CPU80186(null);
    this._loadMZ(new Uint8Array(arrayBuffer));
  }

  _loadMZ(buf) {
    if (buf.length < 64 || buf[0] !== 0x4D || buf[1] !== 0x5A) {
      throw new Error('無效的 SCG.EXE（非 MZ 執行檔）');
    }
    const relocCnt = buf[6] | (buf[7] << 8);
    const hdrPara = buf[8] | (buf[9] << 8);
    const relocOff = buf[24] | (buf[25] << 8);
    const hdrBytes = hdrPara * 16;
    const imgBytes = buf.length - hdrBytes;

    this.cpu.mem.fill(0);
    this.cpu.mem.set(buf.subarray(hdrBytes, hdrBytes + imgBytes), this.BASE_SEG << 4);

    for (let i = 0; i < relocCnt; i++) {
      const roff = buf[relocOff + i * 4] | (buf[relocOff + i * 4 + 1] << 8);
      const rseg = buf[relocOff + i * 4 + 2] | (buf[relocOff + i * 4 + 3] << 8);
      const a = this.cpu.addr(this.BASE_SEG + rseg, roff);
      const v = ((this.cpu.mem[a] | (this.cpu.mem[a + 1] << 8)) + this.BASE_SEG) & 0xFFFF;
      this.cpu.mem[a] = v & 0xFF;
      this.cpu.mem[a + 1] = (v >> 8) & 0xFF;
    }
    this.imageSize = imgBytes;
  }

  render(codeStr, fontMode = 3, { captureSnapshots = true } = {}) {
    const t0 = (typeof performance !== 'undefined') ? performance.now() : Date.now();
    const spec = SCG_SIZE_SPECS[fontMode] || SCG_SIZE_SPECS[3];
    const code = encodeCangjieBytes(codeStr, false);
    const cpu = this.cpu;
    const egSeg = this.EG_SEG;
    const scratchSeg = this.SCRATCH_SEG;

    cpu.wb(scratchSeg, 0x000F, spec.id);
    for (let i = 0; i < 5; i++) cpu.wb(scratchSeg, 0x0010 + i, code[i]);
    cpu.wb(scratchSeg, 0x0100, 0xF4); // HLT return sentinel

    // Zero EG work area
    const egBase = egSeg << 4;
    cpu.mem.fill(0, egBase, egBase + 0x190);
    cpu.wb(egSeg, 0x013C, spec.id);
    cpu.wb(egSeg, 0x0141, spec.nbufsw);

    cpu.resetRegs();
    cpu.s[DS] = scratchSeg;
    cpu.s[ES] = scratchSeg;
    cpu.s[SS] = this.BASE_SEG + 0x1422;
    cpu.r[SP] = 0x0100;
    cpu.r[SI] = 0x0010;
    cpu.push16(scratchSeg);
    cpu.push16(0x0100);

    cpu.s[CS] = this.BASE_SEG;
    if (code[0] > 0x1F) {
      cpu.r[AX] = 0x2100 | code[0];
      cpu.ip = 0x07D0; // ASCPTN
    } else {
      cpu.ip = 0x07D4; // CHIPTN
    }

    const rawStrokes = [];
    const snapshots = [];
    let pendingSnapRetIp = -1;
    let maxSteps = 250000;

    while (maxSteps-- > 0) {
      if (cpu.s[CS] === this.BASE_SEG && cpu.ip === 0x2438) {
        // Intercept CHANGA!
        const retIp = cpu.rw(cpu.s[SS], cpu.r[SP]);
        const parentIp = (cpu.r[SP] + 2 < 0x0100) ? cpu.rw(cpu.s[SS], (cpu.r[SP] + 2) & 0xFFFF) : 0;
        const x1 = (cpu.r[AX] >> 8) & 0xFF;
        const x2 = cpu.r[AX] & 0xFF;
        const y1 = (cpu.r[CX] >> 8) & 0xFF;
        const y2 = cpu.r[CX] & 0xFF;
        const dh = (cpu.r[DX] >> 8) & 0xFF;
        rawStrokes.push([retIp, x1, y1, x2, y2, dh, parentIp]);
        if (captureSnapshots) pendingSnapRetIp = retIp;
      }
      const r = cpu.step();
      if (captureSnapshots && pendingSnapRetIp >= 0 && cpu.s[CS] === this.BASE_SEG && cpu.ip === pendingSnapRetIp) {
        snapshots.push(cpu.mem.slice(egBase + 0x00B0, egBase + 0x00B0 + 96));
        pendingSnapRetIp = -1;
      }
      if (r === 0) break;
      if (r < 0) {
        return { ok: false, error: cpu.lastError || 'CPU fault', telemetry: cpu.getTelemetry() };
      }
    }

    const elapsedMs = ((typeof performance !== 'undefined') ? performance.now() : Date.now()) - t0;
    if (maxSteps <= 0) {
      return { ok: false, error: '超過最大執行步數限制', telemetry: cpu.getTelemetry() };
    }
    const errCode = cpu.rb(egSeg, 0x00AA);
    if (errCode === 3) {
      return { ok: false, notFound: true, error: 'SCG.EXE 查無此倉頡碼', elapsedMs, telemetry: cpu.getTelemetry() };
    }

    let bmp = cpu.mem.slice(egBase + 0x00B0, egBase + 0x00B0 + 96);
    // Fix 1992 NASCD.ASM 0x1E vs 0x28 row-offset bug for 'm' and 'n'
    if (codeStr.startsWith('=') && (code[0] === 109 || code[0] === 110) && spec.id >= 2) {
      const fixed = new Uint8Array(96);
      fixed.set(bmp.subarray(30, 86), 40);
      bmp = fixed;
    }

    // Read NBUFDAT DNA snapshot (0x00..0x40 of EG_SEG)
    const dnaBytes = cpu.mem.slice(egBase, egBase + 0x40);

    // Ensure last snapshot reflects final bitmap
    if (captureSnapshots && (snapshots.length === 0 || snapshots.length < rawStrokes.length)) {
      snapshots.push(bmp.slice());
    }

    return {
      ok: true,
      engine: 'scg1992',
      code: codeStr,
      width: spec.width,
      height: spec.height,
      strideBytes: spec.strideBytes,
      bitmap: bmp,
      snapshots,
      rawStrokes,
      dnaBytes,
      elapsedMs,
      telemetry: cpu.getTelemetry(),
    };
  }
}

/**
 * 2000 CGB.EXE Real-Mode Runner (128x128 Scalable Vector + Raster Engine)
 */
const CGB_FN_MAP = {
  0x26E0: 1,  // ALLDTWC (HENG)
  0x2705: 2,  // ALLJBMM (SHU)
  0x2723: 3,  // ALLODYJ (PIE)
  0x27A0: 4,  // ALLQKMF (NA)
  0x273B: 5,  // ALLWFR  (DIAN)
  0x272C: 6,  // ALLQAMO (TI)
  0x2731: 7,  // ALLCPI  (SHU_HOOK)
  0x2736: 8,  // ALLUCPI (SHU_WAN_GOU)
  0x2B91: 9,  // ALLIPI  (XIE_GOU)
  0x2740: 10, // ALLLNE  (LINE)
  0x2776: 11, // ALLNU   (CURVE_NU)
};

export class CGBRunner {
  constructor(arrayBuffer) {
    this.BASE_SEG = 0x0100;
    this.CG_SEG = this.BASE_SEG + 0x1EDA;
    this.RG_SEG = this.BASE_SEG + 0x1E0D;
    this.OFF_CGENTR = 0x0288;
    this.OFF_CALL_SI = 0x15EF;
    this.OFF_ERR = 0x0010;
    this.OFF_BUFOUT = 0x0020;

    const rgStart = this.RG_SEG << 4;
    const cgStart = this.CG_SEG << 4;
    this.cpu = new CPU80186((a) => (a >= rgStart && a < cgStart) || a >= 0x50000);
    this._loadMZ(new Uint8Array(arrayBuffer));
    this.curSize = -1;
    this.curStyleCl = -1;
    this.savedRG = new Uint8Array(0x0CD0);
    this.setFont(120, 0x00);
  }

  _loadMZ(buf) {
    if (buf.length < 512 || buf[0] !== 0x4D || buf[1] !== 0x5A) {
      throw new Error('無效的 CGB.EXE（非 MZ 執行檔）');
    }
    const relocs = buf[6] | (buf[7] << 8);
    const hdrP = buf[8] | (buf[9] << 8);
    const relocOff = buf[24] | (buf[25] << 8);
    const hdrBytes = hdrP * 16;
    this.origImg = buf.slice(hdrBytes);
    for (let i = 0; i < relocs; i++) {
      const ro = buf[relocOff + i * 4] | (buf[relocOff + i * 4 + 1] << 8);
      const rs = buf[relocOff + i * 4 + 2] | (buf[relocOff + i * 4 + 3] << 8);
      const lin = rs * 16 + ro;
      if (lin + 2 <= this.origImg.length) {
        const v = ((this.origImg[lin] | (this.origImg[lin + 1] << 8)) + this.BASE_SEG) & 0xFFFF;
        this.origImg[lin] = v & 0xFF;
        this.origImg[lin + 1] = (v >> 8) & 0xFF;
      }
    }
    this.imageSize = this.origImg.length;
  }

  setFont(sizePx = 120, styleCl = 0x00) {
    if (this.curSize === sizePx && this.curStyleCl === styleCl) return;
    const cpu = this.cpu;
    cpu.mem.fill(0);
    cpu.mem.set(this.origImg, this.BASE_SEG << 4);
    // HLT return sentinel
    cpu.mem[cpu.addr(this.CG_SEG, 0xF000)] = 0xF4;

    // Apply the 3 upstream BG data typo fixes (zero code changes)
    const tkOff = cpu.addr(this.BASE_SEG + 0x0B5F, 0x58F0);
    if (cpu.mem[tkOff] === 0x60 && cpu.mem[tkOff + 1] === 0xCE && cpu.mem[tkOff + 6] === 0x26 && cpu.mem[tkOff + 7] === 0xCE) {
      const sorted = new Uint8Array([
        cpu.mem[tkOff + 3], cpu.mem[tkOff + 4], cpu.mem[tkOff + 5],
        cpu.mem[tkOff + 6], cpu.mem[tkOff + 7], cpu.mem[tkOff + 8],
        cpu.mem[tkOff + 0], cpu.mem[tkOff + 1], cpu.mem[tkOff + 2],
      ]);
      cpu.mem.set(sorted, tkOff);
    }
    const p1 = cpu.addr(this.BASE_SEG + 0x0B5F, 0x6BD5);
    if (cpu.mem[p1] === 0x40) cpu.mem[p1] = 0xC0;
    const p2 = cpu.addr(this.BASE_SEG + 0x0B5F, 0xAEA0);
    if (cpu.mem[p2] === 0x0A) cpu.mem[p2] = 0x8A;

    cpu.resetRegs();
    cpu.s[CS] = this.CG_SEG;
    cpu.s[DS] = this.RG_SEG;
    cpu.s[ES] = this.RG_SEG;
    cpu.s[SS] = 0x5000;
    cpu.r[SP] = 0x1000;
    cpu.r[BX] = 3; // SETFNT
    cpu.r[AX] = (sizePx & 0xFF) << 8;
    cpu.r[DX] = (sizePx & 0xFF) << 8;
    cpu.r[CX] = styleCl & 0xFF;
    cpu.push16(0xF000);
    cpu.ip = this.OFF_CGENTR;

    let g = 50000;
    while (g-- > 0) {
      const r = cpu.step();
      if (r <= 0) break;
    }
    const rgBase = this.RG_SEG << 4;
    this.savedRG.set(cpu.mem.subarray(rgBase, rgBase + 0x0CD0));
    this.curSize = sizePx;
    this.curStyleCl = styleCl;
  }

  render(codeStr, { sizePx = 120, styleCl = 0x00, skipRaster = false, captureSnapshots = false } = {}) {
    const t0 = (typeof performance !== 'undefined') ? performance.now() : Date.now();
    this.setFont(sizePx, styleCl);

    const cpu = this.cpu;
    const rgBase = this.RG_SEG << 4;
    cpu.mem.set(this.savedRG, rgBase);

    const cj5 = encodeCangjieBytes(codeStr, true);
    const inSeg = 0x6000;
    for (let i = 0; i < 5; i++) cpu.wb(inSeg, i, cj5[i]);

    cpu.resetRegs();
    cpu.s[CS] = this.CG_SEG;
    cpu.s[DS] = inSeg;
    cpu.s[ES] = this.RG_SEG;
    cpu.s[SS] = 0x5000;
    cpu.r[SP] = 0x1000;
    cpu.r[SI] = 0;
    cpu.r[BX] = 0; // BL=0: get char
    cpu.push16(0xF000);
    cpu.ip = this.OFF_CGENTR;

    const rawVecs = [];
    const snapshots = [];
    let pendingSnap = false;
    let g = 900000;

    while (g-- > 0) {
      if (cpu.s[CS] === this.CG_SEG && cpu.ip === this.OFF_CALL_SI) {
        const fid = CGB_FN_MAP[cpu.r[SI]] || 0;
        const x1 = cpu.r[BX] & 0xFF;
        const x2 = (cpu.r[BX] >> 8) & 0xFF;
        const y1 = cpu.r[DX] & 0xFF;
        const y2 = (cpu.r[DX] >> 8) & 0xFF;
        const ang = cpu.r[AX] & 0xFF;
        const par = (cpu.r[AX] >> 8) & 0xFF;
        const thick = cpu.r[CX] & 0xFF;
        rawVecs.push([fid, x1, y1, x2, y2, ang, par, thick]);
        if (skipRaster) {
          cpu.ip = (cpu.ip + 2) & 0xFFFF;
          continue;
        }
        if (captureSnapshots) pendingSnap = true;
      }
      const r = cpu.step();
      if (pendingSnap && cpu.s[CS] === this.CG_SEG && cpu.ip === this.OFF_CALL_SI + 2) {
        snapshots.push(cpu.mem.slice(rgBase + this.OFF_BUFOUT, rgBase + this.OFF_BUFOUT + 128 * 16));
        pendingSnap = false;
      }
      if (r === 0) break;
      if (r < 0) {
        return { ok: false, error: cpu.lastError || 'CPU fault', telemetry: cpu.getTelemetry() };
      }
    }

    const elapsedMs = ((typeof performance !== 'undefined') ? performance.now() : Date.now()) - t0;
    if (g <= 0) {
      return { ok: false, error: '超過最大執行步數限制', telemetry: cpu.getTelemetry() };
    }
    const err = cpu.rb(this.RG_SEG, this.OFF_ERR);
    if (err === 3 || rawVecs.length === 0) {
      return { ok: false, notFound: true, error: 'CGB.EXE 查無此倉頡碼', elapsedMs, telemetry: cpu.getTelemetry() };
    }

    const bitmap = skipRaster
      ? null
      : cpu.mem.slice(rgBase + this.OFF_BUFOUT, rgBase + this.OFF_BUFOUT + 128 * 16);

    return {
      ok: true,
      engine: 'cgb2000',
      code: codeStr,
      width: sizePx,
      height: sizePx,
      strideBytes: 16,
      bitmap,
      snapshots,
      rawVecs,
      elapsedMs,
      telemetry: cpu.getTelemetry(),
    };
  }
}
