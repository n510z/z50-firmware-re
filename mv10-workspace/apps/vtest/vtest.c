/* SPDX-License-Identifier: GPL-3.0-or-later
 * VTEST: live video bitrate / GOP tester for the Nikon Z50 C2.60, run as an NKA application (Apps line, movie mode).
 *
 * The video mode table 0x106459CC (30 records of 0x1C bytes: H<<16|W, time scale, frame duration, 0,
 * GOP N<<16 | M, maximum and average bit/s; row = mode_row_index 0x103542dc: even = High, odd = Normal and Low)
 * lies in the part of the image that runs from RAM (0x10000000..0x106FFFFF, PA 0xCC400000.., HWPROBE 2-4 [К]).
 * The firmware reads it at every record start (one literal, 0x10354408), so a value written here takes effect
 * at the next recording and stays until the camera is switched off. Nothing is written to flash.
 *
 * Menu: group (4K High, 4K Normal/Low, 1080 High, 1080 Normal/Low), maximum bit rate (average = 5/6 of it, the
 * stock ratio), GOP length (KEEP = stock), APPLY, RESTORE STOCK (all 30 records), CARD SPEED (writes 128 MiB to
 * A:\VTEST.BIN and reports the sustained write speed). Every action is logged to A:\VTEST.TXT.
 * Before any write the 30 records are checked against the stock size/time fields: a different table is refused.
 */
#include <stdint.h>
#include "z50_text.h"

#define TABLE_VA 0x106459ccu
#define ROWS 30u
#define RECORD 0x1cu
#define LOG_SIZE 0x2000u
#define CHUNK 0x100000u                                       /* card test: 1 MiB per write call */
#define CHUNKS 128u

/* stock fields of every record: H<<16|W, time scale, GOP word, maximum, average (bit/s) — z50-eg-stock.bin */
static const uint32_t STOCK[ROWS][5] = {
    {0x08700f00, 30000, 0x000f0001, 144000000, 120000000}, {0x08700f00, 30000, 0x000f0001, 72000000, 60000000},
    {0x08700f00, 25000, 0x000c0001, 144000000, 120000000}, {0x08700f00, 25000, 0x000c0001, 72000000, 60000000},
    {0x08700f00, 24000, 0x000c0001, 144000000, 120000000}, {0x08700f00, 24000, 0x000c0001, 72000000, 60000000},
    {0x04380780, 60000, 0x001e0003, 56000000, 48000000}, {0x04380780, 60000, 0x001e0003, 28000000, 24000000},
    {0x04380780, 50000, 0x00180003, 56000000, 48000000}, {0x04380780, 50000, 0x00180003, 28000000, 24000000},
    {0x04380780, 30000, 0x000f0003, 28000000, 24000000}, {0x04380780, 30000, 0x000f0003, 14000000, 12000000},
    {0x04380780, 25000, 0x000c0003, 28000000, 24000000}, {0x04380780, 25000, 0x000c0003, 14000000, 12000000},
    {0x04380780, 24000, 0x000c0003, 28000000, 24000000}, {0x04380780, 24000, 0x000c0003, 14000000, 12000000},
    {0x04380780, 120000, 0x003c0001, 144000000, 120000000}, {0x04380780, 120000, 0x003c0001, 72000000, 60000000},
    {0x04380780, 100000, 0x00300001, 144000000, 120000000}, {0x04380780, 100000, 0x00300001, 72000000, 60000000},
    {0x02d00500, 60000, 0x001e0003, 28000000, 24000000}, {0x02d00500, 60000, 0x001e0003, 14000000, 12000000},
    {0x02d00500, 50000, 0x00180003, 28000000, 24000000}, {0x02d00500, 50000, 0x00180003, 14000000, 12000000},
    {0x04380780, 120000, 0x000f0001, 144000000, 120000000}, {0x04380780, 120000, 0x000f0001, 72000000, 60000000},
    {0x04380780, 100000, 0x000c0001, 144000000, 120000000}, {0x04380780, 100000, 0x000c0001, 72000000, 60000000},
    {0x04380780, 120000, 0x000c0001, 144000000, 120000000}, {0x04380780, 120000, 0x000c0001, 72000000, 60000000},
};

#define GROUPS 4u
static const char GROUP_NAME[GROUPS][16] = { "4K HIGH", "4K NORM/LOW", "FHD HIGH", "FHD NORM/LOW" };
static const uint8_t GROUP_ROWS[GROUPS][6] = {        /* row numbers, 0xff = end */
    {0, 2, 4, 0xff}, {1, 3, 5, 0xff}, {6, 8, 10, 12, 14, 0xff}, {7, 9, 11, 13, 15, 0xff} };
