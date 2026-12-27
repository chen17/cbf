/*
 * High-precision subpixel calligraphic vectorizer for Chu Bong-Foo's
 * 5type-pdf.pdf (五體字源手稿: 隸書 / 草書 / 小篆 / 金文 / 甲骨文).
 *
 * Reads grayscale PGM cell crops from stdin or file list, removes faint
 * printed grid lines and scanner dust, extracts exact CW/CCW subpixel
 * marching-squares contours on a Gaussian-smoothed ink field, simplifies
 * with Douglas-Peucker, and emits JSON contour loops for TrueType QCurve
 * font compilation.
 *
 * Usage:
 *   trace_5type <batch_tsv_file>
 *   Each line: key<TAB>pgm_path<TAB>x0<TAB>y0<TAB>w<TAB>h
 *   Outputs JSON lines: {"k":"...","w":W,"h":H,"c":[[[x,y],...],...]}
 */

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x, y; } Pt;

/* Marching squares edge index helpers on cell (ix, iy) of size (W-1)x(H-1):
 * Corner layout:
 *   TL(ix,iy)=b3   TR(ix+1,iy)=b2
 *   BL(ix,iy+1)=b0 BR(ix+1,iy+1)=b1
 * Edge IDs per cell:
 *   0=top (TL-TR), 1=right (TR-BR), 2=bottom (BL-BR), 3=left (TL-BL)
 * Orientation: ink (>=0.5) on the RIGHT of directed segment (in image Y-down),
 * which maps to CLOCKWISE (solid fill) in TrueType Y-up coordinates!
 */

typedef struct {
    int a_id, b_id;
    Pt pa, pb;
    int used;
} Seg;

static inline int edge_id(int W, int H, int ix, int iy, int side) {
    /* Unique global edge id:
     * Horizontal edges: 0 .. (H * (W-1) - 1) -> (iy * (W-1) + ix)
     * Vertical edges:   H*(W-1) + (iy * W + ix) */
    int nh = H * (W - 1);
    if (side == 0) return iy * (W - 1) + ix;
    if (side == 2) return (iy + 1) * (W - 1) + ix;
    if (side == 3) return nh + iy * W + ix;
    return nh + iy * W + (ix + 1);
}

static Pt edge_pt(const float *fld, int W, int ix, int iy, int side) {
    float v0, v1, t;
    Pt p = {0, 0};
    if (side == 0) {
        v0 = fld[iy * W + ix]; v1 = fld[iy * W + ix + 1];
        t = (fabsf(v1 - v0) > 1e-6f) ? (0.5f - v0) / (v1 - v0) : 0.5f;
        if (t < 0.01f) t = 0.01f; if (t > 0.99f) t = 0.99f;
        p.x = ix + t; p.y = (float)iy;
    } else if (side == 2) {
        v0 = fld[(iy + 1) * W + ix]; v1 = fld[(iy + 1) * W + ix + 1];
        t = (fabsf(v1 - v0) > 1e-6f) ? (0.5f - v0) / (v1 - v0) : 0.5f;
        if (t < 0.01f) t = 0.01f; if (t > 0.99f) t = 0.99f;
        p.x = ix + t; p.y = (float)(iy + 1);
    } else if (side == 3) {
        v0 = fld[iy * W + ix]; v1 = fld[(iy + 1) * W + ix];
        t = (fabsf(v1 - v0) > 1e-6f) ? (0.5f - v0) / (v1 - v0) : 0.5f;
        if (t < 0.01f) t = 0.01f; if (t > 0.99f) t = 0.99f;
        p.x = (float)ix; p.y = iy + t;
    } else {
        v0 = fld[iy * W + ix + 1]; v1 = fld[(iy + 1) * W + ix + 1];
        t = (fabsf(v1 - v0) > 1e-6f) ? (0.5f - v0) / (v1 - v0) : 0.5f;
        if (t < 0.01f) t = 0.01f; if (t > 0.99f) t = 0.99f;
        p.x = (float)(ix + 1); p.y = iy + t;
    }
    return p;
}

