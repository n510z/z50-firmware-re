/* SPDX-License-Identifier: GPL-3.0-or-later
 * PANELTEST 3: run the Linux display start-up inside the stock firmware and watch the frame flag.
 * In Linux the DCORE timing generator never runs (INTF 0x20145214 stays 0 even unmasked); on stock it latches
 * VF/bit 20 at once (REGSNAP 1). If the stock keeps the flag and the picture after our sequence, the sequence
 * is right and Linux lacks something of the system state before it; if the flag dies, the sequence is wrong.
 * Exclusive (exclusive.h). Steps, each after OK (MENU exits):
 *   1 frame-flag check only;  2 stop + start of layers and output;  3 the whole Linux sequence (stop, unit
 *   resets, IFS, timings, layers, start; layer buffers = the stock ones read just before);  4 panel reset +
 *   the 169 init words (as PANELTEST 2).
 * Frame-flag check: INTE 0x20145210 bits 16/20 cleared (the stock does this on an eye-sensor switch), INTF
 * sampled 8 times every 33 ms, INTF acked, INTE put back. Log A:\PANELT3.TXT, saved before every step.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x2000u
#define INTE 0x20145210u
#define INTF 0x20145214u
#define FLAGS 0x00110000u
#define KEEP 0xffffffffu
#define SPI 0x2c0a0900u
#define GPIO_P1 0x04282004u
#define GPIO_P4 0x04282010u
#define CALIB_PTR 0xc1809e00u
#define BRIGHT_IDX 0xc1809df9u
#define BASE_TABLE 0x1063b410u
#define BRIGHT_TABLE 0x1063b408u
#define MAX_WORDS 180u
#define IDLE_MS 300000u

#include "paneltest3_seq.h"

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark;
static uint16_t words[MAX_WORDS];
static uint32_t nwords, timeouts;
static int32_t ui[UI_TASK_COUNT];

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
static int log_save(void) { return z50_save(services, "A:\\PANELT3.TXT", log_text, log_used); }
static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }
static uint16_t rd16(uint32_t a) { return *(volatile uint16_t *)a; }
static void wait_ms(uint32_t ms) { services->tk_dly_tsk((int32_t)ms); }

static void screen(const char *const *lines, uint32_t count)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&s, 0, r, "", TEXT_COLUMNS, ink, paper); }
    text_line(&s, 0, 0, " PANELTEST 3  Z50", TEXT_COLUMNS, paper, ink);
    for (uint32_t i = 0; i < count && i + 2u < TEXT_ROWS; i++) {
        text_line(&s, 0, i + 2u, lines[i], TEXT_COLUMNS, i == 0 ? mark : ink, paper);
    }
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    z50_osd_flush(services, &s);
}

static void log_regs(const char *tag)
{
    static const uint32_t REGS[] = { 0x20144100u, 0x20145200u, 0x20146100u, INTE, INTF, 0x20144210u, 0x20146440u,
                                     0x201464c0u, 0x2014c000u, 0x2014c0b0u };
    char b[140], *o = put_s(b, tag);
    for (uint32_t i = 0; i < sizeof REGS / sizeof REGS[0]; i++) { o = put_s(o, " "); o = put_x(o, rd(REGS[i]), 8); }
    log_line(b);
}

/* Returns the last INTF sample; every sample goes to the log. */
static uint32_t frame_flag(void)
{
    char b[120], *o = put_s(b, "INTF");
    uint32_t inte = rd(INTE), v = 0;
    wr(INTE, inte & ~FLAGS);
    for (uint32_t i = 0; i < 8u; i++) {
        wait_ms(33);
        v = rd(INTF);
        o = put_s(o, " ");
        o = put_x(o, v, 8);
    }
    wr(INTF, FLAGS);                              /* W1C, as the stock handler */
    wr(INTE, inte);
    log_line(b);
    return v;
}

/* ---------- panel words (as PANELTEST 2) ---------- */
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

static void panel_init(void)
{
    static const uint32_t SAVE[] = { 0x08, 0x0c, 0x10, 0x18, 0x1c, 0x20, 0x34, 0x38, 0x3c, 0x4c };
    uint32_t keep[sizeof SAVE / sizeof SAVE[0]];
    for (uint32_t i = 0; i < sizeof SAVE / sizeof SAVE[0]; i++) { keep[i] = rd(SPI + SAVE[i]); }
    wr(GPIO_P1, 0x00400000u);
    wait_ms(20);
    wr(GPIO_P1, 0x00400040u);
    wait_ms(20);
    wr(SPI + 0x3cu, 0);
    wr(SPI + 0x20u, 0);                           /* no SPI interrupts for the stock ISR */
    wr(SPI + 0x08u, 0x31);
    wr(SPI + 0x0cu, 0x3f);
    wr(SPI + 0x10u, 0xf08);                       /* 16 bit, TX only */
    wr(SPI + 0x4cu, 0x801);
    wr(SPI + 0x28u, 0x1ff);
    for (uint32_t i = 0; i < nwords; i++) {
        send_word(words[i]);
        if (i == 1u) { wait_ms(10); }
    }
    wait_ms(90);
    for (uint32_t i = 0; i < sizeof SAVE / sizeof SAVE[0]; i++) { wr(SPI + SAVE[i], keep[i]); }
}

