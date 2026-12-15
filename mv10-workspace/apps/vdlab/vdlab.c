/* SPDX-License-Identifier: GPL-3.0-or-later
 * VDLAB 2: unified video lab for the Nikon Z50 C2.60 (open-gate S131..S144 lineage), run as an NKA
 * application (Apps line, movie mode). Combines VTEST + ENCTEST + an NKA launcher + RAM tools +
 * a USB bridge, so the PC console can drive the camera without touching camera buttons.
 *
 * MODES  — live editor of the video mode table 0x106459CC (bitrate / GOP, RAM copy, next record start,
 *          nothing written to flash) and the 128 MiB card speed test, both as in VTEST v2.
 *          APPLY/RESTORE are refused unless the table passes the stock-layout check.
 * LADDER — automatic encoder frame-size ladder through the PRM1 block (0xD038C000, S105 hooks kept in
 *          S144). For every size: APPLY -> "record ~5 s, then OK". While waiting, the live encoder
 *          parameter block is polled: ptr = *(0xC180A7E8) (doc 09 §2/§3), W = ptr[0], H = ptr[1]
 *          [S: field offsets from the 2026-11-14 live capture; the first 8 words are logged either way].
 *          A reading counts only if it CHANGED since a baseline taken before APPLY (a camera log of
 *          2026-11-15 shows the block holds the previous session while idle: ptr == 0 until REC).
 *          OK accepts the reading and moves to the next size, > skips, MENU stops. Summary: the largest
 *          W*H the encoder actually took = "MAX VIDEO RESOLUTION" for this camera/firmware.
 * RUN    — lists A:\*.NKA and runs any of them from card (own loader: header check, CRC-16/XMODEM,
 *          relocations, bss, cache clean-invalidate, entry with the same app_api_t the loader gave us).
 *          The nested program is "unloaded" (freed) when its entry returns; VDLAB continues.
 * RAM    — peek 4 words at an address (hex editor for the address; any 32-bit value can be entered,
 *          MENU cancels via a separate flag), dump a 64 KiB region to A:\RAM_XXXXXXXX.BIN, poke one
 *          32-bit word. Reads are window-checked (image + RAM) like the writes always were.
 * USB    — BRIDGE: arms a command mailbox in heap RAM and publishes its address in the free STATE[3]
 *          cell (0xD0395EEC) of the NKA loader block. The PC (apps/usb/z50_console.py over the S146
 *          FEE3 write path) executes commands in THIS task: ident/live/peek/poke/group/ladder/table/
 *          run/log/info/read/write/settings. MENU stops the bridge and clears the cell.
 *
 * Rules kept: tk_dly_tsk every pass, 300 ms before anything, MENU exit (+ touch fallback),
 * heap-only memory, log saved before every risky step: A:\VDLAB.TXT.
 */
#include <stdint.h>
#include "z50_text.h"

/* ---------- shared firmware addresses (C2.60 / S144 lineage) ---------- */
#define TABLE_VA    0x106459ccu     /* video mode table (RAM-mapped part of the image) */
#define ROWS        30u
#define RECORD      0x1cu
#define P_BASE      0xd038c000u     /* PRM1 parameter block of the S105..S144 size hooks */
#define P_WORDS     0x400u
#define P_MAGIC     0x314d5250u     /* 'PRM1' */
#define P_WIDTH     (0xbe0u / 4u)
#define P_HEIGHT    (0xbe4u / 4u)
#define ACT_WORD    0xd0395ec4u
#define ACT_OGT1    0x3154474fu     /* 'OGT1' */
#define ENC_PARAMS_PTR 0xc180a7e8u   /* -> live encoder parameter block, doc 09 §2 [S] */
#define LOG_SIZE    0x3000u

/* ---------- USB bridge mailbox (S144 manifest: loader STATE[0..3] at 0xD0395EE0) ---------- */
#define BR_STATE    0xd0395ee0u     /* [0] run, [1] stop request, [2] result, [3] log ptr */
#define BR_PTR_CELL (BR_STATE + 12u)/* STATE[3] is free while THIS app runs */
#define BR_MAGIC    0x314c4456u     /* 'VDL1' */
#define BR_OK       0x2001u
#define BR_PARAM    0x201du
#define BR_GATE     0xa001u
#define BR_DATA     0x600u
typedef struct {
    volatile uint32_t magic;        /* +0x00 'VDL1' while armed */
    volatile uint32_t seq;          /* +0x04 PC writes this LAST (command number) */
    volatile uint32_t ack;          /* +0x08 app: last executed seq */
    volatile uint32_t cmd;          /* +0x0C */
    volatile uint32_t arg[4];       /* +0x10 */
    volatile uint32_t status;       /* +0x20 */
    volatile uint32_t res[4];       /* +0x24 */
    volatile uint32_t length;       /* +0x34 bytes in data[] */
    volatile uint8_t data[BR_DATA]; /* +0x38 */
} bridge_t;
enum { BR_IDENT, BR_LIVE, BR_PEEK, BR_POKE, BR_GROUP, BR_LADDER, BR_TABLE, BR_RUN,
       BR_LOG, BR_INFO, BR_READ, BR_WRITE, BR_SETTING };

/* stock mode-table fields (VTEST v2 check: height/timescale/zero word only) */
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
static const uint8_t GROUP_ROWS[GROUPS][6] = {
    {0, 2, 4, 0xff}, {1, 3, 5, 0xff}, {6, 8, 10, 12, 14, 0xff}, {7, 9, 11, 13, 15, 0xff} };
#define GOPS 9u
static const uint8_t GOP_N[GOPS] = { 0, 1, 3, 6, 12, 15, 24, 30, 60 };

/* encoder size ladder (all fit the stock reference frames with a 256-aligned stride, ENCTEST 1.1) */
typedef struct { uint16_t w, h; const char *note; } enc_size_t;
static const enc_size_t SIZES[] = {
    { 3840, 2160, "FULL WIDTH" }, { 3584, 2304, "14:9" }, { 3072, 2688, "8:7" },
    { 3328, 2480, "4:3" }, { 3456, 2304, "3:2" }, { 3216, 2160, "OG AS IS" },
};
#define NSIZES (sizeof SIZES / sizeof SIZES[0])
#define REF_BYTES 0xbdd800u

static const app_api_t *volatile services;
/* no libc: the compiler may emit memset for local zero-init */
void *memset(void *d, int c, unsigned n) { uint8_t *p = d; while (n--) { *p++ = (uint8_t)c; } return d; }
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark, dim;
static volatile uint32_t *table;                    /* writable view of the mode table (0 = none) */

