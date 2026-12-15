/* SPDX-License-Identifier: GPL-3.0-or-later
 * LUTLAB 2, the part that does not touch the camera: curve files (.NKC) and the .cube reader.
 * No libc, no floating point, no 64-bit division: it builds for the camera and for the test on the PC alike.
 *
 * A camera tone table is 205 u16 values + one zero (103 words): the output at the knots of the firmware's input
 * grid, the input being the linear signal. A curve file NAME.NKC is 'NKC1', name[12], tables R, G, B (1252 bytes).
 *
 * A .cube is a LUT over the codes of the finished picture, so it cannot be loaded as it is. LUTLAB puts it ON
 * TOP of the stock curve: new table(x) = cube(stock(x)), using the grey axis of the LUT (r = g = b) for a 3D LUT
 * and the LUT itself for a 1D one. Three curves carry tone and the tint of shadows and highlights.
 *
 * 2.8: the colour of a 3D LUT (saturation, hue, channel mixing) is carried by a 3x3 matrix after the curves:
 *     LUT(r, g, b) ~ M * (f_r(r), f_g(g), f_b(b))     f = the grey axis, the rows of M add up to 1
 * M is fitted by least squares over a 9x9x9 lattice kept while the file is read. A curve file with a matrix is
 * 'NKC2': the 'NKC1' layout and M (9 x int16, 1024 = 1.0), a flag word.
 */
#ifndef LUT_CORE_H
#define LUT_CORE_H
#include <stdint.h>

#define LUT_KNOTS     205u
#define LUT_WORDS     206u                  /* u16 per table, the last one is zero */
#define NKC_BYTES     (16u + 3u * LUT_WORDS * 2u)
#define NKC_MAGIC     0x31434b4eu           /* 'NKC1' */
#define CUBE_SAMPLES  1025u                 /* points kept of the grey axis / of a 1D LUT */
#define CUBE_LINE     96u
#define CUBE_GRID     9u                    /* points per axis kept of a 3D LUT for the colour fit */
#define NKC2_BYTES    (NKC_BYTES + 20u)

typedef struct {
    uint32_t kind;                          /* 0 = no size line yet, 1 = 1D, 3 = 3D */
    uint32_t size;                          /* LUT_xD_SIZE */
    uint32_t points;                        /* samples kept: min(size, CUBE_SAMPLES) */
    uint32_t row, kept;                     /* data lines seen, samples stored */
    uint32_t bad;                           /* lines that could not be read */
    int32_t low[3], high[3];                /* input domain, 16.16 */
    uint32_t used, skip;                    /* line buffer state */
    char line[CUBE_LINE];
    uint16_t sample[3][CUBE_SAMPLES];       /* 0..32768 = 0.0..1.0 */
    uint32_t grid;                          /* 3D: min(size, CUBE_GRID) */
    uint32_t at[3];                         /* 3D: r, g, b index of the next data line (r runs fastest) */
    uint16_t lattice[3][CUBE_GRID * CUBE_GRID * CUBE_GRID];
} cube_t;

/* Decimal number at *p (sign, digits, fraction, exponent) -> 16.16, saturated to +-16383. 0 = no number. */
static int cube_number(const char **p, int32_t *out)
{
    const char *s = *p;
    uint32_t whole = 0, fraction = 0, digits = 0, any = 0, negative = 0;
    while (*s == ' ' || *s == '\t') { s++; }
    if (*s == '+' || *s == '-') { negative = *s == '-'; s++; }
    for (; *s >= '0' && *s <= '9'; s++) { any = 1; if (whole < 16384u) { whole = whole * 10u + (uint32_t)(*s - '0'); } }
    if (*s == '.') {
        for (s++; *s >= '0' && *s <= '9'; s++) {
            any = 1;
            if (digits < 9u) { fraction = fraction * 10u + (uint32_t)(*s - '0'); digits++; }
        }
    }
    if (!any) { return 0; }
    for (; digits < 9u; digits++) { fraction *= 10u; }
    if (whole > 16383u) { whole = 16383u; }
    /* fraction / 1e9 * 65536 = fraction * (2^48 / 1e9) >> 32 */
    int32_t value = (int32_t)((whole << 16) + (uint32_t)(((uint64_t)fraction * 281475u) >> 32));
    if (*s == 'e' || *s == 'E') {
        uint32_t power = 0, down = 0;
        s++;
        if (*s == '+' || *s == '-') { down = *s == '-'; s++; }
        for (; *s >= '0' && *s <= '9'; s++) { if (power < 100u) { power = power * 10u + (uint32_t)(*s - '0'); } }
        for (; power && value; power--) {
            if (down) { value /= 10; }
            else if (value > 0x3fff0000 / 10) { value = 0x3fff0000; }
            else { value *= 10; }
        }
    }
    *out = negative ? -value : value;
    *p = s;
    return 1;
}

