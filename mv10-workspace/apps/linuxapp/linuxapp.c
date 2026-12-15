/* SPDX-License-Identifier: GPL-3.0-or-later
 * LINUXAPP: boot Linux on the Nikon Z50 from the RUNNING stock firmware (NKA application, way I of docs 46/48).
 *
 * The stock has already powered and started the panel, the EX MCU session and every clock domain. That is the
 * difference from the SAPP path, where none of it happened. The application reads A:\ZIMAGE, A:\Z50.DTB and
 * A:\INITRD.GZ with the stock file service, checks them, then stops T-Kernel and enters the kernel:
 *
 *   1. read the three files in <= 16 KiB pieces (heap buffer, cache_clean_inval before every read) into DDR
 *   2. write the copies out of the cache, wait, read them back from DRAM: the CRC32 must not have changed
 *   3. confirm (OK = go, MENU = leave; until here the camera is untouched)
 *   4. define a handler for a free software interrupt (SGI 15 down to 10) and send it to the OTHER core.
 *      That core's handler switches its own GIC interface off, cleans its data cache, turns MMU and caches
 *      off and enters a wait loop in boot SRAM that behaves like the ROM loop Linux r48 expects
 *      (0x04008FF0 = entry, 0x04008FF8 = 0xBABEBABE)
 *   5. on this core (it has to be core 0): GIC off, clean the data cache, TLB/I-cache/branch predictor
 *      invalidated, MMU/D-cache/I-cache off, r0 = 0, r1 = ~0, r2 = DTB, jump to the zImage in ARM state
 *
 * Every failure before step 4 restores the screen, resumes the interface tasks and returns an error code.
 * Step 4 sends an interrupt and is the point of no return; if the other core does not answer in a second the
 * handler is removed again. After step 5 the stock is gone: switching off is the way back.
 *
 * Rules kept: no ldrex/strex; the display controller, the USB block and the clock/power registers are not
 * written (switching the UI layer to the Linux frame buffer is a compile-time option, off by default);
 * the card is only read, plus one log file A:\LNXAPP.TXT.
 *
 * Evidence tags in comments: [K] camera, [S] stock bytes, [Spec] T-Kernel / ARM documents, [Code] source read,
 * [G] hypothesis, to be checked on the camera. Built by src\build_linuxapp.py through the project's build_nka.py.
 */
#include <stdint.h>
#include "fw/app_api.h"
#include "z50.h"
#include "z50_text.h"
#include "exclusive.h"

/* ---------------------------------------------------------------- configuration */
#define LZ_ZIMAGE       0xa2000000u      /* the r48 layout (sapp1-layout.json), as under SAPP */
#define LZ_DTB          0xa8000000
#define LZ_INITRD       0xa8100000u
#define LZ_ZIMAGE_MAX   0x027f8000u      /* up to the DTB address */
#define LZ_DTB_MAX      0x00080000u      /* the DTB must end before the initramfs */
#define LZ_INITRD_MAX   0x02000000u      /* 32 MiB: ends far below the frame buffer at 0xDFC00000 */
#define LZ_CHUNK        0x00004000u      /* stock rule: card reads in pieces of at most 16 KiB into heap memory */
#define LZ_PATH_LOG     "A:\\LNXAPP.TXT"
static const char *const LZ_PATHS[4] = { "A:\\ZIMAGE", "A:\\Z50.DTB", "A:\\INITRD.GZ", "A:\\LNXCRC.TXT" };
static const char *const LZ_NAMES[3] = { "ZIMAGE", "DTB", "INITRD" };
static const uint32_t LZ_DST[3] = { LZ_ZIMAGE, LZ_DTB, LZ_INITRD };
static const uint32_t LZ_LIMIT[3] = { LZ_ZIMAGE_MAX, LZ_DTB_MAX, LZ_INITRD_MAX };

/* Boot SRAM words the DSC BootLoader and Linux z50_boot_secondary use. [Code] z50-stages.c:434-459 */
#define LZ_PARK_ADDR    0x04008c00u      /* our wait loop: above the r12 area, below the ROM stacks */
#define LZ_PARK_MARK    0x04008fe0u      /* the parked core writes 'PARK' here before it enters the loop */
#define LZ_MAIL_ENTRY   0x04008ff0u      /* entry address for the secondary core */
#define LZ_MAIL_FLAG    0x04008ff8u      /* 0xBABEBABE = jump; the loop clears it, as the ROM loop does */
#define LZ_PARK_MAGIC   0xbabebabeu
#define LZ_PARK_DONE    0x5041524bu      /* 'PARK' */

