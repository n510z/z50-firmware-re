/* SPDX-License-Identifier: GPL-3.0-or-later
 * LUTLAB 2: tone curves (Log, looks, your own .cube) for the video of the Nikon Z50 C2.60, chosen in a menu.
 * NKA application (Apps line, movie mode). Nothing is written to flash; switching the camera off removes all.
 *
 * How it works (docs/11-LUT-LOG-PLUGINS-RU.md, sections 9-12):
 * the firmware loads six tables (3 channels x 2 sets) into each of its two image processors through
 *     0x100e271e (handle, S)            S = six source pointers, 0 = leave that table alone
 * which is nothing but six calls of  0x10112a10 (handle, set, channel, source)  - a copy of 103 words into the
 * table memory 0x20383900 + set/channel + ([handle+4] << 18). [handle+4] is the processor, 0 or 1.
 *
 * LUTLAB 2 replaces the whole of 0x100e271e by a stub in a heap block that is never freed (a 10-byte jump at the
 * entry, the same patch LUTLAB 1 proved on the camera). The stub does what the function did and on the way
 *   - remembers the handle of each processor and counts its loads,
 *   - copies the stock tables into the block (the curve of the current Picture Control),
 *   - gives the loader the replacement table instead where the bit (processor * 6 + table) of `mask` is set.
 * It does not write into the firmware's own structures.
 *
 * TARGET chooses the mask: ALL, only processor 0 / 1, only set 0 / 1. If one processor (or one set) feeds the
 * screen and the other the encoder, one of these gives "normal picture on the screen, Log in the file".
 * Which one, the camera has to show: the menu shows the load counters of both processors.
 *
 * LIVE APPLY: after a choice the tables are also written at once with the firmware's own loader, so there is no
 * need to change Picture Control. Only a processor that the firmware itself has loaded since the hook was
 * installed is written (its block is known to be alive).
 *
 * Curves: the built-in ones (lut_builtin.h), A:\LUT\*.NKC, and A:\LUT\*.cube, which is converted in the camera
 * (lut_core.h) and saved next to the LUT as .NKC.
 *
 * 2.1 (after the first run on the camera, 2026-11-15):
 *   - the application is started from the camera menu, and under the menu there is no live view: a window in
 *     our screen shows black. HOTKEYS: BACKGROUND gives the screen and the keys back to the camera and stays
 *     running: DELETE (or OK held for 0.7 s) switches OFF -> the Log curves -> the chosen curve on live view,
 *     with the name shown for a moment. Choosing the Apps line of the menu again ends it.
 *   - the card lists long names (NAME.cube, not NAME~1.CUB): names up to 27 characters are taken.
 *   - A:\LUTLAB.TXT is kept between runs (the last 8 KiB) and every change is logged with the state of the hook.
 */
#include <stdint.h>
#include "z50_text.h"
#include "lut_core.h"
#include "lut_builtin.h"

#define TARGET      0x100e271eu
#define LOADER      0x10112a11u          /* (handle, set, channel, source), Thumb */
#define PROCESSORS  0xc180afc4u          /* literal 0x100e2760: handles of the two processors at +4 and +8 */
#define PATCH_BYTES 10u
#define CELL_MAGIC  0xd0395ef0u
#define CELL_BLOCK  0xd0395ef4u
#define MAGIC_CELL  0x3254554cu          /* 'LUT2' */
#define MAGIC_BLOCK 0x5232554cu          /* 'LU2R' */
#define TABLES      6u
#define TABLE_BYTES 0x19cu
#define TABLE_STEP  0x1a0u
#define BLOCK_SIZE  0x1500u
#define LOG_SIZE    0x4000u
#define LOG_KEEP    0x2000u          /* of the previous runs */
#define IO_BYTES    0x4000u
#define FILES_MAX   96u
#define FOLDER      "A:\\LUT\\"
#define NAME_BYTES  28u                  /* a file name of the card with its zero */

typedef struct {
    uint32_t magic;                      /* +0x00 */
    uint32_t mask;                       /* +0x04 stub: bit (processor * 6 + table) = give the replacement */
    uint32_t calls;                      /* +0x08 stub: every call of the function */
    uint32_t loads[2];                   /* +0x0c stub: calls with tables, per processor */
    uint32_t handle[2];                  /* +0x14 stub: handle of each processor */
    uint32_t source[TABLES];             /* +0x1c stub: source pointers of the last call */
    uint32_t have;                       /* +0x34 stub: bit k = captured[k] holds a stock table */
    uint32_t target;                     /* +0x38 menu: index of TARGET_MASK */
    uint32_t armed;                      /* +0x3c menu: replacement[] holds a curve */
    uint8_t stub[0x100];                 /* +0x40 */
    uint8_t captured[TABLES][TABLE_STEP];    /* +0x140 */
    uint8_t replacement[TABLES][TABLE_STEP]; /* +0xb00 */
    char name[NAME_BYTES];               /* +0x14c0 menu: name of the armed curve */
    uint32_t live;                       /* +0x14dc menu: LIVE APPLY */
} lut_block_t;

static const uint8_t ORIGINAL[PATCH_BYTES] = { 0x70, 0xb5, 0x0c, 0x00, 0x05, 0x46, 0x38, 0xd0, 0x23, 0x68 };
static const uint8_t JUMP[6] = { 0xdf, 0xf8, 0x04, 0xf0, 0x00, 0xbf };       /* ldr.w pc, [pc, #4]; nop */

#define TARGETS 5u
static const uint16_t TARGET_MASK[TARGETS] = { 0xfff, 0x03f, 0xfc0, 0x555, 0xaaa };
static const char *const TARGET_NAME[TARGETS] = { "ALL", "IMP0", "IMP1", "SET0", "SET1" };