/* Connected-component dust filter on binary mask (removes specks < min_area) */
static void filter_specks(uint8_t *bin, int W, int H, int min_area) {
    int N = W * H;
    int *vis = (int *)calloc((size_t)N, sizeof(int));
    int *q = (int *)malloc((size_t)N * sizeof(int));
    int *comp = (int *)malloc((size_t)N * sizeof(int));
    for (int i = 0; i < N; i++) {
        if (!bin[i] || vis[i]) continue;
        int qh = 0, qt = 0, cn = 0;
        vis[i] = 1; q[qt++] = i;
        int minx = i % W, maxx = minx, miny = i / W, maxy = miny;
        while (qh < qt) {
            int cur = q[qh++];
            comp[cn++] = cur;
            int cx = cur % W, cy = cur / W;
            if (cx < minx) minx = cx; if (cx > maxx) maxx = cx;
            if (cy < miny) miny = cy; if (cy > maxy) maxy = cy;
            const int dx[4] = {-1, 1, 0, 0};
            const int dy[4] = {0, 0, -1, 1};
            for (int d = 0; d < 4; d++) {
                int nx = cx + dx[d], ny = cy + dy[d];
                if (nx >= 0 && nx < W && ny >= 0 && ny < H) {
                    int ni = ny * W + nx;
                    if (bin[ni] && !vis[ni]) { vis[ni] = 1; q[qt++] = ni; }
                }
            }
        }
        /* Remove tiny scanner specks OR thin border-hugging residual grid-line fragments */
        int bw = maxx - minx + 1, bh = maxy - miny + 1;
        int is_border_line =
            ((miny <= 3 && bh <= 6 && bw > 20) ||
             (maxy >= H - 4 && bh <= 6 && bw > 20) ||
             (minx <= 3 && bw <= 6 && bh > 20) ||
             (maxx >= W - 4 && bw <= 6 && bh > 20));
        if (cn < min_area || is_border_line) {
            for (int k = 0; k < cn; k++) bin[comp[k]] = 0;
        }
    }
    free(vis); free(q); free(comp);
}

/* Douglas-Peucker recursive simplification on open polyline */
static void dp_rec(const Pt *in, uint8_t *keep, int a, int b, float eps2) {
    if (b <= a + 1) return;
    float dx = in[b].x - in[a].x, dy = in[b].y - in[a].y;
    float len2 = dx * dx + dy * dy;
    float maxd2 = -1.0f;
    int idx = -1;
    for (int i = a + 1; i < b; i++) {
        float px = in[i].x - in[a].x, py = in[i].y - in[a].y;
        float d2;
        if (len2 < 1e-8f) {
            d2 = px * px + py * py;
        } else {
            float t = (px * dx + py * dy) / len2;
            if (t < 0.0f) t = 0.0f; else if (t > 1.0f) t = 1.0f;
            float ex = px - t * dx, ey = py - t * dy;
            d2 = ex * ex + ey * ey;
        }
        if (d2 > maxd2) { maxd2 = d2; idx = i; }
    }
    if (maxd2 > eps2 && idx > a && idx < b) {
        keep[idx] = 1;
        dp_rec(in, keep, a, idx, eps2);
        dp_rec(in, keep, idx, b, eps2);
    }
}

static int simplify_closed(const Pt *in, int n, Pt *out, float eps) {
    if (n < 4) return 0;
    /* Find two farthest-apart points to split closed loop cleanly */
    int p0 = 0, p1 = n / 2;
    float best = -1.0f;
    for (int i = 0; i < n; i++) {
        float dx = in[i].x - in[0].x, dy = in[i].y - in[0].y;
        float d2 = dx * dx + dy * dy;
        if (d2 > best) { best = d2; p1 = i; }
    }
    if (p1 == 0) p1 = n / 2;

    /* Reorder so p0=p1_far, split at opposite farthest */
    Pt *rot = (Pt *)malloc((size_t)(n + 1) * sizeof(Pt));
    for (int i = 0; i < n; i++) rot[i] = in[(p1 + i) % n];
    rot[n] = rot[0];
    int mid = n / 2;
    best = -1.0f;
    for (int i = 1; i < n; i++) {
        float dx = rot[i].x - rot[0].x, dy = rot[i].y - rot[0].y;
        float d2 = dx * dx + dy * dy;
        if (d2 > best) { best = d2; mid = i; }
    }

    uint8_t *keep = (uint8_t *)calloc((size_t)(n + 1), 1);
    keep[0] = 1; keep[mid] = 1; keep[n] = 1;
    dp_rec(rot, keep, 0, mid, eps * eps);
    dp_rec(rot, keep, mid, n, eps * eps);

    int m = 0;
    for (int i = 0; i < n; i++) {
        if (keep[i]) out[m++] = rot[i];
    }
    free(rot); free(keep);
    return m;
}