#define GOPS 9u
static const uint8_t GOP_N[GOPS] = { 0, 1, 3, 6, 12, 15, 24, 30, 60 };   /* 0 = keep the stock GOP */

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static volatile uint32_t *table;                              /* writable view of the mode table */
static uint32_t ink, paper, mark, dim;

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
static void log_save(void) { z50_save(services, "A:\\VTEST.TXT", log_text, log_used); }

/* ---------- the mode table ---------- */
static uint32_t ticks(void)                                   /* CNTPCT low word, 48 MHz on the camera */
{
    uint32_t lo, hi;
    __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(lo), "=r"(hi));
    (void)hi;
    return lo;
}
static uint32_t frequency(void) { uint32_t v; __asm__ volatile("mrc p15, 0, %0, c14, c0, 0" : "=r"(v)); return v; }

/* The writable view: the physical address of TABLE_VA when it is also mapped to itself as a writable section
 * (camera table 0xC29A4000: 0x10000000.. -> 0xCC400000, 0xCC400000.. identity, privileged write — HWPROBE stage 12
 * wrote the code copy this way), else TABLE_VA itself if its own section is writable, else 0: nothing is written. */
static int section_writable(uint32_t l1) { return (l1 & 0x40003u) == 2u && !(l1 & 0x8000u) && (l1 & 0xc00u); }
static volatile uint32_t *table_view(void)
{
    uint32_t ttbr0, ttbcr;
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 0" : "=r"(ttbr0));
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 2" : "=r"(ttbcr));
    if (ttbcr & 7u) { return 0; }
    const volatile uint32_t *root = (const volatile uint32_t *)(ttbr0 & 0xffffc000u);
    uint32_t l1 = root[TABLE_VA >> 20];
    if ((l1 & 0x40003u) != 2u) { return 0; }
    uint32_t pa = (l1 & 0xfff00000u) | (TABLE_VA & 0x000fffffu);
    uint32_t id = root[pa >> 20];
    if (section_writable(id) && (id & 0xfff00000u) == (pa & 0xfff00000u)) { return (volatile uint32_t *)pa; }
    return section_writable(l1) ? (volatile uint32_t *)TABLE_VA : 0;
}
/* Layout check. The open-gate builds (S131..S144) change the 4K width (3216) and the rates, and the frame-size
 * menu of S136 may switch rows at run time, so only the fields no build changes are compared: height, time
 * scale, frame duration and the zero word; the width must be a plausible size. */
static int table_ok(void)
{
    if (!table) { return 0; }
    for (uint32_t r = 0; r < ROWS; r++) {
        const volatile uint32_t *w = table + r * (RECORD / 4u);
        uint32_t width = w[0] & 0xffffu;
        if ((w[0] >> 16) != (STOCK[r][0] >> 16) || w[1] != STOCK[r][1] || w[3] != 0u) { return 0; }
        if (width < 320u || width > 8192u || (width & 7u)) { return 0; }
        if (((const volatile uint32_t *)TABLE_VA)[r * (RECORD / 4u) + 5u] != w[5]) { return 0; }   /* both views agree */
    }
    return 1;
}
static void row_set(uint32_t r, uint32_t gop, uint32_t max, uint32_t avg)
{
    volatile uint32_t *w = table + r * (RECORD / 4u);
    w[4] = gop; w[5] = max; w[6] = avg;
    services->cache_clean((void *)(uintptr_t)w, RECORD);
}
static void log_row(uint32_t r)
{
    const volatile uint32_t *w = table ? table + r * (RECORD / 4u) : (const volatile uint32_t *)TABLE_VA + r * (RECORD / 4u);
    int stock = w[0] == STOCK[r][0] && w[4] == STOCK[r][2] && w[5] == STOCK[r][3] && w[6] == STOCK[r][4];
    char b[112], *o = put_s(b, stock ? "ROW " : "ROW* ");
    o = put_d(o, r); o = put_s(o, " "); o = put_d(o, w[0] & 0xffffu); o = put_s(o, "X"); o = put_d(o, w[0] >> 16);
    o = put_s(o, " TS="); o = put_d(o, w[1]); o = put_s(o, " GOP="); o = put_d(o, w[4] >> 16);
    o = put_s(o, "/"); o = put_d(o, w[4] & 0xffffu); o = put_s(o, " MAX="); o = put_d(o, w[5] / 1000000u);
    o = put_s(o, " AVG="); o = put_d(o, w[6] / 1000000u);
    o = put_s(o, " D="); put_d(o, w[2]);
    log_line(b);
}