/* The stub: the whole of 0x100e271e (r0 = handle, r1 = S). Position independent, copied into the block. */
extern const uint8_t lut_stub[], lut_stub_block[], lut_stub_end[];
__asm__(
    ".syntax unified\n"
    ".thumb\n"
    ".text\n"
    ".align 2\n"
    ".global lut_stub\n"
    "lut_stub:\n"
    "    push  {r3-r7, lr}\n"                 /* [sp] = the mask bits of this processor */
    "    ldr   r7, lut_stub_block\n"
    "    ldr   r2, [r7, #8]\n"
    "    adds  r2, #1\n"
    "    str   r2, [r7, #8]\n"
    "    mov   r5, r0\n"
    "    movs  r4, r1\n"
    "    beq   9f\n"
    "    movs  r0, #0\n"
    "    ldrb  r6, [r5, #4]\n"
    "    cmp   r6, #1\n"
    "    bhi   1f\n"                          /* an unknown processor: stock tables, no bookkeeping */
    "    add   r2, r7, r6, lsl #2\n"
    "    str   r5, [r2, #0x14]\n"
    "    ldr   r3, [r2, #0xc]\n"
    "    adds  r3, #1\n"
    "    str   r3, [r2, #0xc]\n"
    "    ldr   r0, [r7, #4]\n"
    "    movs  r3, #6\n"
    "    mul   r3, r3, r6\n"
    "    lsrs  r0, r3\n"
    "1:  str   r0, [sp]\n"
    "    movs  r6, #0\n"
    "2:  ldr   r3, [r4, r6, lsl #2]\n"        /* r3 = source of table r6 */
    "    add   r2, r7, r6, lsl #2\n"
    "    str   r3, [r2, #0x1c]\n"
    "    cmp   r3, #0\n"
    "    beq   5f\n"
    "    mov   r2, #0x1a0\n"
    "    mul   r2, r2, r6\n"
    "    add   r2, r2, r7\n"
    "    add   r2, r2, #0x140\n"              /* r2 = captured[r6] */
    "    add   r1, r2, #0x9c0\n"              /* r1 = replacement[r6] */
    "    cmp   r3, r1\n"
    "    beq   4f\n"                          /* our own table comes back: load it, do not capture it */
    "    movs  r0, #0\n"
    "3:  ldr   ip, [r3, r0]\n"
    "    str   ip, [r2, r0]\n"
    "    adds  r0, #4\n"
    "    cmp   r0, #0x19c\n"
    "    blo   3b\n"
    "    ldr   r0, [r7, #0x34]\n"
    "    movs  r2, #1\n"
    "    lsls  r2, r6\n"
    "    orrs  r0, r2\n"
    "    str   r0, [r7, #0x34]\n"
    "    ldr   r0, [sp]\n"
    "    lsrs  r0, r6\n"
    "    lsls  r0, r0, #31\n"
    "    beq   4f\n"
    "    mov   r3, r1\n"
    "4:  mov   r0, r5\n"
    "    and   r1, r6, #1\n"                  /* set */
    "    lsrs  r2, r6, #1\n"                  /* channel */
    "    ldr   ip, lut_stub_loader\n"
    "    blx   ip\n"
    "5:  adds  r6, #1\n"
    "    cmp   r6, #6\n"
    "    blo   2b\n"
    "9:  pop   {r3-r7, pc}\n"
    "    .align 2\n"
    ".global lut_stub_block\n"
    "lut_stub_block:  .word 0\n"
    "lut_stub_loader: .word 0x10112a11\n"
    "    .word 0x32425453\n"                  /* 'STB2': the test finds the stub by it */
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
static void put_n(char *o, const char *s, uint32_t room)
{
    uint32_t i = 0;
    for (; i + 1u < room && s[i]; i++) { o[i] = s[i]; }
    o[i] = 0;
}
static int equal(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}
static void log_line(const char *s)
{
    if (log_used > LOG_SIZE - 200u) {                                 /* full: the newer half stays */
        uint32_t from = log_used / 2u;
        while (from < log_used && log_text[from - 1u] != '\n') { from++; }
        for (uint32_t i = from; i < log_used; i++) { log_text[i - from] = log_text[i]; }
        log_used -= from;
    }
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static void log_save(void) { z50_save(services, "A:\\LUTLAB.TXT", log_text, log_used); }
static void log_value(const char *name, uint32_t v) { char b[64]; put_x(put_s(put_s(b, name), " "), v); log_line(b); }
static void log_two(const char *a, const char *b) { char t[96]; put_n(put_s(t, a), b, 56); log_line(t); }

/* ---------------------------------------------------------------- the hook */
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
    for (uint32_t i = 0; i < 6u; i++) { out[i] = JUMP[i]; }          /* the literal is at +6 */
    out[6] = (uint8_t)entry; out[7] = (uint8_t)(entry >> 8); out[8] = (uint8_t)(entry >> 16); out[9] = (uint8_t)(entry >> 24);
}
static int heap_pointer(uint32_t p) { return p >= 0xc0000000u && p < 0xd0000000u && !(p & 3u); }

/* The resident block of an earlier run, 0 when there is none (the cells hold garbage after power-on). */
static lut_block_t *resident(void)
{
    if (*(volatile uint32_t *)CELL_MAGIC != MAGIC_CELL) { return 0; }
    uint32_t p = *(volatile uint32_t *)CELL_BLOCK;
    if (!heap_pointer(p)) { return 0; }
    lut_block_t *block = (lut_block_t *)p;
    return block->magic == MAGIC_BLOCK ? block : 0;
}
static int stock_code(void) { return same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES); }
static int jump_code(void) { return same((const volatile uint8_t *)TARGET, JUMP, sizeof JUMP); }
static int hooked(const lut_block_t *block)
{
    uint8_t want[PATCH_BYTES];
    if (!block) { return 0; }
    patch_bytes(block, want);
    return same((const volatile uint8_t *)TARGET, want, PATCH_BYTES);
}
static void code_write(volatile uint8_t *view, const uint8_t *bytes)
{
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(cpsr));
    for (uint32_t i = PATCH_BYTES; i-- > 4u;) { view[i] = bytes[i]; }       /* the literal first, the jump last */
    for (uint32_t i = 0; i < 4u; i++) { view[i] = bytes[i]; }
    code_sync(view, PATCH_BYTES);
    if (!(cpsr & 0x80u)) { __asm__ volatile("cpsie i"); }
}

