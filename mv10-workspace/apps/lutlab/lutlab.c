/* SPDX-License-Identifier: GPL-3.0-or-later
 * LUTLAB 1: capture (and, as a test, replace) the tone curve tables the Nikon Z50 C2.60 loads into its image
 * processor in movie mode. NKA application (Apps line, movie mode). Nothing is written to flash.
 *
 * Found 2026-11-15 (docs/11-LUT-LOG-PLUGINS-RU.md, section 9): the firmware loads six tables of 0x19c bytes
 * (103 words) into the IMP table memories 0x20383900, +0x1a0 ... through one function,
 *     0x100e271e (handle, S)      S = six source pointers, 0 = leave that table alone
 * called from the IMP programming routine 0x100e19f2 with S = P[0x5c]. The source tables are temporary, so they can
 * only be seen at the moment of the call. The function lies in the part of the image that runs from RAM
 * (0x10000000..0x106FFFFF, writable through the identity mapping of its physical address, as VTEST uses).
 *
 * INSTALL puts a 10-byte jump at the entry of 0x100e271e to a stub in a heap block that is never freed:
 *     stub: count the call, copy every non-zero source table into the block, optionally put a replacement
 *           pointer into S, run the five displaced instructions, continue at 0x100e2728.
 * The block address is published in two spare RAM words (0xD0395EF0 'LUT1', 0xD0395EF4 pointer) so that the next
 * start of LUTLAB finds it. Use: INSTALL, MENU (exit), change Picture Control on the camera (this makes the
 * firmware reload the tables), start LUTLAB again, SAVE writes the block to A:\LUTLAB.BIN.
 * TEST REVERSE: the replacement of table k is the captured table k with its 103 words in reverse order. The table
 * format is not known yet, so the picture may be an inverted tone curve or plain garbage; it only shows that a
 * replaced table reaches live view. REMOVE puts the original 10 bytes back; switching the camera off removes all.
 */
#include <stdint.h>
#include "z50_text.h"

#define TARGET      0x100e271eu
#define RESUME      0x100e2729u          /* first instruction after the displaced ones, Thumb */
#define PATCH_BYTES 10u
#define CELL_MAGIC  0xd0395ef0u
#define CELL_BLOCK  0xd0395ef4u
#define MAGIC_CELL  0x3154554cu          /* 'LUT1' */
#define MAGIC_BLOCK 0x5254554cu          /* 'LUTR' */
#define TABLES      6u
#define TABLE_BYTES 0x19cu
#define TABLE_STEP  0x1a0u
#define BLOCK_SIZE  0x1500u
#define LOG_SIZE    0x1000u

typedef struct {
    uint32_t magic;                      /* +0x00 */
    uint32_t replace;                    /* +0x04 stub: 0 = capture only */
    uint32_t calls;                      /* +0x08 stub: every call of the function */
    uint32_t loads;                      /* +0x0c stub: calls with a table structure */
    uint32_t source[TABLES];             /* +0x10 stub: source pointers of the last call */
    uint32_t substitute[TABLES];         /* +0x28 replacement pointers, 0 = keep */
    uint8_t stub[0x100];                 /* +0x40 */
    uint8_t captured[TABLES][TABLE_STEP];/* +0x140 */
    uint8_t replacement[TABLES][TABLE_STEP]; /* +0xb00 */
} lut_block_t;

static const uint8_t ORIGINAL[PATCH_BYTES] = { 0x70, 0xb5, 0x0c, 0x00, 0x05, 0x46, 0x38, 0xd0, 0x23, 0x68 };