/* ---------- the steps ---------- */
static void step_check(void) { }

static void step_restart(void)
{
    wr(0x20144100u, 2);
    wr(0x20146100u, 2);
    wr(0x20145200u, 2);
    wait_ms(50);
    wr(0x20145200u, 0x11);
    wr(0x20144100u, 1);
    wr(0x20146100u, 1);
}

static void step_linux_sequence(void)
{
    uint32_t keep[4];
    static const uint32_t BUF[4] = { 0x20144210u, 0x20144220u, 0x20146440u, 0x201464c0u };
    for (uint32_t i = 0; i < 4u; i++) { keep[i] = rd(BUF[i]); }
    for (uint32_t i = 0; i < sizeof SEQ / sizeof SEQ[0]; i++) {
        uint32_t v = SEQ[i][1];
        if (v == KEEP) {
            for (uint32_t k = 0; k < 4u; k++) { if (BUF[k] == SEQ[i][0]) { v = keep[k]; } }
        }
        wr(SEQ[i][0], v);
        wait_ms(1);
    }
}

static void step_panel(void) { panel_init(); }

typedef struct { const char *title, *hint; void (*act)(void); } step_t;
static const step_t STEPS[] = {
    { "FRAME FLAG CHECK ONLY", "CONTROL, NOTHING CHANGES", step_check },
    { "STOP + START DISPLAY", "SCREEN MAY BLINK", step_restart },
    { "FULL LINUX SEQUENCE", "RESET + CONFIG + START", step_linux_sequence },
    { "PANEL RESET + WORDS", "SCREEN BLINKS ~1 S", step_panel },
};
#define STEP_COUNT (sizeof STEPS / sizeof STEPS[0])

static uint32_t wait_key(void)
{
    for (uint32_t i = 0; i < 90u && (z50_keys(services) & (Z50_MENU | Z50_OK)); i++) { wait_ms(33); }
    uint32_t t0 = z50_ms();
    while (!*services->stop_request && z50_ms() - t0 < IDLE_MS) {
        uint32_t keys = z50_keys(services) & (Z50_MENU | Z50_OK);
        if (keys & Z50_MENU) { return Z50_MENU; }
        if (keys) { return Z50_OK; }
        wait_ms(33);
    }
    return 0;
}

int32_t paneltest3_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    char l1[40], l2[40], l3[40], *o;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);                         /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s)) { api->log("paneltest3: overlay state not recognised"); return -2; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    ui_suspend(ui);
    saved.copy = 0;
    z50_osd_save(api, &saved);
    build_words();
    log_line("PANELTEST 3");
    o = put_d(put_s(l1, "WORDS "), nwords);
    o = put_d(put_s(o, " SEQ "), (uint32_t)(sizeof SEQ / sizeof SEQ[0]));
    log_line(l1);
    log_line("REGS: 20144100 20145200 20146100 INTE INTF 20144210 20146440 201464C0 2014C000 2014C0B0");
    log_regs("START");
    log_save();

    uint32_t done = 0, flag = 0;
    l3[0] = 0;
    for (; done < STEP_COUNT; done++) {
        const step_t *st = &STEPS[done];
        o = put_d(put_s(l1, "STEP "), done + 1u);
        o = put_d(put_s(o, " OF "), (uint32_t)STEP_COUNT);
        const char *prompt[] = { l1, st->title, st->hint, "", l3, "", "OK = DO THIS STEP", "MENU = EXIT",
                                 "IF THE SCREEN GOES DARK:", "WAIT 10 S, THEN POWER OFF/ON" };
        screen(prompt, sizeof prompt / sizeof prompt[0]);
        if (wait_key() != Z50_OK) { break; }
        o = put_d(put_s(l2, "== STEP "), done + 1u);
        o = put_s(o, " ");
        put_s(o, st->title);
        log_line(l2);
        log_save();
        st->act();
        wait_ms(300);
        flag = frame_flag();
        log_regs("AFTER");
        log_save();
        o = put_d(put_s(l3, "LAST: STEP "), done + 1u);
        o = put_x(put_s(o, " INTF "), flag, 8);
    }
    o = put_d(put_s(l2, "SPI TIMEOUTS "), timeouts);
    log_line(l2);
    log_line(done == STEP_COUNT ? "== ALL STEPS DONE" : "== EXIT");
    log_save();
    if (done == STEP_COUNT) {
        const char *end[] = { "ALL STEPS DONE", l3, "", "MENU = EXIT", "THEN POWER OFF AND ON" };
        screen(end, sizeof end / sizeof end[0]);
        for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { wait_ms(33); }
    }
    for (int i = 0; i < 60 && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    return (int32_t)(0x6000u + done);
}
