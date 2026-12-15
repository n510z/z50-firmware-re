/* SPDX-License-Identifier: GPL-3.0-or-later
 * ENCTEST: H.264 encoder frame-size ladder for the Nikon Z50 open-gate firmware (S131..S144), run as an NKA
 * application (Apps line, movie mode).
 *
 * The firmware already carries live encoder-size hooks (S105, kept in S144): 7 width sites read P+0xBE0 and
 * 7 height sites read P+0xBE4 of the RAM parameter block P = 0xD038C000 when P holds the magic 'PRM1' and the
 * open-gate frame size is selected (ACT 0xD0395EC4 = 'OGT1'); otherwise they give the stock 3216 x 2160.
 * The application only writes that block. It takes effect at the next record start and is gone at power-off.
 *
 * Limit of this version: the two encoder reference frames are 0xBDD800 bytes each (= 3840 x 2160 x 1.5, set in
 * 0x102935DC), the 0x4000-byte work buffers follow the second one. S105 3840 x 2560 crashed at record start,
 * which this explains. So only sizes that fit those buffers even with a 256-pixel aligned stride are offered:
 * the question answered is whether the encoder takes more than 2160 rows. The input frame is still the
 * 3216-wide open-gate picture: columns and rows beyond it are garbage, by design.
 * The height site 0x10293606 -> 0x11e15dc8 does not check ACT (the width site does): while armed, the plain 4K
 * size would record 3840 x H, past the reference buffers. So: OFF (or power off) before leaving the OG size.
 * APPLY is refused unless the OG size is selected: 1080p and plain 4K never take these hooks (camera 2026-11-14:
 * the first run was made in 1080p30 and recorded 1920 x 1080 as set in the menu).
 * Log: A:\ENCTEST.TXT (block before/after, movie configuration words, largest malloc blocks).
 */
#include <stdint.h>
#include "z50_text.h"

#define P_BASE      0xd038c000u
#define P_WORDS     0x400u                                    /* 4 KiB: every field of the S84..S144 hooks */
#define P_MAGIC     0x314d5250u                               /* 'PRM1' */
#define P_WIDTH     (0xbe0u / 4u)
#define P_HEIGHT    (0xbe4u / 4u)
#define ACT_WORD    0xd0395ec4u
#define ACT_OGT1    0x3154474fu                               /* 'OGT1' */
#define MOVIE_SETTING 0x158eu
#define REF_BYTES   0xbdd800u                                 /* one reference frame, 0x102935DC */
#define LOG_SIZE    0x2000u

typedef struct { uint16_t w, h; const char *note; } enc_size_t;
static const enc_size_t SIZES[] = {
    { 3216, 2160, "OG AS IS" },
    { 3840, 2160, "FULL WIDTH" },
    { 3456, 2304, "3:2" },
    { 3584, 2304, "14:9" },
    { 3328, 2480, "4:3" },
    { 3072, 2688, "8:7" },
};
#define NSIZES (sizeof SIZES / sizeof SIZES[0])

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark, dim;
static volatile uint32_t *const P = (volatile uint32_t *)P_BASE;

