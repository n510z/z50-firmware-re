/* SPDX-License-Identifier: GPL-3.0-or-later
 * LCDSNAP 2: read-only stock snapshot/trace of the LCD bring-up registers, for the Linux display driver.
 * Snapshot -> 60 s change trace (cover/uncover the eye sensor: the LCD goes off and the stock firmware
 * powers the panel up again) -> snapshot -> A:\LCDSNAP.TXT. Never writes a register. The SPI data
 * registers (+0x00 TX, +0x04 RX) are never read: reading RX pops the receive FIFO.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x6000u                 /* keep the NKA small: the loader mallocs image + bss */
#define MAX_WATCH 320u
#define LOG_CHANGES 12u
#define TRACE_MS 60000u

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used, log_saved;
static uint32_t ink, paper, mark, screen_row;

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
    if (log_used >= LOG_SIZE - 3u) { return; }
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static int card_ok;
static int log_save(void)
{
    card_ok = z50_save(services, "A:\\LCDSNAP.TXT", log_text, log_used);
    if (card_ok) { log_saved = log_used; }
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

/* Blocks in order of evidence: read on stock before (S70L dumps, USBCLK) first, then new offsets of
 * the same GPIO block, then the backlight timer and the panel SPI channel (both active on stock). */
static const uint32_t SNAP[][2] = {          /* {first word, count} */
    { 0x04281000u, 32 }, { 0x04280000u, 36 }, { 0x04282000u, 16 },
    { 0x20144100u, 4 }, { 0x20145200u, 16 }, { 0x20145300u, 16 }, { 0x20145400u, 4 }, { 0x20146100u, 4 },
    { 0x20146200u, 8 }, { 0x2014d000u, 4 }, { 0x2014d100u, 4 }, { 0x2014e000u, 4 },
    { 0x04282100u, 16 }, { 0x04282200u, 16 }, { 0x04282300u, 16 }, { 0x04282400u, 16 },
    { 0x2c011000u, 8 }, { 0x2c011100u, 20 }, { 0x2c010000u, 8 }, { 0x2c010100u, 8 },
    { 0x2c0a0908u, 24 }, { 0x2c0a0808u, 24 },
};
#define NSNAP (sizeof SNAP / sizeof SNAP[0])

static void stage_snapshot(const char *tag)
{
    log_line(tag);
    for (uint32_t i = 0; i < NSNAP; i++) {
        char b[24];
        put_x(put_s(b, "# READ "), SNAP[i][0], 8);
        log_line(b);
        log_save();                                    /* a hang here names the block */
        for (uint32_t k = 0; k < SNAP[i][1]; k += 8) {
            char line[120], *o = put_x(line, SNAP[i][0] + 4u * k, 8);
            o = put_s(o, ":");
            for (uint32_t j = k; j < k + 8u && j < SNAP[i][1]; j++) { o = put_s(o, " "); o = put_x(o, rd(SNAP[i][0] + 4u * j), 8); }
            log_line(line);
        }
    }
    log_save();
}

/* ---------- change trace while the user switches the LCD off and on (eye sensor) ---------- */
static uint32_t watch[MAX_WATCH], last[MAX_WATCH], changes[MAX_WATCH], nwatch;

static void stage_trace(void)
{
    nwatch = 0;
    for (uint32_t i = 0; i < NSNAP; i++) {
        for (uint32_t j = 0; j < SNAP[i][1] && nwatch < MAX_WATCH; j++) {
            watch[nwatch] = SNAP[i][0] + 4u * j; last[nwatch] = rd(watch[nwatch]); changes[nwatch] = 0; nwatch++;
        }
    }
    uint32_t t0 = z50_ms(), saved_at = t0, polls = 0;
    log_line("== TRACE (C ms addr old>new)");
    log_save();
    show("COVER EYE SENSOR 2 S, UNCOVER", mark);
    show("REPEAT 3 TIMES. MENU = STOP", ink);
    for (;;) {
        uint32_t now = z50_ms() - t0;
        for (uint32_t i = 0; i < nwatch; i++) {
            uint32_t v = rd(watch[i]);
            if (v != last[i]) {
                if (changes[i] < LOG_CHANGES) {
                    char b[64], *o = put_s(b, "C "); o = put_d(o, now); o = put_s(o, " "); o = put_x(o, watch[i], 8);
                    o = put_s(o, " "); o = put_x(o, last[i], 8); o = put_s(o, ">"); put_x(o, v, 8);
                    log_line(b);
                }
                changes[i]++;
                last[i] = v;
            }
        }
        polls++;
        if (now >= TRACE_MS || (z50_keys(services) & Z50_MENU) || *services->stop_request) { break; }
        if (log_used != log_saved && z50_ms() - saved_at >= 3000u) { log_save(); saved_at = z50_ms(); }
        services->tk_dly_tsk(1);
    }
    char b[64], *o = put_s(b, "== TRACE END polls "); put_d(o, polls);
    log_line(b);
    for (uint32_t i = 0; i < nwatch; i++) {
        if (changes[i] > LOG_CHANGES) {
            char c[48], *p = put_x(put_s(c, "N "), watch[i], 8);
            p = put_s(p, " changes "); put_d(p, changes[i]);
            log_line(c);
        }
    }
    log_save();
}

int32_t lcdsnap_main(const app_api_t *api, uint32_t argc, const char *arg)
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
        text_line(&saved.s, 0, 0, " LCDSNAP 2  Z50", TEXT_COLUMNS, paper, ink);
        for (uint32_t i = 0; i < (uint32_t)saved.s.alpha_stride * saved.s.h; i++) { saved.s.alpha[i] = 255; }
        z50_osd_flush(api, &saved.s);
    }
    screen_row = 1;
    log_line("LCDSNAP 2");
    show("READING REGISTERS", ink);
    stage_snapshot("== BEFORE");
    stage_trace();
    show("READING REGISTERS AGAIN", ink);
    stage_snapshot("== AFTER");
    log_line("READ ONLY: no register writes");
    log_line("== END");
    for (uint32_t i = 0; i < 20u && !log_save(); i++) { api->tk_dly_tsk(500); }
    show(card_ok ? "SAVED A:\\LCDSNAP.TXT" : "NOT SAVED: CARD BUSY", mark);
    if (screen) {
        text_line(&saved.s, 0, 14, " MENU=EXIT", TEXT_COLUMNS, paper, ink);
        z50_osd_flush(api, &saved.s);
    }
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    if (screen) { z50_osd_restore(api, &saved); }
    return 0x600d;
}
