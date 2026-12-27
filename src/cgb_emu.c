/*
 * 16-bit 80186 Emulator & Vector Stroke Extractor for Chu Bong-Foo's
 * 2000 CGB.EXE (from testfont2010.zip) — COMPLETE 128x128 Chinese Character Generator
 * including authentic MODINIT + MOD1 + MOD2 + MODVEC + MODXY + I1..I4 + T11/T12/T21/T3/T4 + BG!
 *
 * ZERO 1992 SCG.EXE mixing! Intercepts ALLCON's `CALL SI` at CG:0x15EF to capture
 * all 11 semantic vector stroke functions at full 0..127 resolution!
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MEM_SIZE (1024 * 1024)
#define BASE_SEG 0x0100
#define CG_SEG   (BASE_SEG + 0x1EDA)
#define RG_SEG   (BASE_SEG + 0x1E0D)

#define OFF_CGENTR  0x0288
#define OFF_CALL_SI 0x15EF
#define OFF_ERR     0x0010
#define OFF_BUFOUT  0x0020

static uint8_t mem[MEM_SIZE];
static uint8_t orig_img[300000];
static size_t orig_img_len = 0;

typedef struct {
    uint16_t r[8];
    uint16_t s[4];
    uint16_t ip;
    uint16_t flags;
} CPU;

enum { AX=0, CX=1, DX=2, BX=3, SP=4, BP=5, SI=6, DI=7 };
enum { ES=0, CS=1, SS=2, DS=3 };

#define FL_CF 0x0001
#define FL_PF 0x0004
#define FL_AF 0x0010
#define FL_ZF 0x0040
#define FL_SF 0x0080
#define FL_DF 0x0400
#define FL_OF 0x0800

static inline uint32_t addr(uint16_t seg, uint16_t off) { return (((uint32_t)seg << 4) + off) & 0xFFFFF; }
static inline uint8_t rb(uint16_t seg, uint16_t off) { return mem[addr(seg, off)]; }
static inline uint16_t rw(uint16_t seg, uint16_t off) {
    uint32_t a = addr(seg, off);
    return (uint16_t)(mem[a] | ((uint16_t)mem[(a + 1) & 0xFFFFF] << 8));
}
static inline int is_writable(uint32_t a) {
    /* Only RG_SEG (0x1F0D0..0x1FDA0) and scratch/stack (>= 0x50000) are writable! */
    return (a >= ((uint32_t)RG_SEG << 4) && a < ((uint32_t)CG_SEG << 4)) || (a >= 0x50000);
}
static inline void wb(uint16_t seg, uint16_t off, uint8_t v) {
    uint32_t a = addr(seg, off);
    if (is_writable(a)) mem[a] = v;
}
static inline void ww(uint16_t seg, uint16_t off, uint16_t v) {
    uint32_t a = addr(seg, off);
    if (is_writable(a)) {
        mem[a] = (uint8_t)(v & 0xFF);
        uint32_t a1 = (a + 1) & 0xFFFFF;
        if (is_writable(a1)) mem[a1] = (uint8_t)(v >> 8);
    }
}

static inline uint8_t get_r8(CPU *c, int idx) { return (idx & 4) ? (uint8_t)(c->r[idx & 3] >> 8) : (uint8_t)(c->r[idx & 3] & 0xFF); }
static inline void set_r8(CPU *c, int idx, uint8_t v) {
    if (idx & 4) c->r[idx & 3] = (c->r[idx & 3] & 0x00FF) | ((uint16_t)v << 8);
    else         c->r[idx & 3] = (c->r[idx & 3] & 0xFF00) | v;
}
static inline uint8_t fetch8(CPU *c) { return rb(c->s[CS], c->ip++); }
static inline uint16_t fetch16(CPU *c) { uint16_t v = rw(c->s[CS], c->ip); c->ip += 2; return v; }
static inline void push16(CPU *c, uint16_t v) { c->r[SP] -= 2; ww(c->s[SS], c->r[SP], v); }
static inline uint16_t pop16(CPU *c) { uint16_t v = rw(c->s[SS], c->r[SP]); c->r[SP] += 2; return v; }

static int parity8(uint8_t v) { v ^= v >> 4; v ^= v >> 2; v ^= v >> 1; return !(v & 1); }
static void set_szp8(CPU *c, uint8_t r) {
    c->flags &= ~(FL_ZF | FL_SF | FL_PF);
    if (r == 0) c->flags |= FL_ZF;
    if (r & 0x80) c->flags |= FL_SF;
    if (parity8(r)) c->flags |= FL_PF;
}
static void set_szp16(CPU *c, uint16_t r) {
    c->flags &= ~(FL_ZF | FL_SF | FL_PF);
    if (r == 0) c->flags |= FL_ZF;
    if (r & 0x8000) c->flags |= FL_SF;
    if (parity8((uint8_t)r)) c->flags |= FL_PF;
}

static uint8_t alu8(CPU *c, int op, uint8_t a, uint8_t b) {
    uint16_t res = 0; int cf = (c->flags & FL_CF) ? 1 : 0;
    switch (op) {
        case 0: res = a + b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (res > 0xFF) c->flags |= FL_CF;
            if (((a^res)&(b^res))&0x80) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 1: res = a | b; c->flags &= ~(FL_CF|FL_OF); set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 2: res = a + b + cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (res > 0xFF) c->flags |= FL_CF;
            if (((a^res)&(b^res))&0x80) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 3: res = (uint16_t)a - b - cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if ((int)a - (int)b - cf < 0) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x80) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 4: res = a & b; c->flags &= ~(FL_CF|FL_OF); set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 5: case 7: res = (uint16_t)a - b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (a < b) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x80) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp8(c, (uint8_t)res); return (op == 7) ? a : (uint8_t)res;
        case 6: res = a ^ b; c->flags &= ~(FL_CF|FL_OF); set_szp8(c, (uint8_t)res); return (uint8_t)res;
    }
    return a;
}