/* The stub. Entered by `ldr.w pc` from the patched entry: r0 = handle, r1 = S, nothing pushed yet. */
extern const uint8_t lut_stub[], lut_stub_block[], lut_stub_end[];
__asm__(
    ".syntax unified\n"
    ".thumb\n"
    ".text\n"
    ".align 2\n"
    ".global lut_stub\n"
    "lut_stub:\n"
    "    push  {r0-r7}\n"
    "    ldr   r7, lut_stub_block\n"
    "    ldr   r2, [r7, #8]\n"
    "    adds  r2, #1\n"
    "    str   r2, [r7, #8]\n"
    "    cbz   r1, 9f\n"
    "    movs  r6, #0\n"
    "2:  ldr   r3, [r1, r6, lsl #2]\n"
    "    add   r4, r7, r6, lsl #2\n"
    "    str   r3, [r4, #0x10]\n"
    "    cbz   r3, 5f\n"
    "    mov   r5, #0x1a0\n"
    "    mul   r5, r5, r6\n"
    "    add   r5, r5, r7\n"
    "    add   r5, r5, #0x140\n"
    "    movs  r2, #0\n"
    "3:  ldr   r0, [r3, r2]\n"
    "    str   r0, [r5, r2]\n"
    "    adds  r2, #4\n"
    "    cmp   r2, #0x19c\n"
    "    blo   3b\n"
    "    ldr   r0, [r7, #4]\n"
    "    cbz   r0, 5f\n"
    "    ldr   r0, [r4, #0x28]\n"
    "    cbz   r0, 5f\n"
    "    str   r0, [r1, r6, lsl #2]\n"
    "5:  adds  r6, #1\n"
    "    cmp   r6, #6\n"
    "    blo   2b\n"
    "    ldr   r2, [r7, #0xc]\n"
    "    adds  r2, #1\n"
    "    str   r2, [r7, #0xc]\n"
    "9:  pop   {r0-r7}\n"
    "    push  {r4, r5, r6, lr}\n"        /* the five displaced instructions of 0x100e271e */
    "    movs  r4, r1\n"
    "    mov   r5, r0\n"
    "    beq   8f\n"
    "    ldr   r3, [r4]\n"
    "    ldr.w pc, lut_stub_back\n"
    "8:  pop   {r4, r5, r6, pc}\n"
    "    .align 2\n"
    ".global lut_stub_block\n"
    "lut_stub_block: .word 0\n"
    "lut_stub_back:  .word 0x100e2729\n"
    ".global lut_stub_end\n"
    "lut_stub_end:\n");

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark, dim;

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
static void log_save(void) { z50_save(services, "A:\\LUTLAB.TXT", log_text, log_used); }
static void log_value(const char *name, uint32_t v) { char b[64]; put_x(put_s(put_s(b, name), " "), v); log_line(b); }

/* Writable view of a code address: its physical address when that is mapped to itself as a writable section. */
static int section_writable(uint32_t l1) { return (l1 & 0x40003u) == 2u && !(l1 & 0x8000u) && (l1 & 0xc00u); }
static volatile uint8_t *code_view(uint32_t va)
{
    uint32_t ttbr0, ttbcr;
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 0" : "=r"(ttbr0));
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 2" : "=r"(ttbcr));
    if (ttbcr & 7u) { return 0; }
    const volatile uint32_t *root = (const volatile uint32_t *)(ttbr0 & 0xffffc000u);
    uint32_t l1 = root[va >> 20];
    if ((l1 & 0x40003u) != 2u) { return 0; }
    uint32_t pa = (l1 & 0xfff00000u) | (va & 0x000fffffu);
    uint32_t id = root[pa >> 20];
    if (section_writable(id) && (id & 0xfff00000u) == (pa & 0xfff00000u)) { return (volatile uint8_t *)pa; }
    return section_writable(l1) ? (volatile uint8_t *)va : 0;
}
static void code_sync(volatile uint8_t *view, uint32_t length)
{
    services->cache_clean((void *)(uintptr_t)view, length);
    __asm__ volatile("dsb\n"
                     "mcr p15, 0, %0, c7, c1, 0\n"            /* ICIALLUIS: every core refetches */
                     "mcr p15, 0, %0, c7, c1, 6\n"            /* BPIALLIS */
                     "dsb\n"
                     "isb\n" : : "r"(0) : "memory");
}

static int same(const volatile uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++) { if (a[i] != b[i]) { return 0; } }
    return 1;
}
static void patch_bytes(const lut_block_t *block, uint8_t out[PATCH_BYTES])
{
    uint32_t entry = (uint32_t)block->stub | 1u;
    out[0] = 0xdf; out[1] = 0xf8; out[2] = 0x04; out[3] = 0xf0;      /* ldr.w pc, [pc, #4]  (literal at +6) */
    out[4] = 0x00; out[5] = 0xbf;                                    /* nop, never executed */
    out[6] = (uint8_t)entry; out[7] = (uint8_t)(entry >> 8); out[8] = (uint8_t)(entry >> 16); out[9] = (uint8_t)(entry >> 24);
}

/* The resident block of an earlier run, 0 when there is none (the cells hold garbage after power-on). */
static lut_block_t *resident(void)
{
    if (*(volatile uint32_t *)CELL_MAGIC != MAGIC_CELL) { return 0; }
    uint32_t p = *(volatile uint32_t *)CELL_BLOCK;
    if (p < 0xc0000000u || p >= 0xd0000000u || (p & 3u)) { return 0; }
    lut_block_t *block = (lut_block_t *)p;
    return block->magic == MAGIC_BLOCK ? block : 0;
}
static int hooked(const lut_block_t *block)
{
    uint8_t want[PATCH_BYTES];
    if (!block) { return 0; }
    patch_bytes(block, want);
    return same((const volatile uint8_t *)TARGET, want, PATCH_BYTES);
}

