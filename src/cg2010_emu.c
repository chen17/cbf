/*
 * 16-bit 80186 Emulator & Vector Stroke Extractor for Chu Bong-Foo's
 * fontdata2010-new.zip (MODINIT + MOD2 + MODVEC + MODXY, linked into cg2010.bin).
 *
 * Runs the authentic 2010/2014 128x128 scalable vector engine:
 *   1) Calls CGENTR(BL=3, SETFNT) for 128x128 resolution (X=0..119, Y=0..119)
 *   2) Loads a character's resolved DATBUF bytecode (extracted from SCG.EXE MOD1)
 *   3) Calls STROKE (MOD2.ASM) and intercepts ALLCON's `CALL DI` (CG:0x04BE) to
 *      capture EVERY atomic stroke across all 11 semantic stroke types at full
 *      0..127 resolution:
 *        ALLDTWC (橫), ALLJBMM (直), ALLODYJ (撇), ALLQKMF (捺), ALLWFR (點),
 *        ALLQAMO (提), ALLCPI (豎鉤), ALLUCPI (豎彎鉤), ALLIPI (折彎),
 *        ALLLNE (斜線), ALLNU (弧)
 *   4) Also dumps the authentic 128x128 BUFOUT bitmap rendered by MODVEC.ASM!
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MEM_SIZE (1024 * 1024)
#define CG_SEG 0x0100
#define RG_SEG 0x0902

/* Linked symbol offsets from cg2010_syms.json */
#define OFF_CGENTR   0x0000
#define OFF_CALL_DI  0x04BE
#define OFF_STROKE   0x04DA
#define OFF_ALLDTWC  24819
#define OFF_ALLJBMM  24958
#define OFF_ALLODYJ  25062
#define OFF_ALLQAMO  25101
#define OFF_ALLCPI   25127
#define OFF_ALLUCPI  25136
#define OFF_ALLWFR   25145
#define OFF_ALLQKMF  25153
#define OFF_ALLLNE   25198
#define OFF_ALLNU    25363
#define OFF_ALLIPI   28104

#define OFF_BUFLAG   0
#define OFF_ERR      41
#define OFF_BWOG     56
#define OFF_BWOGYX   60
#define OFF_BFSTYL   64
#define OFF_BFRAME   102
#define OFF_BUFOUT   265
#define OFF_DATBUF   2377