#define LZ_SGI_FIRST    15u              /* INTID 0-9 carry the kernel's own interrupts (irq-name table) */
#define LZ_SGI_LAST     10u
#define LZ_GIC_FALLBACK 0x04300000u      /* CBAR as measured on the camera [K]; emulators answer 0 */
/* GIC-400: distributor at CBAR + 0x1000, CPU interfaces at CBAR + 0x2000 [S: 0x10020324-0x10020340;
 * K: HWPROBE-4, GICD_CTLR = 1 at 0x04301000]. The CTLR of the CPU interface is banked: every core has its own. */
#define LZ_GICD_CTLR    0x1000u
#define LZ_GICD_ISEN    0x1100u
#define LZ_GICD_IPRIO   0x1400u
#define LZ_GICD_SGIR    0x1f00u
#define LZ_GICD_CPEND   0x1f20u
#define LZ_GICC_CTLR    0x2000u
#define LZ_INT_TABLE    0xc2974ea8u      /* kernel handler table by INTID [S: literal at 0x10035240]; log only */

#define LZ_LED_REG      0x04282020u      /* card LED, port 9 bit 9 with the write mask in bit 25 */
#define LZ_LED_ON       0x02000200u

#ifndef LZ_FB_SWITCH
#define LZ_FB_SWITCH    0                /* 0 leave the display alone; 1 write the UI layer addresses only;
                                           * 2 also stop and start GRCH0. Start with 0 and poke from Linux. */
#endif
#define LZ_FB_COLOR     0xdfc00000u
#define LZ_FB_ALPHA     0xdfd00000u
#define LZ_GR_BASE      0x20146000u      /* UI layer, GRCH0 */

#define LZ_TICKS_1S     48000000u        /* the stock counter runs at 48 MHz [K] */
#define LZ_SPIN_1S      3000000u         /* loop bound for machines whose counter stands still */

/* Wait loop for the parked core: the words src\park_stub.py assembles for 0x04008C00 (ARM state, MMU off).
 * The same sequence as the ROM loop at HWBOOT 0x127AC [S, disassembled]: WFE, compare the flag with
 * 0xBABEBABE, clear the flag, r0 = entry from 0x04008FF0, branch to it. Linux then runs secondary_startup. */
static const uint32_t LZ_PARK_CODE[] = {
    0xe59f002cu, 0xe59f202cu, 0xe320f002u, 0xf57ff05f, 0xe5901000u, 0xe1510002u, 0x1afffffau, 0xe3a01000u,
    0xe5801000u, 0xf57ff05f, 0xe59f100c, 0xe5910000, 0xe12fff10, 0x04008ff8, 0xbabebabe, 0x04008ff0,
};

/* Reference CRC32 and sizes of the three files: compiled in from the kit by build_linuxapp.py
 * (-DLZ_REFn_CRC / -DLZ_REFn_SIZE), or read from A:\LNXCRC.TXT (six hex numbers). Zero = no reference. */
#ifdef LZ_REF0_CRC
static const uint32_t LZ_REF[6] = { LZ_REF0_CRC, LZ_REF0_SIZE, LZ_REF1_CRC, LZ_REF1_SIZE, LZ_REF2_CRC, LZ_REF2_SIZE };
#else
static const uint32_t LZ_REF[6] = { 0, 0, 0, 0, 0, 0 };
#endif

enum {
    LZ_OK = 0, LZ_ERR_API = -1, LZ_ERR_OVERLAY = -2, LZ_ERR_OPEN = -3, LZ_ERR_READ = -4, LZ_ERR_LONG = -5,
    LZ_ERR_MAGIC = -6, LZ_ERR_CRC = -7, LZ_ERR_QUIET = -8, LZ_ERR_SRAM = -9, LZ_ERR_SGI = -10,
    LZ_ERR_CORE0 = -11, LZ_ERR_PARK = -12, LZ_ERR_MEMORY = -13, LZ_ERR_STOP = -14, LZ_ERR_USER = -100,
};

typedef void (*lz_fp_t)(uint32_t, void *);
typedef struct { uint32_t intatr; lz_fp_t inthdr; } lz_dint_t;    /* T_DINT: TA_HLNG = 1 */
/* tk_def_int(dintno, pk_dint): the stock ARM wrapper [S: 40 761 calls per boot]. */
static int32_t (*const tk_def_int_addr)(uint32_t, const void *) = (int32_t (*)(uint32_t, const void *))0x10036000u;