static uint16_t alu16(CPU *c, int op, uint16_t a, uint16_t b) {
    uint32_t res = 0; int cf = (c->flags & FL_CF) ? 1 : 0;
    switch (op) {
        case 0: res = (uint32_t)a + b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (res > 0xFFFF) c->flags |= FL_CF;
            if (((a^res)&(b^res))&0x8000) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 1: res = a | b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 2: res = (uint32_t)a + b + cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (res > 0xFFFF) c->flags |= FL_CF;
            if (((a^res)&(b^res))&0x8000) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 3: res = (uint32_t)a - b - cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if ((int32_t)a - (int32_t)b - cf < 0) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x8000) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 4: res = a & b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 5: case 7: res = (uint32_t)a - b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (a < b) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x8000) c->flags |= FL_OF;
            if ((a^b^res)&0x10) c->flags |= FL_AF;
            set_szp16(c, (uint16_t)res); return (op == 7) ? a : (uint16_t)res;
        case 6: res = a ^ b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
    }
    return a;
}

static uint8_t shift8(CPU *c, int op, uint8_t v, int cnt) {
    if (cnt == 0) return v;
    for (int i = 0; i < cnt; i++) {
        int cf = (c->flags & FL_CF) ? 1 : 0;
        switch (op) {
            case 0: { int b = (v >> 7) & 1; v = (uint8_t)((v << 1) | b); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 1: { int b = v & 1; v = (uint8_t)((v >> 1) | (b << 7)); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 2: { int b = (v >> 7) & 1; v = (uint8_t)((v << 1) | cf); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 3: { int b = v & 1; v = (uint8_t)((v >> 1) | (cf << 7)); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 4: case 6: { int b = (v >> 7) & 1; v = (uint8_t)(v << 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp8(c, v); break; }
            case 5: { int b = v & 1; v = (uint8_t)(v >> 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp8(c, v); break; }
            case 7: { int b = v & 1; v = (uint8_t)((int8_t)v >> 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp8(c, v); break; }
        }
    }
    return v;
}

static uint16_t shift16(CPU *c, int op, uint16_t v, int cnt) {
    if (cnt == 0) return v;
    for (int i = 0; i < cnt; i++) {
        int cf = (c->flags & FL_CF) ? 1 : 0;
        switch (op) {
            case 0: { int b = (v >> 15) & 1; v = (uint16_t)((v << 1) | b); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 1: { int b = v & 1; v = (uint16_t)((v >> 1) | (b << 15)); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 2: { int b = (v >> 15) & 1; v = (uint16_t)((v << 1) | cf); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 3: { int b = v & 1; v = (uint16_t)((v >> 1) | (cf << 15)); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); break; }
            case 4: case 6: { int b = (v >> 15) & 1; v = (uint16_t)(v << 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp16(c, v); break; }
            case 5: { int b = v & 1; v = (uint16_t)(v >> 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp16(c, v); break; }
            case 7: { int b = v & 1; v = (uint16_t)((int16_t)v >> 1); c->flags = (c->flags & ~FL_CF) | (b ? FL_CF : 0); set_szp16(c, v); break; }
        }
    }
    return v;
}

typedef struct { int is_reg; int reg; uint16_t seg; uint16_t off; } EA;

static EA decode_modrm(CPU *c, uint8_t modrm, int seg_ov) {
    EA ea = {0};
    int mod = (modrm >> 6) & 3, rm = modrm & 7;
    if (mod == 3) { ea.is_reg = 1; ea.reg = rm; return ea; }
    int def_seg = DS; uint16_t off = 0;
    if (mod == 0 && rm == 6) { off = fetch16(c); }
    else {
        switch (rm) {
            case 0: off = c->r[BX] + c->r[SI]; break;
            case 1: off = c->r[BX] + c->r[DI]; break;
            case 2: off = c->r[BP] + c->r[SI]; def_seg = SS; break;
            case 3: off = c->r[BP] + c->r[DI]; def_seg = SS; break;
            case 4: off = c->r[SI]; break;
            case 5: off = c->r[DI]; break;
            case 6: off = c->r[BP]; def_seg = SS; break;
            case 7: off = c->r[BX]; break;
        }
        if (mod == 1) off = (uint16_t)(off + (int8_t)fetch8(c));
        else if (mod == 2) off = (uint16_t)(off + fetch16(c));
    }
    ea.seg = c->s[(seg_ov >= 0) ? seg_ov : def_seg];
    ea.off = off;
    return ea;
}

static uint8_t read_ea8(CPU *c, EA ea) { return ea.is_reg ? get_r8(c, ea.reg) : rb(ea.seg, ea.off); }
static void write_ea8(CPU *c, EA ea, uint8_t v) { if (ea.is_reg) set_r8(c, ea.reg, v); else wb(ea.seg, ea.off, v); }
static uint16_t read_ea16(CPU *c, EA ea) { return ea.is_reg ? c->r[ea.reg] : rw(ea.seg, ea.off); }
static void write_ea16(CPU *c, EA ea, uint16_t v) { if (ea.is_reg) c->r[ea.reg] = v; else ww(ea.seg, ea.off, v); }

static int cond_met(CPU *c, int cc) {
    int cf=(c->flags&FL_CF)!=0, pf=(c->flags&FL_PF)!=0, zf=(c->flags&FL_ZF)!=0, sf=(c->flags&FL_SF)!=0, of=(c->flags&FL_OF)!=0;
    switch (cc & 15) {
        case 0: return of; case 1: return !of; case 2: return cf; case 3: return !cf;
        case 4: return zf; case 5: return !zf; case 6: return cf || zf; case 7: return !(cf || zf);
        case 8: return sf; case 9: return !sf; case 10: return pf; case 11: return !pf;
        case 12: return sf != of; case 13: return sf == of; case 14: return zf || (sf != of); case 15: return !zf && (sf == of);
    }
    return 0;
}

static int step(CPU *c) {
    int seg_ov = -1, rep = 0; uint8_t op;
    for (;;) {
        op = fetch8(c);
        if (op == 0x26) seg_ov = ES;
        else if (op == 0x2E) seg_ov = CS;
        else if (op == 0x36) seg_ov = SS;
        else if (op == 0x3E) seg_ov = DS;
        else if (op == 0xF2) rep = 2;
        else if (op == 0xF3) rep = 3;
        else if (op == 0xF0) {}
        else break;
    }
    uint16_t dseg = c->s[(seg_ov >= 0) ? seg_ov : DS];
    int df = (c->flags & FL_DF) ? -1 : 1;

    if ((op & 0xC4) == 0x00) {
        int aop = (op >> 3) & 7, w = op & 1, dir = (op >> 1) & 1;
        if ((op & 4) == 0) {
            uint8_t m = fetch8(c); int reg = (m >> 3) & 7; EA ea = decode_modrm(c, m, seg_ov);
            if (!w) {
                uint8_t a = dir ? get_r8(c, reg) : read_ea8(c, ea);
                uint8_t b = dir ? read_ea8(c, ea) : get_r8(c, reg);
                uint8_t r = alu8(c, aop, a, b);
                if (aop != 7) { if (dir) set_r8(c, reg, r); else write_ea8(c, ea, r); }
            } else {
                uint16_t a = dir ? c->r[reg] : read_ea16(c, ea);
                uint16_t b = dir ? read_ea16(c, ea) : c->r[reg];
                uint16_t r = alu16(c, aop, a, b);
                if (aop != 7) { if (dir) c->r[reg] = r; else write_ea16(c, ea, r); }
            }
            return 1;
        }
    }
    if ((op & 0xC7) == 0x04) { int aop=(op>>3)&7; uint8_t b=fetch8(c), r=alu8(c,aop,(uint8_t)c->r[AX],b); if(aop!=7) set_r8(c,0,r); return 1; }
    if ((op & 0xC7) == 0x05) { int aop=(op>>3)&7; uint16_t b=fetch16(c), r=alu16(c,aop,c->r[AX],b); if(aop!=7) c->r[AX]=r; return 1; }

    switch (op) {
        case 0x06: push16(c, c->s[ES]); return 1; case 0x07: c->s[ES] = pop16(c); return 1;
        case 0x0E: push16(c, c->s[CS]); return 1;
        case 0x16: push16(c, c->s[SS]); return 1; case 0x17: c->s[SS] = pop16(c); return 1;
        case 0x1E: push16(c, c->s[DS]); return 1; case 0x1F: c->s[DS] = pop16(c); return 1;
        case 0x40: case 0x41: case 0x42: case 0x43: case 0x44: case 0x45: case 0x46: case 0x47: {
            int rg=op&7; uint16_t a=c->r[rg], r=a+1;
            c->flags&=~(FL_OF|FL_AF); if(a==0x7FFF) c->flags|=FL_OF; if((a&0xF)==0xF) c->flags|=FL_AF;
            c->r[rg]=r; set_szp16(c,r); return 1;
        }
        case 0x48: case 0x49: case 0x4A: case 0x4B: case 0x4C: case 0x4D: case 0x4E: case 0x4F: {
            int rg=op&7; uint16_t a=c->r[rg], r=a-1;
            c->flags&=~(FL_OF|FL_AF); if(a==0x8000) c->flags|=FL_OF; if((a&0xF)==0) c->flags|=FL_AF;
            c->r[rg]=r; set_szp16(c,r); return 1;
        }
        case 0x50: case 0x51: case 0x52: case 0x53: case 0x54: case 0x55: case 0x56: case 0x57: push16(c, c->r[op&7]); return 1;
        case 0x58: case 0x59: case 0x5A: case 0x5B: case 0x5C: case 0x5D: case 0x5E: case 0x5F: c->r[op&7] = pop16(c); return 1;
        case 0x60: { uint16_t sp0=c->r[SP]; push16(c,c->r[AX]); push16(c,c->r[CX]); push16(c,c->r[DX]); push16(c,c->r[BX]); push16(c,sp0); push16(c,c->r[BP]); push16(c,c->r[SI]); push16(c,c->r[DI]); return 1; }
        case 0x61: { c->r[DI]=pop16(c); c->r[SI]=pop16(c); c->r[BP]=pop16(c); pop16(c); c->r[BX]=pop16(c); c->r[DX]=pop16(c); c->r[CX]=pop16(c); c->r[AX]=pop16(c); return 1; }
        case 0x68: push16(c, fetch16(c)); return 1;
        case 0x6A: push16(c, (uint16_t)(int16_t)(int8_t)fetch8(c)); return 1;
        case 0x69: case 0x6B: {
            uint8_t m=fetch8(c); int reg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov);
            int32_t a=(int16_t)read_ea16(c,ea), b=(op==0x69)?(int16_t)fetch16(c):(int8_t)fetch8(c);
            int32_t res=a*b; c->r[reg]=(uint16_t)res;
            if (res==(int16_t)res) c->flags&=~(FL_CF|FL_OF); else c->flags|=(FL_CF|FL_OF);
            return 1;
        }
        case 0x70: case 0x71: case 0x72: case 0x73: case 0x74: case 0x75: case 0x76: case 0x77:
        case 0x78: case 0x79: case 0x7A: case 0x7B: case 0x7C: case 0x7D: case 0x7E: case 0x7F: {
            int8_t rel=(int8_t)fetch8(c); if(cond_met(c,op&15)) c->ip=(uint16_t)(c->ip+rel); return 1;
        }
        case 0x80: case 0x82: { uint8_t m=fetch8(c); int aop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t b=fetch8(c), r=alu8(c,aop,read_ea8(c,ea),b); if(aop!=7) write_ea8(c,ea,r); return 1; }
        case 0x81: { uint8_t m=fetch8(c); int aop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint16_t b=fetch16(c), r=alu16(c,aop,read_ea16(c,ea),b); if(aop!=7) write_ea16(c,ea,r); return 1; }
        case 0x83: { uint8_t m=fetch8(c); int aop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint16_t b=(uint16_t)(int16_t)(int8_t)fetch8(c), r=alu16(c,aop,read_ea16(c,ea),b); if(aop!=7) write_ea16(c,ea,r); return 1; }
        case 0x84: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); alu8(c,4,read_ea8(c,ea),get_r8(c,rg)); return 1; }
        case 0x85: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); alu16(c,4,read_ea16(c,ea),c->r[rg]); return 1; }
        case 0x86: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t a=get_r8(c,rg), b=read_ea8(c,ea); set_r8(c,rg,b); write_ea8(c,ea,a); return 1; }
        case 0x87: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint16_t a=c->r[rg], b=read_ea16(c,ea); c->r[rg]=b; write_ea16(c,ea,a); return 1; }
        case 0x88: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); write_ea8(c,ea,get_r8(c,rg)); return 1; }
        case 0x89: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); write_ea16(c,ea,c->r[rg]); return 1; }
        case 0x8A: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); set_r8(c,rg,read_ea8(c,ea)); return 1; }
        case 0x8B: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); c->r[rg]=read_ea16(c,ea); return 1; }
        case 0x8C: { uint8_t m=fetch8(c); int sg=(m>>3)&3; EA ea=decode_modrm(c,m,seg_ov); write_ea16(c,ea,c->s[sg]); return 1; }
        case 0x8D: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); c->r[rg]=ea.off; return 1; }
        case 0x8E: { uint8_t m=fetch8(c); int sg=(m>>3)&3; EA ea=decode_modrm(c,m,seg_ov); c->s[sg]=read_ea16(c,ea); return 1; }
        case 0x8F: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ov); write_ea16(c,ea,pop16(c)); return 1; }
        case 0x90: return 1;
        case 0x91: case 0x92: case 0x93: case 0x94: case 0x95: case 0x96: case 0x97: { uint16_t t=c->r[AX]; c->r[AX]=c->r[op&7]; c->r[op&7]=t; return 1; }
        case 0x98: c->r[AX]=(uint16_t)(int16_t)(int8_t)(c->r[AX]&0xFF); return 1;
        case 0x99: c->r[DX]=(c->r[AX]&0x8000)?0xFFFF:0; return 1;
        case 0x9C: push16(c, c->flags); return 1;
        case 0x9D: c->flags=pop16(c); return 1;
        case 0x9E: c->flags=(c->flags&0xFF00)|(c->r[AX]>>8); return 1;
        case 0x9F: c->r[AX]=(c->r[AX]&0x00FF)|((c->flags&0xFF)<<8); return 1;
        case 0xA0: { uint16_t o=fetch16(c); set_r8(c,0,rb(dseg,o)); return 1; }
        case 0xA1: { uint16_t o=fetch16(c); c->r[AX]=rw(dseg,o); return 1; }
        case 0xA2: { uint16_t o=fetch16(c); wb(dseg,o,get_r8(c,0)); return 1; }
        case 0xA3: { uint16_t o=fetch16(c); ww(dseg,o,c->r[AX]); return 1; }
        case 0xA4: { if(rep){while(c->r[CX]){wb(c->s[ES],c->r[DI],rb(dseg,c->r[SI])); c->r[SI]+=df; c->r[DI]+=df; c->r[CX]--;}} else {wb(c->s[ES],c->r[DI],rb(dseg,c->r[SI])); c->r[SI]+=df; c->r[DI]+=df;} return 1; }
        case 0xA5: { if(rep){while(c->r[CX]){ww(c->s[ES],c->r[DI],rw(dseg,c->r[SI])); c->r[SI]+=2*df; c->r[DI]+=2*df; c->r[CX]--;}} else {ww(c->s[ES],c->r[DI],rw(dseg,c->r[SI])); c->r[SI]+=2*df; c->r[DI]+=2*df;} return 1; }
        case 0xA6: { if(rep){while(c->r[CX]){alu8(c,7,rb(dseg,c->r[SI]),rb(c->s[ES],c->r[DI])); c->r[SI]+=df; c->r[DI]+=df; c->r[CX]--; int z=(c->flags&FL_ZF)!=0; if((rep==3&&!z)||(rep==2&&z)) break;}} else {alu8(c,7,rb(dseg,c->r[SI]),rb(c->s[ES],c->r[DI])); c->r[SI]+=df; c->r[DI]+=df;} return 1; }
        case 0xA7: { if(rep){while(c->r[CX]){alu16(c,7,rw(dseg,c->r[SI]),rw(c->s[ES],c->r[DI])); c->r[SI]+=2*df; c->r[DI]+=2*df; c->r[CX]--; int z=(c->flags&FL_ZF)!=0; if((rep==3&&!z)||(rep==2&&z)) break;}} else {alu16(c,7,rw(dseg,c->r[SI]),rw(c->s[ES],c->r[DI])); c->r[SI]+=2*df; c->r[DI]+=2*df;} return 1; }
        case 0xA8: alu8(c,4,(uint8_t)c->r[AX],fetch8(c)); return 1;
        case 0xA9: alu16(c,4,c->r[AX],fetch16(c)); return 1;
        case 0xAA: { if(rep){while(c->r[CX]){wb(c->s[ES],c->r[DI],(uint8_t)c->r[AX]); c->r[DI]+=df; c->r[CX]--;}} else {wb(c->s[ES],c->r[DI],(uint8_t)c->r[AX]); c->r[DI]+=df;} return 1; }
        case 0xAB: { if(rep){while(c->r[CX]){ww(c->s[ES],c->r[DI],c->r[AX]); c->r[DI]+=2*df; c->r[CX]--;}} else {ww(c->s[ES],c->r[DI],c->r[AX]); c->r[DI]+=2*df;} return 1; }
        case 0xAC: { if(rep){while(c->r[CX]){set_r8(c,0,rb(dseg,c->r[SI])); c->r[SI]+=df; c->r[CX]--;}} else {set_r8(c,0,rb(dseg,c->r[SI])); c->r[SI]+=df;} return 1; }
        case 0xAD: { if(rep){while(c->r[CX]){c->r[AX]=rw(dseg,c->r[SI]); c->r[SI]+=2*df; c->r[CX]--;}} else {c->r[AX]=rw(dseg,c->r[SI]); c->r[SI]+=2*df;} return 1; }
        case 0xAE: { if(rep){while(c->r[CX]){alu8(c,7,(uint8_t)c->r[AX],rb(c->s[ES],c->r[DI])); c->r[DI]+=df; c->r[CX]--; int z=(c->flags&FL_ZF)!=0; if((rep==3&&!z)||(rep==2&&z)) break;}} else {alu8(c,7,(uint8_t)c->r[AX],rb(c->s[ES],c->r[DI])); c->r[DI]+=df;} return 1; }
        case 0xAF: { if(rep){while(c->r[CX]){alu16(c,7,c->r[AX],rw(c->s[ES],c->r[DI])); c->r[DI]+=2*df; c->r[CX]--; int z=(c->flags&FL_ZF)!=0; if((rep==3&&!z)||(rep==2&&z)) break;}} else {alu16(c,7,c->r[AX],rw(c->s[ES],c->r[DI])); c->r[DI]+=2*df;} return 1; }
        case 0xB0: case 0xB1: case 0xB2: case 0xB3: case 0xB4: case 0xB5: case 0xB6: case 0xB7: set_r8(c,op&7,fetch8(c)); return 1;
        case 0xB8: case 0xB9: case 0xBA: case 0xBB: case 0xBC: case 0xBD: case 0xBE: case 0xBF: c->r[op&7]=fetch16(c); return 1;
        case 0xC0: { uint8_t m=fetch8(c); int sop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t cnt=fetch8(c)&0x1F; write_ea8(c,ea,shift8(c,sop,read_ea8(c,ea),cnt)); return 1; }
        case 0xC1: { uint8_t m=fetch8(c); int sop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t cnt=fetch8(c)&0x1F; write_ea16(c,ea,shift16(c,sop,read_ea16(c,ea),cnt)); return 1; }
        case 0xC2: { uint16_t imm=fetch16(c); c->ip=pop16(c); c->r[SP]+=imm; return 1; }
        case 0xC3: c->ip=pop16(c); return 1;
        case 0xC4: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); c->r[rg]=rw(ea.seg,ea.off); c->s[ES]=rw(ea.seg,ea.off+2); return 1; }
        case 0xC5: { uint8_t m=fetch8(c); int rg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); c->r[rg]=rw(ea.seg,ea.off); c->s[DS]=rw(ea.seg,ea.off+2); return 1; }
        case 0xC6: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ov); write_ea8(c,ea,fetch8(c)); return 1; }
        case 0xC7: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ov); write_ea16(c,ea,fetch16(c)); return 1; }
        case 0xCA: { uint16_t imm=fetch16(c); c->ip=pop16(c); c->s[CS]=pop16(c); c->r[SP]+=imm; return 1; }
        case 0xCB: { c->ip=pop16(c); c->s[CS]=pop16(c); return 1; }
        case 0xD0: case 0xD2: { uint8_t m=fetch8(c); int sop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); int cnt=(op==0xD0)?1:(c->r[CX]&0x1F); write_ea8(c,ea,shift8(c,sop,read_ea8(c,ea),cnt)); return 1; }
        case 0xD1: case 0xD3: { uint8_t m=fetch8(c); int sop=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); int cnt=(op==0xD1)?1:(c->r[CX]&0x1F); write_ea16(c,ea,shift16(c,sop,read_ea16(c,ea),cnt)); return 1; }
        case 0xD4: { uint8_t base=fetch8(c); uint8_t al=c->r[AX]&0xFF; c->r[AX]=(uint16_t)(((al/base)<<8)|(al%base)); set_szp8(c,(uint8_t)c->r[AX]); return 1; }
        case 0xD5: { uint8_t base=fetch8(c); uint8_t al=(uint8_t)(((c->r[AX]>>8)*base+(c->r[AX]&0xFF))&0xFF); c->r[AX]=al; set_szp8(c,al); return 1; }
        case 0xD7: { set_r8(c,0,rb(dseg,(uint16_t)(c->r[BX]+(c->r[AX]&0xFF)))); return 1; }
        case 0xE0: { int8_t rel=(int8_t)fetch8(c); c->r[CX]--; if(c->r[CX]&&!(c->flags&FL_ZF)) c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xE1: { int8_t rel=(int8_t)fetch8(c); c->r[CX]--; if(c->r[CX]&&(c->flags&FL_ZF)) c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xE2: { int8_t rel=(int8_t)fetch8(c); c->r[CX]--; if(c->r[CX]) c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xE3: { int8_t rel=(int8_t)fetch8(c); if(c->r[CX]==0) c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xE8: { int16_t rel=(int16_t)fetch16(c); push16(c,c->ip); c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xE9: { int16_t rel=(int16_t)fetch16(c); c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xEA: { uint16_t nip=fetch16(c), ncs=fetch16(c); c->ip=nip; c->s[CS]=ncs; return 1; }
        case 0xEB: { int8_t rel=(int8_t)fetch8(c); c->ip=(uint16_t)(c->ip+rel); return 1; }
        case 0xF4: return 0; /* HLT */
        case 0xF5: c->flags^=FL_CF; return 1;
        case 0xF6: {
            uint8_t m=fetch8(c); int g=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t v=read_ea8(c,ea);
            switch (g) {
                case 0: case 1: alu8(c,4,v,fetch8(c)); break;
                case 2: write_ea8(c,ea,(uint8_t)~v); break;
                case 3: { uint8_t r=(uint8_t)(0-v); c->flags&=~(FL_CF|FL_OF|FL_AF); if(v) c->flags|=FL_CF; if(v==0x80) c->flags|=FL_OF; if(v&0xF) c->flags|=FL_AF; set_szp8(c,r); write_ea8(c,ea,r); break; }
                case 4: { uint16_t p=(uint16_t)(c->r[AX]&0xFF)*v; c->r[AX]=p; if(p>>8) c->flags|=(FL_CF|FL_OF); else c->flags&=~(FL_CF|FL_OF); break; }
                case 5: { int16_t p=(int16_t)(int8_t)(c->r[AX]&0xFF)*(int8_t)v; c->r[AX]=(uint16_t)p; if(p==(int8_t)p) c->flags&=~(FL_CF|FL_OF); else c->flags|=(FL_CF|FL_OF); break; }
                case 6: { if(v==0) return -1; uint16_t q=c->r[AX]/v, rm=c->r[AX]%v; c->r[AX]=(uint16_t)((rm<<8)|(q&0xFF)); break; }
                case 7: { if(v==0) return -1; int16_t q=(int16_t)c->r[AX]/(int8_t)v, rm=(int16_t)c->r[AX]%(int8_t)v; c->r[AX]=(uint16_t)(((uint8_t)rm<<8)|(uint8_t)q); break; }
            }
            return 1;
        }
        case 0xF7: {
            uint8_t m=fetch8(c); int g=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint16_t v=read_ea16(c,ea);
            switch (g) {
                case 0: case 1: alu16(c,4,v,fetch16(c)); break;
                case 2: write_ea16(c,ea,(uint16_t)~v); break;
                case 3: { uint16_t r=(uint16_t)(0-v); c->flags&=~(FL_CF|FL_OF|FL_AF); if(v) c->flags|=FL_CF; if(v==0x8000) c->flags|=FL_OF; if(v&0xF) c->flags|=FL_AF; set_szp16(c,r); write_ea16(c,ea,r); break; }
                case 4: { uint32_t p=(uint32_t)c->r[AX]*v; c->r[AX]=(uint16_t)p; c->r[DX]=(uint16_t)(p>>16); if(c->r[DX]) c->flags|=(FL_CF|FL_OF); else c->flags&=~(FL_CF|FL_OF); break; }
                case 5: { int32_t p=(int32_t)(int16_t)c->r[AX]*(int16_t)v; c->r[AX]=(uint16_t)p; c->r[DX]=(uint16_t)(p>>16); if(p==(int16_t)p) c->flags&=~(FL_CF|FL_OF); else c->flags|=(FL_CF|FL_OF); break; }
                case 6: { if(v==0) return -1; uint32_t n=((uint32_t)c->r[DX]<<16)|c->r[AX]; c->r[AX]=(uint16_t)(n/v); c->r[DX]=(uint16_t)(n%v); break; }
                case 7: { if(v==0) return -1; int32_t n=(int32_t)(((uint32_t)c->r[DX]<<16)|c->r[AX]); c->r[AX]=(uint16_t)(n/(int16_t)v); c->r[DX]=(uint16_t)(n%(int16_t)v); break; }
            }
            return 1;
        }
        case 0xF8: c->flags&=~FL_CF; return 1; case 0xF9: c->flags|=FL_CF; return 1;
        case 0xFA: return 1; case 0xFB: return 1;
        case 0xFC: c->flags&=~FL_DF; return 1; case 0xFD: c->flags|=FL_DF; return 1;
        case 0xFE: {
            uint8_t m=fetch8(c); int g=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint8_t a=read_ea8(c,ea);
            if(g==0){ uint8_t r=a+1; c->flags&=~(FL_OF|FL_AF); if(a==0x7F)c->flags|=FL_OF; if((a&0xF)==0xF)c->flags|=FL_AF; set_szp8(c,r); write_ea8(c,ea,r); }
            else if(g==1){ uint8_t r=a-1; c->flags&=~(FL_OF|FL_AF); if(a==0x80)c->flags|=FL_OF; if((a&0xF)==0)c->flags|=FL_AF; set_szp8(c,r); write_ea8(c,ea,r); }
            else return -1;
            return 1;
        }
        case 0xFF: {
            uint8_t m=fetch8(c); int g=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ov); uint16_t a=read_ea16(c,ea);
            switch (g) {
                case 0: { uint16_t r=a+1; c->flags&=~(FL_OF|FL_AF); if(a==0x7FFF)c->flags|=FL_OF; if((a&0xF)==0xF)c->flags|=FL_AF; set_szp16(c,r); write_ea16(c,ea,r); break; }
                case 1: { uint16_t r=a-1; c->flags&=~(FL_OF|FL_AF); if(a==0x8000)c->flags|=FL_OF; if((a&0xF)==0)c->flags|=FL_AF; set_szp16(c,r); write_ea16(c,ea,r); break; }
                case 2: push16(c,c->ip); c->ip=a; break;
                case 3: { uint16_t nip=rw(ea.seg,ea.off), ncs=rw(ea.seg,ea.off+2); push16(c,c->s[CS]); push16(c,c->ip); c->ip=nip; c->s[CS]=ncs; break; }
                case 4: c->ip=a; break;
                case 5: { c->ip=rw(ea.seg,ea.off); c->s[CS]=rw(ea.seg,ea.off+2); break; }
                case 6: push16(c,a); break;
                default: return -1;
            }
            return 1;
        }
        default:
            fprintf(stderr, "Unimplemented opcode 0x%02X at %04X:%04X\n", op, c->s[CS], c->ip - 1);
            return -1;
    }
}

typedef struct {
    uint8_t fid, x1, y1, x2, y2, angle, param, thick;
} Vec2000;

#define MAX_VECS 256

static int fn_id(uint16_t si) {
    switch (si) {
        case 0x26E0: return 1;  /* ALLDTWC (HENG) */
        case 0x2705: return 2;  /* ALLJBMM (SHU) */
        case 0x2723: return 3;  /* ALLODYJ (PIE) */
        case 0x27A0: return 4;  /* ALLQKMF (NA) */
        case 0x273B: return 5;  /* ALLWFR  (DIAN) */
        case 0x272C: return 6;  /* ALLQAMO (TI) */
        case 0x2731: return 7;  /* ALLCPI  (SHU_HOOK) */
        case 0x2736: return 8;  /* ALLUCPI (SHU_WAN_GOU) */
        case 0x2B91: return 9;  /* ALLIPI  (XIE_GOU) */
        case 0x2740: return 10; /* ALLLNE  (LINE) */
        case 0x2776: return 11; /* ALLNU   (CURVE_NU) */
        default: return 0;
    }
}

static const char *fn_name(int fid) {
    static const char *names[] = {"UNK","HENG","SHU","PIE","NA","DIAN","TI","CPI","UCPI","IPI","LNE","NU"};
    return (fid >= 0 && fid <= 11) ? names[fid] : "UNK";
}

static int load_cgb(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror("open CGB.EXE"); return -1; }
    uint8_t hdr[512];
    if (fread(hdr, 1, 512, f) != 512) { fclose(f); return -1; }
    uint16_t relocs = hdr[6] | (hdr[7] << 8);
    uint16_t hdr_p = hdr[8] | (hdr[9] << 8);
    uint16_t reloc_off = hdr[24] | (hdr[25] << 8);
    fseek(f, hdr_p * 16, SEEK_SET);
    orig_img_len = fread(orig_img, 1, sizeof(orig_img), f);
    fclose(f);
    /* Apply DOS MZ relocations with BASE_SEG */
    for (int i = 0; i < relocs; i++) {
        uint16_t ro = hdr[reloc_off + i*4] | (hdr[reloc_off + i*4 + 1] << 8);
        uint16_t rs = hdr[reloc_off + i*4 + 2] | (hdr[reloc_off + i*4 + 3] << 8);
        uint32_t lin = (uint32_t)rs * 16 + ro;
        if (lin + 2 <= orig_img_len) {
            uint16_t v = orig_img[lin] | (orig_img[lin+1] << 8);
            v += BASE_SEG;
            orig_img[lin] = (uint8_t)(v & 0xFF);
            orig_img[lin+1] = (uint8_t)(v >> 8);
        }
    }
    return 0;
}

static void init_mem_and_setfnt(uint8_t style_cl, uint8_t size_px) {
    memset(mem, 0, MEM_SIZE);
    memcpy(mem + (BASE_SEG << 4), orig_img, orig_img_len);
    /* Put HLT return sentinel directly into mem (bypassing write-protect) */
    mem[addr(CG_SEG, 0xF000)] = 0xF4;
    /* Fix 3 tiny upstream data typos in 2000 CGB.EXE BG table (zero code changes!):
     * 1) BG:0x58F0..0x58F8 (tk bucket): 3 unsorted 3-byte entries (ss 0xCE60, sc 0xCC60, sqf 0xCE26 驚) -> sort in-place!
     * 2) BG:0x6BD5 (yep 惄): missing bit 7 (0x40 -> 0xC0)
     * 3) BG:0xAEA0 (srbuu): missing bit 7 (0x0A -> 0x8A) */
    uint32_t tk_off = addr(BASE_SEG + 0x0B5F, 0x58F0);
    if (mem[tk_off] == 0x60 && mem[tk_off+1] == 0xCE && mem[tk_off+6] == 0x26 && mem[tk_off+7] == 0xCE) {
        uint8_t sorted[9] = {
            mem[tk_off+3], mem[tk_off+4], mem[tk_off+5], /* 0xCC60 sc */
            mem[tk_off+6], mem[tk_off+7], mem[tk_off+8], /* 0xCE26 sqf (驚) */
            mem[tk_off+0], mem[tk_off+1], mem[tk_off+2]  /* 0xCE60 ss */
        };
        memcpy(mem + tk_off, sorted, 9);
    }
    if (mem[addr(BASE_SEG + 0x0B5F, 0x6BD5)] == 0x40) mem[addr(BASE_SEG + 0x0B5F, 0x6BD5)] = 0xC0;
    if (mem[addr(BASE_SEG + 0x0B5F, 0xAEA0)] == 0x0A) mem[addr(BASE_SEG + 0x0B5F, 0xAEA0)] = 0x8A;

    CPU cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.s[CS] = CG_SEG;
    cpu.s[DS] = RG_SEG;
    cpu.s[ES] = RG_SEG;
    cpu.s[SS] = 0x5000;
    cpu.r[SP] = 0x1000;
    cpu.r[BX] = 3; /* SETFNT */
    cpu.r[AX] = (uint16_t)((uint16_t)size_px << 8);
    cpu.r[DX] = (uint16_t)((uint16_t)size_px << 8);
    cpu.r[CX] = style_cl;
    push16(&cpu, 0xF000);
    cpu.ip = OFF_CGENTR;
    int g = 50000;
    while (g-- > 0) {
        int r = step(&cpu);
        if (r <= 0) break;
    }
}

static uint8_t saved_rg_after_setfnt[0x0CD0];

static int run_cgb_char(const uint8_t cj5[5], Vec2000 *vecs, int *n_vecs, uint8_t *out_bmp, int skip_raster) {
    /* Fast restore RG to post-SETFNT clean state! */
    memcpy(mem + addr(RG_SEG, 0), saved_rg_after_setfnt, sizeof(saved_rg_after_setfnt));
    /* Put 5-byte Cangjie code at scratch segment 0x6000:0000 */
    uint16_t in_seg = 0x6000;
    for (int i = 0; i < 5; i++) wb(in_seg, (uint16_t)i, cj5[i]);

    CPU cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.s[CS] = CG_SEG;
    cpu.s[DS] = in_seg;
    cpu.s[ES] = RG_SEG;
    cpu.s[SS] = 0x5000;
    cpu.r[SP] = 0x1000;
    cpu.r[SI] = 0;
    cpu.r[BX] = 0; /* BL=0: get char */
    push16(&cpu, 0xF000);
    cpu.ip = OFF_CGENTR;

    *n_vecs = 0;
    int g = 800000;
    while (g-- > 0) {
        if (cpu.s[CS] == CG_SEG && cpu.ip == OFF_CALL_SI) {
            if (*n_vecs < MAX_VECS) {
                Vec2000 *v = &vecs[(*n_vecs)++];
                v->fid   = (uint8_t)fn_id(cpu.r[SI]);
                v->x1    = (uint8_t)(cpu.r[BX] & 0xFF);
                v->x2    = (uint8_t)(cpu.r[BX] >> 8);
                v->y1    = (uint8_t)(cpu.r[DX] & 0xFF);
                v->y2    = (uint8_t)(cpu.r[DX] >> 8);
                v->angle = (uint8_t)(cpu.r[AX] & 0xFF);
                v->param = (uint8_t)(cpu.r[AX] >> 8);
                v->thick = (uint8_t)(cpu.r[CX] & 0xFF);
            }
            if (skip_raster) {
                cpu.ip += 2; /* skip 2-byte CALL SI (FF D6) */
                continue;
            }
        }
        int r = step(&cpu);
        if (r == 0) break;
        if (r < 0) return -2;
    }
    if (g <= 0) return -3;
    uint8_t err = rb(RG_SEG, OFF_ERR);
    if (err == 3 || *n_vecs == 0) return (err == 3) ? 3 : -4;
    if (out_bmp) {
        memcpy(out_bmp, mem + addr(RG_SEG, OFF_BUFOUT), 128 * 16);
    }
    return 0;
}

static void parse_cj(const char *s, uint8_t cj5[5]) {
    memset(cj5, 0, 5);
    for (int i = 0; i < 5 && s[i]; i++) {
        char c = s[i];
        if (c >= 'a' && c <= 'z') cj5[i] = (uint8_t)(c - 'a' + 1);
        else if (c >= 'A' && c <= 'Z') cj5[i] = (uint8_t)(c - 'A' + 1);
        else if (c >= '1' && c <= '5') cj5[i] = (uint8_t)(26 + (c - '0'));
    }
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage:\n  %s CGB.EXE --test <cj1> [cj2 ...]\n  %s CGB.EXE --batch [size=120]\n", argv[0], argv[0]);
        return 1;
    }
    if (load_cgb(argv[1]) != 0) return 1;
    uint8_t sz = (argc >= 4 && strcmp(argv[2], "--batch") == 0) ? (uint8_t)atoi(argv[3])
               : (strcmp(argv[2], "--bmp24") == 0) ? 24 : 120;
    init_mem_and_setfnt(0, sz);
    memcpy(saved_rg_after_setfnt, mem + addr(RG_SEG, 0), sizeof(saved_rg_after_setfnt));

    if (strcmp(argv[2], "--bmp24") == 0) {
        char line[256];
        uint8_t bmp[128 * 16];
        while (fgets(line, sizeof(line), stdin)) {
            char *tab = strchr(line, '\t');
            if (!tab) continue;
            *tab = 0;
            char *cj = tab + 1;
            size_t len = strlen(cj);
            while (len > 0 && (cj[len-1] == '\n' || cj[len-1] == '\r')) cj[--len] = 0;
            uint8_t cj5[5]; parse_cj(cj, cj5);
            Vec2000 vecs[MAX_VECS]; int nv = 0;
            int rc = run_cgb_char(cj5, vecs, &nv, bmp, 0);
            if (rc != 0 || nv == 0) continue;
            printf("%s\t%s\t", line, cj);
            for (int r = 0; r < 24; r++) {
                printf("%02x%02x%02x", bmp[r*16], bmp[r*16+1], bmp[r*16+2]);
            }
            putchar('\n');
        }
        return 0;
    }

    if (strcmp(argv[2], "--batch") == 0) {
        char line[256];
        while (fgets(line, sizeof(line), stdin)) {
            char *tab = strchr(line, '\t');
            if (!tab) continue;
            *tab = 0;
            char *cj = tab + 1;
            size_t len = strlen(cj);
            while (len > 0 && (cj[len-1] == '\n' || cj[len-1] == '\r')) cj[--len] = 0;
            uint8_t cj5[5]; parse_cj(cj, cj5);
            Vec2000 vecs[MAX_VECS]; int nv = 0;
            int rc = run_cgb_char(cj5, vecs, &nv, NULL, 1);
            if (rc != 0 || nv == 0) continue;
            printf("{\"k\":\"%s\",\"c\":\"%s\",\"v\":[", line, cj);
            for (int i = 0; i < nv; i++) {
                if (i) putchar(',');
                printf("[%u,%u,%u,%u,%u,%u,%u]",
                       vecs[i].fid, vecs[i].x1, vecs[i].y1, vecs[i].x2, vecs[i].y2,
                       vecs[i].angle, vecs[i].param);
            }
            printf("]}\n");
        }
        return 0;
    }

    if (strcmp(argv[2], "--test") == 0) {
        for (int a = 3; a < argc; a++) {
            uint8_t cj5[5]; parse_cj(argv[a], cj5);
            Vec2000 vecs[MAX_VECS]; int nv = 0;
            int rc = run_cgb_char(cj5, vecs, &nv, NULL, 1);
            printf("=== %s (rc=%d, vecs=%d) ===\n", argv[a], rc, nv);
            for (int i = 0; i < nv; i++) {
                printf("  [%2d] %-4s (%3u,%3u)->(%3u,%3u)  ang=0x%02x par=0x%02x th=%u\n",
                       i, fn_name(vecs[i].fid), vecs[i].x1, vecs[i].y1, vecs[i].x2, vecs[i].y2,
                       vecs[i].angle, vecs[i].param, vecs[i].thick);
            }
        }
    }
    return 0;
}