static uint8_t mem[MEM_SIZE];
static uint8_t orig_img[65536];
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
    cnt &= 0x1F;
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
    cnt &= 0x1F;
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

        /* 80186 PUSHA / POPA / PUSH imm / IMUL imm */
        case 0x60: {
            uint16_t tsp = c->r[SP];
            push16(c, c->r[AX]); push16(c, c->r[CX]); push16(c, c->r[DX]); push16(c, c->r[BX]);
            push16(c, tsp); push16(c, c->r[BP]); push16(c, c->r[SI]); push16(c, c->r[DI]);
            return 1;
        }
        case 0x61: {
            c->r[DI] = pop16(c); c->r[SI] = pop16(c); c->r[BP] = pop16(c); (void)pop16(c);
            c->r[BX] = pop16(c); c->r[DX] = pop16(c); c->r[CX] = pop16(c); c->r[AX] = pop16(c);
            return 1;
        }
        case 0x68: push16(c, fetch16(c)); return 1;
        case 0x6A: push16(c, (uint16_t)(int16_t)(int8_t)fetch8(c)); return 1;
        case 0x69: {
            uint8_t m = fetch8(c); EA ea = decode_modrm(c, m, seg_ovr);
            int32_t res = (int32_t)(int16_t)read_ea16(c, ea) * (int32_t)(int16_t)fetch16(c);
            c->r[(m>>3)&7] = (uint16_t)res;
            return 1;
        }
        case 0x6B: {
            uint8_t m = fetch8(c); EA ea = decode_modrm(c, m, seg_ovr);
            int32_t res = (int32_t)(int16_t)read_ea16(c, ea) * (int32_t)(int8_t)fetch8(c);
            c->r[(m>>3)&7] = (uint16_t)res;
            return 1;
        }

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

        /* 80186 shift by imm8 */
        case 0xC0: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); uint8_t cnt=fetch8(c);
            write_ea8(c,ea,shift8(c,(m>>3)&7,read_ea8(c,ea),cnt)); return 1; }
        case 0xC1: { uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); uint8_t cnt=fetch8(c);
            write_ea16(c,ea,shift16(c,(m>>3)&7,read_ea16(c,ea),cnt)); return 1; }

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
            else if (g==5) c->r[AX]=(uint16_t)((int16_t)(int8_t)(c->r[AX]&0xFF)*(int16_t)(int8_t)v);
            else if (g==6) { if (!v) return -1; c->r[AX]=(uint16_t)(((c->r[AX]%v)<<8)|((c->r[AX]/v)&0xFF)); }
            else if (g==7) { if (!v) return -1; int16_t a=(int16_t)c->r[AX], b=(int8_t)v; c->r[AX]=(uint16_t)((((uint8_t)(a%b))<<8)|((uint8_t)(a/b))); }
            else { fprintf(stderr, "Unimp F6/%d\n", g); return -1; }
            return 1;
        }
        case 0xF7: {
            uint8_t m=fetch8(c); EA ea=decode_modrm(c,m,seg_ovr); int g=(m>>3)&7; uint16_t v=read_ea16(c,ea);
            if (g==0) alu16(c,4,v,fetch16(c));
            else if (g==2) write_ea16(c,ea,(uint16_t)~v);
            else if (g==3) write_ea16(c,ea,alu16(c,5,0,v));
            else if (g==4) { uint32_t r=(uint32_t)c->r[AX]*v; c->r[AX]=(uint16_t)r; c->r[DX]=(uint16_t)(r>>16); }
            else if (g==5) { int32_t r=(int32_t)(int16_t)c->r[AX]*(int16_t)v; c->r[AX]=(uint16_t)r; c->r[DX]=(uint16_t)((uint32_t)r>>16); }
            else if (g==6) { if (!v) return -1; uint32_t d=((uint32_t)c->r[DX]<<16)|c->r[AX]; c->r[AX]=(uint16_t)(d/v); c->r[DX]=(uint16_t)(d%v); }
            else if (g==7) { if (!v) return -1; int32_t d=((int32_t)(int16_t)c->r[DX]<<16)|c->r[AX]; c->r[AX]=(uint16_t)(d/(int16_t)v); c->r[DX]=(uint16_t)(d%(int16_t)v); }
            else { fprintf(stderr, "Unimp F7/%d\n", g); return -1; }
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
        default:
            fprintf(stderr, "Unknown opcode 0x%02X at %04X:%04X\n", op, c->s[CS], c->ip - 1);
            return -1;
    }
}

static const char *fn_name(uint16_t di) {
    switch (di) {
        case OFF_ALLDTWC: return "HENG";
        case OFF_ALLJBMM: return "SHU";
        case OFF_ALLODYJ: return "PIE";
        case OFF_ALLQKMF: return "NA";
        case OFF_ALLWFR:  return "DIAN";
        case OFF_ALLQAMO: return "TI";
        case OFF_ALLCPI:  return "CPI";
        case OFF_ALLUCPI: return "UCPI";
        case OFF_ALLIPI:  return "IPI";
        case OFF_ALLLNE:  return "LNE";
        case OFF_ALLNU:   return "NU";
        default:          return "UNK";
    }
}

static int fn_id(uint16_t di) {
    switch (di) {
        case OFF_ALLDTWC: return 1;
        case OFF_ALLJBMM: return 2;
        case OFF_ALLODYJ: return 3;
        case OFF_ALLQKMF: return 4;
        case OFF_ALLWFR:  return 5;
        case OFF_ALLQAMO: return 6;
        case OFF_ALLCPI:  return 7;
        case OFF_ALLUCPI: return 8;
        case OFF_ALLIPI:  return 9;
        case OFF_ALLLNE:  return 10;
        case OFF_ALLNU:   return 11;
        default:          return 0;
    }
}

typedef struct {
    uint8_t fid;
    uint8_t x1, y1, x2, y2;
    uint8_t angle; /* AL */
    uint8_t param; /* AH */
    uint8_t thick; /* CL */
} Vec2010;

#define MAX_VECS 128

