/* SPDX-License-Identifier: GPL-3.0-or-later
 * PANELTEST 1: stock-side check of the Linux LCD panel bring-up.
 * Stage A (read only, saved at once): panel calibration pointer 0xc1809e00 and 0x200 bytes behind it (gamma
 * at +0x20/+0x70/+0xc0/+0x110/+0x160/+0x1b0, 18 words each, FUN_1026c588), brightness index 0xc1809df9,
 * SPI ch9 and GPIO state -> A:\PANELTST.TXT.
 * Stage B (only after OK, MENU skips): panel reset p1 b6 0 -> 1, then the init words of FUN_1026c744(1)
 * (FD00 0200, 10 ms, base table 0x1063b410 with the 1Cxx brightness word, real gamma, FD00 0101 FD00) sent
 * the way the Linux console sends them (CS p4 b8 low, EN, word, wait, EN off, CS high). The stock SPI ch9
 * configuration is restored afterwards. If the picture does not come back, a power cycle restores it.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x3000u
#define SPI 0x2c0a0900u
#define GPIO_P1 0x04282004u
#define GPIO_P4 0x04282010u
#define CALIB_PTR 0xc1809e00u
#define BRIGHT_IDX 0xc1809df9u
#define BASE_TABLE 0x1063b410u
#define BRIGHT_TABLE 0x1063b408u
#define MAX_WORDS 180u

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark, screen_row;
static uint16_t words[MAX_WORDS];
static uint32_t nwords, timeouts;
static int card_ok;

static char *put_s(char *o, const char *s) { while (*s) { *o++ = *s++; } *o = 0; return o; }
static char *put_x(char *o, uint32_t v, uint32_t digits)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (uint32_t i = 0; i < digits; i++) { *o++ = HEX[(v >> ((digits - 1u - i) * 4u)) & 15u]; }
    *o = 0;
    return o;
}
static char *put_d(char *o, uint32_t v)
{
    char t[12];
    uint32_t n = 0;
    do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (n) { *o++ = t[--n]; }
    *o = 0;
    return o;
}
static void log_line(const char *s)
{
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    if (log_used < LOG_SIZE - 2u) { log_text[log_used++] = '\r'; log_text[log_used++] = '\n'; }
}
static int log_save(void)
{
    card_ok = z50_save(services, "A:\\PANELTST.TXT", log_text, log_used);
    return card_ok;
}
static void show(const char *text, uint32_t colour)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    if (screen_row >= TEXT_ROWS - 1u) { screen_row = 1; }
    text_line(&s, 0, screen_row++, text, TEXT_COLUMNS, colour, paper);
    z50_osd_flush(services, &s);
}

static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }
static uint16_t rd16(uint32_t a) { return *(volatile uint16_t *)a; }

static void log_words(const char *tag, uint32_t first, uint32_t count)
{
    for (uint32_t k = 0; k < count; k += 8) {
        char line[120], *o = put_s(line, tag);
        o = put_x(o, first + 4u * k, 8);
        o = put_s(o, ":");
        for (uint32_t j = k; j < k + 8u && j < count; j++) { o = put_s(o, " "); o = put_x(o, rd(first + 4u * j), 8); }
        log_line(line);
    }
}

/* ---------- stage A: what the stock panel init would send, read only ---------- */
static int ram_ok(uint32_t a) { return a >= 0xc0000000u && a < 0xe0000000u && !(a & 3u); }

static void build_words(void)
{
    uint32_t calib = rd(CALIB_PTR), idx = *(volatile uint8_t *)BRIGHT_IDX;
    uint16_t bright = rd16(BRIGHT_TABLE + 2u * (idx & 3u));
    nwords = 0;
    words[nwords++] = 0xfd00;
    words[nwords++] = 0x0200;
    for (uint32_t i = 0; i < 0x32u; i++) {
        uint16_t w = rd16(BASE_TABLE + 2u * i);
        words[nwords++] = (w >> 8) == 0x1cu ? bright : w;
    }
    if (ram_ok(calib)) {
        static const uint16_t OFF[6] = { 0x20, 0x70, 0xc0, 0x110, 0x160, 0x1b0 };
        for (uint32_t p = 0; p < 6u; p++) {
            words[nwords++] = (uint16_t)(0xfde1u + p);
            for (uint32_t i = 0; i < 0x12u; i++) {
                words[nwords++] = (uint16_t)((rd16(calib + OFF[p] + 4u * i) & 0xffu) | ((i + 1u) << 8));
            }
        }
    }
    words[nwords++] = 0xfd00;
    words[nwords++] = 0x0101;
    words[nwords++] = 0xfd00;
}

static void stage_read(void)
{
    char b[96], *o;
    uint32_t calib = rd(CALIB_PTR);
    o = put_x(put_s(b, "CALIB PTR "), calib, 8);
    o = put_x(put_s(o, " BRIGHT IDX "), *(volatile uint8_t *)BRIGHT_IDX, 2);
    log_line(b);
    if (ram_ok(calib)) { log_words("C ", calib, 0x80); }
    log_words("T ", BRIGHT_TABLE, 0x1b);
    log_words("S ", SPI + 8u, 18);
    log_words("G ", 0x04282000u, 16);
    build_words();
    o = put_d(put_s(b, "WORDS "), nwords);
    log_line(b);
    for (uint32_t k = 0; k < nwords; k += 12) {
        char line[96];
        o = put_s(line, "W");
        for (uint32_t j = k; j < k + 12u && j < nwords; j++) { o = put_s(o, " "); o = put_x(o, words[j], 4); }
        log_line(line);
    }
    log_save();
}