/* ------------------------------------------------------------ ARM-state helpers */
__attribute__((naked, noinline, target("arm"))) static uint32_t arm_mpidr(void)
{
    __asm__("mrc p15, 0, r0, c0, c0, 5\n bx lr");
}
__attribute__((naked, noinline, target("arm"))) static uint32_t arm_cbar(void)
{
    __asm__("mrc p15, 4, r0, c15, c0, 0\n bx lr");
}
__attribute__((naked, noinline, target("arm"))) static uint32_t arm_clidr(void)
{
    __asm__("mrc p15, 1, r0, c0, c0, 1\n bx lr");
}
__attribute__((naked, noinline, target("arm"))) static uint32_t arm_sctlr(void)
{
    __asm__("mrc p15, 0, r0, c1, c0, 0\n bx lr");
}
__attribute__((naked, noinline, target("arm"))) static uint32_t arm_cntpct_lo(void)
{
    __asm__("isb\n mrrc p15, 0, r0, r1, c14\n bx lr");
}
/* Only for the task, while it still belongs to T-Kernel. The final sequences use "cpsid aif" themselves. */
__attribute__((naked, noinline, target("arm"))) static void arm_irq_off(void)
{
    __asm__("cpsid if\n bx lr");
}
__attribute__((naked, noinline, target("arm"))) static void arm_irq_on(void)
{
    __asm__("cpsie if\n bx lr");
}

static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }
static uint32_t gic_base(void)
{
    uint32_t c = arm_cbar() & 0xffff0000u;     /* [S] 0x10020324-0x10020340: the stock takes GICD/GICC from CBAR */
    return c ? c : LZ_GIC_FALLBACK;
}

/* ---------------------------------------------------------------- CRC32 (zlib) */
static uint32_t crc_table[256];
static void crc_init(void)
{
    for (uint32_t n = 0; n < 256; n++) {
        uint32_t c = n;
        for (uint32_t k = 0; k < 8; k++) { c = (c & 1u) ? 0xedb88320u ^ (c >> 1) : c >> 1; }
        crc_table[n] = c;
    }
}
/* zlib's CRC32 (reflected polynomial 0xEDB88320). The boundary convention: the stored value is the raw
 * register inverted; zlib starts the register at 0xffffffff, so the chain starts from 0. The wrong
 * convention (start 0xffffffff with the same inversions) was caught by the Unicorn test: the application
 * refused its own kit with LZ_ERR_CRC and changed nothing. */
static uint32_t crc32_bytes(uint32_t crc, const uint8_t *p, uint32_t n)
{
    uint32_t c = ~crc;
    for (uint32_t i = 0; i < n; i++) { c = crc_table[(c ^ p[i]) & 0xffu] ^ (c >> 8); }
    return ~c;
}
/* The same over memory, byte-wise, so that a length that is not a multiple of four gives the same value. */
static uint32_t crc32_mem(uint32_t crc, uint32_t at, uint32_t n)
{
    uint32_t c = ~crc;
    for (uint32_t i = 0; i < n; i++) {
        uint32_t b = (rd(at & ~3u) >> ((at & 3u) * 8u)) & 0xffu;   /* aligned word: no unaligned access */
        c = crc_table[(c ^ b) & 0xffu] ^ (c >> 8);
        at++;
    }
    return ~c;
}
static uint32_t crc32_file_start(void) { return 0u; }
static uint32_t be32(uint32_t v) { return (v >> 24) | ((v >> 8) & 0xff00u) | ((v << 8) & 0xff0000u) | (v << 24); }

/* ---------------------------------------------------------------- log and screen */
#define LOG_SIZE 0x1800u
static char log_text[LOG_SIZE];
static uint32_t log_used;
static const app_api_t *volatile services;
static uint32_t ink, paper, mark;
static int32_t ui[UI_TASK_COUNT];
static int ui_stopped;
static z50_osd_save_t saved;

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
    log_text[log_used++] = '\r';
    log_text[log_used++] = '\n';
}
static void log_hex(const char *tag, uint32_t a, uint32_t b)
{
    char line[96], *o = put_s(line, tag);
    o = put_x(put_s(o, " "), a, 8);
    put_x(put_s(o, " "), b, 8);
    log_line(line);
}
static int log_save(void) { return z50_save(services, LZ_PATH_LOG, log_text, log_used); }

/* The lines under the title, the whole overlay opaque. */
static void screen(const char *const *lines, uint32_t count, uint32_t first_colour)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&s, 0, r, "", TEXT_COLUMNS, ink, paper); }
    text_line(&s, 0, 0, " LINUXAPP  Z50", TEXT_COLUMNS, paper, ink);
    for (uint32_t i = 0; i < count && i + 2u < TEXT_ROWS; i++) {
        text_line(&s, 0, i + 2u, lines[i], TEXT_COLUMNS, i == 0 ? first_colour : ink, paper);
    }
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    z50_osd_flush(services, &s);
}

/* ---------------------------------------------------------------- files */
typedef struct { uint32_t crc, size; } lz_sum_t;
static lz_sum_t loaded[3], reference[3];