static void smooth_loop(Pt *pts, int n, int iters) {
    if (n < 5) return;
    Pt *tmp = (Pt *)malloc((size_t)n * sizeof(Pt));
    for (int it = 0; it < iters; it++) {
        /* Taubin-like shrink-free smoothing: +0.33 then -0.34 */
        const float lam[2] = {0.33f, -0.34f};
        for (int pass = 0; pass < 2; pass++) {
            float w = lam[pass];
            for (int i = 0; i < n; i++) {
                int ip = (i + n - 1) % n, inx = (i + 1) % n;
                float mx = 0.5f * (pts[ip].x + pts[inx].x);
                float my = 0.5f * (pts[ip].y + pts[inx].y);
                tmp[i].x = pts[i].x + w * (mx - pts[i].x);
                tmp[i].y = pts[i].y + w * (my - pts[i].y);
            }
            memcpy(pts, tmp, (size_t)n * sizeof(Pt));
        }
    }
    free(tmp);
}

static void trace_cell(const char *key, const uint8_t *gray, int W, int H) {
    /* Pad by 3px white border so all contours close cleanly inside the image */
    int PW = W + 6, PH = H + 6;
    int N = PW * PH;
    uint8_t *bin = (uint8_t *)calloc((size_t)N, 1);

    /* Compute Otsu threshold on dark/mid pixels, capped at 162 to reject faint printed grid lines */
    int hist[256] = {0};
    for (int i = 0; i < W * H; i++) hist[gray[i]]++;
    double total = (double)(W * H), sum = 0.0;
    for (int t = 0; t < 256; t++) sum += t * hist[t];
    double sumB = 0.0, wB = 0.0, bestVar = -1.0;
    int otsu = 155;
    for (int t = 0; t < 256; t++) {
        wB += hist[t];
        if (wB == 0) continue;
        double wF = total - wB;
        if (wF == 0) break;
        sumB += t * hist[t];
        double mB = sumB / wB, mF = (sum - sumB) / wF;
        double var = wB * wF * (mB - mF) * (mB - mF);
        if (var > bestVar) { bestVar = var; otsu = t; }
    }
    int thr = otsu;
    if (thr > 162) thr = 162;
    if (thr < 115) thr = 115;

    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            if (gray[y * W + x] < thr) bin[(y + 3) * PW + (x + 3)] = 1;
        }
    }
    filter_specks(bin, PW, PH, 18);

    /* Separable 5-tap Gaussian blur (sigma ~ 1.05) for silky subpixel marching squares */
    const float k[5] = {0.06136f, 0.24477f, 0.38774f, 0.24477f, 0.06136f};
    float *tmp = (float *)calloc((size_t)N, sizeof(float));
    float *fld = (float *)calloc((size_t)N, sizeof(float));
    for (int y = 0; y < PH; y++) {
        for (int x = 2; x < PW - 2; x++) {
            float s = 0.0f;
            for (int d = -2; d <= 2; d++) s += k[d + 2] * (float)bin[y * PW + x + d];
            tmp[y * PW + x] = s;
        }
    }
    for (int y = 2; y < PH - 2; y++) {
        for (int x = 0; x < PW; x++) {
            float s = 0.0f;
            for (int d = -2; d <= 2; d++) s += k[d + 2] * tmp[(y + d) * PW + x];
            fld[y * PW + x] = s;
        }
    }
    free(tmp); free(bin);

    /* Marching squares segment extraction.
     * Table maps 4-bit case (b3=TL, b2=TR, b1=BR, b0=BL) to up to 2 directed segments (from_side -> to_side)
     * with ink (>=0.5) on the RIGHT side in Y-down image coordinates (=> CW outer / CCW hole in TTF Y-up!). */
    static const int8_t MS_TAB[16][4] = {
        {-1,-1,-1,-1}, /* 0000 */
        { 2, 3,-1,-1}, /* 0001 BL */
        { 1, 2,-1,-1}, /* 0010 BR */
        { 1, 3,-1,-1}, /* 0011 BL+BR */
        { 0, 1,-1,-1}, /* 0100 TR */
        { 0, 1, 2, 3}, /* 0101 TR+BL saddle */
        { 0, 2,-1,-1}, /* 0110 TR+BR */
        { 0, 3,-1,-1}, /* 0111 !TL */
        { 3, 0,-1,-1}, /* 1000 TL */
        { 2, 0,-1,-1}, /* 1001 TL+BL */
        { 3, 0, 1, 2}, /* 1010 TL+BR saddle */
        { 1, 0,-1,-1}, /* 1011 !TR */
        { 3, 1,-1,-1}, /* 1100 TL+TR */
        { 2, 1,-1,-1}, /* 1101 !BR */
        { 3, 2,-1,-1}, /* 1110 !BL */
        {-1,-1,-1,-1}  /* 1111 */
    };

    int max_segs = PW * PH;
    Seg *segs = (Seg *)malloc((size_t)max_segs * sizeof(Seg));
    int n_segs = 0;
    int max_eid = PH * (PW - 1) + (PH - 1) * PW + PW + 10;
    int *head = (int *)malloc((size_t)max_eid * sizeof(int));
    memset(head, -1, (size_t)max_eid * sizeof(int));

    for (int iy = 0; iy < PH - 1; iy++) {
        for (int ix = 0; ix < PW - 1; ix++) {
            int b3 = fld[iy * PW + ix] >= 0.5f ? 8 : 0;
            int b2 = fld[iy * PW + ix + 1] >= 0.5f ? 4 : 0;
            int b1 = fld[(iy + 1) * PW + ix + 1] >= 0.5f ? 2 : 0;
            int b0 = fld[(iy + 1) * PW + ix] >= 0.5f ? 1 : 0;
            int c = b3 | b2 | b1 | b0;
            if (c == 0 || c == 15) continue;
            int8_t s0 = MS_TAB[c][0], s1 = MS_TAB[c][1];
            int8_t s2 = MS_TAB[c][2], s3 = MS_TAB[c][3];
            /* Disambiguate saddle using center average */
            if (c == 5 || c == 10) {
                float avg = 0.25f * (fld[iy*PW+ix] + fld[iy*PW+ix+1] + fld[(iy+1)*PW+ix] + fld[(iy+1)*PW+ix+1]);
                if (avg >= 0.5f) {
                    if (c == 5)  { s0 = 0; s1 = 3; s2 = 2; s3 = 1; }
                    if (c == 10) { s0 = 3; s1 = 2; s2 = 1; s3 = 0; }
                }
            }
            for (int p = 0; p < 2; p++) {
                int sa = (p == 0) ? s0 : s2;
                int sb = (p == 0) ? s1 : s3;
                if (sa < 0) break;
                int ea = edge_id(PW, PH, ix, iy, sa);
                int eb = edge_id(PW, PH, ix, iy, sb);
                segs[n_segs].a_id = ea;
                segs[n_segs].b_id = eb;
                segs[n_segs].pa = edge_pt(fld, PW, ix, iy, sa);
                segs[n_segs].pb = edge_pt(fld, PW, ix, iy, sb);
                segs[n_segs].used = 0;
                head[ea] = n_segs;
                n_segs++;
            }
        }
    }

    /* Link segments into closed loops */
    Pt *loop = (Pt *)malloc((size_t)(n_segs + 4) * sizeof(Pt));
    Pt *simp = (Pt *)malloc((size_t)(n_segs + 4) * sizeof(Pt));

    printf("{\"k\":\"%s\",\"w\":%d,\"h\":%d,\"c\":[", key, W, H);
    int first_loop = 1;
    for (int i = 0; i < n_segs; i++) {
        if (segs[i].used) continue;
        int ln = 0;
        int cur = i;
        while (cur >= 0 && !segs[cur].used) {
            segs[cur].used = 1;
            /* Un-pad by -3.0 */
            loop[ln].x = segs[cur].pa.x - 3.0f;
            loop[ln].y = segs[cur].pa.y - 3.0f;
            ln++;
            cur = head[segs[cur].b_id];
            if (cur == i) break;
        }
        if (ln < 6) continue;
        /* Check signed area to drop degenerate micro-loops (< 10 px^2) */
        double area2 = 0.0;
        for (int j = 0; j < ln; j++) {
            int jn = (j + 1) % ln;
            area2 += (double)loop[j].x * loop[jn].y - (double)loop[jn].x * loop[j].y;
        }
        if (fabs(area2) < 20.0) continue;

        smooth_loop(loop, ln, 2);
        int sn = simplify_closed(loop, ln, simp, 1.25f);
        if (sn < 3) continue;

        if (!first_loop) putchar(',');
        first_loop = 0;
        putchar('[');
        for (int j = 0; j < sn; j++) {
            if (j) putchar(',');
            printf("[%.1f,%.1f]", simp[j].x, simp[j].y);
        }
        putchar(']');
    }
    printf("]}\n");

    free(loop); free(simp); free(head); free(segs); free(fld);
}

