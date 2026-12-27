/*
 * SCG.EXE Vector Stroke Extractor & Coverage Tester
 *
 * Runs Chu Bong-Foo's actual 1992 SCG.EXE (mode 3 = 24x24 MO24 engine),
 * intercepts EVERY call to CHANGA (0x2438) — the single funnel through which
 * 100% of all strokes in MO24.ASM pass — and records:
 *   (ret_ip, x1=AH, x2=AL, y1=CH, y2=CL, dh=DH, bufa, bufs, parent_callers)
 *
 * Also supports batch mode reading "<codepoint>\t<cangjie_code>" from stdin
 * and outputting JSONL with both extracted vector strokes AND the ground-truth
 * 24x24 bitmap for verification!
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MEM_SIZE (1024 * 1024)
#define BASE_SEG 0x0100

static uint8_t mem[MEM_SIZE];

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
static inline void wb(uint16_t seg, uint16_t off, uint8_t v) { mem[addr(seg, off)] = v; }
static inline void ww(uint16_t seg, uint16_t off, uint16_t v) {
    uint32_t a = addr(seg, off);
    mem[a] = (uint8_t)(v & 0xFF);
    mem[(a + 1) & 0xFFFFF] = (uint8_t)(v >> 8);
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
            set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 3: res = a - b - cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (a < b + cf) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x80) c->flags |= FL_OF;
            set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 4: res = a & b; c->flags &= ~(FL_CF|FL_OF); set_szp8(c, (uint8_t)res); return (uint8_t)res;
        case 5: case 7: res = (uint16_t)a - (uint16_t)b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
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
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 1: res = a | b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 2: res = (uint32_t)a + b + cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (res > 0xFFFF) c->flags |= FL_CF;
            if (((a^res)&(b^res))&0x8000) c->flags |= FL_OF;
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 3: res = (uint32_t)a - b - cf; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if ((uint32_t)a < (uint32_t)b + cf) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x8000) c->flags |= FL_OF;
            set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 4: res = a & b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
        case 5: case 7: res = (uint32_t)a - b; c->flags &= ~(FL_CF|FL_OF|FL_AF);
            if (a < b) c->flags |= FL_CF;
            if (((a^b)&(a^res))&0x8000) c->flags |= FL_OF;
            set_szp16(c, (uint16_t)res); return (op == 7) ? a : (uint16_t)res;
        case 6: res = a ^ b; c->flags &= ~(FL_CF|FL_OF); set_szp16(c, (uint16_t)res); return (uint16_t)res;
    }
    return a;
}

typedef struct { int is_reg; int reg; uint16_t seg; uint16_t off; } EA;
static EA decode_modrm(CPU *c, uint8_t modrm, int seg_ovr) {
    EA ea = {0};
    int mod = (modrm >> 6) & 3, rm = modrm & 7;
    if (mod == 3) { ea.is_reg = 1; ea.reg = rm; return ea; }
    int def_seg = DS; uint16_t off = 0;
    if (mod == 0 && rm == 6) off = fetch16(c);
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
        if (mod == 1) off += (int16_t)(int8_t)fetch8(c);
        else if (mod == 2) off += fetch16(c);
    }
    ea.seg = (seg_ovr >= 0) ? c->s[seg_ovr] : c->s[def_seg];
    ea.off = off;
    return ea;
}
static uint8_t read_ea8(CPU *c, EA ea) { return ea.is_reg ? get_r8(c, ea.reg) : rb(ea.seg, ea.off); }
static void write_ea8(CPU *c, EA ea, uint8_t v) { if (ea.is_reg) set_r8(c, ea.reg, v); else wb(ea.seg, ea.off, v); }
static uint16_t read_ea16(CPU *c, EA ea) { return ea.is_reg ? c->r[ea.reg] : rw(ea.seg, ea.off); }
static void write_ea16(CPU *c, EA ea, uint16_t v) { if (ea.is_reg) c->r[ea.reg] = v; else ww(ea.seg, ea.off, v); }

static uint8_t shift8(CPU *c, int op, uint8_t v, int cnt) {
    for (int i = 0; i < cnt; i++) {
        int cf = (c->flags & FL_CF) ? 1 : 0;
        switch (op) {
            case 0: cf = (v>>7)&1; v = (uint8_t)((v<<1)|cf); c->flags = (c->flags&~FL_CF)|(cf?FL_CF:0); break;
            case 1: cf = v&1; v = (uint8_t)((v>>1)|(cf<<7)); c->flags = (c->flags&~FL_CF)|(cf?FL_CF:0); break;
            case 2: { int n=(v>>7)&1; v=(uint8_t)((v<<1)|cf); c->flags=(c->flags&~FL_CF)|(n?FL_CF:0); } break;
            case 3: { int n=v&1; v=(uint8_t)((v>>1)|(cf<<7)); c->flags=(c->flags&~FL_CF)|(n?FL_CF:0); } break;
            case 4: cf=(v>>7)&1; v<<=1; c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp8(c,v); break;
            case 5: cf=v&1; v>>=1; c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp8(c,v); break;
            case 7: cf=v&1; v=(uint8_t)((int8_t)v>>1); c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp8(c,v); break;
        }
    }
    return v;
}
static uint16_t shift16(CPU *c, int op, uint16_t v, int cnt) {
    for (int i = 0; i < cnt; i++) {
        int cf = (c->flags & FL_CF) ? 1 : 0;
        switch (op) {
            case 0: cf=(v>>15)&1; v=(uint16_t)((v<<1)|cf); c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); break;
            case 1: cf=v&1; v=(uint16_t)((v>>1)|(cf<<15)); c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); break;
            case 2: { int n=(v>>15)&1; v=(uint16_t)((v<<1)|cf); c->flags=(c->flags&~FL_CF)|(n?FL_CF:0); } break;
            case 3: { int n=v&1; v=(uint16_t)((v>>1)|(cf<<15)); c->flags=(c->flags&~FL_CF)|(n?FL_CF:0); } break;
            case 4: cf=(v>>15)&1; v<<=1; c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp16(c,v); break;
            case 5: cf=v&1; v>>=1; c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp16(c,v); break;
            case 7: cf=v&1; v=(uint16_t)((int16_t)v>>1); c->flags=(c->flags&~FL_CF)|(cf?FL_CF:0); set_szp16(c,v); break;
        }
    }
    return v;
}

static int cond_ok(CPU *c, int cc) {
    int cf=(c->flags&FL_CF)!=0, pf=(c->flags&FL_PF)!=0, zf=(c->flags&FL_ZF)!=0, sf=(c->flags&FL_SF)!=0, of=(c->flags&FL_OF)!=0;
    switch (cc) {
        case 0: return of; case 1: return !of; case 2: return cf; case 3: return !cf;
        case 4: return zf; case 5: return !zf; case 6: return cf||zf; case 7: return !cf&&!zf;
        case 8: return sf; case 9: return !sf; case 10: return pf; case 11: return !pf;
        case 12: return sf!=of; case 13: return sf==of; case 14: return zf||(sf!=of); case 15: return !zf&&(sf==of);
    }
    return 0;
}

static int step(CPU *c) {
    int seg_ovr = -1, rep = 0; uint8_t op;
    for (;;) {
        op = fetch8(c);
        if (op == 0x26) { seg_ovr = ES; continue; }
        if (op == 0x2E) { seg_ovr = CS; continue; }
        if (op == 0x36) { seg_ovr = SS; continue; }
        if (op == 0x3E) { seg_ovr = DS; continue; }
        if (op == 0xF2) { rep = 1; continue; }
        if (op == 0xF3) { rep = 2; continue; }
        break;
    }
    if ((op & 0xC4) == 0x00) {
        int aop=(op>>3)&7, d=(op>>1)&1, w=op&1; uint8_t m=fetch8(c); int reg=(m>>3)&7; EA ea=decode_modrm(c,m,seg_ovr);
        if (!w) { uint8_t a=d?get_r8(c,reg):read_ea8(c,ea), b=d?read_ea8(c,ea):get_r8(c,reg), r=alu8(c,aop,a,b);
            if (aop!=7) { if (d) set_r8(c,reg,r); else write_ea8(c,ea,r); }
        } else { uint16_t a=d?c->r[reg]:read_ea16(c,ea), b=d?read_ea16(c,ea):c->r[reg], r=alu16(c,aop,a,b);
            if (aop!=7) { if (d) c->r[reg]=r; else write_ea16(c,ea,r); }
        }
        return 1;
    }
    if ((op & 0xC6) == 0x04) {
        int aop=(op>>3)&7;
        if (op&1) { uint16_t r=alu16(c,aop,c->r[AX],fetch16(c)); if (aop!=7) c->r[AX]=r; }
        else { uint8_t r=alu8(c,aop,(uint8_t)c->r[AX],fetch8(c)); if (aop!=7) set_r8(c,0,r); }
        return 1;
    }
    switch (op) {
        case 0x06: push16(c,c->s[ES]); return 1; case 0x07: c->s[ES]=pop16(c); return 1;
        case 0x0E: push16(c,c->s[CS]); return 1; case 0x16: push16(c,c->s[SS]); return 1;
        case 0x17: c->s[SS]=pop16(c); return 1; case 0x1E: push16(c,c->s[DS]); return 1;
        case 0x1F: c->s[DS]=pop16(c); return 1;
        case 0x40: case 0x41: case 0x42: case 0x43: case 0x44: case 0x45: case 0x46: case 0x47: {
            int r=op&7; uint16_t o=c->flags&FL_CF; c->r[r]=alu16(c,0,c->r[r],1); c->flags=(c->flags&~FL_CF)|o; return 1; }
        case 0x48: case 0x49: case 0x4A: case 0x4B: case 0x4C: case 0x4D: case 0x4E: case 0x4F: {
            int r=op&7; uint16_t o=c->flags&FL_CF; c->r[r]=alu16(c,5,c->r[r],1); c->flags=(c->flags&~FL_CF)|o; return 1; }
        case 0x50: case 0x51: case 0x52: case 0x53: case 0x54: case 0x55: case 0x56: case 0x57: push16(c,c->r[op&7]); return 1;
        case 0x58: case 0x59: case 0x5A: case 0x5B: case 0x5C: case 0x5D: case 0x5E: case 0x5F: c->r[op&7]=pop16(c); return 1;
        case 0x70: case 0x71: case 0x72: case 0x73: case 0x74: case 0x75: case 0x76: case 0x77:
        case 0x78: case 0x79: case 0x7A: case 0x7B: case 0x7C: case 0x7D: case 0x7E: case 0x7F: {
            int8_t d=(int8_t)fetch8(c); if (cond_ok(c,op&0xF)) c->ip+=d; return 1; }
        case 0x80: case 0x82: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); uint8_t imm=fetch8(c); int aop=(m>>3)&7;
            uint8_t r=alu8(c,aop,read_ea8(c,ea),imm); if (aop!=7) write_ea8(c,ea,r); return 1; }
        case 0x81: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); uint16_t imm=fetch16(c); int aop=(m>>3)&7;
            uint16_t r=alu16(c,aop,read_ea16(c,ea),imm); if (aop!=7) write_ea16(c,ea,r); return 1; }
        case 0x83: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); uint16_t imm=(uint16_t)(int16_t)(int8_t)fetch8(c); int aop=(m>>3)&7;
            uint16_t r=alu16(c,aop,read_ea16(c,ea),imm); if (aop!=7) write_ea16(c,ea,r); return 1; }
        case 0x84: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); alu8(c,4,read_ea8(c,ea),get_r8(c,(m>>3)&7)); return 1; }
        case 0x85: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); alu16(c,4,read_ea16(c,ea),c->r[(m>>3)&7]); return 1; }
        case 0x86: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int reg=(m>>3)&7;
            uint8_t a=read_ea8(c,ea),b=get_r8(c,reg); write_ea8(c,ea,b); set_r8(c,reg,a); return 1; }
        case 0x87: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int reg=(m>>3)&7;
            uint16_t a=read_ea16(c,ea),b=c->r[reg]; write_ea16(c,ea,b); c->r[reg]=a; return 1; }
        case 0x88: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea8(c,ea,get_r8(c,(m>>3)&7)); return 1; }
        case 0x89: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,c->r[(m>>3)&7]); return 1; }
        case 0x8A: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); set_r8(c,(m>>3)&7,read_ea8(c,ea)); return 1; }
        case 0x8B: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); c->r[(m>>3)&7]=read_ea16(c,ea); return 1; }
        case 0x8C: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,c->s[(m>>3)&3]); return 1; }
        case 0x8D: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); c->r[(m>>3)&7]=ea.off; return 1; }
        case 0x8E: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); c->s[(m>>3)&3]=read_ea16(c,ea); return 1; }
        case 0x8F: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,pop16(c)); return 1; }
        case 0x90: case 0x91: case 0x92: case 0x93: case 0x94: case 0x95: case 0x96: case 0x97: {
            uint16_t t=c->r[AX]; c->r[AX]=c->r[op&7]; c->r[op&7]=t; return 1; }
        case 0x98: c->r[AX]=(uint16_t)(int16_t)(int8_t)(c->r[AX]&0xFF); return 1;
        case 0x99: c->r[DX]=(c->r[AX]&0x8000)?0xFFFF:0; return 1;
        case 0x9A: { uint16_t nip=fetch16(c), ncs=fetch16(c); push16(c,c->s[CS]); push16(c,c->ip); c->s[CS]=ncs; c->ip=nip; return 1; }
        case 0x9C: push16(c,c->flags); return 1; case 0x9D: c->flags=pop16(c); return 1;
        case 0x9E: c->flags=(c->flags&0xFF00)|(c->r[AX]>>8); return 1;
        case 0x9F: c->r[AX]=(c->r[AX]&0x00FF)|((c->flags&0xFF)<<8); return 1;
        case 0xA0: { uint16_t o=fetch16(c); set_r8(c,0,rb(seg_ovr>=0?c->s[seg_ovr]:c->s[DS],o)); return 1; }
        case 0xA1: { uint16_t o=fetch16(c); c->r[AX]=rw(seg_ovr>=0?c->s[seg_ovr]:c->s[DS],o); return 1; }
        case 0xA2: { uint16_t o=fetch16(c); wb(seg_ovr>=0?c->s[seg_ovr]:c->s[DS],o,(uint8_t)c->r[AX]); return 1; }
        case 0xA3: { uint16_t o=fetch16(c); ww(seg_ovr>=0?c->s[seg_ovr]:c->s[DS],o,c->r[AX]); return 1; }
        case 0xA4: { uint16_t src=seg_ovr>=0?c->s[seg_ovr]:c->s[DS]; int16_t d=(c->flags&FL_DF)?-1:1; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { wb(c->s[ES],c->r[DI],rb(src,c->r[SI])); c->r[SI]+=d; c->r[DI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xA5: { uint16_t src=seg_ovr>=0?c->s[seg_ovr]:c->s[DS]; int16_t d=(c->flags&FL_DF)?-2:2; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { ww(c->s[ES],c->r[DI],rw(src,c->r[SI])); c->r[SI]+=d; c->r[DI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xAA: { int16_t d=(c->flags&FL_DF)?-1:1; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { wb(c->s[ES],c->r[DI],(uint8_t)c->r[AX]); c->r[DI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xAB: { int16_t d=(c->flags&FL_DF)?-2:2; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { ww(c->s[ES],c->r[DI],c->r[AX]); c->r[DI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xAC: { uint16_t src=seg_ovr>=0?c->s[seg_ovr]:c->s[DS]; int16_t d=(c->flags&FL_DF)?-1:1; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { set_r8(c,0,rb(src,c->r[SI])); c->r[SI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xAD: { uint16_t src=seg_ovr>=0?c->s[seg_ovr]:c->s[DS]; int16_t d=(c->flags&FL_DF)?-2:2; int cnt=rep?c->r[CX]:1;
            while (cnt-->0) { c->r[AX]=rw(src,c->r[SI]); c->r[SI]+=d; } if (rep) c->r[CX]=0; return 1; }
        case 0xA8: alu8(c,4,(uint8_t)c->r[AX],fetch8(c)); return 1;
        case 0xA9: alu16(c,4,c->r[AX],fetch16(c)); return 1;
        case 0xB0: case 0xB1: case 0xB2: case 0xB3: case 0xB4: case 0xB5: case 0xB6: case 0xB7: set_r8(c,op&7,fetch8(c)); return 1;
        case 0xB8: case 0xB9: case 0xBA: case 0xBB: case 0xBC: case 0xBD: case 0xBE: case 0xBF: c->r[op&7]=fetch16(c); return 1;
        case 0xC2: { uint16_t n=fetch16(c); c->ip=pop16(c); c->r[SP]+=n; return 1; }
        case 0xC3: c->ip=pop16(c); return 1;
        case 0xCA: { uint16_t n=fetch16(c); c->ip=pop16(c); c->s[CS]=pop16(c); c->r[SP]+=n; return 1; }
        case 0xCB: c->ip=pop16(c); c->s[CS]=pop16(c); return 1;
        case 0xCF: c->ip=pop16(c); c->s[CS]=pop16(c); c->flags=pop16(c); return 1;
        case 0xC6: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea8(c,ea,fetch8(c)); return 1; }
        case 0xC7: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,fetch16(c)); return 1; }
        case 0xD0: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea8(c,ea,shift8(c,(m>>3)&7,read_ea8(c,ea),1)); return 1; }
        case 0xD1: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,shift16(c,(m>>3)&7,read_ea16(c,ea),1)); return 1; }
        case 0xD2: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea8(c,ea,shift8(c,(m>>3)&7,read_ea8(c,ea),c->r[CX]&0xFF)); return 1; }
        case 0xD3: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); write_ea16(c,ea,shift16(c,(m>>3)&7,read_ea16(c,ea),c->r[CX]&0xFF)); return 1; }
        case 0xE0: { int8_t d=(int8_t)fetch8(c); if (--c->r[CX]!=0 && !(c->flags&FL_ZF)) c->ip+=d; return 1; }
        case 0xE1: { int8_t d=(int8_t)fetch8(c); if (--c->r[CX]!=0 && (c->flags&FL_ZF)) c->ip+=d; return 1; }
        case 0xE2: { int8_t d=(int8_t)fetch8(c); if (--c->r[CX]!=0) c->ip+=d; return 1; }
        case 0xE3: { int8_t d=(int8_t)fetch8(c); if (c->r[CX]==0) c->ip+=d; return 1; }
        case 0xE8: { int16_t d=(int16_t)fetch16(c); push16(c,c->ip); c->ip+=d; return 1; }
        case 0xE9: { int16_t d=(int16_t)fetch16(c); c->ip+=d; return 1; }
        case 0xEA: { uint16_t nip=fetch16(c), ncs=fetch16(c); c->ip=nip; c->s[CS]=ncs; return 1; }
        case 0xEB: { int8_t d=(int8_t)fetch8(c); c->ip+=d; return 1; }
        case 0xF5: c->flags^=FL_CF; return 1;
        case 0xF8: c->flags&=~FL_CF; return 1; case 0xF9: c->flags|=FL_CF; return 1;
        case 0xFC: c->flags&=~FL_DF; return 1; case 0xFD: c->flags|=FL_DF; return 1;
        case 0xF6: {
            uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int g=(m>>3)&7; uint8_t v=read_ea8(c,ea);
            if (g==0) alu8(c,4,v,fetch8(c));
            else if (g==2) write_ea8(c,ea,(uint8_t)~v);
            else if (g==3) write_ea8(c,ea,alu8(c,5,0,v));
            else if (g==4) c->r[AX]=(uint16_t)(c->r[AX]&0xFF)*v;
            else if (g==6) { if (!v) return -1; c->r[AX]=(uint16_t)(((c->r[AX]%v)<<8)|((c->r[AX]/v)&0xFF)); }
            else return -1;
            return 1;
        }
        case 0xF7: {
            uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int g=(m>>3)&7; uint16_t v=read_ea16(c,ea);
            if (g==0) alu16(c,4,v,fetch16(c));
            else if (g==2) write_ea16(c,ea,(uint16_t)~v);
            else if (g==3) write_ea16(c,ea,alu16(c,5,0,v));
            else return -1;
            return 1;
        }
        case 0xFE: {
            uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int g=(m>>3)&7; uint16_t o=c->flags&FL_CF; uint8_t v=read_ea8(c,ea);
            if (g==0) write_ea8(c,ea,alu8(c,0,v,1)); else if (g==1) write_ea8(c,ea,alu8(c,5,v,1)); else return -1;
            c->flags=(c->flags&~FL_CF)|o; return 1;
        }
        case 0xFF: {
            uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int g=(m>>3)&7; uint16_t o=c->flags&FL_CF;
            if (g==0) { write_ea16(c,ea,alu16(c,0,read_ea16(c,ea),1)); c->flags=(c->flags&~FL_CF)|o; }
            else if (g==1) { write_ea16(c,ea,alu16(c,5,read_ea16(c,ea),1)); c->flags=(c->flags&~FL_CF)|o; }
            else if (g==2) { uint16_t t=read_ea16(c,ea); push16(c,c->ip); c->ip=t; }
            else if (g==4) c->ip=read_ea16(c,ea);
            else if (g==6) push16(c,read_ea16(c,ea));
            else return -1;
            return 1;
        }
        case 0xF4: return 0;
        default: return -1;
    }
}

static int load_scg(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror("open SCG.EXE"); return -1; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc(sz);
    if (fread(buf, 1, sz, f) != (size_t)sz) { fclose(f); free(buf); return -1; }
    fclose(f);
    uint16_t reloc_cnt = buf[6]|(buf[7]<<8), hdr_para = buf[8]|(buf[9]<<8), reloc_off = buf[24]|(buf[25]<<8);
    size_t hdr_bytes = (size_t)hdr_para * 16, img_bytes = sz - hdr_bytes;
    memset(mem, 0, MEM_SIZE);
    memcpy(mem + (BASE_SEG << 4), buf + hdr_bytes, img_bytes);
    for (int i = 0; i < reloc_cnt; i++) {
        uint16_t roff = buf[reloc_off+i*4]|(buf[reloc_off+i*4+1]<<8);
        uint16_t rseg = buf[reloc_off+i*4+2]|(buf[reloc_off+i*4+3]<<8);
        uint32_t a = addr(BASE_SEG + rseg, roff);
        uint16_t v = (uint16_t)((mem[a] | (mem[a+1]<<8)) + BASE_SEG);
        mem[a] = v & 0xFF; mem[a+1] = v >> 8;
    }
    free(buf);
    return 0;
}

typedef struct {
    uint16_t ret_ip;
    uint16_t parent_ip; /* caller above CHANGA's direct caller, if any */
    uint8_t x1, x2, y1, y2;
    uint8_t dh, bufa, bufs;
    uint8_t hook_ctx;   /* 0=none, 1=ST0502/ST0B02, 2=ST0504/CPI, 3=ST0702, 4=ST0802, 5=ST0904 */
} StrokeRec;