/* One file into DDR. 0 or an error code; the CRC32 is computed over the bytes as they arrive. */
static int load_file(const char *path, uint32_t dst, uint32_t limit, lz_sum_t *out, uint8_t *buf)
{
    z50_file_t f;
    uint32_t crc = crc32_file_start(), total = 0, rounds = 0;
    out->crc = 0;
    out->size = 0;
    if (!z50_open_read(services, &f, path)) { return LZ_ERR_OPEN; }
    for (;;) {
        uint32_t got = 0;
        if (total >= limit) { services->file_close(&f); return LZ_ERR_LONG; }
        services->cache_clean_inval(buf, LZ_CHUNK);            /* the card fills the buffer behind the cache */
        if (((uint32_t (*)(void *, void *, uint32_t, uint32_t *))0x102e37b9u)(&f, buf, LZ_CHUNK, &got) != Z50_FILE_OK) {
            services->file_close(&f);
            return LZ_ERR_READ;
        }
        if (got > LZ_CHUNK || total + got > limit) { services->file_close(&f); return LZ_ERR_LONG; }
        for (uint32_t i = 0; i < got; i += 4u) {               /* bytes: files need not be a multiple of four */
            uint32_t w = 0;
            for (uint32_t k = 0; k < 4u && i + k < got; k++) { w |= (uint32_t)buf[i + k] << (8u * k); }
            wr(dst + i, w);
        }
        crc = crc32_bytes(crc, buf, got);
        dst += got;
        total += got;
        if (*services->stop_request) { services->file_close(&f); return LZ_ERR_STOP; }
        if (got != LZ_CHUNK) { break; }
        if (!(++rounds & 15u)) { services->tk_dly_tsk(1); }     /* the application task has a high priority */
    }
    services->file_close(&f);
    out->crc = crc;
    out->size = total;
    return LZ_OK;
}

/* Reference sums: A:\LNXCRC.TXT on the card wins over the values compiled in. Six hex numbers:
 * crc size for ZIMAGE, DTB, INITRD. Without "0x". */
static void read_reference(uint8_t *buf, uint32_t buf_size)
{
    z50_file_t f;
    uint32_t n = 0, k = 0, value[6];                 /* no initialiser: -nostdlib has no memset */
    for (uint32_t i = 0; i < 3; i++) { reference[i].crc = LZ_REF[2 * i]; reference[i].size = LZ_REF[2 * i + 1]; }
    if (!z50_open_read(services, &f, LZ_PATHS[3])) { return; }
    services->cache_clean_inval(buf, buf_size);
    if (((uint32_t (*)(void *, void *, uint32_t, uint32_t *))0x102e37b9u)(&f, buf, buf_size, &n) == Z50_FILE_OK && n > 0) {
        for (uint32_t i = 0; i < n && k < 6;) {
            uint32_t digit = 0;
            if (buf[i] == '0' && i + 1u < n && (buf[i + 1u] | 32u) == 'x') { i += 2u; continue; }
            value[k] = 0;
            for (; i < n; i++) {
                uint32_t c = buf[i], d = c >= '0' && c <= '9' ? c - '0' : (c | 32u) >= 'a' && (c | 32u) <= 'f' ? (c | 32u) - 'a' + 10u : 0xffu;
                if (d > 15u || digit >= 8u) { break; }
                value[k] = value[k] * 16u + d;
                digit++;
            }
            if (digit) { k++; }
        }
        if (k == 6) {
            for (uint32_t i = 0; i < 3; i++) { reference[i].crc = value[2 * i]; reference[i].size = value[2 * i + 1]; }
        }
    }
    services->file_close(&f);
}

/* Is anybody writing here? Two passes over the area from memory, a third of a second apart, nothing written. */
static int area_quiet(uint32_t at, uint32_t size)
{
    uint32_t a, b;
    services->cache_inval((void *)at, size);
    a = crc32_mem(crc32_file_start(), at, size);
    services->tk_dly_tsk(300);
    services->cache_inval((void *)at, size);
    b = crc32_mem(crc32_file_start(), at, size);
    return a == b;
}

/* ---------------------------------------------------------------- core 1: the interrupt handler */
static volatile uint32_t lz_abort;              /* the task sets it when the park is given up */

/* Clean the data cache of THIS core by set/way for every level CLIDR lists, then MMU and caches off,
 * mark, jump to the SRAM loop. ARM state, registers only, no stack, never returns. It runs under the
 * identity page table of the stock (VA = PA [S: l1table_stock.txt]), so the literals stay reachable.
 * [K] HWPROBE-4: CLIDR = 0x09200003, L1 I and D only, no L2; L1 D 32 KiB, 64 B lines, 4 ways, write-back
 * (SCTLR = 0x00C5187D). The set/way walk is the one of stubby cache_v7.c (v7_maint_dcache_level_setway).
 * The rest is the ROM deinit 0xA17C: MMU, D-cache, I-cache off, TLB and branch predictor invalidated. */