/* ---------- text / log ---------- */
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
static void log_save(void) { z50_save(services, "A:\\VDLAB.TXT", log_text, log_used); }
static void log_word(const char *name, uint32_t address)
{
    char b[64], *o = put_s(b, name);
    o = put_s(o, " "); o = put_x(o, address); o = put_s(o, " = "); put_x(o, *(volatile const uint32_t *)address);
    log_line(b);
}

/* ---------- screen ---------- */
static z50_osd_save_t screen;
static int have_screen;
static void row_text(uint32_t row, const char *text, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, TEXT_COLUMNS, colour, paper); }
}
static void flush(void) { if (have_screen) { z50_osd_flush(services, &screen.s); } }
static void status_set(const char *s) { /* row 13 */ row_text(13, s, mark); flush(); }

/* ---------- the mode table (VTEST v2) ---------- */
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
static int table_ok(void)
{
    if (!table) { return 0; }
    for (uint32_t r = 0; r < ROWS; r++) {
        const volatile uint32_t *w = table + r * (RECORD / 4u);
        uint32_t width = w[0] & 0xffffu;
        if ((w[0] >> 16) != (STOCK[r][0] >> 16) || w[1] != STOCK[r][1] || w[3] != 0u) { return 0; }
        if (width < 320u || width > 8192u || (width & 7u)) { return 0; }
        if (((const volatile uint32_t *)TABLE_VA)[r * (RECORD / 4u) + 5u] != w[5]) { return 0; }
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
    const volatile uint32_t *w = table ? table + r * (RECORD / 4u)
                                       : (const volatile uint32_t *)TABLE_VA + r * (RECORD / 4u);
    char b[112], *o = put_s(b, "ROW ");
    o = put_d(o, r); o = put_s(o, " "); o = put_d(o, w[0] & 0xffffu); o = put_s(o, "X"); o = put_d(o, w[0] >> 16);
    o = put_s(o, " TS="); o = put_d(o, w[1]); o = put_s(o, " GOP="); o = put_d(o, w[4] >> 16);
    o = put_s(o, "/"); o = put_d(o, w[4] & 0xffffu); o = put_s(o, " MAX="); o = put_d(o, w[5] / 1000000u);
    o = put_s(o, " AVG="); o = put_d(o, w[6] / 1000000u);
    o = put_s(o, " D="); put_d(o, w[2]);
    log_line(b);
}

/* ---------- PRM1 (ENCTEST) ---------- */
static volatile uint32_t *const P = (volatile uint32_t *)P_BASE;
static int prm_armed(void) { return P[0] == P_MAGIC; }
static int og_selected(void) { return *(volatile const uint32_t *)ACT_WORD == ACT_OGT1; }
static int size_fits(const enc_size_t *s)
{
    uint32_t stride = (s->w + 255u) & ~255u;
    return !(s->w & 15u) && !(s->h & 15u) && stride * s->h / 2u * 3u <= REF_BYTES;
}
static void prm_apply(const enc_size_t *s)
{
    P[0] = 0;
    __asm__ volatile("dsb" ::: "memory");
    for (uint32_t i = 1; i < P_WORDS; i++) { P[i] = 0; }
    P[P_WIDTH] = s->w;
    P[P_HEIGHT] = s->h;
    __asm__ volatile("dsb" ::: "memory");
    P[0] = P_MAGIC;
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)P_BASE, P_WORDS * 4u);
}
static void prm_off(void)
{
    P[0] = 0;
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)P_BASE, 4u);
}

/* ---------- live encoder parameters ---------- */
/* ptr = *(0xC180A7E8); W = ptr[0], H = ptr[1] [S: offsets from the 2026-11-14 capture, 8 words logged]. */
static int live_params(uint32_t *w, uint32_t *h, uint32_t dump[8])
{
    uint32_t ptr = *(volatile const uint32_t *)ENC_PARAMS_PTR;
    if (ptr < 0xc0000000u || ptr >= 0xd0000000u) { return 0; }
    const volatile uint32_t *p = (const volatile uint32_t *)ptr;
    for (int i = 0; i < 8; i++) { dump[i] = p[i]; }
    uint32_t ww = dump[0] & 0xffffu, hh = dump[1] & 0xffffu;
    if (ww < 320u || ww > 8192u || hh < 320u || hh > 8192u) { return 0; }
    *w = ww; *h = hh;
    return 1;
}

/* ---------- own NKA loader (as the flashed loader, but for any A:\*.NKA) ---------- */
#define NKA_MAGIC 0x31414b4eu
static uint16_t crc16_byte(uint16_t crc, uint8_t v)
{
    crc ^= (uint16_t)v << 8;
    for (int i = 0; i < 8; i++) { crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1); }
    return crc;
}
static uint16_t crc16_block(const uint8_t *p, uint32_t n)
{
    uint16_t crc = 0;
    while (n--) { crc = crc16_byte(crc, *p++); }
    return crc;
}
static int32_t run_nka(const char *path)
{
    z50_file_t f;
    uint8_t head[52];                                 /* nka_header_t: crc16 at +34, name at +36 */
    services->bzero(&f, sizeof f);
    services->file_path(&f, path);
    if ((uint32_t)services->file_open(&f, 0, 0) != Z50_FILE_OK) { return -10; }
    if (z50_read(services, &f, head, sizeof head) != sizeof head) { services->file_close(&f); return -11; }
    uint32_t magic = head[0] | head[1] << 8 | head[2] << 16 | (uint32_t)head[3] << 24;
    uint32_t image_size = head[8] | head[9] << 8 | head[10] << 16 | (uint32_t)head[11] << 24;
    uint32_t bss_size = head[12] | head[13] << 8 | head[14] << 16 | (uint32_t)head[15] << 24;
    uint32_t entry_off = head[16] | head[17] << 8 | head[18] << 16 | (uint32_t)head[19] << 24;
    uint32_t reloc_off = head[20] | head[21] << 8 | head[22] << 16 | (uint32_t)head[23] << 24;
    uint32_t reloc_count = head[24] | head[25] << 8 | head[26] << 16 | (uint32_t)head[27] << 24;
    uint32_t crc_file = head[34] | head[35] << 8;
    if (magic != NKA_MAGIC || !image_size || image_size > 512u * 1024u || bss_size > 512u * 1024u) {
        services->file_close(&f); return -12;
    }
    if ((entry_off & ~1u) >= image_size || (reloc_off & 3u) || reloc_off > image_size
        || reloc_count > (image_size - reloc_off) / 4u) {
        services->file_close(&f); return -13;
    }
    uint8_t *image = services->malloc(image_size + bss_size, 0);
    if (!image) { services->file_close(&f); return -14; }
    if (z50_read(services, &f, image, image_size) != image_size) { services->free(image); services->file_close(&f); return -15; }
    services->file_close(&f);
    if (crc16_block(image, image_size) != (uint16_t)crc_file) { services->free(image); return -16; }
    const uint32_t *reloc = (const uint32_t *)(image + reloc_off);
    for (uint32_t i = 0; i < reloc_count; i++) {
        if ((reloc[i] & 3u) || reloc[i] > image_size - 4u) { services->free(image); return -17; }
    }
    for (uint32_t i = 0; i < reloc_count; i++) {
        *(uint32_t *)(image + reloc[i]) += (uint32_t)image;
    }
    services->bzero(image + image_size, bss_size);
    services->cache_clean_inval(image, image_size + bss_size);
    int32_t result = ((nka_entry_t)(image + entry_off))(services, 0, 0);
    services->cache_clean_inval(image, image_size + bss_size);
    services->free(image);
    return result;
}

