/* SPDX-License-Identifier: GPL-3.0-or-later
 * REGSNAP 2: stock snapshot of the system pages REGSNAP 1 did not cover (0x04251000-0x0425F000, rest of
 * 0x0426x000, 0x04283000-0x0428F000; first 0x400 bytes each), for the comparison with the Linux r48 console.
 * Page 0x0426F000 (EX MCU GPIO irq, +8 pending) is left out: reading it on stock upset the MCU link. Exclusive (exclusive.h): the UI
 * tasks are suspended, the screen shows only our fixed text. Each page is copied word by word into a buffer
 * and saved as A:\S<page>.BIN (1024 bytes); A:\REGSNAP2.TXT lists the pages and is saved before every read,
 * so a hang names the page.
 * Read only: no register is written.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x2000u

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
#define PAGE_WORDS 256u
static uint32_t page_copy[PAGE_WORDS];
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
static int log_save(void) { return z50_save(services, "A:\\REGSNAP2.TXT", log_text, log_used); }
static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }

static void screen(const char *line1, const char *line2)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&s, 0, r, "", TEXT_COLUMNS, ink, paper); }
    text_line(&s, 0, 0, " REGSNAP 2  Z50", TEXT_COLUMNS, paper, ink);
    text_line(&s, 0, 2, line1, TEXT_COLUMNS, mark, paper);
    text_line(&s, 0, 3, line2, TEXT_COLUMNS, ink, paper);
    text_line(&s, 0, 5, "READ ONLY, KEEP THE LCD ON", TEXT_COLUMNS, ink, paper);
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    z50_osd_flush(services, &s);
}

/* System pages not in REGSNAP 1; read the same ones from the Linux console for the comparison. */
static const uint32_t PAGES[] = {
    0x04251000u, 0x04252000u, 0x04253000u, 0x04254000u, 0x04255000u, 0x04256000u, 0x04257000u, 0x04258000u,
    0x04259000u, 0x0425a000u, 0x0425b000u, 0x0425c000u, 0x0425d000u, 0x0425e000u, 0x0425f000u, 0x04260000u,
    0x04261000u, 0x04262000u, 0x04263000u, 0x04265000u, 0x04267000u, 0x04268000u, 0x04269000u, 0x0426b000u,
    0x0426d000u, 0x0426e000u, 0x04283000u, 0x04284000u, 0x04285000u, 0x04286000u, 0x04288000u, 0x04289000u,
    0x0428a000u, 0x0428b000u, 0x0428c000u, 0x0428d000u, 0x0428e000u, 0x0428f000u,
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
        for (uint32_t k = 0; k < PAGE_WORDS; k++) { page_copy[k] = rd(PAGES[i] + 4u * k); }
        o = put_x(put_s(path, "A:\\S"), PAGES[i] >> 12, 5);
        put_s(o, ".BIN");
        int ok = z50_save(services, path, page_copy, sizeof page_copy);
        saved += ok ? 1u : 0u;
        log_line(ok ? "  SAVED" : "  NOT SAVED");
    }
    return saved;
}

int32_t regsnap2_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);                         /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s)) { api->log("regsnap2: overlay state not recognised"); return -2; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    ui_suspend(ui);
    saved.copy = 0;
    z50_osd_save(api, &saved);
    screen("READING 38 PAGES...", "");
    log_line("REGSNAP 2");
    uint32_t n = snap_pages();
    log_line("== END");
    int ok = 0;
    for (uint32_t i = 0; i < 20u && !(ok = log_save()); i++) { api->tk_dly_tsk(500); }
    char b[40], *o = put_x(put_s(b, "SAVED PAGES "), n, 2);
    put_s(o, " OF 38");
    screen(ok ? b : "NOT SAVED: CARD BUSY", "MENU = EXIT");
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    for (int i = 0; i < 60 && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    return (int32_t)(0x6000u + n);
}