/* Read simple P5 binary PGM file */
static uint8_t *read_pgm(const char *path, int *W, int *H) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char magic[8];
    if (fscanf(f, "%7s", magic) != 1 || strcmp(magic, "P5") != 0) { fclose(f); return NULL; }
    int c;
    while ((c = fgetc(f)) != EOF) {
        if (c == '#') { while ((c = fgetc(f)) != EOF && c != '\n'); }
        else if (c > ' ') { ungetc(c, f); break; }
    }
    int maxv = 255;
    if (fscanf(f, "%d %d %d", W, H, &maxv) != 3) { fclose(f); return NULL; }
    fgetc(f); /* single whitespace after maxval */
    size_t sz = (size_t)(*W) * (size_t)(*H);
    uint8_t *buf = (uint8_t *)malloc(sz);
    if (fread(buf, 1, sz, f) != sz) { free(buf); fclose(f); return NULL; }
    fclose(f);
    return buf;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <batch_tsv>\n", argv[0]);
        return 1;
    }
    FILE *bf = fopen(argv[1], "r");
    if (!bf) { perror("open batch"); return 1; }
    char line[1024];
    char cached_path[512] = "";
    uint8_t *page_buf = NULL;
    int PW = 0, PH = 0;

    while (fgets(line, sizeof(line), bf)) {
        char key[128], path[512];
        int x0, y0, cw, ch;
        if (sscanf(line, "%127[^\t]\t%511[^\t]\t%d\t%d\t%d\t%d", key, path, &x0, &y0, &cw, &ch) != 6)
            continue;
        if (strcmp(path, cached_path) != 0) {
            free(page_buf);
            page_buf = read_pgm(path, &PW, &PH);
            if (!page_buf) { fprintf(stderr, "Failed to read %s\n", path); continue; }
            strncpy(cached_path, path, sizeof(cached_path) - 1);
        }
        if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0;
        if (x0 + cw > PW) cw = PW - x0;
        if (y0 + ch > PH) ch = PH - y0;
        if (cw < 10 || ch < 10) continue;

        uint8_t *crop = (uint8_t *)malloc((size_t)cw * (size_t)ch);
        for (int y = 0; y < ch; y++) {
            memcpy(crop + (size_t)y * cw, page_buf + (size_t)(y0 + y) * PW + x0, (size_t)cw);
        }
        trace_cell(key, crop, cw, ch);
        free(crop);
    }
    free(page_buf);
    fclose(bf);
    return 0;
}
