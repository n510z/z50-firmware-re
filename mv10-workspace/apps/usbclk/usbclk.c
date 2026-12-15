/* SPDX-License-Identifier: GPL-3.0-or-later
 * USBCLK 4: read-only stock snapshot/trace, not a clock bit test.
 * GTXTHRCFG is unimplemented on this part. BMU/window values do not prove
 * clock enable. Firmware may close the app on cable connection: a partial
 * trace must not be presented as a complete USB initialization trace.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x10000u
#define GDBGBMU 0x2aa0c16cu
#define WINDOW  0x2aa10040u
#define GEVNTADR 0x2aa0c400u
#define DSTS    0x2aa0c70cu
#define GTXTHRCFG 0x2aa0c108u
#define PROBE   0x00010000u
#define MAX_WATCH 256u
#define LOG_CHANGES 6u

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
    card_ok = z50_save(services, "A:\\USBCLK.TXT", log_text, log_used);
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

/* ---------- blocks read by stages 1-3 (all were read on stock before: dumps S70L/S70R, USBCLK 1) ---------- */
static const uint32_t SNAP[][2] = {          /* {first word, count} */
    { 0x04281000u, 32 }, { 0x04280000u, 36 }, { 0x04282000u, 16 }, { 0x04287000u, 8 }, { 0x0426a000u, 8 },
    { 0x04264000u, 16 }, { 0x04251000u, 4 }, { 0x2aa0c100u, 32 }, { 0x2aa0c200u, 4 }, { 0x2aa0c2c0u, 4 },
    { 0x2aa0c400u, 4 }, { 0x2aa0c700u, 8 }, { 0x2aa0c800u, 20 }, { 0x2aa20000u, 4 },
    { 0x2aa31080u, 2 }, { 0x2aa31100u, 4 }, { 0x2b100000u, 4 }, { 0x2b000000u, 8 },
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

/* ---------- stage 2: change trace while the cable is plugged ---------- */
static uint32_t watch[MAX_WATCH], last[MAX_WATCH], changes[MAX_WATCH], nwatch;

static void trace_line(const char *tag, uint32_t t, uint32_t a, uint32_t old, uint32_t now)
{
    char b[64], *o = put_s(b, tag); o = put_d(o, t); o = put_s(o, " "); o = put_x(o, a, 8);
    o = put_s(o, " "); o = put_x(o, old, 8); o = put_s(o, ">"); put_x(o, now, 8);
    log_line(b);
}

static void poll_changes(const char *tag, uint32_t now)
{
    for (uint32_t i = 0; i < nwatch; i++) {
        uint32_t v = rd(watch[i]);
        if (v != last[i]) {
            if (changes[i] < LOG_CHANGES) { trace_line(tag, now, watch[i], last[i], v); }
            changes[i]++;
            last[i] = v;
        }
    }
}

static void stage_trace(void)
{
    nwatch = 0;
    for (uint32_t i = 0; i < NSNAP; i++) {
        for (uint32_t j = 0; j < SNAP[i][1] && nwatch < MAX_WATCH; j++) {
            uint32_t a = SNAP[i][0] + 4u * j;
            if (a >= 0x2aa10000u && a < 0x2aa10040u) { continue; }   /* window: one word is enough */
            watch[nwatch] = a; last[nwatch] = rd(a); changes[nwatch] = 0; nwatch++;
        }
    }
    uint32_t t0 = z50_ms(), up_at = 0, saved_at = t0, polls = 0;
    log_line("== TRACE (C ms addr old>new)");
    log_save();
    show("PLUG USB CABLE TO PC NOW", mark);
    show("MENU = STOP TRACE", ink);
    for (;;) {
        uint32_t now = z50_ms() - t0;
        poll_changes("C ", now);
        polls++;
        if (!up_at && rd(GEVNTADR) != 0u) {
            up_at = now ? now : 1u;
            char b[40];
            put_d(put_s(b, "== EVENT BUFFER SET at ms "), now);
            log_line(b);
            show("EVENT BUFFER SET", mark);
        }
        if (up_at && now - up_at >= 2000u) { break; }
        if (now >= 90000u || (z50_keys(services) & Z50_MENU) || *services->stop_request) { break; }
        if (log_used != log_saved && z50_ms() - saved_at >= 2000u) { log_save(); saved_at = z50_ms(); }
        services->tk_dly_tsk(1);
    }
    char b[64], *o = put_s(b, "== TRACE END polls "); o = put_d(o, polls); o = put_s(o, " up "); put_d(o, up_at);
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

/* stage 5: keep tracing (D lines) and retry the file until the card takes it */
static void stage_save(void)
{
    if (log_save()) { return; }
    for (uint32_t i = 0; i < nwatch; i++) { changes[i] = 0; last[i] = rd(watch[i]); }
    log_line("== CARD BUSY: UNPLUG TRACE (D ms addr old>new)");
    show("UNPLUG USB CABLE TO SAVE", mark);
    uint32_t t0 = z50_ms(), tried = t0, menu = 0;
    for (;;) {
        uint32_t now = z50_ms() - t0;
        poll_changes("D ", now);
        if (z50_ms() - tried >= 1000u) {
            tried = z50_ms();
            if (log_save() || menu) { break; }
        }
        if (z50_keys(services) & Z50_MENU) { menu = 1; }
        if (now >= 600000u || *services->stop_request) { log_save(); break; }
        services->tk_dly_tsk(1);
    }
    if (card_ok) {
        char b[40];
        put_d(put_s(b, "== SAVED AFTER ms "), z50_ms() - t0);
        log_line(b);
        log_save();
    }
}

int32_t usbclk_main(const app_api_t *api, uint32_t argc, const char *arg)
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
        text_line(&saved.s, 0, 0, " USBCLK 4  Z50", TEXT_COLUMNS, paper, ink);
        for (uint32_t i = 0; i < (uint32_t)saved.s.alpha_stride * saved.s.h; i++) { saved.s.alpha[i] = 255; }
        z50_osd_flush(api, &saved.s);
    }
    screen_row = 1;
    log_line("USBCLK 4");
    show("READING REGISTERS", ink);
    stage_snapshot("== BEFORE");
    stage_trace();
    show("READING REGISTERS AGAIN", ink);
    stage_snapshot("== AFTER");
    log_line("READ ONLY: no clock toggles; no SRAM-health inference");
    log_line("== END");
    stage_save();
    show(card_ok ? "SAVED A:\\USBCLK.TXT" : "NOT SAVED: CARD BUSY", mark);
    if (screen) {
        text_line(&saved.s, 0, 14, " MENU=EXIT", TEXT_COLUMNS, paper, ink);
        z50_osd_flush(api, &saved.s);
    }
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    if (screen) { z50_osd_restore(api, &saved); }
    return 0x600d;
}