/* ---------- folder listing ---------- */
#define MAX_NKA 16u
static char nka_names[MAX_NKA][14];
static uint32_t nka_count;
static int32_t take_entry(const uint8_t *entry)     /* file-service task: copy only */
{
    if (nka_count < MAX_NKA) {
        const char *name = (const char *)entry;
        uint32_t i = 0;
        while (name[i] && i < 12u) { nka_names[nka_count][i] = name[i]; i++; }
        nka_names[nka_count][i] = 0;
        if (i >= 4u && nka_names[nka_count][i - 4] == '.' && i >= 4u) {
            char e0 = nka_names[nka_count][i - 3] | 0x20, e1 = nka_names[nka_count][i - 2] | 0x20,
                 e2 = nka_names[nka_count][i - 1] | 0x20;
            if (e0 == 'n' && e1 == 'k' && e2 == 'a') { nka_count++; }
        }
    }
    return 0;
}

/* ---------- RAM tools ---------- */
/* poke window: plain RAM 0x80000000..0xD1000000 or the writable mode-table view */
static int poke_allowed(uint32_t address)
{
    if (address >= 0x80000000u && address < 0xd1000000u && !(address & 3u)) { return 1; }
    if (table && address >= (uint32_t)table && address < (uint32_t)table + ROWS * RECORD && !(address & 3u)) { return 1; }
    return 0;
}
/* read window: image (read-only copy) + plain RAM; an unmapped address would abort the app task */
static int read_allowed(uint32_t address, uint32_t bytes)
{
    if (bytes == 0u || (address & 3u)) { return 0; }
    if (address >= 0x10020000u && address <= 0x12000000u - bytes) { return 1; }
    if (address >= 0x80000000u && address <= 0xd1000000u - bytes) { return 1; }
    return 0;
}
static int ram_dump(uint32_t address, uint32_t bytes)   /* A:\RAM_XXXXXXXX.BIN */
{
    uint8_t *buffer = services->malloc(0x10000, 0);
    if (!buffer) { return -1; }
    char path[24], *o = put_s(path, "A:\\RAM_");
    o = put_x(o, address); put_s(o, ".BIN");
    z50_file_t f;
    services->bzero(&f, sizeof f);
    services->file_path(&f, path);
    if ((uint32_t)services->file_open(&f, 0x301, 0) != Z50_FILE_OK) { services->free(buffer); return -2; }
    uint32_t done = 0;
    while (done < bytes) {
        uint32_t part = bytes - done > 0x10000u ? 0x10000u : bytes - done, put = 0;
        services->memcpy(buffer, (void *)(uintptr_t)(address + done), part);
        services->cache_clean(buffer, part);
        services->file_write((int32_t)f.w[2], buffer, part, &put);
        done += put;
        if (put != part || *services->stop_request) { break; }
    }
    services->file_close(&f);
    services->free(buffer);
    char b[64], *t = put_s(b, "RAMDUMP "); t = put_x(t, address); t = put_s(t, " BYTES "); put_d(t, done);
    log_line(b);
    return (int32_t)done;
}

/* ---------- 8-digit hex editor: 1 = *out holds the value, 0 = cancelled (MENU/stop) ---------- */
static char hexlower(char c) { return (char)(c | 0x20); }
static int hex_edit(uint32_t row, uint32_t initial, uint32_t *out)
{
    static const char HEX[] = "0123456789ABCDEF";
    uint32_t value = initial, digit = 0, held = 1;
    char b[40];
    for (;;) {
        if (*services->stop_request) { return 0; }
        uint32_t k = z50_keys(services);
        if (!k) { held = 0; services->tk_dly_tsk(20); continue; }
        if (held) { services->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { return 0; }
        if (k & Z50_OK) { *out = value; return 1; }
        uint32_t shift = (7u - digit) * 4u;
        uint32_t nib = (value >> shift) & 15u;
        if (k & Z50_UP) { nib = (nib + 1u) & 15u; }
        if (k & Z50_DOWN) { nib = (nib + 15u) & 15u; }
        if (k & (Z50_UP | Z50_DOWN)) { value = (value & ~(15u << shift)) | nib << shift; }
        if (k & Z50_LEFT) { digit = (digit + 7u) % 8u; }
        if (k & Z50_RIGHT) { digit = (digit + 1u) % 8u; }
        char *o = put_s(b, " ");
        for (uint32_t i = 0; i < 8u; i++) { *o++ = i == digit ? HEX[(value >> ((7u - i) * 4u)) & 15u] : hexlower(HEX[(value >> ((7u - i) * 4u)) & 15u]); }
        *o++ = 'h'; *o++ = ' '; put_d(o, digit + 1u);
        row_text(row, b, mark);
        row_text(row + 1, " UP/DN DIGIT  L/R POS  OK", dim);
        flush();
    }
}

/* ===================================================================== MODES */
static uint32_t group, max_mbit[GROUPS] = { 200, 120, 100, 56 }, gop_index[GROUPS];
static uint32_t speed_avg10, speed_min10;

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
static int card_speed(void)
{
    uint32_t CHUNK = 0x100000u, CHUNKS = 128u;
    uint8_t *buffer = services->malloc(CHUNK, 0);
    if (!buffer) { log_line("CARD: NO 1 MIB BUFFER"); return 0; }
    for (uint32_t i = 0; i < CHUNK; i++) { buffer[i] = (uint8_t)(i * 7u + (i >> 9)); }
    services->cache_clean(buffer, CHUNK);
    z50_file_t f;
    services->bzero(&f, sizeof f);
    services->file_path(&f, "A:\\VDLAB.BIN");
    if ((uint32_t)services->file_open(&f, 0x301, 0) != Z50_FILE_OK) { services->free(buffer); log_line("CARD: OPEN FAILED"); return 0; }
    uint32_t hz, written = 0;
    __asm__ volatile("mrc p15, 0, %0, c14, c0, 0" : "=r"(hz));
    uint32_t t_all, hi; __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(t_all), "=r"(hi)); (void)hi;
    uint32_t worst = 0;
    for (uint32_t k = 0; k < CHUNKS; k++) {
        uint32_t put = 0, t0;
        uint32_t dummy; __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(t0), "=r"(dummy));
        services->file_write((int32_t)f.w[2], buffer, CHUNK, &put);
        uint32_t t1; __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(t1), "=r"(dummy));
        written += put;
        if (t1 - t0 > worst) { worst = t1 - t0; }
        if (put != CHUNK || *services->stop_request) { break; }
    }
    uint32_t t_end, dummy2; __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(t_end), "=r"(dummy2));
    uint32_t total = t_end - t_all;
    services->file_close(&f);
    services->free(buffer);
    uint32_t per_us = hz / 1000000u ? hz / 1000000u : 1u;
    uint32_t total_us = total / per_us, worst_us = worst / per_us;
    speed_avg10 = total_us ? written / total_us * 10u + written % total_us * 10u / total_us : 0;
    speed_min10 = worst_us ? CHUNK * 10u / worst_us : 0;
    char b[96], *o = put_s(b, "CARD: WROTE "); o = put_d(o, written >> 20); o = put_s(o, " MIB  AVG ");
    o = put_d(o, speed_avg10 / 10u); o = put_s(o, "."); o = put_d(o, speed_avg10 % 10u);
    o = put_s(o, " MB/S  WORST 1MIB "); o = put_d(o, speed_min10 / 10u); o = put_s(o, "."); put_d(o, speed_min10 % 10u);
    log_line(b);
    return written == CHUNK * CHUNKS;
}