__attribute__((naked, noinline, target("arm"))) static void park_asm(void)
{
    __asm__(
        " cpsid   aif\n"
        " mrc     p15, 1, r0, c0, c0, 1\n"       /* CLIDR */
        " mov     r3, #0\n"                       /* level */
        "1:\n"
        " mov     r2, r3, lsl #1\n"
        " add     r2, r2, r3\n"                   /* 3 * level */
        " mov     r1, r0, lsr r2\n"
        " and     r1, r1, #7\n"
        " cmp     r1, #2\n"                       /* 0 none, 1 instruction only: nothing to clean */
        " blt     4f\n"
        " mov     r2, r3, lsl #1\n"               /* CSSELR: the level, data cache */
        " mcr     p15, 2, r2, c0, c0, 0\n"
        " isb\n"
        " mrc     p15, 1, r1, c0, c0, 0\n"       /* CCSIDR */
        " and     r2, r1, #7\n"
        " add     r2, r2, #4\n"                   /* log2 of the line length in bytes */
        " mov     r6, #0x3ff\n"
        " and     r6, r6, r1, lsr #3\n"           /* ways - 1 */
        " clz     r5, r6\n"                       /* way shift */
        " mov     r4, #0x7fff\n"
        " and     r4, r4, r1, lsr #13\n"          /* sets - 1 */
        " mov     r8, r6\n"
        "2:\n"
        " mov     r7, r4\n"
        "3:\n"
        " orr     r9, r3, r8, lsl r5\n"
        " orr     r9, r9, r7, lsl r2\n"
        " mcr     p15, 0, r9, c7, c14, 2\n"      /* DCCISW: clean and invalidate by set/way */
        " subs    r7, r7, #1\n"
        " bge     3b\n"
        " subs    r8, r8, #1\n"
        " bge     2b\n"
        "4:\n"
        " add     r3, r3, #1\n"
        " cmp     r3, #7\n"
        " ble     1b\n"
        " dsb     sy\n"
        " mov     r0, #0\n"
        " mcr     p15, 0, r0, c8, c7, 0\n"       /* TLBIALL */
        " mcr     p15, 0, r0, c7, c5, 0\n"       /* ICIALLU */
        " mcr     p15, 0, r0, c7, c5, 6\n"       /* BPIALL */
        " dsb     sy\n"
        " isb\n"
        " mrc     p15, 0, r0, c1, c0, 0\n"
        " bic     r0, r0, #5\n"                   /* MMU and D-cache off */
        " bic     r0, r0, #0x1000\n"             /* I-cache off */
        " mcr     p15, 0, r0, c1, c0, 0\n"
        " isb\n"
        " ldr     r3, =0x04008fe0\n"
        " ldr     r4, =0x5041524b\n"
        " str     r4, [r3]\n"                    /* 'PARK': this core is done */
        " ldr     pc, =0x04008c00\n"
        " .ltorg\n");
}

/* T-Kernel TA_HLNG handler (SVC mode, interrupts masked), running on the core that acknowledged the SGI
 * [S: the IRQ entry 0x10035198 dispatches ONE table by INTID, SGI numbers included]. A normal return when
 * the task has given up meanwhile; otherwise this core never comes back to T-Kernel. */
static void park_isr(uint32_t dintno, void *sp)
{
    (void)dintno;
    (void)sp;
    if (lz_abort) { return; }
    wr(gic_base() + LZ_GICC_CTLR, 0);                 /* banked: only this core's interface */
    park_asm();
}