/* ---------- stage B: reset + the Linux way of sending ---------- */
static void spin(uint32_t n) { for (volatile uint32_t i = 0; i < n; i++) { } }

static void send_word(uint16_t w)
{
    wr(GPIO_P4, 0x01000000u);                     /* CS low */
    wr(SPI + 0x3cu, 1);                           /* EN */
    wr(SPI + 0x00u, w);
    uint32_t t0 = z50_ms();
    for (;;) {
        uint32_t st = rd(SPI + 0x14u);
        if ((st & 4u) && !(st & 1u)) { break; }   /* TX empty, no transfer in progress */
        if (z50_ms() - t0 > 5u) { timeouts++; break; }
    }
    spin(200);
    wr(SPI + 0x3cu, 0);
    wr(GPIO_P4, 0x01000100u);                     /* CS high */
    spin(200);
}

static void stage_panel(void)
{
    static const uint32_t SAVE[] = { 0x08, 0x0c, 0x10, 0x18, 0x1c, 0x20, 0x34, 0x38, 0x3c, 0x4c };
    uint32_t keep[sizeof SAVE / sizeof SAVE[0]];
    char b[96], *o;
    for (uint32_t i = 0; i < sizeof SAVE / sizeof SAVE[0]; i++) { keep[i] = rd(SPI + SAVE[i]); }
    log_line("== STAGE B");
    log_save();
    wr(GPIO_P1, 0x00400000u);                     /* panel reset low */
    services->tk_dly_tsk(20);
    wr(GPIO_P1, 0x00400040u);                     /* release */
    services->tk_dly_tsk(20);
    wr(SPI + 0x3cu, 0);
    wr(SPI + 0x20u, 0);                           /* no SPI interrupts for the stock ISR */
    wr(SPI + 0x08u, 0x31);
    wr(SPI + 0x0cu, 0x3f);
    wr(SPI + 0x10u, 0xf08);                       /* 16 bit, TX only */
    wr(SPI + 0x4cu, 0x801);
    wr(SPI + 0x28u, 0x1ff);
    uint32_t t0 = z50_ms();
    for (uint32_t i = 0; i < nwords; i++) {
        send_word(words[i]);
        if (i == 1u) { services->tk_dly_tsk(10); }
    }
    services->tk_dly_tsk(90);
    uint32_t took = z50_ms() - t0;
    for (uint32_t i = 0; i < sizeof SAVE / sizeof SAVE[0]; i++) { wr(SPI + SAVE[i], keep[i]); }
    o = put_d(put_s(b, "SENT "), nwords);
    o = put_d(put_s(o, " TIMEOUTS "), timeouts);
    o = put_d(put_s(o, " MS "), took);
    log_line(b);
    log_words("S ", SPI + 8u, 18);
    log_save();
}

int32_t paneltest_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    saved.copy = 0;
    int screen = z50_osd(api, &saved.s);
    if (screen) {
        z50_osd_save(api, &saved);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&saved.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&saved.s, 0, 0, " PANELTEST 1  Z50", TEXT_COLUMNS, paper, ink);
        for (uint32_t i = 0; i < (uint32_t)saved.s.alpha_stride * saved.s.h; i++) { saved.s.alpha[i] = 255; }
        z50_osd_flush(api, &saved.s);
    }
    screen_row = 1;
    log_line("PANELTEST 1");
    stage_read();
    show(card_ok ? "SAVED A:\\PANELTST.TXT" : "NOT SAVED: CARD BUSY", mark);
    show("OK = PANEL TEST (SCREEN MAY", ink);
    show("GO DARK: POWER OFF/ON FIXES)", ink);
    show("MENU = EXIT", ink);
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & (Z50_MENU | Z50_OK)); i++) { api->tk_dly_tsk(33); }
    uint32_t keys = 0;
    for (uint32_t i = 0; i < 1800u && !*api->stop_request; i++) {
        keys = z50_keys(api) & (Z50_MENU | Z50_OK);
        if (keys) { break; }
        api->tk_dly_tsk(33);
    }
    if (keys & Z50_OK) {
        show("RESET + INIT IN 1 S", mark);
        api->tk_dly_tsk(1000);
        stage_panel();
        api->tk_dly_tsk(500);
        show(timeouts ? "SENT, SPI TIMEOUTS" : "SENT. PICTURE BACK?", mark);
        for (uint32_t i = 0; i < 300u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    } else {
        log_line("STAGE B SKIPPED");
    }
    log_line("== END");
    for (uint32_t i = 0; i < 20u && !log_save(); i++) { api->tk_dly_tsk(500); }
    if (screen) { z50_osd_restore(api, &saved); }
    return 0x600d;
}