#define MITEMS 7u
enum { MI_GROUP, MI_MAX, MI_GOP, MI_APPLY, MI_RESTORE, MI_CARD, MI_EXIT };
static const uint8_t MROW[MITEMS] = { 2, 3, 5, 7, 8, 9, 10 };

static void modes_draw(uint32_t cursor)
{
    char b[40], *o;
    const volatile uint32_t *w = table + GROUP_ROWS[group][0] * (RECORD / 4u);
    o = put_s(b, " NOW "); o = put_d(o, w[5] / 1000000u); o = put_s(o, "/"); o = put_d(o, w[6] / 1000000u);
    o = put_s(o, " MBIT GOP "); put_d(o, w[4] >> 16);
    row_text(1, b, dim);
    for (uint32_t i = 0; i < MITEMS; i++) {
        o = put_s(b, cursor == i ? ">" : " ");
        switch (i) {
        case MI_GROUP: o = put_s(o, "GROUP   < "); o = put_s(o, GROUP_NAME[group]); put_s(o, " >"); break;
        case MI_MAX: o = put_s(o, "MAX     < "); o = put_d(o, max_mbit[group]); put_s(o, " MBIT >"); break;
        case MI_GOP:
            o = put_s(o, "GOP     < ");
            if (GOP_N[gop_index[group]]) { o = put_d(o, GOP_N[gop_index[group]]); } else { o = put_s(o, "KEEP"); }
            put_s(o, " >");
            break;
        case MI_APPLY: put_s(o, "APPLY TO GROUP"); break;
        case MI_RESTORE: put_s(o, "RESTORE NIKON RATES"); break;
        case MI_CARD: put_s(o, "CARD SPEED TEST 128 MIB"); break;
        default: put_s(o, "BACK"); break;
        }
        row_text(MROW[i], b, cursor == i ? mark : ink);
    }
    o = put_s(b, "         AVG "); o = put_d(o, max_mbit[group] * 5u / 6u); put_s(o, " MBIT");
    row_text(4, b, dim);
    if (speed_avg10) {
        o = put_s(b, " CARD "); o = put_d(o, speed_avg10 / 10u); o = put_s(o, " MB/S SAFE ");
        o = put_d(o, speed_min10 * 8u / 10u * 3u / 4u); put_s(o, " MBIT");
        row_text(12, b, ink);
    }
    flush();
}