/* ---------------------------------------------------------------- core 0: the entry into Linux */
__attribute__((naked, noinline, target("arm"))) static void handoff_asm(void)
{
    __asm__(
        " cpsid   aif\n"
        " ldr     r10, =0x04300000\n"            /* CBAR as measured on the camera [K] */
        " mov     r0, #0\n"
        " mov     r1, #0x2000\n"
        " str     r0, [r10, r1]\n"               /* GICC_CTLR: this core's interface */
        " mov     r1, #0x1000\n"
        " str     r0, [r10, r1]\n"               /* GICD_CTLR: the distributor, every source */
        " dsb     sy\n"
        " mrc     p15, 1, r0, c0, c0, 1\n"
        " mov     r3, #0\n"
        "1:\n"
        " mov     r2, r3, lsl #1\n"
        " add     r2, r2, r3\n"
        " mov     r1, r0, lsr r2\n"
        " and     r1, r1, #7\n"
        " cmp     r1, #2\n"
        " blt     4f\n"
        " mov     r2, r3, lsl #1\n"
        " mcr     p15, 2, r2, c0, c0, 0\n"
        " isb\n"
        " mrc     p15, 1, r1, c0, c0, 0\n"
        " and     r2, r1, #7\n"
        " add     r2, r2, #4\n"
        " mov     r6, #0x3ff\n"
        " and     r6, r6, r1, lsr #3\n"
        " clz     r5, r6\n"
        " mov     r4, #0x7fff\n"
        " and     r4, r4, r1, lsr #13\n"
        " mov     r8, r6\n"
        "2:\n"
        " mov     r7, r4\n"
        "3:\n"
        " orr     r9, r3, r8, lsl r5\n"
        " orr     r9, r9, r7, lsl r2\n"
        " mcr     p15, 0, r9, c7, c14, 2\n"      /* DCCISW over both cores' leftovers in this L1 */
        " subs    r7, r7, #1\n"
        " bge     3b\n"
        " subs    r8, r8, #1\n"
        " bge     2b\n"
        "4:\n"
        " add     r3, r3, #1\n"
        " cmp     r3, #7\n"
        " ble     1b\n"
        " dsb     sy\n"
        " mov     r0, #0\n"
        " mcr     p15, 0, r0, c8, c7, 0\n"       /* TLBIALL */
        " mcr     p15, 0, r0, c7, c5, 0\n"       /* ICIALLU */
        " mcr     p15, 0, r0, c7, c5, 6\n"       /* BPIALL */
        " dsb     sy\n"
        " isb\n"
        " mrc     p15, 0, r0, c1, c0, 0\n"
        " bic     r0, r0, #5\n"                   /* MMU and D-cache off */
        " bic     r0, r0, #0x1000\n"             /* I-cache off */
        " mcr     p15, 0, r0, c1, c0, 0\n"
        " isb\n"
        " msr     cpsr_c, #0xd3\n"               /* SVC mode, A/I/F masked: the kernel's conditions */
        " mov     r0, #0\n"
        " mvn     r1, #0\n"                       /* r1 = machine type: none, DTB in r2 */
        " ldr     r2, =0xa8000000\n"
        " ldr     r3, =0xa2000000\n"
        " bx      r3\n"
        " .ltorg\n");
}

/* From the SGI on there is no way back to the stock. Everything before it is undone on a failure. */
static int park_other_core(uint32_t *sgi_used)
{
    uint32_t gic = gic_base(), sgi, i, tries, start;
    lz_dint_t d;
    volatile uint8_t *prio;
    int32_t defined = LZ_ERR_SGI;
    if (!(rd(gic + LZ_GICD_CTLR) & 1u)) { return LZ_ERR_SGI; }

    /* 1. the wait loop for Linux and the mailbox words (SRAM is strongly ordered in the stock table).
     *    Done before anything is defined in the kernel: a core that does not keep SRAM cannot be parked. */
    wr(LZ_MAIL_ENTRY, 0);
    wr(LZ_MAIL_FLAG, 0);
    wr(LZ_PARK_MARK, 0);
    for (i = 0; i < sizeof LZ_PARK_CODE / 4u; i++) { wr(LZ_PARK_ADDR + 4u * i, LZ_PARK_CODE[i]); }
    for (i = 0; i < sizeof LZ_PARK_CODE / 4u; i++) {
        if (rd(LZ_PARK_ADDR + 4u * i) != LZ_PARK_CODE[i]) { return LZ_ERR_SRAM; }
    }

    /* 2. a software interrupt nobody uses: INTID 10..15, the kernel's own ones are 0..9 */
    d.intatr = 1;                                       /* TA_HLNG */
    d.inthdr = park_isr;
    for (sgi = LZ_SGI_FIRST + 1u; sgi-- > LZ_SGI_LAST;) {
        defined = tk_def_int_addr(sgi, &d);
        if (defined == 0) { break; }
    }
    if (defined != 0) { return LZ_ERR_SGI; }
    *sgi_used = sgi;

    /* 3. this task has to be core 0: the DTB lists cpu@f00 first and Linux boots on the core it is entered */
    arm_irq_off();
    if ((arm_mpidr() & 0xffu) != 0u) { arm_irq_on(); tk_def_int_addr(sgi, 0); return LZ_ERR_CORE0; }

    /* 4. the stock leaves priority 0xF8 for these interrupts, equal to the interface mask 0xF8 [K]: raise it.
     *    Target list filter 1 = every core but this one. No kernel call after this line. */
    prio = (volatile uint8_t *)(gic + LZ_GICD_IPRIO + sgi);
    i = *prio;
    *prio = 0x80u;
    start = arm_cntpct_lo();
    wr(gic + LZ_GICD_SGIR, 0x01000000u | sgi);
    for (tries = 0; rd(LZ_PARK_MARK) != LZ_PARK_DONE; tries++) {
        if ((arm_cntpct_lo() - start) >= LZ_TICKS_1S || tries >= LZ_SPIN_1S) {
            lz_abort = 1;                               /* a handler that starts late has to return */
            wr(gic + LZ_GICD_CPEND + 4u * (sgi >> 2), 1u << (8u * (sgi & 3u)));
            *prio = (uint8_t)i;
            arm_irq_on();
            tk_def_int_addr(sgi, 0);
            return LZ_ERR_PARK;
        }
    }
#if LZ_FB_SWITCH
    wr(LZ_GR_BASE + 0x440u, LZ_FB_COLOR);
    wr(LZ_GR_BASE + 0x4c0u, LZ_FB_ALPHA);
#endif
#if LZ_FB_SWITCH > 1
    wr(LZ_GR_BASE, 2);                                  /* stop the UI layer, as the stock does for every change */
    for (volatile uint32_t n = 0; n < 20000; n++) { }
    wr(LZ_GR_BASE + 0x440u, LZ_FB_COLOR);
    wr(LZ_GR_BASE + 0x4c0u, LZ_FB_ALPHA);
    wr(LZ_GR_BASE, 1);
#endif
    wr(LZ_LED_REG, LZ_LED_ON);
    handoff_asm();
    return LZ_OK;                                       /* not reached */
}