static lut_block_t *install(void)
{
    volatile uint8_t *view = code_view(TARGET);
    log_value("CODE VIEW", (uint32_t)view);
    if (!view) { log_line("INSTALL REFUSED: NO WRITABLE MAPPING OF THE CODE"); return 0; }
    if (!same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES) || !same(view, ORIGINAL, PATCH_BYTES)) {
        log_line("INSTALL REFUSED: THE 10 BYTES AT 100E271E ARE NOT THE STOCK ONES");
        return 0;
    }
    lut_block_t *block = resident();
    if (!block) {
        block = services->malloc(BLOCK_SIZE, 0);
        if (!block || ((uint32_t)block & 3u)) { log_line("INSTALL REFUSED: NO MEMORY"); return 0; }
        services->bzero(block, BLOCK_SIZE);
        uint32_t size = (uint32_t)(lut_stub_end - lut_stub);
        if (size > sizeof block->stub) { log_line("INSTALL REFUSED: STUB TOO LONG"); return 0; }
        const uint8_t *code = (const uint8_t *)((uint32_t)lut_stub & ~1u);
        for (uint32_t i = 0; i < size; i++) { block->stub[i] = code[i]; }
        uint32_t literal = (uint32_t)(lut_stub_block - lut_stub);
        block->stub[literal] = (uint8_t)(uint32_t)block; block->stub[literal + 1u] = (uint8_t)((uint32_t)block >> 8);
        block->stub[literal + 2u] = (uint8_t)((uint32_t)block >> 16); block->stub[literal + 3u] = (uint8_t)((uint32_t)block >> 24);
        block->magic = MAGIC_BLOCK;
        *(volatile uint32_t *)CELL_BLOCK = (uint32_t)block;
        *(volatile uint32_t *)CELL_MAGIC = MAGIC_CELL;
    }
    services->cache_clean(block, BLOCK_SIZE);
    code_sync((volatile uint8_t *)block->stub, sizeof block->stub);
    uint8_t patch[PATCH_BYTES];
    patch_bytes(block, patch);
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(cpsr));
    for (uint32_t i = PATCH_BYTES; i-- > 4u;) { view[i] = patch[i]; }       /* literal first, the jump last */
    for (uint32_t i = 0; i < 4u; i++) { view[i] = patch[i]; }
    code_sync(view, PATCH_BYTES);
    if (!(cpsr & 0x80u)) { __asm__ volatile("cpsie i"); }
    log_value("BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "INSTALLED: HOOK AT 100E271E" : "INSTALL FAILED: READ-BACK DIFFERS");
    return hooked(block) ? block : 0;
}

static int uninstall(lut_block_t *block)
{
    volatile uint8_t *view = code_view(TARGET);
    if (!view || !hooked(block)) { log_line("REMOVE: NO HOOK OF THIS BLOCK"); return 0; }
    block->replace = 0;
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(cpsr));
    for (uint32_t i = 0; i < PATCH_BYTES; i++) { view[i] = ORIGINAL[i]; }
    code_sync(view, PATCH_BYTES);
    if (!(cpsr & 0x80u)) { __asm__ volatile("cpsie i"); }
    int ok = same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES);
    log_line(ok ? "REMOVED: STOCK BYTES BACK" : "REMOVE FAILED: READ-BACK DIFFERS");
    return ok;
}

/* Replacement k = captured table k with the 103 words in reverse order (format unknown: a visibility test). */
static uint32_t make_reverse(lut_block_t *block)
{
    uint32_t made = 0;
    for (uint32_t k = 0; k < TABLES; k++) {
        const uint32_t *from = (const uint32_t *)(const void *)block->captured[k];
        uint32_t *to = (uint32_t *)(void *)block->replacement[k], any = 0;
        for (uint32_t i = 0; i < TABLE_BYTES / 4u; i++) { any |= from[i]; }
        if (!block->source[k] || !any) { block->substitute[k] = 0; continue; }
        for (uint32_t i = 0; i < TABLE_BYTES / 4u; i++) { to[i] = from[TABLE_BYTES / 4u - 1u - i]; }
        block->substitute[k] = (uint32_t)to;
        made++;
    }
    services->cache_clean(block, BLOCK_SIZE);
    return made;
}

static void log_block(const lut_block_t *block)
{
    char b[96], *o;
    o = put_s(b, "CALLS "); o = put_d(o, block->calls); o = put_s(o, " LOADS "); o = put_d(o, block->loads);
    o = put_s(o, " REPLACE "); put_d(o, block->replace);
    log_line(b);
    for (uint32_t k = 0; k < TABLES; k++) {
        const uint16_t *t = (const uint16_t *)(const void *)block->captured[k];
        o = put_s(b, "T"); o = put_d(o, k); o = put_s(o, " SRC "); o = put_x(o, block->source[k]); o = put_s(o, " :");
        for (uint32_t i = 0; i < 6u; i++) { o = put_s(o, " "); o = put_d(o, t[i]); }
        o = put_s(o, " ..");
        for (uint32_t i = 200u; i < 206u; i++) { o = put_s(o, " "); o = put_d(o, t[i]); }
        log_line(b);
    }
}