static void modes_screen(void)
{
    if (!table) {
        row_text(2, " NO WRITABLE MODE TABLE", mark);
        row_text(3, " (READ VTEST.TXT)", dim);
        status_set(" MODES: READ ONLY");
        return;
    }
    uint32_t can_write = (uint32_t)table_ok();         /* refuse APPLY on a foreign layout */
    uint32_t cursor = 0, held = 1;
    modes_draw(cursor);
    for (;;) {
        if (*services->stop_request) { return; }
        uint32_t k = z50_keys(services);
        if (!k) { held = 0; services->tk_dly_tsk(20); continue; }
        if (held) { services->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { return; }
        if (k & Z50_UP) { cursor = cursor ? cursor - 1u : MITEMS - 1u; }
        if (k & Z50_DOWN) { cursor = (cursor + 1u) % MITEMS; }
        int step = (k & Z50_RIGHT) ? 1 : (k & Z50_LEFT) ? -1 : 0;
        if (step && cursor == MI_GROUP) { group = (group + GROUPS + (uint32_t)step) % GROUPS; }
        if (step && cursor == MI_MAX) {
            uint32_t v = max_mbit[group];
            v = step > 0 ? (v < 480u ? v + 8u : 480u) : (v > 8u ? v - 8u : 8u);
            max_mbit[group] = v;
        }
        if (step && cursor == MI_GOP) { gop_index[group] = (gop_index[group] + GOPS + (uint32_t)step) % GOPS; }
        if (k & Z50_OK) {
            if (cursor == MI_APPLY) {
                if (!can_write) {
                    log_line("MODES APPLY REFUSED: TABLE LAYOUT UNKNOWN");
                    log_save();
                    status_set(" REFUSED: TABLE LAYOUT");
                } else {
                    log_line("MODES APPLY");
                    apply_group();
                    log_save();
                    status_set(" APPLIED (NEXT RECORD)");
                }
            } else if (cursor == MI_RESTORE) {
                if (!can_write) {
                    log_line("MODES RESTORE REFUSED: TABLE LAYOUT UNKNOWN");
                    log_save();
                    status_set(" REFUSED: TABLE LAYOUT");
                } else {
                    for (uint32_t r = 0; r < ROWS; r++) { row_set(r, STOCK[r][2], STOCK[r][3], STOCK[r][4]); }
                    log_line("MODES RESTORE: GOP/RATES = STOCK (WIDTHS KEPT)");
                    log_save();
                    status_set(" STOCK RESTORED");
                }
            } else if (cursor == MI_CARD) {
                status_set(" WRITING 128 MIB...");
                int done = card_speed();
                log_save();
                status_set(done ? " CARD TEST DONE" : " CARD TEST INCOMPLETE");
            } else if (cursor == MI_EXIT) { return; }
        }
        modes_draw(cursor);
    }
}

/* ===================================================================== LADDER */
static void ladder_screen(void)
{
    char b[48], *o;
    uint32_t accepted[NSIZES][2];                        /* live W/H per size, 0 = not seen */
    uint32_t idx = 0;
    for (uint32_t i = 0; i < NSIZES; i++) { accepted[i][0] = 0; accepted[i][1] = 0; }

    if (!og_selected()) {
        row_text(2, " SELECT OG FRAME SIZE FIRST!", mark);
        row_text(3, " (MENU OF THE CAMERA)", dim);
        status_set(" LADDER REFUSED");
        log_line("LADDER REFUSED: OG FRAME SIZE NOT SELECTED");
        log_save();
        return;
    }
    log_line("LADDER START (AUTO: APPLY, RECORD 5S, OK)");
    log_save();

    while (idx < NSIZES && !*services->stop_request) {
        const enc_size_t *s = &SIZES[idx];
        if (!size_fits(s)) {
            o = put_s(b, "SIZE "); o = put_d(o, s->w); o = put_s(o, "X"); o = put_d(o, s->h);
            put_s(o, " TOO BIG: SKIPPED");
            log_line(b);
            idx++;
            continue;
        }
        /* baseline BEFORE the apply: the idle block still holds the previous session */
        uint32_t base_w = 0, base_h = 0, base_dump[8];
        int base_seen = live_params(&base_w, &base_h, base_dump);
        if (base_seen) {
            o = put_s(b, "BASE LIVE "); o = put_d(o, base_w); o = put_s(o, "X"); put_d(o, base_h);
            log_line(b);
        }
        prm_apply(s);
        o = put_s(b, "APPLY "); o = put_d(o, s->w); o = put_s(o, "X"); o = put_d(o, s->h); put_s(o, " OK");
        log_line(b);
        log_save();
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { row_text(r, "", ink); }
        text_line(&screen.s, 0, 0, " VDLAB  SIZE LADDER", TEXT_COLUMNS, paper, ink);
        o = put_s(b, " SIZE "); o = put_d(o, s->w); o = put_s(o, "X"); o = put_d(o, s->h);
        o = put_s(o, " ("); o = put_d(o, idx + 1u); o = put_s(o, "/"); o = put_d(o, NSIZES); put_s(o, ")");
        row_text(1, b, mark);
        row_text(2, " 1. RECORD ~5 S (REC BUTTON)", ink);
        row_text(3, " 2. STOP, THEN OK HERE", ink);
        row_text(4, " OK NEXT   > SKIP   MENU STOP", dim);
        uint32_t seen = 0, dump[8] = { 0, 0, 0, 0, 0, 0, 0, 0 }, live_w = 0, live_h = 0, held = 1;
        for (;;) {
            if (*services->stop_request) { break; }
            if (!seen) {
                uint32_t w, h;
                /* latch only a CHANGED reading: the idle block holds the previous session */
                if (live_params(&w, &h, dump) && (!base_seen || w != base_w || h != base_h)) {
                    seen = 1; live_w = w; live_h = h;
                    o = put_s(b, " LIVE "); o = put_d(o, w); o = put_s(o, "X"); o = put_d(o, h); put_s(o, " !");
                    row_text(6, b, mark);
                    o = put_s(b, " P0 "); o = put_x(o, dump[0]); o = put_s(o, " P1 "); put_x(o, dump[1]);
                    row_text(7, b, ink);
                    o = put_s(b, " P2 "); o = put_x(o, dump[2]); o = put_s(o, " P3 "); put_x(o, dump[3]);
                    row_text(8, b, ink);
                    o = put_s(b, " PTR "); put_x(o, *(volatile const uint32_t *)ENC_PARAMS_PTR);
                    row_text(9, b, dim);
                    flush();
                }
            }
            uint32_t k = z50_keys(services);
            if (!k) { held = 0; services->tk_dly_tsk(50); continue; }
            if (held) { services->tk_dly_tsk(50); continue; }
            held = 1;
            if (k & Z50_MENU) { idx = NSIZES; break; }
            o = put_s(b, "SIZE "); o = put_d(o, s->w); o = put_s(o, "X"); o = put_d(o, s->h);
            if (k & Z50_OK) {
                if (seen) {
                    accepted[idx][0] = live_w; accepted[idx][1] = live_h;
                    o = put_s(o, " LIVE "); o = put_d(o, live_w); o = put_s(o, "X"); o = put_d(o, live_h);
                    o = put_s(o, " P="); o = put_d(o, live_w * live_h / 1000000u);
                    o = put_s(o, "."); o = put_d(o, live_w * live_h / 100000u % 10u);
                    put_s(o, " MEGAPIXELS ACCEPTED");
                } else {
                    put_s(o, " LIVE PARAMS NOT SEEN");
                }
                log_line(b);
                if (seen) {
                    o = put_s(b, " PARAMS"); o = put_x(o, dump[0]); o = put_s(o, " "); o = put_x(o, dump[1]);
                    o = put_s(o, " "); o = put_x(o, dump[2]); o = put_s(o, " "); o = put_x(o, dump[3]);
                    o = put_s(o, " "); put_x(o, dump[4]);
                    log_line(b);
                }
                idx++;
                break;
            }
            if (k & Z50_RIGHT) { put_s(o, " SKIPPED"); log_line(b); idx++; break; }
        }
        log_save();
    }
    prm_off();
    log_line("LADDER OFF (PRM1 DISARMED)");

    /* summary: the largest W*H the encoder really took */
    uint32_t best = 0, bw = 0, bh = 0;
    for (uint32_t i = 0; i < NSIZES; i++) {
        if (!accepted[i][0]) { continue; }
        o = put_s(b, "RES "); o = put_d(o, SIZES[i].w); o = put_s(o, "X"); o = put_d(o, SIZES[i].h);
        o = put_s(o, " -> LIVE "); o = put_d(o, accepted[i][0]); o = put_s(o, "X"); put_d(o, accepted[i][1]);
        log_line(b);
        if (accepted[i][0] * accepted[i][1] > best) {
            best = accepted[i][0] * accepted[i][1]; bw = accepted[i][0]; bh = accepted[i][1];
        }
    }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { row_text(r, "", ink); }
    text_line(&screen.s, 0, 0, " VDLAB  LADDER RESULT", TEXT_COLUMNS, paper, ink);
    if (bw) {
        o = put_s(b, " MAX VIDEO: "); o = put_d(o, bw); o = put_s(o, "X"); put_d(o, bh);
        row_text(2, b, mark);
        o = put_s(b, " "); o = put_d(o, best / 1000000u); o = put_s(o, "."); o = put_d(o, best / 100000u % 10u);
        put_s(o, " MEGAPIXELS ACCEPTED");
        row_text(3, b, ink);
        log_line(b + 1);
    } else {
        row_text(2, " NO LIVE READINGS SEEN", mark);
        row_text(3, " (SEE VDLAB.TXT)", dim);
        log_line("LADDER: NO LIVE READINGS");
    }
    row_text(5, " OFF BEFORE PLAIN 4K!", mark);
    row_text(7, " OK = BACK TO MENU", ink);
    flush();
    o = put_s(b, "LADDER MAX "); if (bw) { o = put_d(o, bw); o = put_s(o, "X"); put_d(o, bh); } else { put_s(o, "NONE"); }
    log_line(b);
    log_save();
    for (uint32_t i = 0, held2 = 1; i < 6000u; i++) {
        if (*services->stop_request) { break; }
        uint32_t k = z50_keys(services);
        if (!k) { held2 = 0; services->tk_dly_tsk(20); continue; }
        if (held2) { services->tk_dly_tsk(20); continue; }
        held2 = 1;
        if (k & (Z50_OK | Z50_MENU)) { break; }
    }
}

/* ===================================================================== RUN NKA */
static void run_screen(void)
{
    char b[40], *o;
    nka_count = 0;
    z50_list("A:\\", take_entry);
    o = put_s(b, "RUN: NKA FILES ON CARD "); put_d(o, nka_count);
    log_line(b);
    log_save();
    if (!nka_count) {
        row_text(2, " NO .NKA FILES IN A:\\", mark);
        status_set(" RUN: NOTHING TO RUN");
        return;
    }
    uint32_t pick = 0, top = 0, held = 1, dirty = 1;
    for (;;) {
        if (*services->stop_request) { return; }
        if (pick < top) { top = pick; }
        if (pick >= top + 8u) { top = pick - 7u; }
        if (dirty) {
            dirty = 0;
            text_line(&screen.s, 0, 0, " VDLAB  RUN NKA FROM CARD", TEXT_COLUMNS, paper, ink);
            for (uint32_t r = 1; r < TEXT_ROWS; r++) { row_text(r, "", ink); }
            for (uint32_t i = 0; i < nka_count && i < 8u; i++) {
                uint32_t n = top + i;
                o = put_s(b, n == pick ? ">" : " "); o = put_s(o, " "); put_s(o, nka_names[n]);
                row_text(2 + i, b, n == pick ? mark : ink);
            }
            row_text(11, " OK RUN   MENU BACK", dim);
            row_text(12, " RESULT IN VDLAB.TXT", dim);
            flush();
        }
        uint32_t k = z50_keys(services);
        if (!k) { held = 0; services->tk_dly_tsk(20); continue; }
        if (held) { services->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { return; }
        if (k & Z50_UP) { pick = pick ? pick - 1u : nka_count - 1u; dirty = 1; }
        if (k & Z50_DOWN) { pick = (pick + 1u) % nka_count; dirty = 1; }
        if (k & Z50_OK) {
            char path[20], *t = put_s(path, "A:\\"); put_s(t, nka_names[pick]);
            o = put_s(b, "RUN "); put_s(o, nka_names[pick]);
            log_line(b);
            log_save();
            row_text(13, " RUNNING...", mark);
            flush();
            int32_t result = run_nka(path);
            o = put_s(b, "RUN "); o = put_s(o, nka_names[pick]); o = put_s(o, " RESULT ");
            o = put_d(o, (uint32_t)result); o = put_s(o, " ("); put_x(o, (uint32_t)result);
            put_s(o, ") FREED");
            log_line(b);
            log_save();
            /* the nested program owned the screen: restore the pre-app frame, then re-capture it
             * (restore frees the saved copy - without the re-save the exit restore is a no-op) */
            if (have_screen) { z50_osd_restore(services, &screen); z50_osd_save(services, &screen); }
            dirty = 1;                              /* redraw the file list */
            o = put_s(b, " RESULT "); put_d(o, (uint32_t)result);
            row_text(13, b, mark);
            flush();
        }
    }
}

/* ===================================================================== RAM tools */
static void ram_screen(void)
{
    char b[48], *o;
    const char *ITEMS_R[] = { "PEEK 4 WORDS", "DUMP 64K TO A:\\", "POKE WORD", "BACK" };
    uint32_t cursor = 0, held = 1, address = ENC_PARAMS_PTR, dirty = 1;
    for (;;) {
        if (*services->stop_request) { return; }
        if (dirty) {
            dirty = 0;
            text_line(&screen.s, 0, 0, " VDLAB  RAM TOOLS", TEXT_COLUMNS, paper, ink);
            for (uint32_t r = 1; r < TEXT_ROWS; r++) { row_text(r, "", ink); }
            o = put_s(b, " ADDR "); put_x(o, address);
            row_text(1, b, dim);
            for (uint32_t i = 0; i < 4u; i++) {
                o = put_s(b, cursor == i ? ">" : " "); o = put_s(o, " "); put_s(o, ITEMS_R[i]);
                row_text(3 + i, b, cursor == i ? mark : ink);
            }
            row_text(8, " EDIT ADDR: SELECT PEEK, OK", dim);
            row_text(9, " UP/DN DIGIT  L/R POS", dim);
            flush();
        }
        uint32_t k = z50_keys(services);
        if (!k) { held = 0; services->tk_dly_tsk(20); continue; }
        if (held) { services->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { return; }
        if (k & Z50_UP) { cursor = cursor ? cursor - 1u : 3u; dirty = 1; }
        if (k & Z50_DOWN) { cursor = (cursor + 1u) % 4u; dirty = 1; }
        if (k & Z50_OK) {
            dirty = 1;
            if (cursor == 0) {
                uint32_t edit;
                if (!hex_edit(11, address, &edit)) { continue; }
                address = edit;
                if (!read_allowed(address, 16u)) {
                    log_line("PEEK REFUSED: OUT OF READ WINDOW");
                    log_save();
                    row_text(12, " PEEK REFUSED (WINDOW)", mark);
                    flush();
                    continue;
                }
                const volatile uint32_t *p = (const volatile uint32_t *)(uintptr_t)address;
                o = put_s(b, "PEEK "); o = put_x(o, address);
                o = put_s(o, " "); o = put_x(o, p[0]); o = put_s(o, " "); o = put_x(o, p[1]);
                o = put_s(o, " "); o = put_x(o, p[2]); o = put_s(o, " "); put_x(o, p[3]);
                log_line(b);
                log_save();
                row_text(12, b + 5, ink);
                flush();
            } else if (cursor == 1) {
                if (!read_allowed(address, 0x10000u)) {
                    log_line("DUMP REFUSED: OUT OF READ WINDOW");
                    log_save();
                    row_text(12, " DUMP REFUSED (WINDOW)", mark);
                    flush();
                    continue;
                }
                int32_t done = ram_dump(address, 0x10000);
                o = put_s(b, " DUMP DONE: "); put_d(o, (uint32_t)done);
                row_text(12, b, done > 0 ? ink : mark);
                log_save();
                flush();
            } else if (cursor == 2) {
                uint32_t edit;
                if (!hex_edit(11, address, &edit)) { continue; }
                address = edit;
                uint32_t value;
                if (!hex_edit(11, 0, &value)) { continue; }
                if (!poke_allowed(address)) {
                    log_line("POKE REFUSED: OUT OF RAM WINDOW");
                    log_save();
                    row_text(12, " POKE REFUSED (WINDOW)", mark);
                    flush();
                } else {
                    *(volatile uint32_t *)address = value;
                    __asm__ volatile("dsb" ::: "memory");
                    services->cache_clean((void *)(uintptr_t)address, 4u);
                    o = put_s(b, "POKE "); o = put_x(o, address); o = put_s(o, " = "); put_x(o, value);
                    log_line(b);
                    log_save();
                    row_text(12, " POKE DONE (SEE LOG)", ink);
                    flush();
                }
            } else { return; }
        }
    }
}

/* ===================================================================== USB BRIDGE */
static void bridge_exec(bridge_t *m)
{
    char b[80], *o;
    m->status = BR_PARAM;
    m->res[0] = 0; m->res[1] = 0; m->res[2] = 0; m->res[3] = 0; m->length = 0;
    switch (m->cmd) {
    case BR_IDENT:
        m->status = BR_OK;
        m->res[0] = BR_MAGIC; m->res[1] = 2u; m->res[2] = (uint32_t)table;
        break;
    case BR_LIVE: {
        uint32_t w, h, dump[8];
        m->res[0] = *(volatile const uint32_t *)ENC_PARAMS_PTR;
        if (live_params(&w, &h, dump)) {
            m->status = BR_OK; m->res[1] = w; m->res[2] = h;
            for (int i = 0; i < 8; i++) { ((volatile uint32_t *)m->data)[i] = dump[i]; }
            m->length = 32u;
        }
        break; }
    case BR_PEEK:
        if (read_allowed(m->arg[0], 16u)) {
            const volatile uint32_t *p = (const volatile uint32_t *)(uintptr_t)m->arg[0];
            m->res[0] = p[0]; m->res[1] = p[1]; m->res[2] = p[2]; m->res[3] = p[3];
            m->status = BR_OK;
        }
        break;
    case BR_POKE:
        if (poke_allowed(m->arg[0])) {
            *(volatile uint32_t *)(uintptr_t)m->arg[0] = m->arg[1];
            __asm__ volatile("dsb" ::: "memory");
            services->cache_clean((void *)(uintptr_t)m->arg[0], 4u);
            m->status = BR_OK;
        }
        break;
    case BR_GROUP:
        if (!table || !table_ok()) { m->status = BR_GATE; break; }
        if (m->arg[0] >= GROUPS || m->arg[1] < 8u || m->arg[1] > 480u || m->arg[2] >= GOPS) { break; }
        group = m->arg[0];
        max_mbit[group] = m->arg[1];
        gop_index[group] = m->arg[2];
        apply_group();
        m->status = BR_OK;
        break;
    case BR_LADDER: {
        if (m->arg[0] == 0u && m->arg[1] == 0u) { prm_off(); m->status = BR_OK; break; }
        enc_size_t s = { (uint16_t)m->arg[0], (uint16_t)m->arg[1], "REMOTE" };
        if (og_selected() && size_fits(&s)) { prm_apply(&s); m->status = BR_OK; }
        else { m->status = BR_GATE; }
        break; }
    case BR_TABLE: {
        const volatile uint32_t *src = table ? table : (const volatile uint32_t *)TABLE_VA;
        for (uint32_t i = 0; i < ROWS * RECORD / 4u; i++) { ((volatile uint32_t *)m->data)[i] = src[i]; }
        m->length = ROWS * RECORD;
        m->status = BR_OK;
        break; }
    case BR_RUN: {
        char name[14];
        uint32_t i = 0;
        while (i < 12u && m->data[i]) { name[i] = (char)m->data[i]; i++; }
        name[i] = 0;
        if (i < 5u) { break; }                       /* too short for "X.NKA" */
        char path[20], *t = put_s(path, "A:\\"); put_s(t, name);
        int32_t result = run_nka(path);
        if (have_screen) { z50_osd_restore(services, &screen); z50_osd_save(services, &screen); }
        m->res[0] = (uint32_t)result;
        m->status = BR_OK;
        break; }
    case BR_LOG: {
        uint32_t n = log_used < BR_DATA ? log_used : BR_DATA;
        for (uint32_t i = 0; i < n; i++) { m->data[i] = (uint8_t)log_text[log_used - n + i]; }
        m->length = n; m->res[0] = log_used;
        m->status = BR_OK;
        break; }
    case BR_INFO:
        m->res[0] = og_selected();
        m->res[1] = (uint32_t)table;
        m->res[2] = prm_armed();
        m->res[3] = *(volatile const uint32_t *)ENC_PARAMS_PTR;
        m->status = BR_OK;
        break;
    case BR_READ:
        if (m->arg[1] && m->arg[1] <= BR_DATA && read_allowed(m->arg[0], m->arg[1])) {
            services->memcpy((void *)m->data, (const void *)(uintptr_t)m->arg[0], m->arg[1]);
            m->length = m->arg[1]; m->status = BR_OK;
        }
        break;
    case BR_WRITE:
        if (m->arg[1] && m->arg[1] <= BR_DATA && !(m->arg[0] & 3u) && !(m->arg[1] & 3u)) {
            uint32_t ok = 1;
            for (uint32_t a = m->arg[0]; a < m->arg[0] + m->arg[1]; a += 4u) {
                if (!poke_allowed(a)) { ok = 0; }
            }
            if (ok) {
                services->memcpy((void *)(uintptr_t)m->arg[0], (const void *)m->data, m->arg[1]);
                __asm__ volatile("dsb" ::: "memory");
                services->cache_clean((void *)(uintptr_t)m->arg[0], m->arg[1]);
                m->res[0] = m->arg[1]; m->status = BR_OK;
            }
        }
        break;
    case BR_SETTING:
        m->res[0] = services->settings_get(m->arg[0]);
        m->status = BR_OK;
        break;
    default:
        break;
    }
    o = put_s(b, "BRIDGE CMD "); o = put_d(o, m->cmd); o = put_s(o, " STATUS "); put_x(o, m->status);
    log_line(b);
}

static void bridge_screen(void)
{
    char b[48], *o;
    bridge_t *m = (bridge_t *)services->malloc(sizeof(bridge_t), 0);
    if (!m) {
        row_text(2, " NO MEMORY FOR THE MAILBOX", mark);
        status_set(" BRIDGE REFUSED");
        return;
    }
    services->bzero((void *)m, sizeof *m);
    m->magic = BR_MAGIC;
    *(volatile uint32_t *)BR_PTR_CELL = (uint32_t)m;   /* publish while armed; STATE[3] is ours */
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)BR_PTR_CELL, 4u);
    log_line("BRIDGE ARMED, CELL D0395EEC -> MAILBOX");
    log_save();

    uint32_t acked = 0, held = 1, dirty = 1;
    for (;;) {
        if (*services->stop_request) { break; }
        services->cache_inval((void *)m, sizeof *m);   /* the PTP task writes from the PC side */
        if (m->magic == BR_MAGIC && m->seq != m->ack) {
            bridge_exec(m);
            m->ack = m->seq;
            __asm__ volatile("dsb" ::: "memory");
            services->cache_clean((void *)m, sizeof *m);
            acked++;
            dirty = 1;
            log_save();
        }
        if (dirty) {
            dirty = 0;
            text_line(&screen.s, 0, 0, " VDLAB  USB BRIDGE", TEXT_COLUMNS, paper, ink);
            for (uint32_t r = 1; r < TEXT_ROWS; r++) { row_text(r, "", ink); }
            o = put_s(b, " MAILBOX "); put_x(o, (uint32_t)m);
            row_text(1, b, mark);
            row_text(2, " 1. PLUG THE USB CABLE", ink);
            row_text(3, " 2. ON THE PC: z50_console.py", ink);
            row_text(4, "    status  (everything else too)", ink);
            o = put_s(b, " CMDS DONE "); o = put_d(o, acked); put_s(o, "  (VDLAB.TXT)");
            row_text(6, b, dim);
            uint32_t w, h, dump[8];
            if (live_params(&w, &h, dump)) {
                o = put_s(b, " LIVE "); o = put_d(o, w); o = put_s(o, "X"); put_d(o, h);
                o = put_s(o, "  (RECORDING)");
                row_text(8, b, ink);
            } else {
                row_text(8, " LIVE: NOT RECORDING", dim);
            }
            row_text(13, " MENU = STOP THE BRIDGE", mark);
            flush();
        }
        uint32_t k = z50_keys(services);
        if (!k) { held = 0; services->tk_dly_tsk(50); continue; }
        if (held) { services->tk_dly_tsk(50); continue; }
        held = 1;
        if (k & Z50_MENU) { break; }
        if (k & Z50_OK) { dirty = 1; }                 /* refresh the LIVE row */
    }
    m->magic = 0;
    *(volatile uint32_t *)BR_PTR_CELL = 0;
    __asm__ volatile("dsb" ::: "memory");
    services->cache_clean((void *)BR_PTR_CELL, 4u);
    services->cache_clean((void *)m, sizeof *m);
    services->free((void *)m);
    log_line("BRIDGE OFF");
    log_save();
}

/* ===================================================================== main */
int32_t vdlab_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    int32_t ui[UI_TASK_COUNT];
    char b[96], *o;
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    dim = z50_yuv_pair(150, 150, 150);

    log_line("VDLAB 2");
    api->tk_dly_tsk(300);
    table = table_view();
    o = put_s(b, "TABLE VIEW "); put_x(o, (uint32_t)table);
    log_line(b);
    int ok = table_ok();
    log_line(ok ? "TABLE MATCHES STOCK LAYOUT" : table ? "TABLE DIFFERENT: MODES READ ONLY"
                                                      : "NO WRITABLE TABLE: MODES READ ONLY");
    log_line(og_selected() ? "OG SELECTED" : "OG NOT SELECTED (LADDER WILL REFUSE)");
    log_word("ENC PARAMS PTR", ENC_PARAMS_PTR);
    log_word("ACT", ACT_WORD);
    log_word("CFG SIZE/FPS", 0xc1d77218u);
    log_save();

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " VDLAB  VIDEO LAB Z50", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " ARROWS MOVE  OK RUN", TEXT_COLUMNS, dim, paper);
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }

    static const char *ITEMS[] = { "MODES  BITRATE GOP CARD", "LADDER  AUTO MAX SIZE",
                                   "RUN    NKA FROM CARD", "RAM    PEEK DUMP POKE",
                                   "USB    BRIDGE: PC CONSOLE", "EXIT" };
