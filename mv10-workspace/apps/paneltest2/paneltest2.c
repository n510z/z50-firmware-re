/* SPDX-License-Identifier: GPL-3.0-or-later
 * PANELTEST 2: on the stock firmware with a working LCD, make the system step by step look like Linux and
 * see which step takes the picture away. Exclusive (exclusive.h, as SNAKE-X): the camera UI tasks are
 * suspended, the keys reach only this application, our opaque screen stays fixed.
 *
 * The steps are cumulative. After each one the panel is reset and initialised again the Linux way
 * (p1 b6 pulse, then the FUN_1026c744(1) words with the real gamma, CS p4 b8 around each word).
 * Differences come from LCDSNAP (stock, LCD on) against the Linux r48 console dumps of 2026-11-24.
 * Steps 2 and 3 hold one panel line for 3 s: the picture should go away and come back (proves the pin).
 * A:\PANELT2.TXT is saved before and after every step, so a hang still shows the last step started.
 * After the test the camera must be switched off and on: the steps are not undone.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x4000u
#define SPI 0x2c0a0900u
#define GPIO_P1 0x04282004u
#define GPIO_P4 0x04282010u
#define GPIO_P7 0x0428201cu
#define GPIO_P9 0x04282024u
#define GPIO_P10 0x04282028u
#define FUNC_P9 0x04282224u
#define SYS_74 0x04280074u
#define CLK_28 0x04281028u
#define CLK_3C 0x0428103cu
#define CLK_3C_CLR 0x0428123cu
#define RAM_PD 0x04281058u
#define RAM_PD2 0x0428105cu
#define CALIB_PTR 0xc1809e00u
#define BRIGHT_IDX 0xc1809df9u
#define BASE_TABLE 0x1063b410u
#define BRIGHT_TABLE 0x1063b408u
#define MAX_WORDS 180u
#define IDLE_MS 300000u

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
static int log_save(void) { return z50_save(services, "A:\\PANELT2.TXT", log_text, log_used); }

static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }
static uint16_t rd16(uint32_t a) { return *(volatile uint16_t *)a; }
static void wait_ms(uint32_t ms) { services->tk_dly_tsk((int32_t)ms); }

/* Up to 8 lines under the title; the whole overlay opaque, nothing of the camera picture behind it. */
static void screen(const char *const *lines, uint32_t count, uint32_t first_colour)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&s, 0, r, "", TEXT_COLUMNS, ink, paper); }
    text_line(&s, 0, 0, " PANELTEST 2  Z50", TEXT_COLUMNS, paper, ink);
    for (uint32_t i = 0; i < count && i + 2u < TEXT_ROWS; i++) {
        text_line(&s, 0, i + 2u, lines[i], TEXT_COLUMNS, i == 0 ? first_colour : ink, paper);
    }
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    z50_osd_flush(services, &s);
}

static void log_regs(const char *tag)
{
    static const uint32_t REGS[] = { SYS_74, CLK_28, CLK_3C, RAM_PD, RAM_PD2, GPIO_P1, GPIO_P4, GPIO_P7, GPIO_P9,
                                     GPIO_P10, FUNC_P9, SPI + 0x14u };
    char b[160], *o = put_s(b, tag);
    for (uint32_t i = 0; i < sizeof REGS / sizeof REGS[0]; i++) { o = put_s(o, " "); o = put_x(o, rd(REGS[i]), 8); }
    log_line(b);
}

/* ---------- the words of FUN_1026c744(1) with the real gamma (as PANELTEST 1) ---------- */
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