static int cube_word(const char *line, const char *word, const char **rest)
{
    while (*word) { if (*line++ != *word++) { return 0; } }
    if (*line != ' ' && *line != '\t') { return 0; }
    *rest = line;
    return 1;
}

static void cube_begin(cube_t *c)
{
    c->kind = c->size = c->points = c->row = c->kept = c->bad = c->used = c->skip = 0;
    c->grid = c->at[0] = c->at[1] = c->at[2] = 0;
    for (uint32_t i = 0; i < 3u; i++) { c->low[i] = 0; c->high[i] = 0x10000; }
}

/* Index of the data line that holds sample j. */
static uint32_t cube_wanted(const cube_t *c, uint32_t j)
{
    if (c->kind == 3u) { return j * (c->size * c->size + c->size + 1u); }
    if (c->size <= CUBE_SAMPLES) { return j; }
    return (j * (c->size - 1u) + (CUBE_SAMPLES - 1u) / 2u) / (CUBE_SAMPLES - 1u);
}

/* Lattice point k of an axis is line index cube_grid_index(k); cube_coarse is the way back, -1 = not kept. */
static uint32_t cube_grid_index(const cube_t *c, uint32_t k)
{
    return (k * (c->size - 1u) + (c->grid - 1u) / 2u) / (c->grid - 1u);
}
static int32_t cube_coarse(const cube_t *c, uint32_t i)
{
    uint32_t k = (i * (c->grid - 1u) + (c->size - 1u) / 2u) / (c->size - 1u);
    return k < c->grid && cube_grid_index(c, k) == i ? (int32_t)k : -1;
}