/* ---------------------------------------------------------------- application */
/* OK or MENU once the previous press is released; 0 on a stop request or after idle_ms without a key. */
static uint32_t wait_key(uint32_t idle_ms)
{
    for (uint32_t i = 0; i < 90u && (z50_keys(services) & (Z50_MENU | Z50_OK)); i++) { services->tk_dly_tsk(33); }
    uint32_t t0 = z50_ms();
    while (!*services->stop_request && z50_ms() - t0 < idle_ms) {
        uint32_t keys = z50_keys(services) & (Z50_MENU | Z50_OK);
        if (keys) { return keys; }
        services->tk_dly_tsk(33);
    }
    return 0;
}

static void leave_exclusive(void)
{
    for (uint32_t i = 0; i < 60u && (z50_keys(services) & (Z50_MENU | Z50_OK)); i++) { services->tk_dly_tsk(33); }
    z50_osd_restore(services, &saved);
    ui_resume(ui);
    ui_stopped = 0;
}

static const char *error_text(int32_t e)
{
    switch (e) {
    case LZ_ERR_API: return "LOADER TOO OLD";
    case LZ_ERR_OVERLAY: return "OVERLAY NOT RECOGNISED";
    case LZ_ERR_OPEN: return "FILE MISSING (ZIMAGE Z50.DTB INITRD.GZ)";
    case LZ_ERR_READ: return "CARD READ ERROR";
    case LZ_ERR_LONG: return "FILE TOO LONG";
    case LZ_ERR_MAGIC: return "BAD FILE FORMAT";
    case LZ_ERR_CRC: return "CRC WRONG: KIT AND LINUXAPP DIFFER";
    case LZ_ERR_QUIET: return "DDR AREA IN USE OR UNSTABLE";
    case LZ_ERR_SRAM: return "BOOT SRAM NOT RETAINED";
    case LZ_ERR_SGI: return "NO FREE SOFTWARE INTERRUPT";
    case LZ_ERR_CORE0: return "NOT ON CORE 0, TRY AGAIN";
    case LZ_ERR_PARK: return "CORE 1 DID NOT ANSWER";
    case LZ_ERR_MEMORY: return "OUT OF HEAP";
    case LZ_ERR_STOP: return "STOPPED";
    default: return "EXIT";
    }
}