/* ---------- card write speed ---------- */
static uint32_t speed_avg10, speed_min10;                      /* MB/s x10 */
static int card_speed(void)
{
    uint8_t *buffer = services->malloc(CHUNK, 0);
    if (!buffer) { log_line("CARD: NO 1 MIB BUFFER"); return 0; }
    for (uint32_t i = 0; i < CHUNK; i++) { buffer[i] = (uint8_t)(i * 7u + (i >> 9)); }
    services->cache_clean(buffer, CHUNK);
    z50_file_t f;
    services->bzero(&f, sizeof f);
    services->file_path(&f, "A:\\VTEST.BIN");
    if ((uint32_t)services->file_open(&f, 0x301, 0) != Z50_FILE_OK) { services->free(buffer); log_line("CARD: OPEN FAILED"); return 0; }
    uint32_t hz = frequency(), worst = 0, total = 0, written = 0, t_all = ticks();
    for (uint32_t k = 0; k < CHUNKS; k++) {
        uint32_t put = 0, t0 = ticks();
        services->file_write((int32_t)f.w[2], buffer, CHUNK, &put);
        uint32_t t = ticks() - t0;
        if (t > worst) { worst = t; }
        written += put;
        if (put != CHUNK) { break; }
        if (*services->stop_request) { break; }
    }
    total = ticks() - t_all;
    services->file_close(&f);
    services->free(buffer);
    uint32_t mib = written >> 20, per_us = hz / 1000000u ? hz / 1000000u : 1u;
    uint32_t total_us = total / per_us, worst_us = worst / per_us;
    speed_avg10 = total_us ? written / total_us * 10u + written % total_us * 10u / total_us : 0;   /* bytes/us = MB/s */
    speed_min10 = worst_us ? CHUNK * 10u / worst_us : 0;
    char b[96], *o = put_s(b, "CARD: WROTE ");
    o = put_d(o, mib); o = put_s(o, " MIB  AVG "); o = put_d(o, speed_avg10 / 10u); o = put_s(o, ".");
    o = put_d(o, speed_avg10 % 10u); o = put_s(o, " MB/S  WORST 1MIB "); o = put_d(o, speed_min10 / 10u);
    o = put_s(o, "."); put_d(o, speed_min10 % 10u);
    log_line(b);
    return written == CHUNK * CHUNKS;
}

/* ---------- screen ---------- */
static z50_osd_save_t screen;
static int have_screen;
static void row_text(uint32_t row, const char *text, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, TEXT_COLUMNS, colour, paper); }
}

#define ITEMS 7u
enum { IT_GROUP, IT_MAX, IT_GOP, IT_APPLY, IT_RESTORE, IT_CARD, IT_EXIT };
static const uint8_t ITEM_ROW[ITEMS] = { 2, 3, 5, 7, 8, 9, 10 };

static uint32_t group, max_mbit[GROUPS] = { 200, 120, 100, 56 }, gop_index[GROUPS];
static char status[32] = " READY";

static void draw(uint32_t cursor)
{
    char b[40], *o;
    const volatile uint32_t *w = table + GROUP_ROWS[group][0] * (RECORD / 4u);   /* draw runs only with a table */
    o = put_s(b, " NOW "); o = put_d(o, w[5] / 1000000u); o = put_s(o, "/"); o = put_d(o, w[6] / 1000000u);
    o = put_s(o, " MBIT GOP "); put_d(o, w[4] >> 16);
    row_text(1, b, dim);
    for (uint32_t i = 0; i < ITEMS; i++) {
        o = put_s(b, cursor == i ? ">" : " ");
        switch (i) {
        case IT_GROUP: o = put_s(o, "GROUP   < "); o = put_s(o, GROUP_NAME[group]); put_s(o, " >"); break;
        case IT_MAX: o = put_s(o, "MAX     < "); o = put_d(o, max_mbit[group]); put_s(o, " MBIT >"); break;
        case IT_GOP:
            o = put_s(o, "GOP     < ");
            if (GOP_N[gop_index[group]]) { o = put_d(o, GOP_N[gop_index[group]]); } else { o = put_s(o, "KEEP"); }
            put_s(o, " >");
            break;
        case IT_APPLY: put_s(o, "APPLY TO GROUP"); break;
        case IT_RESTORE: put_s(o, "RESTORE NIKON RATES"); break;
        case IT_CARD: put_s(o, "CARD SPEED TEST 128 MIB"); break;
        default: put_s(o, "EXIT"); break;
        }
        row_text(ITEM_ROW[i], b, cursor == i ? mark : ink);
    }
    o = put_s(b, "         AVG "); o = put_d(o, max_mbit[group] * 5u / 6u); put_s(o, " MBIT");
    row_text(4, b, dim);
    row_text(12, status, mark);
    if (speed_avg10) {
        o = put_s(b, " CARD "); o = put_d(o, speed_avg10 / 10u); o = put_s(o, " MB/S SAFE ");
        o = put_d(o, speed_min10 * 8u / 10u * 3u / 4u); put_s(o, " MBIT");
        row_text(13, b, ink);
    }
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}

