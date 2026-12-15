/* SPDX-License-Identifier: GPL-3.0-or-later
 * HWPROBE 4: survey of the Nikon Z50 main processor, run as an NKA application (Apps line, movie mode).
 * Writes A:\HWPROBE.TXT; the file is saved after every stage, so a hang still leaves the earlier stages.
 * Stage 15 also writes A:\HWBOOT.BIN.
 *
 * Stages (the number is shown on the screen and written as "== N" in the log):
 *  1 processor mode and identification registers (cores in the cluster: L2CTLR[25:24] + 1)
 *  2 caches (CCSIDR), FPU / NEON (CPACR, MVFR)
 *  3 interrupt controller at CBAR: GICD_TYPER, groups, every enabled line with priority, target, trigger
 *  4 translation table: every mapped range with its attributes
 *  5 clocks: Generic Timer against the kernel clock, core frequency (dependent-add chain, PMU cycle counter)
 *  6 memory speed, which cores run the task, two tasks at once
 *  7 RAM aliases inside the window the USB debugger already reads (0x80000000..0xd1000000)
 *  8 the two memory pools of the firmware's malloc: size, free bytes, largest free block
 *  9 RAM aliases outside that window
 * 10 per-core registers: the task waits until it lands on each core and reads them there
 * 11 CRC-32 of every 64 KiB of the first megabytes of the firmware code as it is executed (the RAM copy)
 * 12 the RAM copy of the code: one word written back with the SAME value through its RAM address
 * 13 RAM proof by writing: a word above the known window is inverted, read back and restored (interrupts off)
 * 14 secure or non-secure state: SCR is read with our own vector table in VBAR for a few instructions
 *    (HWPROBE 3: the table is copied to a 32-byte aligned heap buffer first; HWPROBE 2 skipped this stage)
 * 15 the first 256 KiB of the code as executed (0x10000000..0x1003ffff) to A:\HWBOOT.BIN: 0x10000000..0x1001ffff
 *    is not in the update file, 0x10020000.. is (file offset 0), so the dump checks itself against the file
 * 16 core frequency sampled 8 times over 4 s (does the firmware change it while we run?)
 * 17 read-only words of the blocks the kernel start code programs with a "set, start, wait for ready" sequence
 *    (FUN_10023cc4: 0x2002xxxx / 0x2004xxxx, FUN_100205b0: 0x20023xxx) [S, hypothesis: memory controllers];
 *    the log is saved before every group, so a bus hang shows which group it was
 * 18 read-only words of the TOP block 0x2B200000 (offsets the boot loader / firmware use: +0x000..+0x05c,
 *    +0x100..+0x15c, +0x200..+0x23c), the block-reset word block 0x2B000000..+0x1c and 0x28000000..+0x1c [S]
 * 19 L1 data prefetch: ACTLR[14:13] (L1PCTL) is 0 on the camera (reset value 3). The stage measures memcpy and
 *    a read loop with the stock ACTLR, then with L1PCTL = 3 on every core, then with the stock value written back.
 *    The camera runs in the secure state (HWPROBE 3), so ACTLR is writable. Each core is written only while the
 *    task runs on it with interrupts off; the stock value is restored on every core before the stage ends.
 *
 * Writes done: our own heap buffers; CSSELR, CPACR, PMCR, PMCNTENSET, VBAR, ACTLR (each put back); I-cache and
 * branch predictor invalidation (stage 14);
 * stage 12: one word of the code copy, same value; stage 13: up to four RAM words, each restored at once.
 */
#include <stdint.h>
#include "z50_text.h"

#define LOG_SIZE 0x10000u
#define CHAIN_ADDS 62u
#define CHAIN_N 2000u
#define WINDOW_LO 0x80000000u
#define WINDOW_HI 0xd1000000u
#define TRUSTED_ROOT 0x10030000u

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark;
static uint32_t screen_row;

/* ---------- text ---------- */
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
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static void log_x(const char *key, uint32_t value)
{
    char b[80], *o = put_s(b, key);
    o = put_s(o, "="); put_x(o, value, 8);
    log_line(b);
}
static void log_d(const char *key, uint32_t value)
{
    char b[80], *o = put_s(b, key);
    o = put_s(o, "="); put_d(o, value);
    log_line(b);
}
static void log_save(void) { z50_save(services, "A:\\HWPROBE.TXT", log_text, log_used); }

static void show(const char *text, uint32_t colour)
{
    z50_osd_t s;
    if (!z50_osd(services, &s)) { return; }
    if (screen_row >= TEXT_ROWS - 1u) { screen_row = 1; }
    text_line(&s, 0, screen_row++, text, TEXT_COLUMNS, colour, paper);
    z50_osd_flush(services, &s);
}
static void stage(uint32_t n, const char *name)
{
    char b[80], *o = put_s(b, "== "); o = put_d(o, n); o = put_s(o, " "); put_s(o, name);
    log_line(b);
    log_save();
    show(b + 3, ink);
}