/* Panel reset pulse (unless the step already held it) and the init words; the stock SPI setup comes back. */
static void panel_init(int pulse)
{
    static const uint32_t SAVE[] = { 0x08, 0x0c, 0x10, 0x18, 0x1c, 0x20, 0x34, 0x38, 0x3c, 0x4c };
    uint32_t keep[sizeof SAVE / sizeof SAVE[0]];
    for (uint32_t i = 0; i < sizeof SAVE / sizeof SAVE[0]; i++) { keep[i] = rd(SPI + SAVE[i]); }
    if (pulse) {
        wr(GPIO_P1, 0x00400000u);
        wait_ms(20);
        wr(GPIO_P1, 0x00400040u);
        wait_ms(20);
    }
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

/* ---------- the steps: return 1 when the panel reset was already done (held) by the step ---------- */
static int step_control(void) { return 0; }
static int step_hold_reset(void)
{
    wr(GPIO_P1, 0x00400000u);                     /* p1 b6 = 0: panel reset held */
    wait_ms(3000);
    wr(GPIO_P1, 0x00400040u);
    wait_ms(20);
    return 1;
}
static int step_hold_p7b13(void)
{
    wr(GPIO_P7, 0x20000000u);                     /* p7 b13 = 0 (FUN_10371648), then 1 (FUN_1037104a) */
    wait_ms(3000);
    wr(GPIO_P7, 0x20002000u);
    wait_ms(20);
    return 0;
}
static int step_sys74(void) { wr(SYS_74, 0xa4); return 0; }                     /* stock C8, Linux A4 */
static int step_clk28(void) { wr(CLK_28, rd(CLK_28) | 0xc0u); return 0; }       /* Linux has bits 6, 7 */
static int step_clk3c(void) { wr(CLK_3C_CLR, 0x52); return 0; }                 /* stock stops bits 1/4/6 */
static int step_pd19(void) { wr(RAM_PD, rd(RAM_PD) | (1u << 19)); return 0; }   /* module IRQ 127, 0x2013xxxx */
static int step_pd2223(void) { wr(RAM_PD, rd(RAM_PD) | (3u << 22)); return 0; } /* image processing */
static int step_pd30(void) { wr(RAM_PD, rd(RAM_PD) | (1u << 30)); return 0; }   /* block 0x2c040000 */
static int step_gpio(void)
{
    wr(GPIO_P1, 0x00010000u);                     /* p1 b0 = 0 */
    wr(GPIO_P10, 0x20000000u);                    /* p10 b13 = 0 */
    wr(GPIO_P4, 0x40004000u);                     /* p4 b14 = 1 */
    return 0;
}
static int step_backlight(void)
{
    wr(GPIO_P9, 0x00020002u);                     /* data 1 first, then the pin leaves the PWM */
    wr(FUNC_P9, rd(FUNC_P9) & ~2u);
    return 0;
}

typedef struct { const char *title, *hint; int (*act)(void); } step_t;
static const step_t STEPS[] = {
    { "RESET + INIT ONLY", "CONTROL: PICTURE STAYS", step_control },
    { "HOLD PANEL RESET 3 S", "WATCH: DARK 3 S, THEN BACK?", step_hold_reset },
    { "HOLD P7 B13 LOW 3 S", "WATCH: DARK 3 S, THEN BACK?", step_hold_p7b13 },
    { "SYS 04280074 = A4", "LINUX VALUE (STOCK C8)", step_sys74 },
    { "CLK 04281028 BITS 6 7", "LINUX VALUE", step_clk28 },
    { "CLOCKS 3C BITS 1 4 6 ON", "LINUX VALUE", step_clk3c },
    { "RAM POWER BIT 19 OFF", "LINUX VALUE", step_pd19 },
    { "RAM POWER BITS 22 23 OFF", "LINUX VALUE", step_pd2223 },
    { "RAM POWER BIT 30 OFF", "LINUX VALUE", step_pd30 },
    { "GPIO P1B0 P10B13 P4B14", "LINUX VALUES", step_gpio },
    { "BACKLIGHT AS GPIO", "LINUX WAY", step_backlight },
};
#define STEP_COUNT (sizeof STEPS / sizeof STEPS[0])

/* OK or MENU after the previous press is released; 0 on stop request or after IDLE_MS without a key. */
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

int32_t paneltest2_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    char l1[40], l2[40], *o;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);                         /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s)) { api->log("paneltest2: overlay state not recognised"); return -2; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    ui_suspend(ui);
    saved.copy = 0;
    z50_osd_save(api, &saved);

    build_words();
    log_line("PANELTEST 2");
    o = put_d(put_s(l1, "WORDS "), nwords);
    log_line(l1);
    log_line("REGS: 04280074 04281028 0428103C 04281058 0428105C P1 P4 P7 P9 P10 FUNC_P9 SPI_ST");
    log_regs("START");
    int saved_ok = log_save();

    uint32_t done = 0;
    for (; done < STEP_COUNT; done++) {
        const step_t *st = &STEPS[done];
        o = put_d(put_s(l1, "STEP "), done + 1u);
        o = put_d(put_s(o, " OF "), (uint32_t)STEP_COUNT);
        const char *prompt[] = {
            l1, st->title, st->hint, "",
            "OK = DO THIS STEP", "MENU = EXIT",
            "IF THE SCREEN GOES DARK:", "REMEMBER THE STEP NUMBER,", "POWER OFF AND ON",
        };
        if (done == 0 && !saved_ok) { prompt[3] = "LOG NOT SAVED: CARD BUSY"; }
        screen(prompt, sizeof prompt / sizeof prompt[0], mark);
        if (wait_key() != Z50_OK) { break; }
        o = put_d(put_s(l2, "STEP "), done + 1u);
        put_s(o, " RUNNING");
        const char *running[] = { l2, st->title, st->hint };
        screen(running, 3, mark);
        o = put_d(put_s(l1, "== STEP "), done + 1u);
        o = put_s(o, " ");
        put_s(o, st->title);
        log_line(l1);
        log_save();
        uint32_t t0 = timeouts;
        int held = st->act();
        panel_init(!held);
        wait_ms(500);
        log_regs("AFTER");
        o = put_d(put_s(l1, "SPI TIMEOUTS "), timeouts - t0);
        log_line(l1);
        log_save();
    }
    log_line(done == STEP_COUNT ? "== ALL STEPS DONE" : "== EXIT");
    log_save();
    if (done == STEP_COUNT) {
        const char *end[] = { "ALL STEPS DONE", "PICTURE STILL HERE", "", "MENU = EXIT", "THEN POWER OFF AND ON" };
        screen(end, sizeof end / sizeof end[0], mark);
        for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { wait_ms(33); }
    }
    for (int i = 0; i < 60 && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    api->log("paneltest2: exit");
    return (int32_t)(0x6000u + done);
}