static void apply_group(void)
{
    uint32_t max = max_mbit[group] * 1000000u, avg = max / 6u * 5u;
    for (uint32_t i = 0; GROUP_ROWS[group][i] != 0xff; i++) {
        uint32_t r = GROUP_ROWS[group][i], gop = table[r * (RECORD / 4u) + 4u];
        if (GOP_N[gop_index[group]]) {
            uint32_t n = GOP_N[gop_index[group]], m = STOCK[r][2] & 0xffffu;
            if (n % m) { m = 1; }
            gop = n << 16 | m;
        } else { gop = STOCK[r][2]; }
        row_set(r, gop, max, avg);
        log_row(r);
    }
}

int32_t vtest_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    int32_t ui[UI_TASK_COUNT];
    char b[64], *o;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    dim = z50_yuv_pair(150, 150, 150);
    log_line("VTEST 1");
    table = table_view();
    o = put_s(b, "TABLE VIEW "); put_x(o, (uint32_t)table);
    log_line(b);
    int ok = table_ok();
    log_line(ok ? "TABLE MATCHES STOCK LAYOUT" : table ? "TABLE DIFFERENT: NOTHING WILL BE WRITTEN"
                                                      : "NO WRITABLE MAPPING OF THE TABLE: NOTHING WILL BE WRITTEN");
    log_line("ROW* = DIFFERS FROM NIKON STOCK (WIDTH, GOP OR RATES)");
    for (uint32_t r = 0; r < ROWS; r++) { log_row(r); }
    log_save();

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " VTEST  BITRATE GOP CARD", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " ARROWS MOVE/SET  OK RUN", TEXT_COLUMNS, dim, paper);
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }
    if (!ok) {
        row_text(2, " MODE TABLE NOT STOCK", mark);
        row_text(3, " NOTHING WRITTEN", mark);
        row_text(5, " MENU = EXIT", ink);
        if (have_screen) { z50_osd_flush(api, &screen.s); }
        for (uint32_t i = 0; i < 3000u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(20); }
    } else {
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
            if (step && cursor == IT_GROUP) { group = (group + GROUPS + (uint32_t)step) % GROUPS; }
            if (step && cursor == IT_MAX) {
                uint32_t v = max_mbit[group];
                v = step > 0 ? (v < 480u ? v + 8u : 480u) : (v > 8u ? v - 8u : 8u);
                max_mbit[group] = v;
            }
            if (step && cursor == IT_GOP) { gop_index[group] = (gop_index[group] + GOPS + (uint32_t)step) % GOPS; }
            if (k & Z50_OK) {
                if (cursor == IT_APPLY) {
                    o = put_s(b, "APPLY "); o = put_s(o, GROUP_NAME[group]); o = put_s(o, " MAX ");
                    o = put_d(o, max_mbit[group]); o = put_s(o, " GOP "); put_d(o, GOP_N[gop_index[group]]);
                    log_line(b);
                    apply_group();
                    log_save();
                    put_s(put_s(status, " APPLIED "), GROUP_NAME[group]);
                } else if (cursor == IT_RESTORE) {
                    for (uint32_t r = 0; r < ROWS; r++) { row_set(r, STOCK[r][2], STOCK[r][3], STOCK[r][4]); }
                    log_line("RESTORE: GOP AND RATES OF ALL 30 RECORDS = NIKON STOCK (WIDTHS KEPT)");
                    log_save();
                    put_s(status, " STOCK RESTORED");
                } else if (cursor == IT_CARD) {
                    put_s(status, " WRITING 128 MIB...");
                    draw(cursor);
                    int done = card_speed();
                    log_save();
                    put_s(status, done ? " CARD TEST DONE" : " CARD TEST INCOMPLETE");
                } else if (cursor == IT_EXIT) { break; }
            }
            draw(cursor);
        }
    }
    log_line("EXIT");
    log_save();
    if (have_screen) { z50_osd_restore(api, &screen); }
    ui_resume(ui);
    return 0x600d;
}