static z50_osd_save_t screen;
static int have_screen;
static void row_text(uint32_t row, const char *text, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, TEXT_COLUMNS, colour, paper); }
}

#define ITEMS 6u
enum { IT_INSTALL, IT_SAVE, IT_REVERSE, IT_STOCK, IT_REMOVE, IT_EXIT };
static const char *const ITEM_NAME[ITEMS] = { "INSTALL HOOK", "SAVE CAPTURE TO CARD", "TEST: REVERSE TABLES",
                                              "STOCK TABLES AGAIN", "REMOVE HOOK", "EXIT" };
static char status[32] = " READY";

static void draw(uint32_t cursor, const lut_block_t *block)
{
    char b[40], *o;
    o = put_s(b, hooked(block) ? " HOOK ON " : " HOOK OFF");
    if (block) { o = put_s(o, "  LOADS "); o = put_d(o, block->loads); o = put_s(o, block->replace ? " REPL" : ""); }
    row_text(1, b, dim);
    for (uint32_t i = 0; i < ITEMS; i++) {
        put_s(put_s(b, cursor == i ? ">" : " "), ITEM_NAME[i]);
        row_text(3u + i, b, cursor == i ? mark : ink);
    }
    row_text(10, " AFTER INSTALL: MENU, CHANGE", dim);
    row_text(11, " PICTURE CONTROL, RUN AGAIN", dim);
    row_text(13, status, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}

int32_t lutlab_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    int32_t ui[UI_TASK_COUNT];
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    dim = z50_yuv_pair(150, 150, 150);
    log_line("LUTLAB 1");
    lut_block_t *block = resident();
    log_value("RESIDENT BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "HOOK IS ON" : same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES)
                                                ? "HOOK IS OFF, STOCK BYTES" : "UNKNOWN BYTES AT 100E271E");
    if (block) { log_block(block); }
    log_save();

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " LUTLAB 1  VIDEO TONE TABLES", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " ARROWS MOVE  OK RUN  MENU EXIT", TEXT_COLUMNS, dim, paper);
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }
    uint32_t cursor = 0, held = 1;
    draw(cursor, block);
    for (;;) {
        if (*api->stop_request) { break; }
        uint32_t k = z50_keys(api);
        if (!k) { held = 0; api->tk_dly_tsk(20); continue; }
        if (held) { api->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { break; }
        if (k & Z50_UP) { cursor = cursor ? cursor - 1u : ITEMS - 1u; }
        if (k & Z50_DOWN) { cursor = (cursor + 1u) % ITEMS; }
        if (k & Z50_OK) {
            if (cursor == IT_INSTALL) {
                if (hooked(block)) { put_s(status, " ALREADY INSTALLED"); }
                else {
                    log_line("INSTALL");
                    log_save();                                  /* the log survives a hang in the next step */
                    lut_block_t *made = install();
                    if (made) { block = made; }
                    log_save();
                    put_s(status, made ? " INSTALLED" : " INSTALL REFUSED");
                }
            } else if (cursor == IT_SAVE) {
                if (!block) { put_s(status, " NOTHING TO SAVE"); }
                else {
                    log_block(block);
                    int ok = z50_save(api, "A:\\LUTLAB.BIN", block, BLOCK_SIZE);
                    log_line(ok ? "SAVED A:\\LUTLAB.BIN" : "SAVE FAILED");
                    log_save();
                    put_s(status, ok ? " SAVED LUTLAB.BIN" : " SAVE FAILED");
                }
            } else if (cursor == IT_REVERSE) {
                if (!hooked(block) || !block->loads) { put_s(status, " NEED HOOK AND A CAPTURE"); }
                else {
                    uint32_t made = make_reverse(block);
                    block->replace = made ? 1u : 0u;
                    log_value("REVERSE TABLES MADE", made);
                    log_save();
                    put_s(status, made ? " REVERSE ARMED" : " NO CAPTURED TABLE");
                }
            } else if (cursor == IT_STOCK) {
                if (block) { block->replace = 0; }
                log_line("REPLACE OFF");
                log_save();
                put_s(status, " STOCK TABLES");
            } else if (cursor == IT_REMOVE) {
                log_line("REMOVE");
                log_save();
                int ok = block && uninstall(block);
                log_save();
                put_s(status, ok ? " HOOK REMOVED" : " NOT REMOVED");
            } else { break; }
        }
        draw(cursor, block);
    }
    log_line("EXIT");
    log_save();
    if (have_screen) { z50_osd_restore(api, &screen); }
    ui_resume(ui);
    return 0x600d;
}