int32_t linuxapp_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    char line[6][48], text[96], *o;
    const char *lines[9];
    int32_t result = LZ_OK;
    uint32_t gic, sgi = 0, i;
    (void)argc;
    (void)arg;
    services = api;
    if (api->version < 1u) { return LZ_ERR_API; }
    api->tk_dly_tsk(300);                               /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s)) { return LZ_ERR_OVERLAY; }   /* the confirmation needs the overlay layer */
    ink = z50_yuv_pair(235, 235, 235);
    paper = z50_yuv_pair(0, 0, 60);
    mark = z50_yuv_pair(255, 220, 0);
    crc_init();
    gic = gic_base();
    log_line("LINUXAPP 1");
    log_hex("MPIDR SCTLR", arm_mpidr(), arm_sctlr());
    log_hex("CLIDR CBAR", arm_clidr(), arm_cbar());
    log_hex("GICD_CTLR ISEN0", rd(gic + LZ_GICD_CTLR), rd(gic + LZ_GICD_ISEN));
    log_hex("INTTBL15 INTTBL10", rd(LZ_INT_TABLE + 4u * 15u), rd(LZ_INT_TABLE + 4u * 10u));
    log_save();                                         /* on the card before anything else */

    uint8_t *buf = api->malloc(LZ_CHUNK, 0);
    if (!buf) { return LZ_ERR_MEMORY; }
    read_reference(buf, 256);
    for (i = 0; i < 3 && result == LZ_OK; i++) {
        if (reference[i].size && !area_quiet(LZ_DST[i], reference[i].size)) { result = LZ_ERR_QUIET; break; }
        result = load_file(LZ_PATHS[i], LZ_DST[i], LZ_LIMIT[i], &loaded[i], buf);
        log_hex(LZ_NAMES[i], loaded[i].size, loaded[i].crc);
        log_save();
    }
    api->free(buf);
    if (result == LZ_OK && rd(LZ_ZIMAGE + 36u) != 0x016f2818u) { result = LZ_ERR_MAGIC; }       /* "magic" of an ARM zImage */
    if (result == LZ_OK && (rd(LZ_DTB) != 0xedfe0dd0u || be32(rd(LZ_DTB + 4u)) != loaded[1].size)) { result = LZ_ERR_MAGIC; }   /* d0 0d fe ed */
    if (result == LZ_OK && (rd(LZ_INITRD) & 0xffffu) != 0x8b1fu) { result = LZ_ERR_MAGIC; }     /* gzip */
    for (i = 0; i < 3 && result == LZ_OK; i++) {          /* no reference: the CRC is shown, not enforced */
        if ((reference[i].crc || reference[i].size) && (reference[i].crc != loaded[i].crc || reference[i].size != loaded[i].size)) {
            result = LZ_ERR_CRC;
        }
    }
    if (result == LZ_OK) {
        /* out of the cache, a pause, back from memory: nobody may have written into the copies */
        for (i = 0; i < 3; i++) { api->cache_clean_inval((void *)LZ_DST[i], loaded[i].size); }
        api->tk_dly_tsk(300);
        for (i = 0; i < 3 && result == LZ_OK; i++) {
            api->cache_inval((void *)LZ_DST[i], loaded[i].size);
            if (crc32_mem(crc32_file_start(), LZ_DST[i], loaded[i].size) != loaded[i].crc) { result = LZ_ERR_QUIET; }
        }
        log_hex("VERIFY", (uint32_t)result, 0);
        log_save();
    }
    if (result == LZ_OK) {
        /* from here the interface is ours: the stock must not repaint over the last screen it will ever show */
        ui_suspend(ui);
        ui_stopped = 1;
        z50_osd_save(api, &saved);
        for (i = 0; i < 3; i++) {
            o = put_s(line[i], LZ_NAMES[i]);
            o = put_s(put_d(o, loaded[i].size), "  ");
            o = put_x(o, loaded[i].crc, 8);
            put_s(o, (reference[i].crc || reference[i].size) ? "  OK" : "  NO REFERENCE");
        }
        lines[0] = "OK = BOOT LINUX. THE CAMERA IS LINUX UNTIL POWER OFF";
        lines[1] = "MENU = EXIT. THE CAMERA IS NOT CHANGED";
        lines[2] = line[0];
        lines[3] = line[1];
        lines[4] = line[2];
        lines[5] = "PLUG USB TO THE PC AFTER ONE MINUTE";
        lines[6] = "PULL THE BATTERY IF NOTHING HAPPENS IN 3 MIN";
        screen(lines, 7, mark);
        if (wait_key(120000u) != Z50_OK) { result = LZ_ERR_USER; }
        if (result == LZ_OK) {
            log_line("HANDOFF: CORE 1 PARK, THEN LINUX");
            log_save();                                 /* last card write before the stock stops */
            result = park_other_core(&sgi);
        }
    }
    if (result != LZ_OK) {
        o = put_s(text, "CODE ");
        o = put_d(o, (uint32_t)-(int32_t)result);
        put_s(o, result == LZ_ERR_USER ? "" : "  LOG A:\\LNXAPP.TXT");
        lines[0] = result == LZ_ERR_USER ? "EXIT" : error_text(result);
        lines[1] = text;
        for (i = 0; i < 3; i++) {
            o = put_s(line[i], LZ_NAMES[i]);
            o = put_s(put_d(o, loaded[i].size), "  ");
            put_x(o, loaded[i].crc, 8);
            lines[2 + i] = line[i];
        }
        lines[5] = "MENU = EXIT";
        screen(lines, result == LZ_ERR_USER ? 2u : 6u, mark);
        wait_key(result == LZ_ERR_USER ? 1500u : 15000u);
    }
    if (ui_stopped) { leave_exclusive(); }
    log_hex("EXIT", (uint32_t)result, sgi);
    log_save();
    return result;
}
