/* SPDX-License-Identifier: GPL-3.0-or-later
 * LUTLAB 2, the part that does not touch the camera: curve files (.NKC) and the .cube reader.
 * No libc, no floating point, no 64-bit division: it builds for the camera and for the test on the PC alike.
 *
 * A camera tone table is 205 u16 values + one zero (103 words): the output at the knots of the firmware's input
 * grid, the input being the linear signal. A curve file NAME.NKC is 'NKC1', name[12], tables R, G, B (1252 bytes).
 *
 * A .cube is a LUT over the codes of the finished picture, so it cannot be loaded as it is. LUTLAB puts it ON
 * TOP of the stock curve: new table(x) = cube(stock(x)), using the grey axis of the LUT (r = g = b) for a 3D LUT
 * and the LUT itself for a 1D one. Three curves carry tone and the tint of shadows and highlights; saturation and
 * hue changes of a 3D LUT cannot be carried.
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
    for (uint32_t i = 0; i < 3u; i++) { c->low[i] = 0; c->high[i] = 0x10000; }
}

/* Index of the data line that holds sample j. */
static uint32_t cube_wanted(const cube_t *c, uint32_t j)
{
    if (c->kind == 3u) { return j * (c->size * c->size + c->size + 1u); }
    if (c->size <= CUBE_SAMPLES) { return j; }
    return (j * (c->size - 1u) + (CUBE_SAMPLES - 1u) / 2u) / (CUBE_SAMPLES - 1u);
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

/* ---------- curve files ---------- */
static int nkc_valid(const uint8_t *file, uint32_t length)
{
    return length == NKC_BYTES && file[0] == 'N' && file[1] == 'K' && file[2] == 'C' && file[3] == '1';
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
#endif