static void cube_line(cube_t *c)
{
    const char *s = c->line, *rest;
    int32_t v[3];
    c->line[c->used] = 0;
    c->used = 0;
    while (*s == ' ' || *s == '\t') { s++; }
    if (!*s || *s == '#') { return; }
    if ((*s >= '0' && *s <= '9') || *s == '-' || *s == '+' || *s == '.') {
        if (!c->kind) { c->bad++; return; }
        if (!cube_number(&s, &v[0]) || !cube_number(&s, &v[1]) || !cube_number(&s, &v[2])) { c->bad++; return; }
        if (c->kept < c->points && c->row == cube_wanted(c, c->kept)) {
            for (uint32_t i = 0; i < 3u; i++) {
                c->sample[i][c->kept] = (uint16_t)((v[i] < 0 ? 0 : v[i] > 0x10000 ? 0x10000 : v[i]) >> 1);
            }
            c->kept++;
        }
        if (c->kind == 3u && c->at[2] < c->size) {
            int32_t k0 = cube_coarse(c, c->at[0]), k1 = cube_coarse(c, c->at[1]), k2 = cube_coarse(c, c->at[2]);
            if (k0 >= 0 && k1 >= 0 && k2 >= 0) {
                uint32_t n = (uint32_t)k0 + c->grid * ((uint32_t)k1 + c->grid * (uint32_t)k2);
                for (uint32_t i = 0; i < 3u; i++) {
                    c->lattice[i][n] = (uint16_t)((v[i] < 0 ? 0 : v[i] > 0x10000 ? 0x10000 : v[i]) >> 1);
                }
            }
            if (++c->at[0] == c->size) { c->at[0] = 0; if (++c->at[1] == c->size) { c->at[1] = 0; c->at[2]++; } }
        }
        c->row++;
        return;
    }
    if (cube_word(s, "LUT_3D_SIZE", &rest) || cube_word(s, "LUT_1D_SIZE", &rest)) {
        uint32_t size = 0, is3 = s[4] == '3';
        if (c->kind) { return; }                                     /* the first size line wins */
        while (*rest == ' ' || *rest == '	') { rest++; }
        for (; *rest >= '0' && *rest <= '9'; rest++) { if (size < 100000u) { size = size * 10u + (uint32_t)(*rest - '0'); } }
        if (size < 2u || size > (is3 ? 256u : 65536u)) { c->bad++; return; }
        c->kind = is3 ? 3u : 1u;
        c->size = size;
        c->points = size < CUBE_SAMPLES ? size : CUBE_SAMPLES;
        c->grid = is3 ? (size < CUBE_GRID ? size : CUBE_GRID) : 0u;
    } else if (cube_word(s, "DOMAIN_MIN", &rest)) {
        if (cube_number(&rest, &v[0]) && cube_number(&rest, &v[1]) && cube_number(&rest, &v[2])) {
            for (uint32_t i = 0; i < 3u; i++) { c->low[i] = v[i]; }
        }
    } else if (cube_word(s, "DOMAIN_MAX", &rest)) {
        if (cube_number(&rest, &v[0]) && cube_number(&rest, &v[1]) && cube_number(&rest, &v[2])) {
            for (uint32_t i = 0; i < 3u; i++) { c->high[i] = v[i]; }
        }
    } else if (cube_word(s, "LUT_3D_INPUT_RANGE", &rest) || cube_word(s, "LUT_1D_INPUT_RANGE", &rest)) {
        if (cube_number(&rest, &v[0]) && cube_number(&rest, &v[1])) {
            for (uint32_t i = 0; i < 3u; i++) { c->low[i] = v[0]; c->high[i] = v[1]; }
        }
    }                                                                /* TITLE and unknown keywords: ignored */
}

/* The next piece of the file, any length. */
static void cube_feed(cube_t *c, const uint8_t *data, uint32_t length)
{
    for (uint32_t i = 0; i < length; i++) {
        char ch = (char)data[i];
        if (ch == '\n' || ch == '\r') {
            if (c->used || c->skip) { cube_line(c); }
            c->skip = 0;
        } else if (c->used < CUBE_LINE - 1u) {
            c->line[c->used++] = ch;
        } else {
            c->skip = 1;                                             /* a long TITLE: keep the beginning */
        }
    }
}

/* After the last piece: 1 = the LUT is complete. */
static int cube_end(cube_t *c)
{
    if (c->used) { cube_line(c); }
    return c->kind && c->kept == c->points && c->points >= 2u;
}

/* The LUT on top of the stock curves -> three camera tables (205 values and the zero).
 * stock[channel] = the table the camera loads for that channel; 1.0 of the LUT = the largest stock value. */
static void cube_tables(const cube_t *c, const uint16_t *const stock[3], uint16_t out[3][LUT_WORDS])
{
    uint32_t top = 1;
    for (uint32_t ch = 0; ch < 3u; ch++) {
        for (uint32_t i = 0; i < LUT_KNOTS; i++) { if (stock[ch][i] > top) { top = stock[ch][i]; } }
    }
    for (uint32_t ch = 0; ch < 3u; ch++) {
        int32_t low = c->low[ch], range = c->high[ch] - c->low[ch];
        if (range <= 0) { low = 0; range = 0x10000; }
        for (uint32_t i = 0; i < LUT_KNOTS; i++) {
            int32_t t = (int32_t)(((uint32_t)stock[ch][i] << 16) / top) - low;     /* code of the picture, 16.16 */
            uint32_t r = (uint32_t)range, u = t < 0 ? 0u : (uint32_t)t > r ? r : (uint32_t)t;
            while (r > 0xffffu) { r >>= 1; u >>= 1; }
            uint32_t position = u * (c->points - 1u), index = position / r, value;
            if (index >= c->points - 1u) {
                value = c->sample[ch][c->points - 1u];
            } else {
                int32_t a = c->sample[ch][index], b = c->sample[ch][index + 1u];
                int32_t part = (int32_t)(((position - index * r) << 15) / r);
                value = (uint32_t)(a + ((b - a) * part) / 32768);
            }
            out[ch][i] = (uint16_t)((value * top + 16384u) >> 15);
        }
        out[ch][LUT_KNOTS] = 0;
    }
}