#define MAIN_ITEMS 6u
    uint32_t cursor = 0, held = 1, dirty = 1;
    for (;;) {
        if (*api->stop_request) { break; }
        if (dirty) {
            dirty = 0;
            for (uint32_t r = 1; r < TEXT_ROWS - 1; r++) { row_text(r, "", ink); }
            for (uint32_t i = 0; i < MAIN_ITEMS; i++) {
                o = put_s(b, cursor == i ? ">" : " "); o = put_s(o, " "); put_s(o, ITEMS[i]);
                row_text(2 + i * 2u, b, cursor == i ? mark : ink);
            }
            row_text(13, ok ? " MODE TABLE WRITABLE" : " MODE TABLE READ ONLY", ok ? dim : mark);
            flush();
        }
        uint32_t k = z50_keys(api);
        if (!k) { held = 0; api->tk_dly_tsk(20); continue; }
        if (held) { api->tk_dly_tsk(20); continue; }
        held = 1;
        if (k & Z50_MENU) { break; }
        if (k & Z50_UP) { cursor = cursor ? cursor - 1u : MAIN_ITEMS - 1u; dirty = 1; }
        if (k & Z50_DOWN) { cursor = (cursor + 1u) % MAIN_ITEMS; dirty = 1; }
        if (k & Z50_OK) {
            if (cursor == 0) { modes_screen(); }
            else if (cursor == 1) { ladder_screen(); }
            else if (cursor == 2) { run_screen(); }
            else if (cursor == 3) { ram_screen(); }
            else if (cursor == 4) { bridge_screen(); }
            else { break; }
            dirty = 1;
        }
    }
    prm_off();                                          /* never leave the size hooks armed */
    log_line("EXIT");
    log_save();
    if (have_screen) { z50_osd_restore(api, &screen); }
    ui_resume(ui);
    return 0x600d;
}