/* ---------- processor registers ---------- */
#define CP15(op1, crn, crm, op2) __extension__ ({ uint32_t v_; \
    __asm__ volatile("mrc p15, " #op1 ", %0, " #crn ", " #crm ", " #op2 : "=r"(v_)); v_; })
#define CP15_SET(op1, crn, crm, op2, value) \
    __asm__ volatile("mcr p15, " #op1 ", %0, " #crn ", " #crm ", " #op2 "\n isb" : : "r"((uint32_t)(value)))

static uint32_t cpsr(void) { uint32_t v; __asm__ volatile("mrs %0, cpsr" : "=r"(v)); return v; }
static uint32_t irq_off(void) { uint32_t v; __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(v)); return v; }
static void irq_back(uint32_t v) { __asm__ volatile("msr cpsr_c, %0" : : "r"(v)); }
static uint32_t ticks(void)                            /* CNTPCT, low word */
{
    uint32_t lo, hi;
    __asm__ volatile("mrrc p15, 0, %0, %1, c14" : "=r"(lo), "=r"(hi));
    (void)hi;
    return lo;
}
static uint32_t core(void) { return CP15(0, c0, c0, 5) & 0xffu; }
/* vmrs r0, <reg>: FPSID 0xeef00a10, MVFR1 0xeef60a10, MVFR0 0xeef70a10, FPEXC 0xeef80a10 */
#define VMRS(code) __extension__ ({ register uint32_t r0_ __asm__("r0"); \
    __asm__ volatile(".inst.w " #code : "=r"(r0_)); r0_; })

static uint32_t privileged, has_timer, has_l2ctlr, cluster_cores, id_pfr1, gic_base;

static void stage_ids(void)
{
    uint32_t c = cpsr();
    log_x("CPSR", c);
    privileged = (c & 0x1fu) != 0x10u;
    if (!privileged) { log_line("USER MODE: no register access, stop"); return; }
    uint32_t midr = CP15(0, c0, c0, 0), pfr1 = CP15(0, c0, c1, 1), part = (midr >> 4) & 0xfffu;
    log_x("MIDR", midr);
    id_pfr1 = pfr1;
    log_save();
    has_timer = ((pfr1 >> 16) & 15u) != 0;                  /* Generic Timer */
    has_l2ctlr = (midr >> 24) == 0x41u && (part == 0xc07u || part == 0xc0du || part == 0xc0eu || part == 0xc0fu);
    log_x("CTR", CP15(0, c0, c0, 1));
    log_x("TLBTR", CP15(0, c0, c0, 3));
    log_x("MPIDR", CP15(0, c0, c0, 5));
    log_x("REVIDR", CP15(0, c0, c0, 6));
    log_x("ID_PFR0", CP15(0, c0, c1, 0));
    log_x("ID_PFR1", CP15(0, c0, c1, 1));
    log_x("ID_DFR0", CP15(0, c0, c1, 2));
    log_x("ID_MMFR0", CP15(0, c0, c1, 4));
    log_x("ID_MMFR1", CP15(0, c0, c1, 5));
    log_x("ID_MMFR2", CP15(0, c0, c1, 6));
    log_x("ID_MMFR3", CP15(0, c0, c1, 7));
    log_x("ID_ISAR0", CP15(0, c0, c2, 0));
    log_x("ID_ISAR1", CP15(0, c0, c2, 1));
    log_x("ID_ISAR2", CP15(0, c0, c2, 2));
    log_x("ID_ISAR3", CP15(0, c0, c2, 3));
    log_x("ID_ISAR4", CP15(0, c0, c2, 4));
    log_x("CLIDR", CP15(1, c0, c0, 1));
    log_x("SCTLR", CP15(0, c1, c0, 0));
    log_x("ACTLR", CP15(0, c1, c0, 1));
    log_x("CPACR", CP15(0, c1, c0, 2));
    if ((pfr1 >> 4) & 15u) { log_x("NSACR", CP15(0, c1, c1, 2)); log_x("VBAR", CP15(0, c12, c0, 0)); }
    log_x("TTBR0", CP15(0, c2, c0, 0));
    log_x("TTBR1", CP15(0, c2, c0, 1));
    log_x("TTBCR", CP15(0, c2, c0, 2));
    log_x("DACR", CP15(0, c3, c0, 0));
    if (has_timer) { log_x("CNTFRQ", CP15(0, c14, c0, 0)); log_x("CNTKCTL", CP15(0, c14, c1, 0)); }
    else { log_line("no Generic Timer in ID_PFR1: no speed figures"); }
    log_x("PMCR", CP15(0, c9, c12, 0));
    if (has_l2ctlr) {                                         /* Cortex-A7 / A12 / A15 / A17 only */
        uint32_t l2 = CP15(1, c9, c0, 2);
        cluster_cores = ((l2 >> 24) & 3u) + 1u;
        log_x("L2CTLR", l2);
        log_d("CORES_IN_CLUSTER", cluster_cores);
        log_x("CBAR", CP15(4, c15, c0, 0));
    } else { log_line("not a Cortex-A7 class core: L2CTLR and CBAR not read"); }
}

static void stage_caches(void)
{
    uint32_t clidr = CP15(1, c0, c0, 1);
    for (uint32_t level = 0; level < 7u; level++) {
        uint32_t type = (clidr >> (level * 3u)) & 7u;
        if (!type) { break; }
        for (uint32_t ind = 0; ind < 2u; ind++) {
            if (ind ? !(type & 1u) : !(type & 6u)) { continue; }      /* ind 0 = data / unified, 1 = instruction */
            uint32_t saved = irq_off(), old = CP15(2, c0, c0, 0);
            CP15_SET(2, c0, c0, 0, level << 1 | ind);
            uint32_t id = CP15(1, c0, c0, 0);
            CP15_SET(2, c0, c0, 0, old);
            irq_back(saved);
            uint32_t line = 1u << ((id & 7u) + 4u), ways = ((id >> 3) & 0x3ffu) + 1u, sets = ((id >> 13) & 0x7fffu) + 1u;
            char b[96], *o = put_s(b, "CACHE L");
            o = put_d(o, level + 1u); o = put_s(o, ind ? "I" : "D"); o = put_s(o, " CCSIDR="); o = put_x(o, id, 8);
            o = put_s(o, " KB="); o = put_d(o, line * ways * sets / 1024u);
            o = put_s(o, " LINE="); o = put_d(o, line); o = put_s(o, " WAYS="); put_d(o, ways);
            log_line(b);
        }
    }
    /* FPU / NEON: MVFR is readable only with cp10/cp11 access; the old CPACR value is put back */
    uint32_t saved = irq_off(), old = CP15(0, c1, c0, 2), fpsid = 0, mvfr0 = 0, mvfr1 = 0, fpexc = 0;
    CP15_SET(0, c1, c0, 2, old | 0x00f00000u);
    uint32_t now = CP15(0, c1, c0, 2);
    if ((now & 0x00f00000u) == 0x00f00000u) {
        fpsid = VMRS(0xeef00a10); mvfr0 = VMRS(0xeef70a10); mvfr1 = VMRS(0xeef60a10); fpexc = VMRS(0xeef80a10);
    }
    CP15_SET(0, c1, c0, 2, old);
    irq_back(saved);
    log_x("CPACR_STOCK", old);
    log_x("CPACR_WITH_FPU", now);
    log_x("FPSID", fpsid); log_x("MVFR0", mvfr0); log_x("MVFR1", mvfr1); log_x("FPEXC", fpexc);
}

/* ---------- translation table (short descriptors) ---------- */
static const uint32_t *root;
static uint32_t afe, dacr, tre;

static int section_identity(uint32_t address)
{
    uint32_t l1 = root[address >> 20];
    return (l1 & 0x40003u) == 2u && (l1 & 0xfff00000u) == (address & 0xfff00000u);
}
/* 0 = not mapped or not readable; 1 = section, 2 = small page, 3 = large page. *normal = RAM-type memory. */
static int lookup(uint32_t va, uint32_t *pa, uint32_t *normal)
{
    uint32_t l1 = root[va >> 20], ap, tex, cb, kind;
    uint32_t domain = (dacr >> (((l1 >> 5) & 15u) * 2u)) & 3u;
    if ((l1 & 3u) == 2u) {
        *pa = (l1 & 0x40000u) ? (l1 & 0xff000000u) | (va & 0x00ffffffu) : (l1 & 0xfff00000u) | (va & 0x000fffffu);
        ap = (l1 >> 10) & 3u; tex = (l1 >> 12) & 7u; cb = (l1 >> 2) & 3u; kind = 1;
        if (l1 & 0x40000u) { domain = dacr & 3u; }
    } else if ((l1 & 3u) == 1u) {
        uint32_t table = l1 & 0xfffffc00u;
        if (!section_identity(table)) { return 0; }
        uint32_t l2 = ((const uint32_t *)table)[(va >> 12) & 0xffu];
        if (l2 & 2u) {
            *pa = (l2 & 0xfffff000u) | (va & 0xfffu); tex = (l2 >> 6) & 7u; kind = 2;
        } else if (l2 & 1u) {
            *pa = (l2 & 0xffff0000u) | (va & 0xffffu); tex = (l2 >> 12) & 7u; kind = 3;
        } else { return 0; }
        ap = (l2 >> 4) & 3u; cb = (l2 >> 2) & 3u;
    } else { return 0; }
    if (domain != 1u && domain != 3u) { return 0; }
    if (domain == 1u && (afe ? !(ap & 1u) : !ap)) { return 0; }
    *normal = !tre && ((cb & 2u) || tex == 1u || (tex & 4u));
    return (int)kind;
}

static uint32_t run_open, run_start, run_last, run_kind, run_attr, run_delta, run_lines, run_total;
static void run_flush(void)
{
    static const char KIND[] = "?SPLX";
    if (!run_open) { return; }
    run_open = 0;
    run_total++;
    if (run_lines < 500u) {
        char b[96], *o = put_s(b, "MAP ");
        o = put_x(o, run_start, 8); o = put_s(o, "-"); o = put_x(o, run_last, 8);
        *o++ = ' '; *o++ = KIND[run_kind]; o = put_s(o, " PA-VA="); o = put_x(o, run_delta, 8);
        o = put_s(o, " ATTR="); put_x(o, run_attr, 5);
        log_line(b);
        run_lines++;
    }
}
static void run_unit(uint32_t va, uint32_t size, uint32_t kind, uint32_t attr, uint32_t delta)
{
    if (run_open && (va != run_last + 1u || kind != run_kind || attr != run_attr || delta != run_delta)) { run_flush(); }
    if (!run_open) { run_open = 1; run_start = va; run_kind = kind; run_attr = attr; run_delta = delta; }
    run_last = va + size - 1u;
}

static int table_ready(void)
{
    uint32_t sctlr = CP15(0, c1, c0, 0), ttbcr = CP15(0, c2, c0, 2), ttbr0 = CP15(0, c2, c0, 0) & 0xffffc000u;
    afe = (sctlr >> 29) & 1u; tre = (sctlr >> 28) & 1u;
    dacr = CP15(0, c3, c0, 0);
    if (!(sctlr & 1u)) { log_line("MMU OFF"); return 0; }
    if (ttbcr & 0x80000007u) { log_line("TTBCR: long descriptors or split tables, table not walked"); return 0; }
    root = (const uint32_t *)TRUSTED_ROOT;                   /* the image's own table: mapped, the code runs from there */
    if (ttbr0 != TRUSTED_ROOT) {
        uint32_t pa, normal;
        if (!lookup(ttbr0, &pa, &normal) || pa != ttbr0) { log_line("TTBR0 table not reachable"); return 0; }
        root = (const uint32_t *)ttbr0;
    }
    if (tre) { log_x("PRRR", CP15(0, c10, c2, 0)); log_x("NMRR", CP15(0, c10, c2, 1)); }
    return 1;
}

static void stage_table(void)
{
    log_x("TABLE_ROOT", (uint32_t)root);
    log_line("MAP lines: range, S section / P 4K page / L 64K page / X table not readable, PA-VA, descriptor low bits");
    run_open = run_lines = run_total = 0;
    for (uint32_t i = 0; i < 4096u; i++) {
        uint32_t va = i << 20, l1 = root[i];
        if ((l1 & 3u) == 2u) {
            uint32_t pa = (l1 & 0x40000u) ? (l1 & 0xff000000u) | (va & 0x00f00000u) : l1 & 0xfff00000u;
            run_unit(va, 0x100000u, 1, l1 & 0xfffffu, pa - va);
        } else if ((l1 & 3u) == 1u) {
            uint32_t table = l1 & 0xfffffc00u;
            if (!section_identity(table)) { run_unit(va, 0x100000u, 4, l1 & 0x3ffu, table); continue; }
            for (uint32_t j = 0; j < 256u; j++) {
                uint32_t page = va | j << 12, l2 = ((const uint32_t *)table)[j];
                if (l2 & 2u) { run_unit(page, 0x1000u, 2, l2 & 0xfffu, (l2 & 0xfffff000u) - page); }
                else if (l2 & 1u) { run_unit(page, 0x1000u, 3, l2 & 0xffffu, (l2 & 0xffff0000u) - (page & 0xffff0000u)); }
                else { run_flush(); }
            }
        } else { run_flush(); }
        if ((i & 255u) == 255u) { services->tk_dly_tsk(1); }
    }
    run_flush();
    log_d("MAP_RANGES", run_total);
}

/* ---------- interrupt controller ---------- */
static void stage_gic(void)
{
    uint32_t cbar = has_l2ctlr ? CP15(4, c15, c0, 0) & 0xffff8000u : 0, pa, normal;
    if (!cbar) { cbar = 0x2c000000u; log_line("CBAR reads 0: the address of the stock start code is used"); }
    volatile const uint32_t *d = (volatile const uint32_t *)(cbar + 0x1000u);
    if (!root || !lookup((uint32_t)d, &pa, &normal) || pa != (uint32_t)d || normal
        || !lookup(cbar + 0x2000u, &pa, &normal) || pa != cbar + 0x2000u || normal) {
        log_line("GIC registers not mapped as a device at CBAR: skipped");
        return;
    }
    log_x("GIC_BASE", cbar);
    log_line("reading the distributor...");
    log_save();
    gic_base = cbar;
    uint32_t typer = d[1], words = (typer & 0x1fu) + 1u, enabled = 0, shown = 0;
    log_x("GICD_CTLR", d[0]);
    log_x("GICD_TYPER", typer);
    log_x("GICD_IIDR", d[2]);
    log_x("GICD_ICPIDR2", d[0xfe8 / 4]);
    log_d("GIC_CPUS", ((typer >> 5) & 7u) + 1u);
    log_d("GIC_LINES", words * 32u);
    log_d("GIC_SECURITY_EXTENSIONS", (typer >> 10) & 1u);
    log_x("GICD_ITARGETSR0", d[0x800 / 4]);                  /* read-only: the mask of the core that reads it */
    for (uint32_t i = 0; i < words; i++) {
        uint32_t e = d[0x100 / 4 + i];
        char b[96], *o = put_s(b, "GICD_ISENABLER"); o = put_d(o, i); o = put_s(o, "="); o = put_x(o, e, 8);
        o = put_s(o, " IGROUPR="); o = put_x(o, d[0x080 / 4 + i], 8);
        o = put_s(o, " ISACTIVER="); put_x(o, d[0x300 / 4 + i], 8);
        log_line(b);
        for (; e; e &= e - 1u) { enabled++; }
    }
    log_d("GIC_ENABLED_LINES", enabled);
    log_line("IRQ lines: number, priority, target cores, EDGE 1 = edge / 0 = level, GROUP");
    for (uint32_t n = 0; n < words * 32u && shown < 400u; n++) {
        if (!((d[0x100 / 4 + n / 32u] >> (n & 31u)) & 1u)) { continue; }
        char b[96], *o = put_s(b, "IRQ "); o = put_d(o, n);
        o = put_s(o, " PRIO="); o = put_x(o, (d[0x400 / 4 + n / 4u] >> ((n & 3u) * 8u)) & 0xffu, 2);
        o = put_s(o, " TARGET="); o = put_x(o, (d[0x800 / 4 + n / 4u] >> ((n & 3u) * 8u)) & 0xffu, 2);
        o = put_s(o, " EDGE="); o = put_d(o, (d[0xc00 / 4 + n / 16u] >> ((n & 15u) * 2u + 1u)) & 1u);
        o = put_s(o, " GROUP="); put_d(o, (d[0x080 / 4 + n / 32u] >> (n & 31u)) & 1u);
        log_line(b);
        shown++;
        if ((shown & 63u) == 0) { services->tk_dly_tsk(1); }
    }
}

/* ---------- speed ---------- */
__attribute__((naked, noinline)) static uint32_t chain(uint32_t n __attribute__((unused)))
{
    __asm__("mov r1, #1\n"
            "1:\n"
            ".rept 62\n"
            "add.w r1, r1, #1\n"                              /* each add waits for the one before it: 1 cycle each */
            ".endr\n"
            "subs r0, r0, #1\n"
            "bne 1b\n"
            "mov r0, r1\n"
            "bx lr\n");
}

static uint32_t best_ticks, best_cycles;
static void measure_chain(uint32_t runs, int pmu)
{
    best_ticks = 0xffffffffu; best_cycles = 0;
    for (uint32_t i = 0; i < runs; i++) {
        uint32_t c0 = pmu ? CP15(0, c9, c13, 0) : 0, t0 = ticks();
        chain(CHAIN_N);
        uint32_t t = ticks() - t0, c = pmu ? CP15(0, c9, c13, 0) - c0 : 0;
        if (t < best_ticks) { best_ticks = t; best_cycles = c; }
        if ((i & 31u) == 31u) { services->tk_dly_tsk(1); }
    }
}

static uint32_t mhz10;                                       /* core frequency, units of 0.1 MHz */
static void stage_clock(void)
{
    if (!has_timer) { return; }
    uint32_t frq = CP15(0, c14, c0, 0);
    uint32_t m0 = z50_ms(), t0 = ticks();
    services->tk_dly_tsk(200);
    uint32_t t = ticks() - t0, m = z50_ms() - m0;
    log_d("TIMER_TICKS", t); log_d("KERNEL_MS", m);
    if (m) { log_d("TIMER_HZ_MEASURED", t / m * 1000u); }
    if (!t) { log_line("Generic Timer does not count: no speed figures"); return; }

    measure_chain(400, 0);
    log_d("CHAIN_ITERATIONS", CHAIN_N); log_d("CHAIN_ADDS", CHAIN_ADDS); log_d("CHAIN_BEST_TICKS", best_ticks);
    uint32_t cycles = CHAIN_N * (CHAIN_ADDS + 1u);            /* 62 dependent adds + the loop end: 63 +-1 cycles */
    if (best_ticks) { mhz10 = cycles * (frq / 100000u) / best_ticks; }
    log_d("CORE_MHZ_X10_BY_CHAIN", mhz10);

    /* exact figure: the PMU cycle counter against the Generic Timer; the registers are put back */
    uint32_t pmcr = CP15(0, c9, c12, 0), enabled = CP15(0, c9, c12, 1);
    if ((pmcr >> 24) == 0x41u) {
        CP15_SET(0, c9, c12, 0, (pmcr & ~0x8u) | 1u);         /* E = 1, D = 0: every cycle */
        CP15_SET(0, c9, c12, 1, 0x80000000u);                 /* PMCNTENSET: cycle counter */
        uint32_t seen = 0;
        for (uint32_t pass = 0; pass < 8u && !best_cycles; pass++) {
            uint32_t s = irq_off();                           /* enable on the core we run on right now */
            CP15_SET(0, c9, c12, 0, (CP15(0, c9, c12, 0) & ~0x8u) | 1u);
            CP15_SET(0, c9, c12, 1, 0x80000000u);
            seen |= 1u << (core() & 7u);
            irq_back(s);
            measure_chain(60, 1);
        }
        log_x("PMU_CORES_TRIED", seen);
        log_d("PMU_BEST_TICKS", best_ticks); log_d("PMU_CYCLES", best_cycles);
        if (best_cycles && best_ticks && best_cycles < 40000000u) {
            log_d("CYCLES_PER_ITERATION_X100", best_cycles / (CHAIN_N / 100u));
            log_d("CORE_MHZ_X10_BY_PMU", best_cycles * (frq / 100000u) / best_ticks);
        }
        for (uint32_t pass = 0; pass < 8u; pass++) {          /* put back on whichever core we land on */
            uint32_t s = irq_off();
            if (!(enabled & 0x80000000u)) { CP15_SET(0, c9, c12, 2, 0x80000000u); }
            CP15_SET(0, c9, c12, 0, pmcr);
            irq_back(s);
            services->tk_dly_tsk(1);
        }
    } else { log_line("PMU not implemented by ARM: skipped"); }
}

static volatile uint32_t worker_go, worker_stop, worker_count, worker_cores, worker_state, worker_limit;
static void worker(int32_t stacd, void *exinf)
{
    (void)stacd; (void)exinf;
    worker_state = 1;
    while (!worker_go) { services->tk_dly_tsk(1); }
    uint32_t t0 = ticks();                                    /* stops by itself: never spins for more than 150 ms */
    while (!worker_stop && ticks() - t0 < worker_limit) { chain(CHAIN_N); worker_count++; worker_cores |= 1u << (core() & 7u); }
    worker_state = 2;
    services->tk_exd_tsk();
}
static uint32_t spin(uint32_t tick_count, uint32_t *cores)
{
    uint32_t n = 0, t0 = ticks();
    while (ticks() - t0 < tick_count) { chain(CHAIN_N); n++; *cores |= 1u << (core() & 7u); }
    return n;
}

static void stage_speed(void)
{
    const app_api_t *api = services;
    uint32_t frq = has_timer ? CP15(0, c14, c0, 0) : 0, seen = 0;
    if (frq < 1000000u || !ticks()) { log_line("no timer: skipped"); return; }

    for (uint32_t i = 0; i < 300u; i++) { seen |= 1u << (core() & 7u); api->tk_dly_tsk(1); }
    log_x("CORES_THAT_RAN_THE_TASK", seen);

    uint8_t *a = api->malloc(0x400000u, 0), *b = api->malloc(0x400000u, 0);
    if (a && b) {
        uint32_t best = 0xffffffffu;
        api->bzero(a, 0x400000u); api->bzero(b, 0x400000u);
        for (uint32_t i = 0; i < 6u; i++) {
            uint32_t t0 = ticks();
            api->memcpy(b, a, 0x400000u);
            uint32_t t = ticks() - t0;
            if (t < best) { best = t; }
            api->tk_dly_tsk(2);
        }
        log_d("MEMCPY_4MB_TICKS", best);
        if (best) { log_d("MEMCPY_4MB_MB_PER_S", 4u * frq / best); }
        best = 0xffffffffu;
        for (uint32_t i = 0; i < 6u; i++) {
            uint32_t t0 = ticks();
            for (uint32_t k = 0; k < 256u; k++) { api->memcpy(b, a, 0x4000u); }
            uint32_t t = ticks() - t0;
            if (t < best) { best = t; }
            api->tk_dly_tsk(2);
        }
        log_d("MEMCPY_16KB_X256_TICKS", best);
        if (best) { log_d("MEMCPY_16KB_MB_PER_S", 4u * frq / best); }
        best = 0xffffffffu;
        for (uint32_t i = 0; i < 6u; i++) {
            uint32_t t0 = ticks();
            api->bzero(b, 0x400000u);
            uint32_t t = ticks() - t0;
            if (t < best) { best = t; }
            api->tk_dly_tsk(2);
        }
        log_d("BZERO_4MB_TICKS", best);
        if (best) { log_d("BZERO_4MB_MB_PER_S", 4u * frq / best); }
    } else { log_line("no 4 MB blocks: memory speed skipped"); }
    if (a) { api->free(a); }
    if (b) { api->free(b); }
    log_save();

    /* one task alone, then two tasks at once: on two free cores neither slows down */
    uint32_t window = frq / 20u, cores = 0;                  /* 50 ms */
    uint32_t alone = spin(window, &cores);
    log_d("SPIN_ALONE", alone); log_x("SPIN_ALONE_CORES", cores);
    api->tk_dly_tsk(20);
    uint32_t ctsk[14];
    api->bzero(ctsk, sizeof ctsk);
    ctsk[1] = 0x41; ctsk[2] = (uint32_t)worker; ctsk[3] = 0x27; ctsk[4] = 0x2000;   /* one step below this task */
    ctsk[12] = 0x52505748; ctsk[13] = 0x0000424f;            /* "HWPROB" */
    worker_go = worker_stop = worker_count = worker_cores = worker_state = 0;
    worker_limit = window * 3u;
    int32_t id = api->tk_cre_tsk(ctsk);
    log_x("WORKER_ID", (uint32_t)id);
    if (id > 0 && api->tk_sta_tsk(id, 0) >= 0) {
        for (uint32_t i = 0; i < 100u && !worker_state; i++) { api->tk_dly_tsk(2); }
        cores = 0;
        worker_go = 1;
        api->tk_dly_tsk(3);                                  /* the worker leaves its wait */
        uint32_t before = worker_count, both = spin(window, &cores), during = worker_count - before;
        worker_stop = 1;
        for (uint32_t i = 0; i < 200u && worker_state != 2u; i++) { api->tk_dly_tsk(2); }
        log_d("SPIN_MAIN_WITH_WORKER", both); log_x("SPIN_MAIN_CORES", cores);
        log_d("SPIN_WORKER", during); log_x("SPIN_WORKER_CORES", worker_cores);
        log_d("WORKER_ENDED", worker_state == 2u);
    }
}

/* ---------- RAM aliases ---------- */
#define PATTERN 256u
static uint8_t *probe;                                       /* 4 KiB-aligned heap bytes */
static uint32_t probe_pa;
static void *probe_block;

static void pattern(uint32_t seed)
{
    for (uint32_t i = 0; i < PATTERN; i++) {
        seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5;
        probe[i] = (uint8_t)seed;
    }
    services->cache_clean(probe, PATTERN);                    /* into the RAM itself */
}
/* 0 = not mapped as plain RAM at PA == VA, 1 = other content, 2 = our bytes */
static uint32_t same(uint32_t candidate)
{
    uint32_t pa, normal;
    if (!lookup(candidate + PATTERN - 1u, &pa, &normal) || !normal) { return 0; }
    if (!lookup(candidate, &pa, &normal) || pa != candidate || !normal) { return 0; }
    services->cache_clean_inval((void *)candidate, PATTERN);  /* read the RAM, not a stale cache line */
    const volatile uint8_t *c = (const volatile uint8_t *)candidate;
    for (uint32_t i = 0; i < PATTERN; i++) { if (c[i] != probe[i]) { return 1; } }
    return 2;
}
static int probe_ready(void)
{
    uint32_t normal;
    if (!root) { return 0; }
    if (!probe_block) { probe_block = services->malloc(0x2000u, 0); }
    if (!probe_block) { log_line("no heap"); return 0; }
    probe = (uint8_t *)(((uint32_t)probe_block + 0xfffu) & ~0xfffu);
    if (!lookup((uint32_t)probe, &probe_pa, &normal)) { log_line("probe buffer not in the table"); return 0; }
    log_x("PROBE_VA", (uint32_t)probe); log_x("PROBE_PA", probe_pa);
    return probe_pa == (uint32_t)probe;
}
static void stage_alias(int outside)
{
    if (!probe_ready()) { log_line("alias test skipped"); return; }
    for (uint32_t bit = 24; bit < 32u; bit++) {
        uint32_t candidate = probe_pa ^ (1u << bit);
        int in_window = candidate >= WINDOW_LO && candidate < WINDOW_HI - PATTERN;
        if (in_window == outside) { continue; }
        char b[96], *o = put_s(b, "ALIAS BIT"); o = put_d(o, bit); o = put_s(o, " AT "); o = put_x(o, candidate, 8);
        if (outside) { put_s(o, " reading..."); log_line(b); log_save(); }
        pattern(0x1234567u + bit);
        uint32_t first = same(candidate);
        pattern(0x89abcdeu + bit * 77u);
        uint32_t second = first ? same(candidate) : 0;
        o = put_s(o, first == 0 ? " NOT MAPPED" : first == 2u && second == 2u ? " ALIAS (SAME RAM)" : " OTHER MEMORY");
        log_line(b);
        services->tk_dly_tsk(1);
    }
}

/* ---------- heap: the two memory pools behind the firmware's malloc 0x10172348(size, pool) ----------
 * [S] table 0xc1f96b98, 20 bytes per pool: +0 pool id, +4 size, +8 base; 0x10172398(pool) = free bytes and
 * 0x101723ba(pool) = largest free block, both through tk_ref_mpl. Nothing is allocated here. */
static uint32_t heap_best;
static void stage_heap(void)
{
    const uint32_t *pools = (const uint32_t *)0xc1f96b98u;
    for (uint32_t i = 0; i < 2u; i++) {
        uint32_t id = pools[i * 5u], size = pools[i * 5u + 1u], base = pools[i * 5u + 2u];
        char b[112], *o = put_s(b, "POOL"); o = put_d(o, i);
        o = put_s(o, " ID="); o = put_x(o, id, 8); o = put_s(o, " BASE="); o = put_x(o, base, 8);
        o = put_s(o, " SIZE_KB="); o = put_d(o, size / 1024u);
        if (id) {                                             /* object numbers here look like 0x0100000N */
            uint32_t free_bytes = ((uint32_t (*)(uint32_t))0x10172399u)(i);
            uint32_t largest = ((uint32_t (*)(uint32_t))0x101723bbu)(i);
            o = put_s(o, " FREE_KB="); o = put_d(o, free_bytes / 1024u);
            o = put_s(o, " LARGEST_KB="); put_d(o, largest / 1024u);
            if (!i) { heap_best = largest; }
        }
        log_line(b);
    }
}

/* ---------- per-core registers ---------- */
#define CORE_WORDS 16u
static const char CORE_KEY[CORE_WORDS][16] = {
    "MPIDR", "ACTLR", "SCTLR", "CPACR", "TTBR0", "VBAR", "CNTKCTL", "CNTP_CTL", "CNTV_CTL", "PMCR",
    "GICC_CTLR", "GICC_PMR", "GICC_BPR", "GICC_RPR", "GICD_ISENABLER0", "GICD_ITARGETSR0" };
static int core_read(uint32_t want, uint32_t *v)
{
    for (uint32_t i = 0; i < 800u; i++) {
        uint32_t s = irq_off();
        if ((core() & 0xffu) == want) {
            v[0] = CP15(0, c0, c0, 5); v[1] = CP15(0, c1, c0, 1); v[2] = CP15(0, c1, c0, 0); v[3] = CP15(0, c1, c0, 2);
            v[4] = CP15(0, c2, c0, 0);
            v[5] = ((id_pfr1 >> 4) & 15u) ? CP15(0, c12, c0, 0) : 0;
            if (has_timer) { v[6] = CP15(0, c14, c1, 0); v[7] = CP15(0, c14, c2, 1); v[8] = CP15(0, c14, c3, 1); }
            v[9] = CP15(0, c9, c12, 0);
            if (gic_base) {
                volatile const uint32_t *c = (volatile const uint32_t *)(gic_base + 0x2000u);
                volatile const uint32_t *d = (volatile const uint32_t *)(gic_base + 0x1000u);
                v[10] = c[0]; v[11] = c[1]; v[12] = c[2]; v[13] = c[5];      /* no IAR read: that would take an interrupt */
                v[14] = d[0x100 / 4]; v[15] = d[0x800 / 4];
            }
            irq_back(s);
            return 1;
        }
        irq_back(s);
        services->tk_dly_tsk(1);
    }
    return 0;
}
static void stage_cores(void)
{
    for (uint32_t n = 0; n < (cluster_cores ? cluster_cores : 2u); n++) {
        uint32_t v[CORE_WORDS];
        char b[64], *o;
        services->bzero(v, sizeof v);
        if (!core_read(n, v)) { o = put_s(b, "CPU"); o = put_d(o, n); put_s(o, " not reached in 800 tries"); log_line(b); continue; }
        for (uint32_t k = 0; k < CORE_WORDS; k++) {
            o = put_s(b, "CPU"); o = put_d(o, n); o = put_s(o, "_"); put_s(o, CORE_KEY[k]);
            log_x(b, v[k]);
        }
    }
}

/* ---------- the firmware code as it is executed ---------- */
static uint32_t crc32(const uint8_t *p, uint32_t n)
{
    static const uint32_t T[16] = { 0x00000000u, 0x1db71064u, 0x3b6e20c8u, 0x26d930acu, 0x76dc4190u, 0x6b6b51f4u,
        0x4db26158u, 0x5005713cu, 0xedb88320u, 0xf00f9344u, 0xd6d6a3e8u, 0xcb61b38cu, 0x9b64c2b0u, 0x86d3d2d4u,
        0xa00ae278u, 0xbdbdf21cu };
    uint32_t c = 0xffffffffu;
    while (n--) { c ^= *p++; c = (c >> 4) ^ T[c & 15u]; c = (c >> 4) ^ T[c & 15u]; }
    return ~c;
}
#define CODE_VA 0x10000000u
static uint32_t copy_va;                                     /* RAM address of the code copy when it is mapped 1:1 too */
static void stage_code(void)
{
    uint32_t megabytes = 0, pa0 = root[CODE_VA >> 20] & 0xfff00000u, pa, normal;
    for (uint32_t i = 0; i < 64u; i++) {
        uint32_t l1 = root[(CODE_VA >> 20) + i];
        if ((l1 & 0x40003u) != 2u || (l1 & 0xfff00000u) != pa0 + (i << 20) || pa0 == CODE_VA) { break; }
        megabytes++;
    }
    log_d("CODE_COPY_MB", megabytes);
    if (megabytes) {
        log_x("CODE_COPY_PA", pa0);
        log_x("CODE_COPY_OWN_ATTR", root[pa0 >> 20] & 0xfffffu);
        if (lookup(pa0, &pa, &normal) == 1 && pa == pa0 && normal) { copy_va = pa0; }
        log_d("CODE_COPY_MAPPED_AT_ITS_OWN_ADDRESS", copy_va != 0);
    }
    uint32_t blocks = (megabytes ? megabytes : 7u) * 16u;
    log_line("CRC lines: address as executed, CRC-32 of 64 KiB");
    for (uint32_t k = 0; k < blocks; k++) {
        uint32_t va = CODE_VA + k * 0x10000u;
        char b[48], *o = put_s(b, "CRC "); o = put_x(o, va, 8);
        if (!lookup(va, &pa, &normal) || !lookup(va + 0xffffu, &pa, &normal)) { put_s(o, " NOT MAPPED"); }
        else { *o++ = ' '; put_x(o, crc32((const uint8_t *)va, 0x10000u), 8); }
        log_line(b);
        if ((k & 3u) == 3u) { services->tk_dly_tsk(1); }
    }
}
static void stage_code_write(void)
{
    if (!copy_va) { log_line("no RAM copy of the code at its own address: skipped"); return; }
    uint32_t l1 = root[copy_va >> 20];
    if ((l1 & 0x8000u) || !(l1 & 0xc00u)) { log_line("the copy is mapped read-only: no write tried"); return; }
    volatile uint32_t *p = (volatile uint32_t *)(copy_va + 0x200u);
    const volatile uint32_t *code = (const volatile uint32_t *)(CODE_VA + 0x200u);
    uint32_t same = 1;
    for (uint32_t i = 0; i < 64u; i++) { if (p[i] != code[i]) { same = 0; } }
    log_d("CODE_COPY_SAME_BYTES_BOTH_VIEWS", same);
    if (!same) { return; }
    log_x("CODE_COPY_WRITE_AT", (uint32_t)p);
    log_line("writing the same value...");
    log_save();
    uint32_t s = irq_off(), v = *p;
    *p = v;
    irq_back(s);
    log_x("CODE_COPY_WORD", v);
    log_d("CODE_COPY_WRITE_OK", *code == v);
}

/* ---------- RAM proof by writing ---------- */
__attribute__((noinline)) static uint32_t poke(volatile uint32_t *p, const volatile uint32_t *other, uint32_t *old)
{
    uint32_t s = irq_off(), a = *p, x, b, c;
    *p = ~a;
    x = *other;                                               /* another address on the bus between write and read */
    b = *p;
    *p = a;
    x ^= *other;
    c = *p;
    irq_back(s);
    (void)x;
    *old = a;
    return (b == ~a ? 1u : 0u) | (c == a ? 2u : 0u);
}
static void stage_ram_write(void)
{
    uint32_t list[4], pa, normal, other = 0x80100000u;
    if (!probe || probe_pa != (uint32_t)probe) { log_line("no probe buffer: skipped"); return; }
    list[0] = probe_pa ^ 0x10000000u; list[1] = probe_pa ^ 0x20000000u; list[2] = probe_pa ^ 0x30000000u;
    list[3] = 0xffe00000u | (probe_pa & 0xff000u);
    if (!lookup(other, &pa, &normal) || pa != other || !normal) { other = (uint32_t)probe; }
    for (uint32_t i = 0; i < 4u; i++) {
        uint32_t c = list[i], l1 = root[c >> 20], old = 0;
        char b[112], *o = put_s(b, "RAMWRITE "); o = put_x(o, c, 8);
        int plain = lookup(c, &pa, &normal) == 1 && pa == c && normal && !(l1 & 0x800cu) && (l1 & 0xc00u);
        if (c < WINDOW_HI || !plain) { put_s(o, " NOT TESTED (inside the window or not plain uncached writable RAM)"); log_line(b); continue; }
        put_s(o, " writing..."); log_line(b); log_save();
        uint32_t r = poke((volatile uint32_t *)c, (const volatile uint32_t *)other, &old);
        o = put_s(b, "RAMWRITE "); o = put_x(o, c, 8); o = put_s(o, " OLD="); o = put_x(o, old, 8);
        put_s(o, r == 3u ? " RAM" : r == 2u ? " NO RAM (the write did not hold)" : " CHANGED UNDER US");
        log_line(b);
        services->tk_dly_tsk(2);
    }
}

/* ---------- secure or non-secure state ----------
 * SCR is readable only in secure privileged modes; elsewhere the read is an undefined-instruction exception.
 * For the few instructions around the read VBAR points to our own table: its undefined-instruction entry sets r12
 * and returns past the 4-byte instruction. IRQ and FIQ are masked meanwhile; VBAR is per core and is put back. */
extern const uint32_t hw_vectors[];
#define VECTOR_WORDS 11u                                     /* 8 entries + the 3-instruction handler, all PC-relative */
static void *vector_block;
/* VBAR needs 32-byte alignment; the loader puts the application only 16-byte aligned (HWPROBE 2 on the camera:
 * 0xC2B832D0), so the table is copied into a heap buffer aligned at run time and made visible to instruction
 * fetch on every core: D-cache cleaned to RAM, then I-cache and branch predictor invalidated (inner shareable). */
static uint32_t aligned_vectors(void)
{
    uint32_t source = (uint32_t)hw_vectors & ~1u;
    if (!(source & 31u)) { return source; }
    if (!vector_block) { vector_block = services->malloc(VECTOR_WORDS * 4u + 32u, 0); }
    if (!vector_block) { return 0; }
    uint32_t *t = (uint32_t *)(((uint32_t)vector_block + 31u) & ~31u);
    for (uint32_t i = 0; i < VECTOR_WORDS; i++) { t[i] = ((const uint32_t *)source)[i]; }
    services->cache_clean(t, VECTOR_WORDS * 4u);
    __asm__ volatile("dsb\n"
                     "mcr p15, 0, %0, c7, c1, 0\n"           /* ICIALLUIS */
                     "mcr p15, 0, %0, c7, c1, 6\n"           /* BPIALLIS */
                     "dsb\n"
                     "isb\n" : : "r"(0) : "memory");
    return (uint32_t)t;
}
static void stage_secure(void)
{
    uint32_t table, scr, undef;
    if (!((id_pfr1 >> 4) & 15u)) { log_line("no Security Extensions: one state only"); return; }
    log_x("VECTORS_IN_IMAGE", (uint32_t)hw_vectors & ~1u);
    table = aligned_vectors();
    log_x("PROBE_VECTORS", table);
    if (!table || (table & 31u)) { log_line("no aligned vector table: skipped"); return; }
    log_line("reading SCR...");
    log_save();
    __asm__ volatile(
        "mrs r3, cpsr\n"
        "cpsid if\n"
        "mrc p15, 0, r2, c12, c0, 0\n"
        "mcr p15, 0, %[t], c12, c0, 0\n"
        "isb\n"
        "mov r12, #0\n"
        "mov r0, #0\n"
        ".inst.w 0xee110f11\n"                                /* mrc p15, 0, r0, c1, c1, 0 = SCR, always 4 bytes */
        "mcr p15, 0, r2, c12, c0, 0\n"
        "isb\n"
        "msr cpsr_c, r3\n"
        "mov %[scr], r0\n"
        "mov %[und], r12\n"
        : [scr] "=&r"(scr), [und] "=&r"(undef) : [t] "r"(table) : "r0", "r2", "r3", "r12", "cc");
    log_d("SCR_READ_UNDEFINED", undef);
    if (undef) { log_line("STATE=NON-SECURE"); }
    else { log_x("SCR", scr); log_line(scr & 1u ? "STATE=NON-SECURE (SCR.NS)" : "STATE=SECURE"); }
}
__asm__(".text\n"
        ".balign 32\n"
        ".arm\n"
        ".global hw_vectors\n"
        ".type hw_vectors, %object\n"
        "hw_vectors:\n"
        "b .\n"
        "b 1f\n"                                              /* undefined instruction */
        "b .\n"
        "b .\n"
        "b .\n"
        "b .\n"
        "b .\n"
        "b .\n"
        "1:\n"
        "mov r12, #1\n"
        "add lr, lr, #2\n"                                    /* Thumb: lr = instruction + 2, the instruction is 4 bytes */
        "movs pc, lr\n"
        ".thumb\n"
        ".syntax unified\n");

/* ---------- stage 15: the start of the code as executed ---------- */
#define BOOT_VA 0x10000000u
#define BOOT_BYTES 0x40000u
static void stage_boot_dump(void)
{
    uint32_t pa, normal;
    for (uint32_t at = BOOT_VA; at < BOOT_VA + BOOT_BYTES; at += 0x1000u) {
        if (!lookup(at, &pa, &normal) || !normal) { log_x("BOOT_NOT_MAPPED_AT", at); return; }
    }
    uint8_t *copy = services->malloc(BOOT_BYTES, 0);
    if (!copy) { log_line("no 256 KiB block: skipped"); return; }
    services->memcpy(copy, (const void *)BOOT_VA, BOOT_BYTES);
    log_line("CRC lines: address as executed, CRC-32 of 64 KiB of the copy");
    for (uint32_t k = 0; k < BOOT_BYTES / 0x10000u; k++) {
        char b[48], *o = put_s(b, "BOOTCRC "); o = put_x(o, BOOT_VA + k * 0x10000u, 8);
        *o++ = ' '; put_x(o, crc32(copy + k * 0x10000u, 0x10000u), 8);
        log_line(b);
        services->tk_dly_tsk(1);
    }
    log_save();
    int ok = z50_save(services, "A:\\HWBOOT.BIN", copy, BOOT_BYTES);
    log_d("BOOT_DUMP_BYTES", BOOT_BYTES);
    log_d("BOOT_DUMP_SAVED", ok != 0);
    services->free(copy);
}

/* ---------- stage 16: core frequency over time ---------- */
static void stage_clock_samples(void)
{
    uint32_t frq = has_timer ? CP15(0, c14, c0, 0) : 0;
    if (frq < 1000000u || !ticks()) { log_line("no timer: skipped"); return; }
    for (uint32_t i = 0; i < 8u; i++) {
        measure_chain(40, 0);
        uint32_t m = best_ticks ? CHAIN_N * (CHAIN_ADDS + 1u) * (frq / 100000u) / best_ticks : 0;
        char b[64], *o = put_s(b, "MHZ_X10_SAMPLE "); o = put_d(o, i); o = put_s(o, " MS="); o = put_d(o, z50_ms());
        o = put_s(o, " CORE="); o = put_d(o, core()); o = put_s(o, " MHZ_X10="); put_d(o, m);
        log_line(b);
        services->tk_dly_tsk(500);
    }
}

/* ---------- stage 17: read-only words of the blocks the kernel start code programs ----------
 * [S] FUN_10023cc4: per block write 0, configure, start (+0x10 / +0x100 = 1), poll +0x30 / +0x300 bit 0 with a
 * 40e6 timeout; 0x2002102x / 0x2004102x get 0x1010001 first. FUN_100205b0: fields from a parameter into
 * 0x20023614/618/620/634, start 0x20023104, wait 0x20023304, then 0x20023800, 0x20023108 / 0x20023308.
 * Only words the firmware itself writes or polls are read; nothing is written. */
static const uint16_t REG_SUB[] = {                           /* offsets inside one 64 KiB window */
    0x1020, 0x1024, 0x1028, 0x102c, 0x1030, 0x1038,
    0x3104, 0x3108, 0x3204, 0x3208, 0x3304, 0x3308, 0x3614, 0x3618, 0x3620, 0x3634, 0x3800,
    0x4000, 0x4100, 0x4300, 0x4400, 0x4404, 0x4408,
    0x8000, 0x8010, 0x8030, 0x8040, 0x8800, 0x8810, 0x8830, 0x8c00, 0x8c10, 0x8c30,
    0x9000, 0x9010, 0x9030, 0x9040,
    0xa000, 0xa010, 0xa030, 0xa040,
    0xb000, 0xb010, 0xb030, 0xb040,
    0xc000, 0xc010, 0xc030, 0xc040,
    0xe000, 0xe100, 0xe300, 0xe400, 0xe600, 0xe604, 0xe608, 0xe700, 0xe704, 0xe708, 0xe70c, 0xe710 };
static void stage_clock_regs(void)
{
    static const uint32_t WINDOW[2] = { 0x20020000u, 0x20040000u };
    for (uint32_t w = 0; w < 2u; w++) {
        uint32_t group = 0xffffffffu;
        for (uint32_t i = 0; i < sizeof REG_SUB / sizeof REG_SUB[0]; i++) {
            uint32_t a = WINDOW[w] + REG_SUB[i], pa, normal;
            if ((a >> 12) != group) {                           /* new 4 KiB group: save first */
                group = a >> 12;
                char g[48], *o = put_s(g, "REGGROUP "); put_x(o, group << 12, 8);
                log_line(g);
                log_save();
                services->tk_dly_tsk(1);
            }
            char b[48], *o = put_s(b, "REG "); o = put_x(o, a, 8);
            if (!lookup(a, &pa, &normal) || pa != a || normal) { put_s(o, " NOT DEVICE"); log_line(b); continue; }
            *o++ = '='; put_x(o, *(volatile const uint32_t *)a, 8);
            log_line(b);
        }
    }
}

/* ---------- stage 18: read-only words of the TOP, reset and 0x28000000 blocks ---------- */
static void read_range(uint32_t from, uint32_t to)          /* [from, to], 4-byte words, one saved group */
{
    char g[48], *o = put_s(g, "REGGROUP "); put_x(o, from, 8);
    log_line(g);
    log_save();
    services->tk_dly_tsk(1);
    for (uint32_t a = from; a <= to; a += 4u) {
        uint32_t pa, normal;
        char b[48]; o = put_s(b, "REG "); o = put_x(o, a, 8);
        if (!lookup(a, &pa, &normal) || pa != a || normal) { put_s(o, " NOT DEVICE"); log_line(b); continue; }
        *o++ = '='; put_x(o, *(volatile const uint32_t *)a, 8);
        log_line(b);
    }
}
static void stage_top_regs(void)
{
    read_range(0x2b200000u, 0x2b20005cu);
    read_range(0x2b200100u, 0x2b20015cu);
    read_range(0x2b200200u, 0x2b20023cu);
    read_range(0x2b000000u, 0x2b00001cu);
    read_range(0x28000000u, 0x2800001cu);
}

/* ---------- stage 19: L1 data prefetch ---------- */
#define L1PCTL_MASK 0x6000u                                    /* ACTLR[14:13]: outstanding data prefetches, 0 = off */
static uint32_t read_sum(const volatile uint32_t *p, uint32_t words)
{
    uint32_t s = 0;
    for (uint32_t i = 0; i < words; i += 8u) { s += p[i] + p[i + 4u]; }   /* 2 words per 32-byte step: line-bound */
    return s;
}
static void speed_pair(const char *label, uint8_t *a, uint8_t *b, uint32_t frq)
{
    uint32_t best = 0xffffffffu, best_read = 0xffffffffu, cores = 0, sink = 0;
    for (uint32_t i = 0; i < 6u; i++) {
        uint32_t t0 = ticks();
        services->memcpy(b, a, 0x400000u);
        uint32_t t = ticks() - t0;
        if (t < best) { best = t; }
        cores |= 1u << (core() & 7u);
        t0 = ticks();
        sink += read_sum((const volatile uint32_t *)a, 0x100000u);
        t = ticks() - t0;
        if (t < best_read) { best_read = t; }
        services->tk_dly_tsk(2);
    }
    char k[64], *o;
    o = put_s(k, label); put_s(o, "_MEMCPY_4MB_MB_PER_S"); log_d(k, best ? 4u * frq / best : 0);
    o = put_s(k, label); put_s(o, "_READ_4MB_MB_PER_S"); log_d(k, best_read ? 4u * frq / best_read : 0);
    o = put_s(k, label); put_s(o, "_CORES"); log_x(k, cores);
    (void)sink;
}
/* write ACTLR on core n while the task runs there, interrupts off; 1 = done, *readback = ACTLR afterwards */
static int actlr_on_core(uint32_t n, uint32_t value, uint32_t keep_mask, uint32_t *old, uint32_t *readback)
{
    for (uint32_t i = 0; i < 800u; i++) {
        uint32_t s = irq_off();
        if ((core() & 0xffu) == n) {
            uint32_t now = CP15(0, c1, c0, 1);
            if (old) { *old = now; }
            CP15_SET(0, c1, c0, 1, (now & keep_mask) | value);
            *readback = CP15(0, c1, c0, 1);
            irq_back(s);
            return 1;
        }
        irq_back(s);
        services->tk_dly_tsk(1);
    }
    return 0;
}
static void stage_prefetch(void)
{
    uint32_t frq = has_timer ? CP15(0, c14, c0, 0) : 0, cores = cluster_cores ? cluster_cores : 1u;
    static uint32_t old[4];                                   /* static: an initialiser would call memset */
    uint32_t rb, ok = 1;
    if (frq < 1000000u || !ticks()) { log_line("no timer: skipped"); return; }
    if (cores > 4u) { cores = 4u; }
    uint8_t *a = services->malloc(0x400000u, 0), *b = services->malloc(0x400000u, 0);
    if (!a || !b) {
        log_line("no 4 MB blocks: skipped");
        if (a) { services->free(a); }
        if (b) { services->free(b); }
        return;
    }
    services->bzero(a, 0x400000u); services->bzero(b, 0x400000u);
    speed_pair("STOCK", a, b, frq);
    log_save();
    for (uint32_t n = 0; n < cores; n++) {                    /* L1PCTL = 3 on every core */
        char k[40], *o = put_s(k, "CPU"); o = put_d(o, n);
        if (!actlr_on_core(n, L1PCTL_MASK, ~L1PCTL_MASK, &old[n], &rb)) { put_s(o, " not reached"); log_line(k); ok = 0; continue; }
        put_s(o, "_ACTLR_STOCK"); log_x(k, old[n]);
        o = put_s(k, "CPU"); o = put_d(o, n); put_s(o, "_ACTLR_PREFETCH"); log_x(k, rb);
    }
    log_save();
    if (ok) { speed_pair("PREFETCH", a, b, frq); }
    for (uint32_t n = 0; n < cores; n++) {                    /* the stock word back, whatever it was */
        char k[40], *o = put_s(k, "CPU"); o = put_d(o, n); put_s(o, "_ACTLR_BACK");
        if (actlr_on_core(n, old[n] & L1PCTL_MASK, ~L1PCTL_MASK, 0, &rb)) { log_x(k, rb); if (rb != old[n]) { ok = 0; } }
        else { ok = 0; log_line(k); }
    }
    log_d("ACTLR_RESTORED_OK", ok);
    log_save();
    speed_pair("BACK", a, b, frq);
    services->free(a); services->free(b);
}

int32_t hwprobe_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    char b[64], *o;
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
        text_line(&saved.s, 0, 0, " HWPROBE 4  Z50", TEXT_COLUMNS, paper, ink);
        for (uint32_t i = 0; i < (uint32_t)saved.s.alpha_stride * saved.s.h; i++) { saved.s.alpha[i] = 255; }
        z50_osd_flush(api, &saved.s);
    }
    screen_row = 1;
    log_line("HWPROBE 4");

    stage(1, "CPU REGISTERS"); stage_ids();
    if (privileged) {
        stage(2, "CACHES FPU"); stage_caches();
        int table = table_ready();
        stage(3, "INTERRUPT CONTROLLER"); stage_gic();
        if (table) { stage(4, "MEMORY MAP"); stage_table(); }
        stage(5, "CLOCKS"); stage_clock();
        stage(6, "SPEED"); stage_speed();
        if (table) { stage(7, "RAM ALIAS INSIDE"); stage_alias(0); }
        stage(8, "HEAP"); stage_heap();
        if (table) { stage(9, "RAM ALIAS OUTSIDE"); stage_alias(1); }
        stage(10, "PER CORE"); stage_cores();
        if (table) {
            stage(11, "CODE CRC"); stage_code();
            stage(12, "CODE COPY WRITE"); stage_code_write();
            stage(13, "RAM WRITE"); stage_ram_write();
        }
        stage(14, "SECURE STATE"); stage_secure();
        if (table) { stage(15, "BOOT DUMP"); stage_boot_dump(); }
        stage(16, "CLOCK SAMPLES"); stage_clock_samples();
        if (table) { stage(17, "CLOCK REGS"); stage_clock_regs(); }
        if (table) { stage(18, "TOP REGS"); stage_top_regs(); }
        stage(19, "PREFETCH"); stage_prefetch();
        if (probe_block) { api->free(probe_block); }
        if (vector_block) { api->free(vector_block); }
    }
    log_line("== END");
    log_save();

    screen_row = 11;
    o = put_s(b, "CORES "); o = put_d(o, cluster_cores);
    o = put_s(o, "  MHZ "); o = put_d(o, mhz10 / 10u); o = put_s(o, "  HEAP MB "); put_d(o, heap_best >> 20);
    show(b, mark);
    show("SAVED HWPROBE.TXT HWBOOT.BIN", mark);
    if (screen) {
        text_line(&saved.s, 0, 14, " MENU=EXIT", TEXT_COLUMNS, paper, ink);
        z50_osd_flush(api, &saved.s);
    }
    for (uint32_t i = 0; i < 1800u && !(z50_keys(api) & Z50_MENU) && !*api->stop_request; i++) { api->tk_dly_tsk(33); }
    for (uint32_t i = 0; i < 90u && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    if (screen) { z50_osd_restore(api, &saved); }
    return 0x600d;
}