/* ---------- the colour of a 3D LUT ---------- */
static int64_t lut_div64(int64_t a, int64_t b)                        /* no library: shift and subtract */
{
    uint64_t n = a < 0 ? 0u - (uint64_t)a : (uint64_t)a, d = b < 0 ? 0u - (uint64_t)b : (uint64_t)b, q = 0, r = 0;
    if (!d) { return 0; }
    for (uint32_t i = 0; i < 64u; i++) {
        r = (r << 1) | (n >> 63);
        n <<= 1;
        q <<= 1;
        if (r >= d) { r -= d; q |= 1u; }
    }
    return (a < 0) != (b < 0) ? -(int64_t)q : (int64_t)q;
}

/* The matrix M (rows = output R, G, B; 1024 = 1.0) that takes the three curves of the grey axis to the LUT.
 * 1 = the LUT changes colour (M is not the unit matrix), 0 = curves alone carry it (M = unit). */
static int cube_colour(const cube_t *c, int16_t m[9])
{
    uint32_t grid = c->grid, n = grid * grid * grid, step = 1u + grid + grid * grid;
    int differs = 0;
    for (uint32_t i = 0; i < 9u; i++) { m[i] = i % 4u == 0u ? 1024 : 0; }
    if (c->kind != 3u || grid < 2u) { return 0; }
    for (uint32_t ch = 0; ch < 3u; ch++) {
        uint32_t a = (ch + 1u) % 3u, b = (ch + 2u) % 3u;
        int64_t uu = 0, uw = 0, ww = 0, uy = 0, wy = 0;
        for (uint32_t p = 0; p < n; p++) {
            uint32_t k[3];
            k[0] = p % grid; k[1] = (p / grid) % grid; k[2] = p / (grid * grid);
            int32_t fc = c->lattice[ch][k[ch] * step] >> 5, fa = c->lattice[a][k[a] * step] >> 5;
            int32_t fb = c->lattice[b][k[b] * step] >> 5;
            int32_t u = fa - fc, w = fb - fc, y = (c->lattice[ch][p] >> 5) - fc;
            uu += u * u; uw += u * w; ww += w * w; uy += u * y; wy += w * y;
        }
        int64_t det = uu * ww - uw * uw;
        int32_t ma = 0, mb = 0;
        if (uu > 0 && ww > 0 && det > (uu >> 6) * ww && (det >> 10) > 0) {
            ma = (int32_t)lut_div64(uy * ww - wy * uw, det >> 10);
            mb = (int32_t)lut_div64(wy * uu - uy * uw, det >> 10);
        }
        ma = ma < -4096 ? -4096 : ma > 4096 ? 4096 : ma;
        mb = mb < -4096 ? -4096 : mb > 4096 ? 4096 : mb;
        m[ch * 3u + a] = (int16_t)ma;
        m[ch * 3u + b] = (int16_t)mb;
        m[ch * 3u + ch] = (int16_t)(1024 - ma - mb);
        if (ma > 12 || ma < -12 || mb > 12 || mb < -12) { differs = 1; }
    }
    if (!differs) { for (uint32_t i = 0; i < 9u; i++) { m[i] = i % 4u == 0u ? 1024 : 0; } }
    return differs;
}

/* M in R'G'B' -> the same change in Y, Cb, Cr (BT.709): C = K * M * inverse(K). The rows of M add up to 1, so
 * the first column of C is 1, 0, 0; the other six numbers are c[] = C01 C02 C11 C12 C21 C22, 1024 = 1.0. */