static lut_block_t *install(void)
{
    volatile uint8_t *view = code_view(TARGET);
    log_value("CODE VIEW", (uint32_t)view);
    if (!view) { log_line("INSTALL REFUSED: NO WRITABLE MAPPING OF THE CODE"); return 0; }
    if (!stock_code() || !same(view, ORIGINAL, PATCH_BYTES)) {
        log_line("INSTALL REFUSED: THE 10 BYTES AT 100E271E ARE NOT THE STOCK ONES");
        return 0;
    }
    lut_block_t *block = resident();
    if (!block) {
        uint32_t size = (uint32_t)(lut_stub_end - lut_stub), literal = (uint32_t)(lut_stub_block - lut_stub);
        if (size > sizeof block->stub) { log_line("INSTALL REFUSED: STUB TOO LONG"); return 0; }
        block = services->malloc(BLOCK_SIZE, 0);
        if (!block || !heap_pointer((uint32_t)block)) { log_line("INSTALL REFUSED: NO MEMORY"); return 0; }
        services->bzero(block, BLOCK_SIZE);
        const uint8_t *code = (const uint8_t *)((uint32_t)lut_stub & ~1u);
        for (uint32_t i = 0; i < size; i++) { block->stub[i] = code[i]; }
        for (uint32_t i = 0; i < 4u; i++) { block->stub[literal + i] = (uint8_t)((uint32_t)block >> (i * 8u)); }
        block->live = 1;
        put_s(block->name, "OFF");
        block->magic = MAGIC_BLOCK;
        *(volatile uint32_t *)CELL_BLOCK = (uint32_t)block;
        *(volatile uint32_t *)CELL_MAGIC = MAGIC_CELL;
    }
    services->cache_clean(block, BLOCK_SIZE);
    code_sync((volatile uint8_t *)block->stub, sizeof block->stub);
    uint8_t patch[PATCH_BYTES];
    patch_bytes(block, patch);
    code_write(view, patch);
    log_value("BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "INSTALLED: HOOK AT 100E271E" : "INSTALL FAILED: READ-BACK DIFFERS");
    return hooked(block) ? block : 0;
}

/* Stock bytes back. Also removes the hook of LUTLAB 1 (the same jump to another block). */
static int uninstall(lut_block_t *block)
{
    volatile uint8_t *view = code_view(TARGET);
    if (!view || !jump_code()) { log_line("REMOVE: NO HOOK"); return 0; }
    if (block) { block->mask = 0; }
    code_write(view, ORIGINAL);
    log_line(stock_code() ? "REMOVED: STOCK BYTES BACK" : "REMOVE FAILED: READ-BACK DIFFERS");
    return stock_code();
}

/* ---------------------------------------------------------------- curves */
static uint16_t work[3][LUT_WORDS];      /* the curve being prepared: R, G, B */
static cube_t cube;
static uint8_t *io;                      /* heap buffer for the card */

static void arm(lut_block_t *block, const char *name)
{
    block->mask = 0;
    for (uint32_t k = 0; k < TABLES; k++) {
        uint16_t *to = (uint16_t *)(void *)block->replacement[k];
        for (uint32_t i = 0; i < LUT_WORDS; i++) { to[i] = work[k >> 1][i]; }
    }
    services->cache_clean(block, BLOCK_SIZE);
    put_n(block->name, name, sizeof block->name);
    block->armed = 1;
    block->mask = TARGET_MASK[block->target];
}

/* Write the tables now with the firmware's loader: the replacement where the mask says so, else the captured
 * stock one. -> number of processors written (a processor the firmware has not loaded yet is left alone). */
static uint32_t apply_live(const lut_block_t *block)
{
    void (*load)(uint32_t, uint32_t, uint32_t, const void *) = (void (*)(uint32_t, uint32_t, uint32_t, const void *))LOADER;
    uint32_t done = 0;
    for (uint32_t p = 0; p < 2u; p++) {
        uint32_t handle = block->handle[p];
        if (!block->loads[p] || !heap_pointer(handle) || ((const volatile uint8_t *)handle)[4] != p
            || (handle != ((const volatile uint32_t *)PROCESSORS)[1] && handle != ((const volatile uint32_t *)PROCESSORS)[2])) {
            continue;                                                /* not one of the firmware's two objects */
        }
        for (uint32_t k = 0; k < TABLES; k++) {
            const void *source = (block->mask >> (p * 6u + k)) & 1u ? block->replacement[k]
                               : (block->have >> k) & 1u ? block->captured[k] : 0;
            if (source) { load(handle, k & 1u, k >> 1, source); }
        }
        done++;
    }
    return done;
}

static void log_state(const lut_block_t *block)
{
    char b[160], *o = put_s(b, "  STATE MASK ");
    const volatile uint32_t *g = (const volatile uint32_t *)PROCESSORS;
    o = put_x(o, block->mask); o = put_s(o, " CALLS "); o = put_d(o, block->calls);
    o = put_s(o, " LOADS "); o = put_d(o, block->loads[0]); o = put_s(o, "/"); o = put_d(o, block->loads[1]);
    o = put_s(o, " HAVE "); o = put_d(o, block->have); o = put_s(o, " H "); o = put_x(o, block->handle[0]);
    o = put_s(o, " "); o = put_x(o, block->handle[1]); o = put_s(o, " G "); o = put_x(o, g[1]); o = put_s(o, " "); put_x(o, g[2]);
    log_line(b);
}

static void builtin_curve(uint32_t index)
{
    for (uint32_t ch = 0; ch < 3u; ch++) {
        const uint16_t *from = BUILTIN_CURVE[BUILTIN_ROW[index][ch]];
        for (uint32_t i = 0; i < LUT_KNOTS; i++) { work[ch][i] = from[i]; }
        work[ch][LUT_KNOTS] = 0;
    }
}

#define PATH_BYTES 48u
static uint32_t base_length(const char *name);
static void path_of(char *out, const char *name, const char *extension)
{
    char *o = put_s(out, FOLDER);
    uint32_t n = extension ? base_length(name) : NAME_BYTES;
    for (uint32_t i = 0; i < n && name[i]; i++) { *o++ = name[i]; }
    *o = 0;
    if (extension) { put_s(o, extension); }
}

static int nkc_load(const char *path)
{
    z50_file_t f;
    if (!z50_open_read(services, &f, path)) { return 0; }
    uint32_t got = z50_read(services, &f, io, NKC_BYTES + 4u);
    services->file_close(&f);
    if (!nkc_valid(io, got)) { return 0; }
    nkc_unpack(io, work);
    return 1;
}

static void progress(const char *text, uint32_t value);

/* A .cube of the card -> work[] and NAME.NKC next to it. 1 = converted (saved or not is in *saved). */
static int cube_convert(const lut_block_t *block, const char *name, uint32_t size, int *saved)
{
    char path[PATH_BYTES];
    z50_file_t f;
    uint32_t total = 0, got;
    path_of(path, name, 0);
    if (!z50_open_read(services, &f, path)) { log_two("CUBE: CANNOT OPEN ", path); return 0; }
    cube_begin(&cube);
    do {
        got = z50_read(services, &f, io, IO_BYTES);
        cube_feed(&cube, io, got);
        total += got;
        progress(" READING ", size ? total / ((size + 99u) / 100u) : 0);
    } while (got == IO_BYTES && !*services->stop_request);
    services->file_close(&f);
    int complete = cube_end(&cube);
    char b[128], *o = put_s(b, "CUBE "); o = put_s(o, name); o = put_s(o, cube.kind == 3u ? " 3D " : " 1D "); o = put_d(o, cube.size);
    o = put_s(o, " ROWS "); o = put_d(o, cube.row); o = put_s(o, " KEPT "); o = put_d(o, cube.kept);
    o = put_s(o, " BAD "); put_d(o, cube.bad);
    log_line(b);
    if (!complete) { log_line("CUBE: NOT A COMPLETE LUT"); return 0; }
    const uint16_t *stock[3];
    for (uint32_t ch = 0; ch < 3u; ch++) {
        stock[ch] = block && ((block->have >> (ch * 2u)) & 1u) ? (const uint16_t *)(const void *)block->captured[ch * 2u]
                                                               : BUILTIN_CURVE[0];
    }
    cube_tables(&cube, stock, work);
    nkc_pack(io, name, work);
    path_of(path, name, ".NKC");
    *saved = z50_save(services, path, io, NKC_BYTES);
    log_two(*saved ? "SAVED " : "NOT SAVED ", path);
    return 1;
}

/* ---------------------------------------------------------------- the list of the card */
typedef struct { char name[NAME_BYTES]; uint8_t cube; uint32_t size; } card_file_t;
static card_file_t files[FILES_MAX];
static volatile uint32_t file_count, files_skipped;

static char capital(char c) { return c >= 'a' && c <= 'z' ? (char)(c - 32) : c; }
static uint32_t base_length(const char *name)                         /* up to the last dot */
{
    uint32_t n = 0, dot = 0;
    for (; name[n]; n++) { if (name[n] == '.') { dot = n; } }
    return dot ? dot : n;
}
static int same_base(const char *a, const char *b)
{
    uint32_t n = base_length(a);
    if (n != base_length(b)) { return 0; }
    for (uint32_t i = 0; i < n; i++) { if (a[i] != b[i]) { return 0; } }
    return 1;
}
static int32_t found(const uint8_t *entry)                           /* runs in the file service task */
{
    uint32_t n = 0, dot = 0, count = file_count;
    char e[5] = { 0, 0, 0, 0, 0 };
    while (n < 0x200u && entry[n]) { if (entry[n] == '.') { dot = n; } n++; }
    if ((entry[Z50_ENTRY_ATTRIBUTES] & 0x10u) || count >= FILES_MAX || !dot || n - dot < 4u || n - dot > 5u) { return 0; }
    for (uint32_t i = dot + 1u; i < n; i++) { e[i - dot - 1u] = capital((char)entry[i]); }
    int is_cube = e[0] == 'C' && e[1] == 'U' && e[2] == 'B' && (!e[3] || e[3] == 'E');       /* .CUB (8.3) or .cube */
    if (!is_cube && !(e[0] == 'N' && e[1] == 'K' && e[2] == 'C' && !e[3])) { return 0; }
    if (n >= NAME_BYTES) { files_skipped++; return 0; }                /* too long for the menu */
    for (uint32_t i = 0; i < n; i++) { if (entry[i] < 0x20u || entry[i] > 0x7eu) { files_skipped++; return 0; } }
    for (uint32_t i = 0; i < n; i++) { files[count].name[i] = capital((char)entry[i]); }
    files[count].name[n] = 0;
    files[count].cube = (uint8_t)is_cube;
    files[count].size = (uint32_t)entry[Z50_ENTRY_SIZE] | (uint32_t)entry[Z50_ENTRY_SIZE + 1u] << 8
                      | (uint32_t)entry[Z50_ENTRY_SIZE + 2u] << 16 | (uint32_t)entry[Z50_ENTRY_SIZE + 3u] << 24;
    file_count = count + 1u;
    return 0;
}
static int before(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return (uint8_t)*a < (uint8_t)*b;
}
/* Hidden: a curve file that is built in, and the .NKC made from a .cube of the same name (the .cube is shown). */
static int hidden(uint32_t i)
{
    if (files[i].cube) { return 0; }
    if (same_base(files[i].name, "STOCK")) { return 1; }
    for (uint32_t k = 0; k < BUILTIN_COUNT; k++) { if (same_base(files[i].name, BUILTIN_NAME[k])) { return 1; } }
    for (uint32_t k = 0; k < file_count; k++) { if (files[k].cube && same_base(files[i].name, files[k].name)) { return 1; } }
    return 0;
}
static int has_nkc(const char *cube_name)
{
    for (uint32_t k = 0; k < file_count; k++) { if (!files[k].cube && same_base(files[k].name, cube_name)) { return 1; } }
    return 0;
}
static void scan(void)
{
    file_count = files_skipped = 0;
    z50_list(FOLDER, found);
    for (uint32_t i = 1; i < file_count; i++) {                      /* by name */
        card_file_t moved = files[i];
        uint32_t k = i;
        for (; k && before(moved.name, files[k - 1u].name); k--) { files[k] = files[k - 1u]; }
        files[k] = moved;
    }
}

/* ---------------------------------------------------------------- the menu */
enum { E_TARGET, E_LIVE, E_BACKGROUND, E_OFF, E_BUILTIN, E_FILE, E_CONVERT, E_SAVE, E_REMOVE, E_EXIT };
typedef struct { uint8_t kind, index; } entry_t;
#define ENTRIES_MAX (4u + BUILTIN_COUNT + FILES_MAX + 4u)
static entry_t entries[ENTRIES_MAX];
static uint32_t entry_count;
#define LIST_TOP   3u
#define LIST_ROWS  10u
#define LIST_WIDTH TEXT_COLUMNS

static z50_osd_save_t screen;
static int have_screen;
static char status[40] = " READY";
static lut_block_t *block;
static uint32_t menu_target, menu_live = 1;                          /* used while there is no block */

static void add_entry(uint32_t kind, uint32_t index)
{
    if (entry_count < ENTRIES_MAX) { entries[entry_count].kind = (uint8_t)kind; entries[entry_count].index = (uint8_t)index; entry_count++; }
}
static void build_entries(void)
{
    entry_count = 0;
    add_entry(E_TARGET, 0); add_entry(E_LIVE, 0); add_entry(E_BACKGROUND, 0); add_entry(E_OFF, 0);
    for (uint32_t i = 0; i < BUILTIN_COUNT; i++) { add_entry(E_BUILTIN, i); }
    for (uint32_t i = 0; i < file_count; i++) { if (!hidden(i)) { add_entry(E_FILE, i); } }
    add_entry(E_CONVERT, 0); add_entry(E_SAVE, 0); add_entry(E_REMOVE, 0); add_entry(E_EXIT, 0);
}
static const char *entry_name(const entry_t *e)
{
    return e->kind == E_BUILTIN ? BUILTIN_NAME[e->index] : e->kind == E_FILE ? files[e->index].name : "OFF";
}
static void row_text(uint32_t row, const char *text, uint32_t width, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, width, colour, paper); }
}
static void draw(uint32_t cursor)
{
    static uint32_t first;
    char b[48], *o;
    uint32_t target = block ? block->target : menu_target, live = block ? block->live : menu_live;
    o = put_s(b, hooked(block) ? " HOOK ON " : jump_code() ? " OLD HOOK" : " HOOK OFF");
    if (block) { o = put_s(o, " IMP0:"); o = put_d(o, block->loads[0]); o = put_s(o, " IMP1:"); o = put_d(o, block->loads[1]); }
    row_text(1, b, TEXT_COLUMNS, dim);
    o = put_s(b, " NOW: "); o = put_s(o, block && block->armed && hooked(block) ? block->name : "OFF");
    o = put_s(o, " > "); put_s(o, TARGET_NAME[target]);
    row_text(2, b, TEXT_COLUMNS, mark);
    if (cursor < first) { first = cursor; }
    if (cursor >= first + LIST_ROWS) { first = cursor + 1u - LIST_ROWS; }
    for (uint32_t r = 0; r < LIST_ROWS; r++) {
        uint32_t i = first + r;
        b[0] = 0;
        if (i < entry_count) {
            const entry_t *e = &entries[i];
            o = put_s(b, cursor == i ? ">" : " ");
            switch (e->kind) {
            case E_TARGET: o = put_s(o, "TARGET: "); put_s(o, TARGET_NAME[target]); break;
            case E_LIVE: put_s(o, live ? "LIVE APPLY: ON" : "LIVE APPLY: OFF"); break;
            case E_BACKGROUND: put_s(o, "HOTKEYS: BACKGROUND"); break;
            case E_OFF: put_s(o, "OFF: STOCK CURVE"); break;
            case E_BUILTIN: o = put_s(o, BUILTIN_NAME[e->index]); if (e->index < BUILTIN_LOGS) { put_s(o, "  LOG"); } break;
            case E_FILE: put_s(o, files[e->index].name); break;
            case E_CONVERT: put_s(o, "CONVERT ALL .CUBE"); break;
            case E_SAVE: put_s(o, "SAVE CAPTURE"); break;
            case E_REMOVE: put_s(o, "REMOVE HOOK"); break;
            default: put_s(o, "EXIT"); break;
            }
        }
        int active = i < entry_count && block && block->armed && hooked(block)
                     && (entries[i].kind == E_BUILTIN || entries[i].kind == E_FILE) && same_base(entry_name(&entries[i]), block->name);
        row_text(LIST_TOP + r, b, LIST_WIDTH, cursor == i ? mark : active ? z50_yuv_pair(90, 255, 120) : ink);
    }
    row_text(13, status, TEXT_COLUMNS, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}
static void progress(const char *text, uint32_t value)
{
    char b[40], *o = put_s(b, text);
    o = put_d(o, value > 100u ? 100u : value); put_s(o, "%");
    row_text(13, b, TEXT_COLUMNS, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}

/* ---------------------------------------------------------------- settings on the card */
typedef struct { uint32_t magic, target, live; char name[NAME_BYTES]; } config_t;
#define CONFIG_MAGIC 0x3346434cu         /* 'LCF3' */
#define CONFIG_PATH  FOLDER "LUTLAB.CFG"
static config_t config;

static void config_read(void)
{
    z50_file_t f;
    config.magic = 0;
    if (!z50_open_read(services, &f, CONFIG_PATH)) { return; }
    if (z50_read(services, &f, io, sizeof config + 4u) == sizeof config) {
        services->memcpy(&config, io, sizeof config);
        config.name[sizeof config.name - 1u] = 0;
        if (config.magic != CONFIG_MAGIC || config.target >= TARGETS || config.live > 1u) { config.magic = 0; }
    }
    services->file_close(&f);
}
static void config_save(void)
{
    config.magic = CONFIG_MAGIC;
    config.target = block ? block->target : menu_target;
    config.live = block ? block->live : menu_live;
    put_n(config.name, block && block->armed ? block->name : "OFF", sizeof config.name);
    services->memcpy(io, &config, sizeof config);
    z50_save(services, CONFIG_PATH, io, sizeof config);
}

/* ---------------------------------------------------------------- actions */
static int need_hook(void)
{
    if (hooked(block)) { return 1; }
    if (jump_code()) { put_s(status, " OLD HOOK: REMOVE HOOK FIRST"); return 0; }
    log_line("INSTALL");
    log_save();                                                      /* the log survives a hang in the next step */
    lut_block_t *made = install();
    log_save();
    if (!made) { put_s(status, " HOOK REFUSED, SEE LUTLAB.TXT"); return 0; }
    block = made;
    block->target = menu_target;
    block->live = menu_live;
    return 1;
}
/* After a change of curve, target or OFF: tell what happens next. */
static void applied(const char *what)
{
    uint32_t done = block->live ? apply_live(block) : 0;
    char *o = status;
    put_s(status, " ");
    put_n(status + 1, what, 14);
    while (*o) { o++; }
    put_s(o, done == 2u ? ": ON, IMP0+IMP1" : done ? ": ON, ONE IMP" : ": CHANGE PIC.CTRL");
    char b[112]; o = put_s(b, "CURVE "); o = put_s(o, block->armed ? block->name : "OFF"); o = put_s(o, " TARGET ");
    o = put_s(o, TARGET_NAME[block->target]); o = put_s(o, block->live ? " LIVE ON, WRITTEN " : " LIVE OFF, WRITTEN "); put_d(o, done);
    log_line(b);
    log_state(block);
    config_save();
    log_save();
}
static void choose(const entry_t *e)
{
    char path[PATH_BYTES];
    const char *name = entry_name(e);
    if (e->kind == E_BUILTIN) {
        builtin_curve(e->index);
    } else if (!files[e->index].cube) {
        path_of(path, name, 0);
        if (!nkc_load(path)) { put_s(status, " BAD .NKC FILE"); return; }
    } else {
        int saved = 0;
        path_of(path, name, ".NKC");
        if (!(has_nkc(name) && nkc_load(path)) && !cube_convert(block, name, files[e->index].size, &saved)) {
            put_s(status, " CANNOT READ THIS .CUBE");
            log_save();
            return;
        }
    }
    if (!need_hook()) { return; }
    arm(block, name);
    applied(name);
}
static void turn_off(void)
{
    if (block) {
        block->mask = 0;
        block->armed = 0;
        put_s(block->name, "OFF");
        if (hooked(block)) { applied("OFF"); return; }
    }
    put_s(status, " OFF");
}

/* A name on the top row of the camera's own screen for a moment. */
static z50_osd_t label_screen;
static uint8_t *label_copy;
static void label_off(void)
{
    z50_osd_t now;
    if (!label_copy) { return; }
    uint32_t color = (uint32_t)label_screen.color_stride * TEXT_CELL_H, alpha = (uint32_t)label_screen.alpha_stride * TEXT_CELL_H;
    if (z50_osd(services, &now) && now.color == label_screen.color && now.alpha == label_screen.alpha) {
        services->memcpy(label_screen.color, label_copy, color);
        services->memcpy(label_screen.alpha, label_copy + color, alpha);
        services->cache_clean(label_screen.color, color);
        services->cache_clean(label_screen.alpha, alpha);
    }
    services->free(label_copy);
    label_copy = 0;
}
static void label_on(const char *text)
{
    char b[40];
    label_off();
    if (!z50_osd(services, &label_screen)) { return; }
    uint32_t color = (uint32_t)label_screen.color_stride * TEXT_CELL_H, alpha = (uint32_t)label_screen.alpha_stride * TEXT_CELL_H;
    label_copy = services->malloc(color + alpha, 0);
    if (!label_copy) { return; }
    services->memcpy(label_copy, label_screen.color, color);
    services->memcpy(label_copy + color, label_screen.alpha, alpha);
    put_n(put_s(b, " LUT: "), text, 30);
    text_line(&label_screen, 0, 0, b, TEXT_COLUMNS, paper, mark);
    for (uint32_t y = 0; y < TEXT_CELL_H; y++) {
        uint8_t *a = label_screen.alpha + y * label_screen.alpha_stride;
        for (uint32_t x = 0; x < label_screen.w; x++) { a[x] = 255; }
    }
    services->cache_clean(label_screen.color, color);
    services->cache_clean(label_screen.alpha, alpha);
}

static void choose(const entry_t *e);

/* The camera has its screen and keys back; we stay and switch curves on live view.
 * DELETE, or OK held for 0.7 s: the next of OFF, the Log curves, the curve chosen in the menu.
 * Ends when the loader asks (the Apps line of the menu chosen again). */
static void background(uint32_t chosen)
{
    uint32_t ring[2u + BUILTIN_LOGS], count = 0, at = 0;
    ring[count++] = ~0u;                                             /* OFF */
    for (uint32_t i = 0; i < entry_count; i++) {
        if (entries[i].kind == E_BUILTIN && entries[i].index < BUILTIN_LOGS) { ring[count++] = i; }
    }
    if (chosen < entry_count && !(entries[chosen].kind == E_BUILTIN && entries[chosen].index < BUILTIN_LOGS)) { ring[count++] = chosen; }
    for (uint32_t i = 1; i < count; i++) {
        if (block && block->armed && same_base(entry_name(&entries[ring[i]]), block->name)) { at = i; }
    }
    log_line("BACKGROUND: DELETE OR LONG OK = NEXT CURVE");
    log_save();
    uint32_t held = ~0u, ok_since = 0, label_until = 0, switches = 0;
    label_on(block && block->armed ? block->name : "OFF");
    label_until = z50_ms() + 2500u;
    while (!*services->stop_request) {
        uint32_t k = z50_keys(services), now = z50_ms(), down = k & ~held, next = (down & Z50_DELETE) != 0;
        if (!(k & Z50_OK)) { ok_since = 0; }
        else if (down & Z50_OK) { ok_since = now | 1u; }
        else if (ok_since && now - ok_since > 700u) { next = 1; ok_since = 0; }
        held = k;
        if (next) {
            at = (at + 1u) % count;
            if (ring[at] == ~0u) { turn_off(); } else { choose(&entries[ring[at]]); }
            label_on(ring[at] == ~0u ? "OFF" : status + 1);          /* the status says what happened */
            label_until = now + 1800u;
            switches++;
        }
        if (label_copy && (int32_t)(now - label_until) > 0) { label_off(); }
        services->tk_dly_tsk(30);
    }
    label_off();
    log_value("BACKGROUND END, SWITCHES", switches);
}

static void convert_all(void)
{
    uint32_t cubes = 0, made = 0;
    for (uint32_t i = 0; i < file_count && !*services->stop_request; i++) {
        int saved = 0;
        if (!files[i].cube) { continue; }
        cubes++;
        if (cube_convert(block, files[i].name, files[i].size, &saved) && saved) { made++; }
    }
    char *o = put_s(status, " CONVERTED "); o = put_d(o, made); o = put_s(o, " OF "); put_d(o, cubes);
    log_line(status);
    log_save();
    uint32_t keep = file_count;                                      /* the new .NKC files: list again */
    scan();
    if (!file_count && keep) { log_line("RESCAN EMPTY"); }
    build_entries();
}
static void save_capture(void)
{
    if (!block) { put_s(status, " NOTHING TO SAVE"); return; }
    char b[96], *o;
    o = put_s(b, "CALLS "); o = put_d(o, block->calls); o = put_s(o, " LOADS "); o = put_d(o, block->loads[0]); o = put_s(o, " ");
    o = put_d(o, block->loads[1]); o = put_s(o, " MASK "); o = put_x(o, block->mask); o = put_s(o, " HAVE "); put_x(o, block->have);
    log_line(b);
    log_value("HANDLE0", block->handle[0]);
    log_value("HANDLE1", block->handle[1]);
    for (uint32_t k = 0; k < TABLES; k++) {
        const uint16_t *t = (const uint16_t *)(const void *)block->captured[k];
        o = put_s(b, "T"); o = put_d(o, k); o = put_s(o, " SRC "); o = put_x(o, block->source[k]); o = put_s(o, " :");
        for (uint32_t i = 0; i < 5u; i++) { o = put_s(o, " "); o = put_d(o, t[i]); }
        o = put_s(o, " .. "); o = put_d(o, t[100]); o = put_s(o, " .. "); put_d(o, t[204]);
        log_line(b);
    }
    int ok = z50_save(services, "A:\\LUTLAB.BIN", block, BLOCK_SIZE);
    if (ok && block->have) {                                         /* the curve of this Picture Control as a file */
        for (uint32_t ch = 0; ch < 3u; ch++) {
            const uint16_t *t = (const uint16_t *)(const void *)block->captured[ch * 2u];
            for (uint32_t i = 0; i < LUT_WORDS; i++) { work[ch][i] = i < LUT_KNOTS ? t[i] : 0; }
        }
        nkc_pack(io, "CAPTURE", work);
        z50_save(services, FOLDER "CAPTURE.NKC", io, NKC_BYTES);
    }
    log_line(ok ? "SAVED A:\\LUTLAB.BIN" : "SAVE FAILED");
    log_save();
    put_s(status, ok ? " SAVED LUTLAB.BIN" : " SAVE FAILED");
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
    io = api->malloc(IO_BYTES, 0);
    if (!io) { return -2; }
    {                                                                /* the log of the previous runs */
        z50_file_t f;
        if (z50_open_read(api, &f, "A:\\LUTLAB.TXT")) {
            uint32_t got = z50_read(api, &f, io, IO_BYTES), from = got > LOG_KEEP ? got - LOG_KEEP : 0;
            api->file_close(&f);
            while (from && from < got && io[from - 1u] != '\n') { from++; }
            for (uint32_t i = from; i < got; i++) { log_text[log_used++] = (char)io[i]; }
        }
    }
    log_line("==== LUTLAB 2.1");
    block = resident();
    log_value("RESIDENT BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "HOOK IS ON" : stock_code() ? "HOOK IS OFF, STOCK BYTES" : jump_code() ? "ANOTHER HOOK (LUTLAB 1?)"
                                                                                                    : "UNKNOWN BYTES AT 100E271E");
    config_read();
    if (config.magic) { menu_target = config.target; menu_live = config.live; }
    if (block) { menu_target = block->target < TARGETS ? block->target : 0; menu_live = block->live; block->target = menu_target; }
    scan();
    build_entries();
    log_value("CARD FILES", file_count);
    if (files_skipped) { log_value("NAMES TOO LONG OR NOT ASCII", files_skipped); }
    if (block) { log_state(block); }
    log_save();

    uint32_t cursor = 3;                                             /* OFF */
    const char *last = block && block->armed ? block->name : config.magic ? config.name : "";
    for (uint32_t i = 0; i < entry_count; i++) {
        if ((entries[i].kind == E_BUILTIN || entries[i].kind == E_FILE) && same_base(entry_name(&entries[i]), last)) { cursor = i; }
    }

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " LUTLAB 2.1  VIDEO CURVES", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " UP/DOWN  OK  </> TARGET  MENU", TEXT_COLUMNS, dim, paper);
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }
    uint32_t held = ~0u, since = z50_ms(), repeat = 0, in_background = 0, chosen = ~0u;
    for (uint32_t i = 0; i < entry_count; i++) { if (cursor == i && (entries[i].kind == E_BUILTIN || entries[i].kind == E_FILE)) { chosen = i; } }
    draw(cursor);
    for (;;) {
        if (*api->stop_request) { break; }
        uint32_t k = z50_keys(api), now = z50_ms(), down = k & ~held;
        if (k != held) { since = now; repeat = 0; }
        held = k;
        if ((k & (Z50_UP | Z50_DOWN)) && now - since > (repeat ? 110u : 450u)) {         /* a held arrow repeats */
            down |= k & (Z50_UP | Z50_DOWN); since = now; repeat = 1;
        }
        if (!down) { api->tk_dly_tsk(20); continue; }
        if (down & Z50_MENU) { break; }
        if (down & Z50_UP) { cursor = cursor ? cursor - 1u : entry_count - 1u; }
        if (down & Z50_DOWN) { cursor = (cursor + 1u) % entry_count; }
        const entry_t *e = &entries[cursor];
        if ((down & (Z50_LEFT | Z50_RIGHT)) || ((down & Z50_OK) && e->kind == E_TARGET)) {
            uint32_t t = block ? block->target : menu_target;
            t = (down & Z50_LEFT) ? (t + TARGETS - 1u) % TARGETS : (t + 1u) % TARGETS;
            menu_target = t;
            if (block) {
                block->target = t;
                if (block->armed) { block->mask = TARGET_MASK[t]; }
                if (hooked(block)) { applied("TARGET"); } else { config_save(); }
            } else {
                config_save();
            }
        } else if (down & Z50_OK) {
            if (e->kind == E_LIVE) {
                menu_live = !(block ? block->live : menu_live);
                if (block) { block->live = menu_live; }
                config_save();
                put_s(status, menu_live ? " LIVE APPLY ON" : " APPLY ON PIC.CTRL CHANGE");
            } else if (e->kind == E_BACKGROUND) {
                if (need_hook()) { in_background = 1; break; }
            } else if (e->kind == E_OFF) {
                turn_off();
            } else if (e->kind == E_BUILTIN || e->kind == E_FILE) {
                choose(e);
                chosen = cursor;
            } else if (e->kind == E_CONVERT) {
                convert_all();
                if (cursor >= entry_count) { cursor = entry_count - 1u; }
            } else if (e->kind == E_SAVE) {
                save_capture();
            } else if (e->kind == E_REMOVE) {
                log_line("REMOVE");
                log_save();
                if (block && hooked(block)) {                        /* stock tables back first */
                    block->mask = 0;
                    block->armed = 0;
                    put_s(block->name, "OFF");
                    apply_live(block);
                }
                int ok = uninstall(block);
                log_save();
                put_s(status, ok ? " HOOK REMOVED" : " NOT REMOVED");
            } else {
                break;
            }
        }
        draw(cursor);
    }
    if (have_screen) { z50_osd_restore(api, &screen); }
    have_screen = 0;
    ui_resume(ui);
    if (in_background) { background(chosen); }
    log_line("EXIT");
    log_save();
    api->free(io);
    return 0x600d;
}