#define MAX_STROKES 128

static int run_scg_extract(const uint8_t code[5], uint8_t font_mode,
                           StrokeRec *recs, int *n_recs, uint8_t out_bmp[96]) {
    uint16_t scratch_seg = 0x3000;
    uint16_t eg_seg = BASE_SEG + 0x1409;
    wb(scratch_seg, 0x000F, font_mode);
    for (int i = 0; i < 5; i++) wb(scratch_seg, 0x0010 + i, code[i]);
    wb(scratch_seg, 0x0100, 0xF4);

    /* Reset EG working area cleanly before each call */
    memset(mem + (eg_seg << 4), 0, 0x190);
    wb(eg_seg, 0x013C, font_mode);
    wb(eg_seg, 0x0141, 24); /* NBUFSW */

    CPU cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.s[DS] = scratch_seg;
    cpu.s[ES] = scratch_seg;
    cpu.s[SS] = BASE_SEG + 0x1422;
    cpu.r[SP] = 0x0100;
    cpu.r[SI] = 0x0010;
    push16(&cpu, scratch_seg);
    push16(&cpu, 0x0100);

    cpu.s[CS] = BASE_SEG;
    if (code[0] > 0x1F) {
        cpu.r[AX] = (uint16_t)(0x2100 | code[0]);
        cpu.ip = 0x07D0; /* ASCPTN */
    } else {
        cpu.ip = 0x07D4; /* CHIPTN */
    }

    *n_recs = 0;
    int max_steps = 250000;
    while (max_steps-- > 0) {
        if (cpu.s[CS] == BASE_SEG && cpu.ip == 0x2438) {
            /* Intercept CHANGA! */
            uint16_t ret_ip = rw(cpu.s[SS], cpu.r[SP]);
            uint16_t parent_ip = (cpu.r[SP] + 2 < 0x0100) ? rw(cpu.s[SS], cpu.r[SP] + 2) : 0;
            if (*n_recs < MAX_STROKES) {
                StrokeRec *sr = &recs[(*n_recs)++];
                sr->ret_ip = ret_ip;
                sr->parent_ip = parent_ip;
                sr->x1 = (uint8_t)(cpu.r[AX] >> 8);
                sr->x2 = (uint8_t)(cpu.r[AX] & 0xFF);
                sr->y1 = (uint8_t)(cpu.r[CX] >> 8);
                sr->y2 = (uint8_t)(cpu.r[CX] & 0xFF);
                sr->dh = (uint8_t)(cpu.r[DX] >> 8);
                sr->bufa = rb(eg_seg, 0x0131);
                sr->bufs = rb(eg_seg, 0x0132);
                /* Check call stack for hook routines (CPI / ST0502 / ST0504) */
                sr->hook_ctx = 0;
                for (uint16_t sp_scan = cpu.r[SP] + 2; sp_scan < 0x00FC; sp_scan += 2) {
                    uint16_t w = rw(cpu.s[SS], sp_scan);
                    if (w == 0x1A18 || w == 0x1A1B) { sr->hook_ctx = 1; break; } /* ST0502 */
                    if (w == 0x1ACF || w == 0x1AD2 || w == 0x1AEF) { sr->hook_ctx = 2; break; } /* ST0504/CPI */
                }
            }
        }
        int r = step(&cpu);
        if (r == 0) break;
        if (r < 0) return -2;
    }
    if (max_steps <= 0) return -3;
    if (rb(eg_seg, 0x00AA) == 3) return 3;
    for (int i = 0; i < 96; i++) out_bmp[i] = rb(eg_seg, 0x00B0 + i);
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "Usage:\n  %s <SCG.EXE> --batch   (reads 'key<TAB>cjcode' on stdin)\n  %s <SCG.EXE> <cj1> [cj2 ...]\n", argv[0], argv[0]);
        return 1;
    }
    if (load_scg(argv[1]) != 0) return 1;

    if (argc >= 3 && strcmp(argv[2], "--batch") == 0) {
        char line[256];
        while (fgets(line, sizeof(line), stdin)) {
            char *tab = strchr(line, '\t');
            if (!tab) continue;
            *tab = 0;
            char *cj = tab + 1;
            size_t len = strlen(cj);
            while (len > 0 && (cj[len-1] == '\n' || cj[len-1] == '\r')) cj[--len] = 0;
            uint8_t code[5] = {0,0,0,0,0};
            if (cj[0] == '=') {
                /* Raw ASCII mode: =<decimal_code> */
                code[0] = (uint8_t)atoi(cj + 1);
            } else {
                for (int i = 0; i < 5 && cj[i]; i++) {
                    char ch = cj[i];
                    if (ch >= 'a' && ch <= 'z') code[i] = (uint8_t)(ch - 'a' + 1);
                    else if (ch >= 'A' && ch <= 'Z') code[i] = (uint8_t)(ch - 'A' + 1);
                }
            }
            StrokeRec recs[MAX_STROKES];
            int n_recs = 0;
            uint8_t bmp[96];
            int rc = run_scg_extract(code, 3, recs, &n_recs, bmp);
            if (rc != 0) continue;
            printf("{\"k\":\"%s\",\"c\":\"%s\",\"s\":[", line, cj);
            for (int i = 0; i < n_recs; i++) {
                StrokeRec *r = &recs[i];
                if (i) putchar(',');
                printf("[%u,%u,%u,%u,%u,%u,%u,%u]",
                       r->ret_ip, r->x1, r->y1, r->x2, r->y2, r->dh, r->parent_ip, r->bufs);
            }
            printf("],\"b\":\"");
            if (cj[0] == '=' && (code[0] == 109 || code[0] == 110)) {
                /* Fix 1992 NASCD.ASM 0x1E (10*3) vs 0x28 (10*4) row-offset bug for 'm' and 'n' */
                uint8_t fixed[96] = {0};
                memcpy(fixed + 40, bmp + 30, 56);
                memcpy(bmp, fixed, 96);
            }
            for (int y = 0; y < 24; y++) {
                printf("%02x%02x%02x", bmp[y*4], bmp[y*4+1], bmp[y*4+2]);
            }
            printf("\"}\n");
        }
        return 0;
    }

    for (int a = 2; a < argc; a++) {
        const char *s = argv[a];
        uint8_t code[5] = {0,0,0,0,0};
        for (int i = 0; i < 5 && s[i]; i++) {
            char ch = s[i];
            if (ch >= 'a' && ch <= 'z') code[i] = (uint8_t)(ch - 'a' + 1);
            else if (ch >= 'A' && ch <= 'Z') code[i] = (uint8_t)(ch - 'A' + 1);
        }
        StrokeRec recs[MAX_STROKES];
        int n_recs = 0;
        uint8_t bmp[96];
        int rc = run_scg_extract(code, 3, recs, &n_recs, bmp);
        printf("=== %s (rc=%d, strokes=%d) ===\n", s, rc, n_recs);
        for (int i = 0; i < n_recs; i++) {
            StrokeRec *r = &recs[i];
            printf("  [%2d] ret=0x%04x parent=0x%04x  (%2u,%2u)->(%2u,%2u)  dh=0x%02x bufa=0x%02x bufs=0x%02x\n",
                   i, r->ret_ip, r->parent_ip, r->x1, r->y1, r->x2, r->y2, r->dh, r->bufa, r->bufs);
        }
    }
    return 0;
}