/* ---------- text ---------- */
static char *put_s(char *o, const char *s) { while (*s) { *o++ = *s++; } *o = 0; return o; }
static char *put_d(char *o, uint32_t v)
{
    char t[12];
    uint32_t n = 0;
    do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (n) { *o++ = t[--n]; }
    *o = 0;
    return o;
}
static char *put_x(char *o, uint32_t v)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (int i = 7; i >= 0; i--) { *o++ = HEX[(v >> (i * 4)) & 15u]; }
    *o = 0;
    return o;
}
static void log_line(const char *s)
{
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static void log_save(void) { z50_save(services, "A:\\ENCTEST.TXT", log_text, log_used); }
static void log_word(const char *name, uint32_t address)
{
    char b[64], *o = put_s(b, name);
    o = put_s(o, " "); o = put_x(o, address); o = put_s(o, " = "); put_x(o, *(volatile const uint32_t *)address);
    log_line(b);
}

/* ---------- sizes ---------- */
/* Fits the stock reference frames with the stride rounded up to 256 pixels and both sides multiples of 16. */
static int size_fits(const enc_size_t *s)
{
    uint32_t stride = (s->w + 255u) & ~255u;
    return !(s->w & 15u) && !(s->h & 15u) && stride * s->h / 2u * 3u <= REF_BYTES;
}
static char *put_size(char *o, const enc_size_t *s) { o = put_d(o, s->w); o = put_s(o, "X"); return put_d(o, s->h); }

static int prm_armed(void) { return P[0] == P_MAGIC; }
static int og_selected(void) { return *(volatile const uint32_t *)ACT_WORD == ACT_OGT1; }

static void log_block(const char *when)
{
    char b[96], *o = put_s(b, when);
    o = put_s(o, " PRM MAGIC "); o = put_x(o, P[0]); o = put_s(o, " FLAGS "); o = put_x(o, P[1]);
    o = put_s(o, " W "); o = put_d(o, P[P_WIDTH]); o = put_s(o, " H "); put_d(o, P[P_HEIGHT]);
    log_line(b);
}

/* Disarm first, clear every field the hooks read (flags, hit counters, 0x6E0, 0x7E0.., 0x900, 0xA00.., 0xBE0..,
 * journal), set the size, then the magic last: a hook never sees a half-written block. */
static void prm_apply(const enc_size_t *s)
{
    P[0] = 0;
    __asm__ volatile("dsb" ::: "memory");
    for (uint32_t i = 1; i < P_WORDS; i++) { P[i] = 0; }
    P[P_WIDTH] = s->w;
    P[P_HEIGHT] = s->h;
    __asm__ volatile("dsb" ::: "memory");
    P[0] = P_MAGIC;
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)P_BASE, P_WORDS * 4u);
}
static void prm_off(void)
{
    P[0] = 0;
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)P_BASE, 4u);
}

/* Largest heap blocks (1 MiB steps, all freed again): memory for bigger reference frames in the next version. */
static uint32_t largest_block(uint32_t limit_mib, void **keep)
{
    for (uint32_t mib = limit_mib; mib; mib--) {
        void *p = services->malloc(mib << 20, 0);
        if (p) { *keep = p; return mib; }
    }
    *keep = 0;
    return 0;
}
static void heap_probe(void)
{
    void *a, *b;
    uint32_t first = largest_block(64, &a);
    uint32_t second = largest_block(64, &b);
    if (b) { services->free(b); }
    if (a) { services->free(a); }
    char t[64], *o = put_s(t, "MALLOC LARGEST ");
    o = put_d(o, first); o = put_s(o, " MIB, THEN "); o = put_d(o, second); put_s(o, " MIB (FREED)");
    log_line(t);
}

/* ---------- screen ---------- */
static z50_osd_save_t screen;
static int have_screen;
static void row_text(uint32_t row, const char *text, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, TEXT_COLUMNS, colour, paper); }
}

#define ITEMS 4u
enum { IT_SIZE, IT_APPLY, IT_OFF, IT_EXIT };
static const uint8_t ITEM_ROW[ITEMS] = { 3, 5, 6, 7 };
static uint32_t pick;
static char status[32] = " READY";

