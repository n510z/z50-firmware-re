/* SPDX-License-Identifier: GPL-3.0-or-later
 * REGSNAP 1: stock snapshot of whole register pages with the LCD on, for the page-by-page comparison with
 * the Linux r48 console dump (lcd-probe-20261123/70-linux-pages-full.log). Exclusive (exclusive.h): the UI
 * tasks are suspended, the screen shows only our fixed text. Each page is copied word by word into a buffer
 * and saved as A:\R<page>.BIN (4096 bytes); A:\REGSNAP.TXT lists the pages and is saved before every read,
 * so a hang names the page.
 * The only write: the frame-flag check. DCORE INTE 0x20145210 bits 16/20 are cleared for ~0.5 s (the stock
 * firmware does the same on an eye-sensor switch, LCDSNAP trace), INTF 0x20145214 is sampled, then INTE is
 * put back. It shows whether the frame flag VF latches on stock: the criterion used for the Linux tests.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x2000u
#define INTE 0x20145210u
#define INTF 0x20145214u
#define SAMPLES 16u

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t page_copy[1024];
static uint32_t ink, paper, mark;
static int32_t ui[UI_TASK_COUNT];

static char *put_s(char *o, const char *s) { while (*s) { *o++ = *s++; } *o = 0; return o; }
static char *put_x(char *o, uint32_t v, uint32_t digits)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (uint32_t i = 0; i < digits; i++) { *o++ = HEX[(v >> ((digits - 1u - i) * 4u)) & 15u]; }
    *o = 0;
    return o;
}
static void log_line(const char *s)
{
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    if (log_used < LOG_SIZE - 2u) { log_text[log_used++] = '\r'; log_text[log_used++] = '\n'; }
}
static int log_save(void) { return z50_save(services, "A:\\REGSNAP.TXT", log_text, log_used); }
static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }

static void screen(const char *line1, const char *line2)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&s, 0, r, "", TEXT_COLUMNS, ink, paper); }
    text_line(&s, 0, 0, " REGSNAP 1  Z50", TEXT_COLUMNS, paper, ink);
    text_line(&s, 0, 2, line1, TEXT_COLUMNS, mark, paper);
    text_line(&s, 0, 3, line2, TEXT_COLUMNS, ink, paper);
    text_line(&s, 0, 5, "READ ONLY, KEEP THE LCD ON", TEXT_COLUMNS, ink, paper);
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    z50_osd_flush(services, &s);
}

/* The same pages as the Linux dump, in its order. No SPI data/FIFO page is read (RX pops the FIFO). */
static const uint32_t PAGES[] = {
    0x20140000u, 0x20141000u, 0x20142000u, 0x20143000u, 0x20144000u, 0x20145000u, 0x20146000u, 0x20147000u,
    0x2014c000u, 0x2014d000u, 0x2014e000u, 0x04250000u, 0x04264000u, 0x04266000u, 0x0426a000u, 0x0426c000u,
    0x0426f000u, 0x04280000u, 0x04281000u, 0x04282000u, 0x04287000u, 0x2c010000u, 0x2c011000u,
};
#define NPAGES (sizeof PAGES / sizeof PAGES[0])

static uint32_t snap_pages(void)
{
    uint32_t saved = 0;
    for (uint32_t i = 0; i < NPAGES; i++) {
        char b[40], path[20], *o;
        o = put_x(put_s(b, "# PAGE "), PAGES[i], 8);
        log_line(b);
        log_save();
        for (uint32_t k = 0; k < 1024u; k++) { page_copy[k] = rd(PAGES[i] + 4u * k); }
        o = put_x(put_s(path, "A:\\R"), PAGES[i] >> 12, 5);
        put_s(o, ".BIN");
        int ok = z50_save(services, path, page_copy, sizeof page_copy);
        saved += ok ? 1u : 0u;
        log_line(ok ? "  SAVED" : "  NOT SAVED");
    }
    return saved;
}

static void frame_flag_check(void)
{
    char b[120], *o;
    uint32_t inte = rd(INTE);
    o = put_x(put_s(b, "INTE "), inte, 8);
    o = put_x(put_s(o, " INTF "), rd(INTF), 8);
    log_line(b);
    log_line("== FRAME FLAG CHECK: INTE bits 16/20 off, INTF samples every 33 ms");
    log_save();
    wr(INTE, inte & ~0x00110000u);
    o = put_s(b, "INTF");
    for (uint32_t i = 0; i < SAMPLES; i++) {
        services->tk_dly_tsk(33);
        o = put_s(o, " ");
        o = put_x(o, rd(INTF), 8);
    }
    wr(INTF, 0x00110000u);                        /* W1C, as the stock handler */
    wr(INTE, inte);
    log_line(b);
    o = put_x(put_s(b, "RESTORED INTE "), rd(INTE), 8);
    log_line(b);
}

int32_t regsnap_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);                         /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s)) { api->log("regsnap: overlay state not recognised"); return -2; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    ui_suspend(ui);
    saved.copy = 0;
    z50_osd_save(api, &saved);
    screen("READING 23 PAGES...", "");
    log_line("REGSNAP 1");
    uint32_t n = snap_pages();
    frame_flag_check();
    log_line("== END");
    int ok = 0;
    for (uint32_t i = 0; i < 20u && !(ok = log_save()); i++) { api->tk_dly_tsk(500); }
    char b[40], *o = put_x(put_s(b, "SAVED PAGES "), n, 2);
    put_s(o, " OF 23");
    screen(ok ? b : "NOT SAVED: CARD BUSY", "MENU = EXIT");
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    for (int i = 0; i < 60 && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    return (int32_t)(0x6000u + n);
}