static void colour_yc(const int16_t m[9], int16_t c[6])
{
    static const int32_t K[9] = { 3483, 11718, 1183, -1877, -6315, 8192, 8192, -7441, -751 };          /* 2^14 */
    static const int32_t BACK[9] = { 16384, 0, 25802, 16384, -3069, -7670, 16384, 30402, 0 };
    int32_t t[9], full[9];
    for (uint32_t i = 0; i < 3u; i++) {
        for (uint32_t j = 0; j < 3u; j++) {
            t[i * 3u + j] = (m[i * 3u] * BACK[j] + m[i * 3u + 1u] * BACK[3u + j] + m[i * 3u + 2u] * BACK[6u + j] + 8192) >> 14;
        }
    }
    for (uint32_t i = 0; i < 3u; i++) {
        for (uint32_t j = 0; j < 3u; j++) {
            full[i * 3u + j] = (K[i * 3u] * t[j] + K[i * 3u + 1u] * t[3u + j] + K[i * 3u + 2u] * t[6u + j] + 8192) >> 14;
        }
    }
    c[0] = (int16_t)full[1]; c[1] = (int16_t)full[2]; c[2] = (int16_t)full[4];
    c[3] = (int16_t)full[5]; c[4] = (int16_t)full[7]; c[5] = (int16_t)full[8];
}

/* ---------- curve files ---------- */
/* 1 = 'NKC1' (curves), 2 = 'NKC2' (curves and a colour matrix), 0 = not a curve file. */
static int nkc_valid(const uint8_t *file, uint32_t length)
{
    if (file[0] != 'N' || file[1] != 'K' || file[2] != 'C') { return 0; }
    return length == NKC_BYTES && file[3] == '1' ? 1 : length == NKC2_BYTES && file[3] == '2' ? 2 : 0;
}
/* The matrix of an 'NKC2' file -> m[], 1 = it changes colour. */
static int nkc_colour(const uint8_t *file, int16_t m[9])
{
    const uint8_t *p = file + NKC_BYTES;
    for (uint32_t i = 0; i < 9u; i++) { m[i] = (int16_t)(p[i * 2u] | p[i * 2u + 1u] << 8); }
    return p[18] == 1u;
}

static void nkc_unpack(const uint8_t *file, uint16_t out[3][LUT_WORDS])
{
    for (uint32_t ch = 0; ch < 3u; ch++) {
        const uint8_t *p = file + 16u + ch * LUT_WORDS * 2u;
        for (uint32_t i = 0; i < LUT_KNOTS; i++) { out[ch][i] = (uint16_t)(p[i * 2u] | p[i * 2u + 1u] << 8); }
        out[ch][LUT_KNOTS] = 0;
    }
}

static void nkc_pack(uint8_t *file, const char *name, const uint16_t tables[3][LUT_WORDS])
{
    uint32_t n = 0;
    file[0] = 'N'; file[1] = 'K'; file[2] = 'C'; file[3] = '1';
    for (; n < 11u && name[n] && name[n] != '.'; n++) { file[4u + n] = (uint8_t)name[n]; }
    for (; n < 12u; n++) { file[4u + n] = 0; }
    for (uint32_t ch = 0; ch < 3u; ch++) {
        uint8_t *p = file + 16u + ch * LUT_WORDS * 2u;
        for (uint32_t i = 0; i < LUT_WORDS; i++) {
            uint16_t v = i < LUT_KNOTS ? tables[ch][i] : 0;
            p[i * 2u] = (uint8_t)v; p[i * 2u + 1u] = (uint8_t)(v >> 8);
        }
    }
}
static void nkc_pack2(uint8_t *file, const char *name, const uint16_t tables[3][LUT_WORDS], const int16_t m[9], int colour)
{
    uint8_t *p = file + NKC_BYTES;
    nkc_pack(file, name, tables);
    file[3] = '2';
    for (uint32_t i = 0; i < 9u; i++) { p[i * 2u] = (uint8_t)m[i]; p[i * 2u + 1u] = (uint8_t)((uint16_t)m[i] >> 8); }
    p[18] = colour ? 1u : 0u; p[19] = 0;
}
#endif