static void draw(uint32_t cursor)
{
    char b[40], *o;
    o = put_s(b, " NOW ");
    if (prm_armed() && P[P_WIDTH]) { o = put_d(o, P[P_WIDTH]); o = put_s(o, "X"); put_d(o, P[P_HEIGHT]); }
    else { put_s(o, "STOCK 3216X2160"); }
    row_text(1, b, dim);
    row_text(2, og_selected() ? " OG FRAME SIZE SELECTED" : " SELECT OG FRAME SIZE FIRST!", og_selected() ? dim : mark);
    for (uint32_t i = 0; i < ITEMS; i++) {
        o = put_s(b, cursor == i ? ">" : " ");
        switch (i) {
        case IT_SIZE: o = put_s(o, "SIZE < "); o = put_size(o, &SIZES[pick]); put_s(o, " >"); break;
        case IT_APPLY: put_s(o, "APPLY FOR NEXT RECORD"); break;
        case IT_OFF: put_s(o, "OFF (STOCK OG SIZE)"); break;
        default: put_s(o, "EXIT"); break;
        }
        row_text(ITEM_ROW[i], b, cursor == i ? mark : ink);
    }
    o = put_s(b, "       "); o = put_s(o, SIZES[pick].note); o = put_s(o, "  MB ");
    put_d(o, (uint32_t)SIZES[pick].w / 16u * (SIZES[pick].h / 16u));
    row_text(4, b, dim);
    row_text(9, " THEN EXIT, RECORD 5 S,", dim);
    row_text(10, " NEXT SIZE. BATTERY IF HANG.", dim);
    row_text(11, " OFF BEFORE PLAIN 4K SIZE!", mark);
    row_text(12, status, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}

int32_t enctest_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    int32_t ui[UI_TASK_COUNT];
    char b[96], *o;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    dim = z50_yuv_pair(150, 150, 150);
    log_line("ENCTEST 1");
    o = put_s(b, "MOVIE SETTING 158E = "); put_d(o, api->settings_get(MOVIE_SETTING));
    log_line(b);
    log_word("ACT", ACT_WORD);
    log_line(og_selected() ? "OG FRAME SIZE SELECTED" : "OG FRAME SIZE NOT SELECTED: HOOKS GIVE STOCK 4K");
    log_block("START");
    /* movie configuration read by 0x102935DC: size/fps codes, stream area and ring code, reference base, work */
    log_word("CFG SIZE/FPS", 0xc1d77218u);
    log_word("CFG STREAM BASE", 0xc1d7722cu);
    log_word("CFG STREAM CODE", 0xc1d77230u);
    log_word("CFG REF BASE", 0xc1d7723cu);
    log_word("CFG WORK BASE", 0xc1d77244u);
    log_word("ENC PARAMS PTR", 0xc180a7e8u);
    log_word("ENC STATE", 0xc180a7c4u);
    log_line("WARNING: HEIGHT HOOK IGNORES ACT: OFF BEFORE PLAIN 4K");
    heap_probe();
    for (uint32_t i = 0; i < NSIZES; i++) {
        o = put_s(b, "SIZE "); o = put_size(o, &SIZES[i]); o = put_s(o, " "); o = put_s(o, SIZES[i].note);
        put_s(o, size_fits(&SIZES[i]) ? " FITS" : " TOO BIG");
        log_line(b);
    }
    log_save();

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " ENCTEST  ENCODER SIZE", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " ARROWS MOVE/SET  OK RUN", TEXT_COLUMNS, dim, paper);
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }
    uint32_t cursor = 0, held = 1;
    draw(cursor);
    for (;;) {
        if (*api->stop_request) { break; }
        uint32_t k = z50_keys(api);
        if (!k) { held = 0; api->tk_dly_tsk(20); continue; }
        if (held) { api->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { break; }
        if (k & Z50_UP) { cursor = cursor ? cursor - 1u : ITEMS - 1u; }
        if (k & Z50_DOWN) { cursor = (cursor + 1u) % ITEMS; }
        int step = (k & Z50_RIGHT) ? 1 : (k & Z50_LEFT) ? -1 : 0;
        if (step && cursor == IT_SIZE) { pick = (pick + NSIZES + (uint32_t)step) % NSIZES; }
        if (k & Z50_OK) {
            if (cursor == IT_APPLY) {
                if (!og_selected()) {
                    log_line("APPLY REFUSED: OG FRAME SIZE NOT SELECTED");
                    log_save();
                    put_s(status, " REFUSED: PICK OG SIZE IN MENU");
                } else if (!size_fits(&SIZES[pick])) {
                    put_s(status, " TOO BIG FOR REF BUFFERS");
                } else {
                    prm_apply(&SIZES[pick]);
                    o = put_s(b, "APPLY "); put_size(o, &SIZES[pick]);
                    log_line(b);
                    log_block("AFTER");
                    log_save();
                    put_size(put_s(status, " SET "), &SIZES[pick]);
                }
            } else if (cursor == IT_OFF) {
                prm_off();
                log_line("OFF");
                log_block("AFTER");
                log_save();
                put_s(status, " OFF: STOCK OG SIZE");
            } else if (cursor == IT_EXIT) { break; }
        }
        draw(cursor);
    }
    log_line("EXIT");
    log_block("EXIT");
    log_save();
    if (have_screen) { z50_osd_restore(api, &screen); }
    ui_resume(ui);
    return 0x600d;
}