static int run_cg2010(const uint8_t *datbuf, int datlen, uint8_t style_cl, uint8_t size_px,
                      Vec2010 *vecs, int *n_vecs, uint8_t *out_bmp128, int skip_raster) {
    /* Reset image cleanly */
    memset(mem, 0, MEM_SIZE);
    memcpy(mem + (CG_SEG << 4), orig_img, orig_img_len);

    /* HLT sentinel at CG:0xF000 */
    wb(CG_SEG, 0xF000, 0xF4);

    CPU cpu;
    memset(&cpu, 0, sizeof(cpu));
    cpu.s[CS] = CG_SEG;
    cpu.s[DS] = RG_SEG;
    cpu.s[ES] = RG_SEG;
    cpu.s[SS] = 0x2000;
    cpu.r[SP] = 0x1000;

    /* 1. Call CGENTR(BL=3: SETFNT) with X=0..size-1, Y=0..size-1, CL=style_cl */
    push16(&cpu, 0xF000);
    cpu.r[AX] = (uint16_t)(((size_px - 1) << 8) | 0); /* BP = X2, X1 */
    cpu.r[DX] = (uint16_t)(((size_px - 1) << 8) | 0); /* DX = Y2, Y1 */
    cpu.r[CX] = style_cl;
    cpu.r[BX] = 3;
    cpu.ip = OFF_CGENTR;
    int guard = 200000;
    while (guard-- > 0) { int r = step(&cpu); if (r == 0) break; if (r < 0) return -1; }

    /* 2. Call CGENTR(BL=0) to init BFRAME/BWOGYX/STFRAM (our BEGIN stub returns immediately) */
    cpu.s[CS] = CG_SEG;
    cpu.s[DS] = 0x3000;
    cpu.r[SI] = 0x0010;
    cpu.r[BX] = 0;
    cpu.r[DX] = 0;
    cpu.r[SP] = 0x1000;
    push16(&cpu, 0xF000);
    cpu.ip = OFF_CGENTR;
    guard = 200000;
    while (guard-- > 0) { int r = step(&cpu); if (r == 0) break; if (r < 0) return -2; }

    /* 3. Load DATBUF with resolved vector bytecode (0x00, 0x00 terminated) and call STROKE! */
    wb(RG_SEG, OFF_BUFLAG, 0);
    wb(RG_SEG, OFF_BUFLAG + 1, 0);
    for (int i = 0; i < datlen && i < 140; i++) wb(RG_SEG, OFF_DATBUF + i, datbuf[i]);
    wb(RG_SEG, OFF_DATBUF + datlen, 0);
    wb(RG_SEG, OFF_DATBUF + datlen + 1, 0);
    wb(RG_SEG, OFF_DATBUF + datlen + 2, 0);

    cpu.s[CS] = CG_SEG;
    cpu.s[DS] = RG_SEG;
    cpu.s[ES] = RG_SEG;
    cpu.s[SS] = 0x2000;
    cpu.r[SP] = 0x1000;
    cpu.r[CX] = 0;
    push16(&cpu, 0xF000);
    cpu.ip = OFF_STROKE;

    *n_vecs = 0;
    guard = 800000;
    while (guard-- > 0) {
        if (cpu.s[CS] == CG_SEG && cpu.ip == 0x0581) {
            /* STROKER (single 0x00 component separator): cleanly reset cross-component state! */
            wb(RG_SEG, 34, 0); wb(RG_SEG, 35, 0); /* BBINST, BBINST+1 */
            ww(RG_SEG, 27, 0);                    /* BFSFLG */
        }
        if (cpu.s[CS] == CG_SEG && cpu.ip == OFF_CALL_DI) {
            if (*n_vecs < MAX_VECS) {
                Vec2010 *v = &vecs[(*n_vecs)++];
                v->fid   = (uint8_t)fn_id(cpu.r[DI]);
                v->x1    = (uint8_t)(cpu.r[BX] & 0xFF);
                v->x2    = (uint8_t)(cpu.r[BX] >> 8);
                v->y1    = (uint8_t)(cpu.r[DX] & 0xFF);
                v->y2    = (uint8_t)(cpu.r[DX] >> 8);
                v->angle = (uint8_t)(cpu.r[AX] & 0xFF);
                v->param = (uint8_t)(cpu.r[AX] >> 8);
                v->thick = (uint8_t)(cpu.r[CX] & 0xFF);
            }
            if (skip_raster) {
                /* Skip 2-byte CALL DI (FF D7) for ultra-fast pure vector extraction! */
                cpu.ip += 2;
                continue;
            }
        }
        int r = step(&cpu);
        if (r == 0) break;
        if (r < 0) return -3;
    }
    if (guard <= 0) return -4;

    if (out_bmp128) {
        memcpy(out_bmp128, mem + addr(RG_SEG, OFF_BUFOUT), 128 * 16);
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage:\n  %s cg2010.bin --test <hex_bytes> [style=0] [out.pbm]\n  %s cg2010.bin --batch [style=0]\n", argv[0], argv[0]);
        return 1;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("open cg2010.bin"); return 1; }
    orig_img_len = fread(orig_img, 1, sizeof(orig_img), f);
    fclose(f);

    if (strcmp(argv[2], "--batch") == 0) {
        uint8_t style_cl = (argc >= 4) ? (uint8_t)atoi(argv[3]) : 0;
        char line[1024];
        while (fgets(line, sizeof(line), stdin)) {
            char *tab = strchr(line, '\t');
            if (!tab) continue;
            *tab = 0;
            char *hex = tab + 1;
            uint8_t buf[140];
            int n = 0;
            while (*hex && *hex != '\n' && *hex != '\r' && n < 138) {
                while (*hex == ' ') hex++;
                if (!hex[0] || !hex[1] || hex[0] == '\n' || hex[0] == '\r') break;
                unsigned int b = 0;
                if (sscanf(hex, "%2x", &b) != 1) break;
                /* Filter SCG.EXE's 0x0D component separator byte */
                buf[n++] = (uint8_t)b;
                hex += 2;
            }
            Vec2010 vecs[MAX_VECS];
            int nv = 0;
            int rc = run_cg2010(buf, n, style_cl, 120, vecs, &nv, NULL, 1);
            if (rc != 0 || nv == 0) continue;
            printf("{\"k\":\"%s\",\"v\":[", line);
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

    if (strcmp(argv[2], "--test") == 0 && argc >= 4) {
        uint8_t buf[140]; int n = 0;
        const char *hex = argv[3];
        while (*hex && n < 138) {
            while (*hex == ' ') hex++;
            if (!hex[0] || !hex[1]) break;
            unsigned int b = 0;
            if (sscanf(hex, "%2x", &b) != 1) break;
            buf[n++] = (uint8_t)b;
            hex += 2;
        }
        uint8_t style_cl = (argc >= 5) ? (uint8_t)atoi(argv[4]) : 0;
        Vec2010 vecs[MAX_VECS]; int nv = 0;
        uint8_t bmp[128 * 16];
        int rc = run_cg2010(buf, n, style_cl, 120, vecs, &nv, bmp, 0);
        printf("rc=%d, vectors=%d (style_cl=%u)\n", rc, nv, style_cl);
        for (int i = 0; i < nv; i++) {
            printf("  [%2d] %-4s (%3u,%3u)->(%3u,%3u)  ang=0x%02x param=0x%02x thick=%u\n",
                   i, fn_name(
                       vecs[i].fid==1?OFF_ALLDTWC:vecs[i].fid==2?OFF_ALLJBMM:
                       vecs[i].fid==3?OFF_ALLODYJ:vecs[i].fid==4?OFF_ALLQKMF:
                       vecs[i].fid==5?OFF_ALLWFR:vecs[i].fid==6?OFF_ALLQAMO:
                       vecs[i].fid==7?OFF_ALLCPI:vecs[i].fid==8?OFF_ALLUCPI:
                       vecs[i].fid==9?OFF_ALLIPI:vecs[i].fid==10?OFF_ALLLNE:OFF_ALLNU),
                   vecs[i].x1, vecs[i].y1, vecs[i].x2, vecs[i].y2,
                   vecs[i].angle, vecs[i].param, vecs[i].thick);
        }
        if (argc >= 6 && rc == 0) {
            FILE *pf = fopen(argv[5], "wb");
            fprintf(pf, "P4\n128 128\n");
            fwrite(bmp, 1, 128 * 16, pf);
            fclose(pf);
            printf("Wrote 128x128 PBM -> %s\n", argv[5]);
        }
    }
    return 0;
}
