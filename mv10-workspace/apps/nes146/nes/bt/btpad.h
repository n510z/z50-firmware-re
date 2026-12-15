/* SPDX-License-Identifier: GPL-3.0-or-later
 * Bluetooth gamepad for NKA applications: the HID host HIDH926 (hidh926.c) in the ARM926 + the stock classic
 * Bluetooth of the camera (mv10/apps/btscan: start, inquiry, events). Docs: docs/research/BT-GAMEPAD-RU.md.
 *
 * 1. btpad_begin: while the ARM926 is held in reset (0x0428105c bit 0 [S 0x101d95d2], the EG loader 0x102f9874 has
 *    copied the stock blob to 0xc1000000) the HIDH926 image is written to 0xc1235d00, the stack handler of
 *    CAM_SetDebugMode (0xc110a420) and the 566 BL sites of the stack log are pointed to it. Then the stock
 *    BluetoothService "mode 0" + "start classic" requests start the ARM926 and CAM_Init [Рљ BTSCAN v5].
 *    The A7 maps 0xc1000000.. non-cacheable (static L1 0x10030000: TEX 4, C 0, B 0) - no A7 cache maintenance;
 *    the ARM926 caches its own image (its L1 0xc1238000: C 1, B 1), so HIDH926 cleans/invalidates by line.
 * 2. btpad_scan: CAM_Inquiry (0x4006 device records, 0x4007 end) [Рљ BTSCAN v5: 8BitDo Pro 2 found].
 * 3. btpad_connect: CAM_SetDebugMode(op) runs hidh_command in the stack task: ACL link, L2CAP 0x11 then 0x13.
 *    Pairing questions (0x4002) are answered yes from btpad_tick (not from the event task).
 * 4. Reports: event 0x4009 p2 'R' -> slot in the shared block; copied to btpad.report.
 * 5. btpad_end: close, stop Bluetooth, stock event handlers back. The ARM926 image stays until the next ARM926
 *    start; a later btpad_begin finds it by magic and version.
 * S151. S150 on the camera (evidence/camera/nes150-btpad-2026-11-14.txt): HIDH926 answers, the pad is found, the
 * link comes up, the request for the HID control channel is accepted (detail 0x103) and then nothing: no pairing
 * question, 8 s later the application gave up, 15 s later it sent a second OPEN on top, then both channels closed
 * with status 5 (the stack's security manager refused: no authentication) and the link went down (reason 8).
 *  - the stack log now works in a running ARM926 too: its stub 0xc11047ec (bx lr) becomes a branch to a
 *    12-byte jump written into the zero padding 0xc110474c (bp_log_hook); the journal gets the stack's own lines;
 *  - CAM_SetSecurity(1, 0) before the first connection, as the firmware does before its own pairing (0x102e6466;
 *    IO capability "display yes/no", general bonding); the question 0x4002 is answered yes as before;
 *  - 0x4001 PIN / 0x4003, 0x4004 passkey requests are listened to and written down (S150 could not see them);
 *  - one connection attempt lasts 40 s and ends with CLOSE; no second OPEN on top of a waiting one;
 *  - every journal line of an event has the time in ms; the HID status line is written out at every change.
 * S150: the cause of the silence of S148/S149 (failure 0x301) is in hidh926.c: "mcr p15" in the user mode of the
 * stack task. Only the ARM926 image changed (HIDH_VERSION 2), nothing in this file but the version text.
 * S149: a command without an answer is the last one (btpad.dead): the next call would block the application for
 * ever (S148 on the camera). The journal then gets the step marker of HIDH926.
 * S148: CAM_SetDebugMode is always sent with 0: while the ARM926 still uses the cached stock table word the
 * stock handler gets it, and only a non-zero value changes anything there (0xc104c308 -> 0xc104942c(1), debug
 * mode of the stack); HIDH926 reads the op from the command line when the parameter is 0.
 * S147: installs into a RUNNING ARM926 too (see bp_install); the STATUS answer is checked by the command counter.
 * S146 (mv10/apps/nes146): the journal is saved before every step that may hang and every second while something
 * happens; link, pairing and SDP events (0x400a/0x400d/0x400e/0x4005) are listed; after a failed connection the
 * screen asks to press PAIR on the pad again (BTSCAN v7 on the camera: after a dropped link the pad stops answering).
 * NOT verified on the camera: everything after the inquiry. [S] static, [U] Unicorn, [Рљ] camera.
 */
#ifndef NKA_BTPAD_H
#define NKA_BTPAD_H
#include <stdint.h>
#include "z50.h"
#include "hidh926.h"
#include "hidh926_blob.h"

#define BT_REGISTER   ((void (*)(uint32_t, void *))0x102fa2cbu)
#define BT_EVENT_SLOT ((uint32_t (*)(uint32_t))0x102fa24du)          /* code -> cell index, 0x57 = none */
#define BT_EVENT_TABLE 0xc1d89270u
#define BT_INQUIRY    ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa50bu)
#define BT_CANCEL     ((int32_t (*)(void *))0x102fa52du)
#define BT_DEBUGMODE  ((int32_t (*)(uint32_t, void *))0x102fa463u)   /* cmd 9, answer 0x1009 */
#define BT_SSPCONFIRM ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa4a5u)
#define BT_SETSECURITY ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa441u)  /* cmd 8, answer 0x1008 [K BTSCAN v7] */
#define HIDH_LOG_STUB    0xc11047ecu       /* Thumb "bx lr" (0x4770): the disabled stack log, 566 callers */
#define HIDH_LOG_JUMP    0xc110474cu       /* 52 zero bytes between two kernel functions, 160 bytes before the stub */
#define BTPAD_CONNECT_MS 40000u
#define BT_START      ((int32_t (*)(const uint32_t *, void *))0x102e77b1u)
#define BT_STOP       ((int32_t (*)(const uint32_t *, void *))0x102e77f9u)
#define BT_MODE       ((int32_t (*)(const uint8_t *, void *))0x102e762du)
#define BT_SVC_CALLBACK  (*(volatile uint32_t *)0xc2963f24u)
#define BT_MODE_CALLBACK (*(volatile uint32_t *)0xc2963f18u)
#define BT_PENDING_CODE  (*(volatile uint16_t *)0xc180e824u)
#define ARM926_RESET     (*(volatile uint32_t *)0x0428105cu)
#define HIDH             ((volatile hidh_shared_t *)HIDH_BASE)
#define BTPAD_DEVICES    6u
#define BTPAD_TEXT       49152u

enum { BTPAD_OFF, BTPAD_STARTING, BTPAD_ON, BTPAD_SEARCHING, BTPAD_CONNECTING, BTPAD_CONNECTED, BTPAD_FAILED };

typedef struct {
    uint8_t address[6];
    char name[22];
    uint32_t cod;
} btpad_device_t;

typedef struct {
    const app_api_t *api;
    volatile uint32_t state, failure, installed;
    volatile uint32_t answers, answer_code, answer_p1, inquiry_done, device_count;
    volatile uint32_t confirm_pending, confirm_device, confirms, pairing, pairing_status;
    volatile uint32_t hid_state, hid_status, hid_events, report_seq, report_length;
    volatile uint8_t report[HIDH_REPORT_MAX];
    btpad_device_t devices[BTPAD_DEVICES];
    uint8_t target[6];
    uint32_t want, retry_at, command_seq, inquiry_at;
    uint32_t old[12];
    volatile uint32_t ev[32][3], ev_used, hint;
    uint32_t ev_logged, saved_at, saved_used, live, dead, log_hook, secured, started_at;
    char text[BTPAD_TEXT];
    uint32_t text_used, log_seen;
} btpad_t;

static btpad_t btpad;
#define BTPAD_NCODES 11u
static const uint16_t BTPAD_CODES[BTPAD_NCODES] = { 0x4002, 0x4005, 0x4006, 0x4007, HIDH_EVENT, 0x400a, 0x400d, 0x400e,
                                                    0x4001, 0x4003, 0x4004 };

/* ---- journal A:\BTPAD.TXT ---- */
static void bp_put(const char *s)
{
    while (*s && btpad.text_used < BTPAD_TEXT - 3u) { btpad.text[btpad.text_used++] = *s++; }
}
static void bp_hex(uint32_t v, uint32_t digits)
{
    char b[9];
    for (uint32_t i = 0; i < digits; i++) { b[i] = "0123456789ABCDEF"[(v >> ((digits - 1u - i) * 4u)) & 15u]; }
    b[digits] = 0;
    bp_put(b);
}
static void bp_dec(int32_t v)
{
    char b[12]; uint32_t n = 0, u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    if (v < 0) { bp_put("-"); }
    do { b[n++] = (char)('0' + u % 10u); u /= 10u; } while (u);
    while (n) { char c[2] = { b[--n], 0 }; bp_put(c); }
}
static void bp_line(const char *s) { bp_put(s); bp_put("\r\n"); }
static void bp_time(void) { bp_put("["); bp_dec((int32_t)(z50_ms() - btpad.started_at)); bp_put("] "); }
/* the status line of HIDH926 as the ARM926 last wrote it back */
static void bp_hid_line(void)
{
    const volatile hidh_status_t *s = &HIDH->status_line;
    bp_put("  hid state="); bp_hex(s->state, 2); bp_put(" status="); bp_hex(s->status, 4);
    bp_put(" cid="); bp_hex(s->cid_control, 4); bp_put("/"); bp_hex(s->cid_interrupt, 4);
    bp_put(" link="); bp_dec((int32_t)s->link_events); bp_put(":"); bp_hex(s->last_link, 8);
    bp_put(" chan="); bp_dec((int32_t)s->channel_events); bp_put(":"); bp_hex(s->last_channel, 8);
    bp_put(" step="); bp_hex(s->spare[0], 2); bp_put("\r\n");
}
static void bp_kv(const char *k, uint32_t v) { bp_put(k); bp_put("="); bp_hex(v, 8); bp_put("\r\n"); }

/* One line of the ARM926 stack log: printf of the stock format with r2, r3 and three stack words. */
static void bp_stack_line(const volatile hidh_log_t *l)
{
    const char *tag = (const char *)(uintptr_t)l->tag, *f = (const char *)(uintptr_t)l->format;
    uint32_t arg = 0;
    if (l->tag < 0xc1000000u || l->tag >= 0xc1240000u || l->format < 0xc1000000u || l->format >= 0xc1240000u) {
        bp_put(" ? "); bp_hex(l->lr, 8); bp_put("\r\n");
        return;
    }
    bp_put(" "); bp_put(tag); bp_put(": ");
    for (uint32_t n = 0; *f && n < 160u; f++, n++) {
        if (*f != '%') { char c[2] = { *f, 0 }; if (*f != '\n' && *f != '\r') { bp_put(c); } continue; }
        f++;
        while (*f == '-' || *f == '#' || *f == '0' || (*f >= '1' && *f <= '9') || *f == 'l' || *f == 'h') { f++; }
        uint32_t v = arg < 5u ? l->arg[arg] : 0;
        arg++;
        if (*f == 'd' || *f == 'i') { bp_dec((int32_t)v); }
        else if (*f == 'u') { bp_dec((int32_t)v); }
        else if (*f == 'x' || *f == 'X' || *f == 'p') { bp_hex(v, 8); }
        else if (*f == 'c') { char c[2] = { (char)v, 0 }; bp_put(c); }
        else if (*f == 's') { if (v >= 0xc1000000u && v < 0xc1240000u) { bp_put((const char *)(uintptr_t)v); } else { bp_hex(v, 8); } }
        else if (*f == '%') { bp_put("%"); arg--; }
        else if (!*f) { break; }
    }
    bp_put("\r\n");
}

static void bp_stack_log(void)
{
    uint32_t n = HIDH->log_count;
    if (!btpad.installed || HIDH->magic != HIDH_MAGIC) { return; }
    if (n < btpad.log_seen) { btpad.log_seen = 0; }                 /* the ARM926 started again */
    if (n - btpad.log_seen > HIDH_LOG) { bp_put(" ... "); bp_dec((int32_t)(n - btpad.log_seen - HIDH_LOG)); bp_line(" lines lost"); btpad.log_seen = n - HIDH_LOG; }
    for (; btpad.log_seen != n; btpad.log_seen++) { bp_stack_line(&HIDH->log[btpad.log_seen & (HIDH_LOG - 1u)]); }
}

static void bp_save(void)
{
    z50_save(btpad.api, "A:\\BTPAD.TXT", btpad.text, btpad.text_used);
    btpad.saved_at = z50_ms(); btpad.saved_used = btpad.text_used;
}
static void bp_stack_log(void);
/* events and stack lines into the journal; saved at most once a second, only when something was added */
static void bp_flush(int force)
{
    uint32_t n = btpad.ev_used;
    if (n - btpad.ev_logged > 32u) { btpad.ev_logged = n - 32u; }
    for (; btpad.ev_logged != n; btpad.ev_logged++) {
        volatile uint32_t *e = btpad.ev[btpad.ev_logged & 31u];
        bp_time(); bp_put("ev "); bp_hex(e[0], 4); bp_put(" p1="); bp_hex(e[1], 8); bp_put(" p2="); bp_hex(e[2], 8);
        if (e[0] == 0x4001u) { bp_put("  PIN REQUEST (not answered)"); }
        if (e[0] == 0x4003u) { bp_put("  PASSKEY REQUEST (not answered)"); }
        if (e[0] == 0x4004u) { bp_put("  PASSKEY NOTIFY"); }
        if (e[0] == 0x4005u) { bp_put((e[2] & 0xffffu) ? "  PAIRING FAILED" : "  PAIRING OK"); }
        if (e[0] == 0x400eu) { bp_put("  LINK DOWN"); }
        if (e[0] == 0x400du) { bp_put("  LINK UP"); }
        if (e[0] == 0x4002u) { bp_put("  CONFIRM REQUEST"); }
        bp_put("\r\n");
    }
    bp_stack_log();
    if (btpad.text_used != btpad.saved_used && (force || z50_ms() - btpad.saved_at > 1000u)) { bp_save(); }
}

/* ---- event handlers: they run in the task that receives the ARM926 messages; copy and return ---- */
static void bp_on_answer(uint32_t code, uint32_t p1, uint32_t p2)
{
    (void)p2;
    btpad.answer_code = code;
    btpad.answer_p1 = p1;
    btpad.answers++;
}

static void bp_on_event(uint32_t code, uint32_t p1, uint32_t p2)
{
    if (!(code == HIDH_EVENT && (p2 & 0xff000000u) == HIDH_TAG_REPORT)) {   /* every event but the reports: journal */
        uint32_t n = btpad.ev_used;
        btpad.ev[n & 31u][0] = code; btpad.ev[n & 31u][1] = p1; btpad.ev[n & 31u][2] = p2;
        btpad.ev_used = n + 1u;
    }
    if (code == 0x4002u) {                                          /* CAM_CONFIRM_REQ: p1 = device, p2 = number */
        btpad.confirm_device = p1;
        btpad.confirm_pending = 1;
    } else if (code == 0x4005u) {                                   /* CAM_PAIRING_COMPLETE */
        btpad.pairing++;
        btpad.pairing_status = p2;
    } else if (code == 0x4006u) {                                   /* CAM_INQUIRY_DEVICE: record of 0x110 bytes */
        const uint8_t *r = (const uint8_t *)(uintptr_t)p1;
        uint32_t i = 0, n = btpad.device_count;
        if (p1 < 0xc0000000u || p1 >= 0xd0000000u - 0x110u) { return; }
        for (; i < n; i++) {
            uint32_t k = 0;
            while (k < 6 && btpad.devices[i].address[k] == r[1 + k]) { k++; }
            if (k == 6) { break; }
        }
        if (i >= BTPAD_DEVICES) { return; }
        for (uint32_t k = 0; k < 6; k++) { btpad.devices[i].address[k] = r[1 + k]; }
        btpad.devices[i].cod = *(const uint32_t *)(const void *)(r + 8);
        if (r[0] & 1u) {
            uint32_t k = 0;
            for (; k + 1u < sizeof btpad.devices[i].name && r[0x10 + k]; k++) { btpad.devices[i].name[k] = (char)r[0x10 + k]; }
            btpad.devices[i].name[k] = 0;
        }
        if (i == n) { btpad.device_count = n + 1u; }
    } else if (code == 0x4007u) {
        btpad.inquiry_done = 1;
    } else if (code == HIDH_EVENT && (p2 & 0xff000000u) == HIDH_TAG_REPORT) {
        uint32_t length = p2 & 0xffu;
        const volatile hidh_report_t *slot = (const volatile hidh_report_t *)(uintptr_t)p1;
        if (p1 < HIDH_BASE + HIDH_OFFSET_RING || p1 >= HIDH_BASE + HIDH_OFFSET_LOGN || length > HIDH_REPORT_MAX) { return; }
        btpad.report_seq++;                                         /* odd while the copy is not complete */
        for (uint32_t i = 0; i < length; i++) { btpad.report[i] = slot->data[i]; }
        btpad.report_length = length;
        btpad.report_seq++;
    } else if (code == HIDH_EVENT && (p2 & 0xff000000u) == HIDH_TAG_STATUS) {
        btpad.hid_state = p1 & 0xffffu;
        btpad.hid_status = p1 >> 16;
        btpad.hid_events++;
    }
}

/* Latest report into out (HIDH_REPORT_MAX bytes); returns its length, 0 = none yet. */
static uint32_t btpad_report(uint8_t *out)
{
    for (uint32_t tries = 0; tries < 4u; tries++) {
        uint32_t seq = btpad.report_seq, n = btpad.report_length;
        if (seq & 1u) { continue; }
        for (uint32_t i = 0; i < n; i++) { out[i] = btpad.report[i]; }
        if (seq == btpad.report_seq) { return seq ? n : 0; }
    }
    return 0;
}

/* ---- the stock BluetoothService ---- */
static volatile uint32_t bp_done, bp_ok;
static void bp_on_service(uint32_t code, const uint32_t *result)
{
    (void)code;
    bp_ok = (uint32_t)(uintptr_t)result >= 0xc0000000u && (uint32_t)(uintptr_t)result < 0xd0000000u ? *result : 0xbadu;
    bp_done = 1;
}

static uint32_t bp_wait(uint32_t tenths)
{
    for (uint32_t i = 0; i < tenths && !bp_done; i++) { btpad.api->tk_dly_tsk(100); }
    return bp_done && bp_ok == 1u;
}

/* S151: the stack log in a RUNNING ARM926. The 566 BL sites cannot be changed there (two halfwords each), but all
 * of them call one stub: Thumb "bx lr" at 0xc11047ec. One aligned halfword turns it into "b 0xc110474c"; there, in
 * zero padding nothing refers to, stands "bx pc; nop; ldr pc, [pc, #-4]; .word hidh_log" (the stock linker's own
 * veneer form, see 0xc11047e0). The jump is written first, the stub last. Registers and stack are untouched, so
 * hidh_log sees what the caller passed. The ARM926 may run the old stub from its I-cache for a while: no lines
 * until then, nothing else. Returns 1 = hooked, 2 = was hooked, < 0 = memory not as expected (nothing written). */
static int32_t bp_log_hook(void)
{
    volatile uint16_t *stub = (volatile uint16_t *)HIDH_LOG_STUB;
    volatile uint32_t *jump = (volatile uint32_t *)HIDH_LOG_JUMP;
    const uint32_t code[3] = { 0x46c04778u, 0xe51ff004u, HIDH_ENTRY_LOG };   /* bx pc; nop / ldr pc, [pc, #-4] / target */
    const uint16_t branch = (uint16_t)(0xe000u | (((HIDH_LOG_JUMP - (HIDH_LOG_STUB + 4u)) >> 1) & 0x7ffu));
    if (*stub == branch && jump[0] == code[0] && jump[1] == code[1] && jump[2] == code[2]) { return 2; }
    if (*stub != 0x4770u) { return -1; }
    for (uint32_t i = 0; i < 3u; i++) { if (jump[i]) { return -2; } }
    for (uint32_t i = 0; i < 3u; i++) { jump[i] = code[i]; }
    __asm__ volatile("dsb" ::: "memory");
    for (uint32_t i = 0; i < 3u; i++) { if (jump[i] != code[i]) { return -3; } }
    *stub = branch;
    __asm__ volatile("dsb" ::: "memory");
    return 1;
}

/* ---- installing HIDH926 into the ARM926 RAM ---- */
/* S147: the camera runs the ARM926 from power on (S146 on the camera: reset bit 0 right after boot, Bluetooth off),
 * so the code is also put in while it runs ("live"): the image goes into the zero padding before its page table
 * (nothing reads it, so no stale ARM926 cache line), then ONE aligned word of the stack handler table is replaced.
 * The 566 log call sites are patched only while the ARM926 stands (two halfwords cannot be changed atomically in
 * running code), so a live install has no stack log. The ARM926 may see the old table word from its D-cache for a
 * while: btpad_begin checks the answer by the HIDH926 command counter and repeats.
 * Returns 1 = installed while stopped, 3 = installed live, 2 = already there, < 0 = refused (nothing written). */
static int32_t bp_install(void)
{
    volatile uint8_t *area = (volatile uint8_t *)HIDH_BASE;
    volatile uint32_t *table = (volatile uint32_t *)HIDH_TABLE_WORD;
    uint32_t stopped = ARM926_RESET & 1u;
    int image = HIDH->magic == HIDH_MAGIC && HIDH->version == HIDH_VERSION;
    if (image && *table == HIDH_ENTRY_COMMAND) { return 2; }       /* the ARM926 has it already */
    if (*table != HIDH_TABLE_STOCK && *table != HIDH_ENTRY_COMMAND) { return -2; }
    if (!image) {
        for (uint32_t i = 0; i < HIDH_IMAGE_SIZE; i++) { if (area[i]) { return -3; } }
        if (stopped) {
            for (uint32_t i = 0; i < HIDH_LOG_SITES; i++) {
                volatile uint16_t *h = (volatile uint16_t *)HIDH_SITES[i].at;
                if (h[0] != HIDH_SITES[i].stock[0] || h[1] != HIDH_SITES[i].stock[1]) { return -4; }
            }
        }
        for (uint32_t i = 0; i < HIDH_IMAGE_SIZE; i++) { area[i] = HIDH_IMAGE[i]; }
        __asm__ volatile("dsb" ::: "memory");
        for (uint32_t i = 0; i < HIDH_IMAGE_SIZE; i++) { if (area[i] != HIDH_IMAGE[i]) { return -6; } }
        if (stopped && (ARM926_RESET & 1u)) {
            for (uint32_t i = 0; i < HIDH_LOG_SITES; i++) {
                volatile uint16_t *h = (volatile uint16_t *)HIDH_SITES[i].at;
                h[0] = HIDH_SITES[i].hook[0];
                h[1] = HIDH_SITES[i].hook[1];
            }
        }
    }
    *table = HIDH_ENTRY_COMMAND;                                    /* one aligned word: atomic for the ARM926 */
    __asm__ volatile("dsb" ::: "memory");
    btpad.live = !stopped;
    return stopped ? 1 : 3;
}

static void bp_handlers(int on)
{
    for (uint32_t i = 0; i < BTPAD_NCODES; i++) {
        uint32_t cell = BT_EVENT_SLOT(BTPAD_CODES[i]);
        if (cell >= 0x57u) { continue; }
        if (on) { btpad.old[i] = *(volatile uint32_t *)(BT_EVENT_TABLE + cell * 4u); BT_REGISTER(BTPAD_CODES[i], (void *)bp_on_event); }
        else { BT_REGISTER(BTPAD_CODES[i], (void *)(uintptr_t)btpad.old[i]); }
    }
}

/* Writes the command line and runs CAM_SetDebugMode(op); the answer is hidh_command's result. */
static uint32_t bp_command(uint32_t op)
{
    volatile hidh_command_t *c = &HIDH->command;
    uint32_t seen;
    if (btpad.dead) { return 0xfffc0000u; }
    for (uint32_t i = 0; i < 30u && BT_PENDING_CODE != 0xffffu; i++) { btpad.api->tk_dly_tsk(50); }
    if (BT_PENDING_CODE != 0xffffu) { btpad.dead = 1; bp_kv("command still pending, stop", BT_PENDING_CODE); return 0xfffc0000u; }
    c->magic = HIDH_COMMAND_MAGIC;
    c->seq = ++btpad.command_seq;
    c->op = op;
    for (uint32_t i = 0; i < 6u; i++) { c->address[i] = btpad.target[i]; }
    __asm__ volatile("dsb" ::: "memory");
    seen = btpad.answers;
    int32_t r = BT_DEBUGMODE(0, (void *)bp_on_answer);   /* S148: op in the command line */
    bp_put("cmd "); bp_dec((int32_t)op); bp_put(" ret="); bp_dec(r);
    if (r != 2) { bp_line(""); return 0xffff0000u | (uint32_t)r; }
    for (uint32_t i = 0; i < 100u && btpad.answers == seen; i++) { btpad.api->tk_dly_tsk(50); }
    if (btpad.answers == seen) {                                    /* never send another one: it would block */
        btpad.dead = 1;
        bp_line(" NO ANSWER");
        bp_kv("  hidh step", HIDH->status_line.spare[0]);
        bp_kv("  hidh commands", HIDH->status_line.commands);
        bp_kv("  hidh state", HIDH->status_line.state | HIDH->status_line.status << 16);
        bp_kv("  table word", *(volatile uint32_t *)HIDH_TABLE_WORD);
        bp_kv("  pending", BT_PENDING_CODE);
        bp_save();
        return 0xfffc0000u;
    }
    bp_put(" answer="); bp_hex(btpad.answer_code, 4); bp_put(":"); bp_hex(btpad.answer_p1, 8); bp_line("");
    bp_stack_log();
    return btpad.answers != seen && btpad.answer_code == 0x1009u ? btpad.answer_p1 : 0xfffe0000u;
}

/* Starts Bluetooth with HIDH926. Returns 1, or 0 with btpad.failure set (shown to the user). */
static int btpad_begin(const app_api_t *api)
{
    static const uint8_t mode = 0;
    uint32_t request[6] = { 1, 0, 0, 0, 0, 0 };
    btpad.api = api;
    if (btpad.state != BTPAD_OFF) { return btpad.state != BTPAD_FAILED; }
    btpad.state = BTPAD_STARTING;
    bp_line("BTPAD S151");
    btpad.started_at = z50_ms();
    bp_kv("arm926 reset", ARM926_RESET);
    bp_kv("pending", BT_PENDING_CODE);
    int32_t r = 0;
    if (ARM926_RESET & 1u) {                                        /* stands: put the code in before the start */
        bp_line("install HIDH926 (ARM926 stopped) ...");
        bp_save();
        r = bp_install();
        bp_put("install "); bp_dec(r); bp_line("");
        if (r < 0) { btpad.failure = 0x100u + (uint32_t)-r; btpad.state = BTPAD_FAILED; bp_save(); return 0; }
        btpad.installed = 1;
        btpad.log_seen = HIDH->log_count;
    }
    bp_handlers(1);
    bp_save();
    bp_done = 0; bp_ok = 0;
    BT_MODE(&mode, (void *)bp_on_service);
    uint32_t ok = bp_wait(100);
    bp_kv("mode0", ok | bp_done << 4);
    bp_line("start classic ..."); bp_save();
    bp_done = 0; bp_ok = 0;
    BT_START(request, (void *)bp_on_service);
    ok = bp_wait(450);
    bp_kv("start", ok | bp_done << 4);
    bp_kv("arm926 reset", ARM926_RESET);
    if (!ok) { btpad.failure = 0x200u; btpad.state = BTPAD_FAILED; bp_stack_log(); bp_save(); return 0; }
    bp_save();
    api->tk_dly_tsk(1500);
    if (!btpad.installed || HIDH->magic != HIDH_MAGIC) {             /* running ARM926 (the camera), or reloaded */
        bp_line("install HIDH926 (ARM926 running) ...");
        bp_save();
        r = bp_install();
        bp_put("install "); bp_dec(r); bp_line("");
        if (r < 0) { btpad.failure = 0x100u + (uint32_t)-r; btpad.state = BTPAD_FAILED; bp_save(); return 0; }
        btpad.installed = 1;
        btpad.log_seen = HIDH->log_count;
        bp_save();
    }
    uint32_t s = 0xfffd0000u;
    for (uint32_t attempt = 0; attempt < 12u; attempt++) {           /* the old table word may still be cached */
        uint32_t before = HIDH->status_line.commands;
        bp_put("status command, try "); bp_dec((int32_t)attempt + 1); bp_line(" ..."); bp_save();
        s = bp_command(HIDH_OP_STATUS);
        if (HIDH->status_line.commands != before && s == 0) { break; }
        if (btpad.dead) { break; }
        bp_kv("  not HIDH926 yet, answer", s);
        s = 0xfffd0000u;
        if (*(volatile uint32_t *)HIDH_TABLE_WORD != HIDH_ENTRY_COMMAND) {
            bp_kv("  table word changed back", *(volatile uint32_t *)HIDH_TABLE_WORD);
            if (*(volatile uint32_t *)HIDH_TABLE_WORD == HIDH_TABLE_STOCK) { *(volatile uint32_t *)HIDH_TABLE_WORD = HIDH_ENTRY_COMMAND; }
        }
        api->tk_dly_tsk(700);
    }
    bp_kv("hidh status", s);
    bp_kv("hidh commands", HIDH->status_line.commands);
    bp_kv("stack log lines", HIDH->log_count);
    bp_stack_log();
    bp_save();
    if (s != 0) { btpad.failure = btpad.dead ? 0x301u : 0x300u; btpad.state = BTPAD_FAILED; return 0; }
    if (btpad.live) {                                               /* stopped install: the BL sites are patched */
        int32_t h = bp_log_hook();
        btpad.log_hook = h > 0;
        bp_put("stack log hook "); bp_dec(h); bp_line("");
    }
    if (!btpad.secured) {                                           /* pairing set up as the firmware does it */
        uint32_t seen = btpad.answers;
        for (uint32_t i = 0; i < 30u && BT_PENDING_CODE != 0xffffu; i++) { api->tk_dly_tsk(50); }
        r = BT_SETSECURITY(1, 0, (void *)bp_on_answer);
        bp_put("setsecurity(1,0) ret="); bp_dec(r);
        if (r == 2) {
            for (uint32_t i = 0; i < 60u && btpad.answers == seen; i++) { api->tk_dly_tsk(50); }
            if (btpad.answers != seen) { bp_put(" answer="); bp_hex(btpad.answer_code, 4); bp_put(":"); bp_hex(btpad.answer_p1, 8); }
            else { bp_put(" NO ANSWER"); }
        }
        bp_line("");
        btpad.secured = 1;
    }
    bp_save();
    btpad.state = BTPAD_ON;
    return 1;
}

static void btpad_scan(void)
{
    if (btpad.state < BTPAD_ON || btpad.state == BTPAD_FAILED || btpad.dead) { return; }
    btpad.inquiry_done = 0;
    int32_t r = BT_INQUIRY(8, 20, (void *)bp_on_answer);
    bp_put("inquiry ret="); bp_dec(r); bp_line("");
    btpad.inquiry_at = z50_ms();
    if (r == 2) { btpad.state = BTPAD_SEARCHING; }
}

static void btpad_connect(const uint8_t *address)
{
    if (btpad.state < BTPAD_ON || btpad.state == BTPAD_FAILED || btpad.dead) { return; }
    if (btpad.state == BTPAD_SEARCHING) {
        BT_CANCEL((void *)bp_on_answer);
        for (uint32_t i = 0; i < 30u && BT_PENDING_CODE != 0xffffu; i++) { btpad.api->tk_dly_tsk(100); }
    }
    for (uint32_t i = 0; i < 6u; i++) { btpad.target[i] = address[i]; }
    btpad.want = btpad.hid_events;
    btpad.hint = 0;
    btpad.state = BTPAD_CONNECTING;
    bp_time(); bp_put("connect "); for (uint32_t i = 0; i < 6u; i++) { bp_hex(address[i], 2); }
    for (uint32_t i = 0; i < btpad.device_count; i++) {
        uint32_t k = 0;
        while (k < 6u && btpad.devices[i].address[k] == address[k]) { k++; }
        if (k == 6u) { bp_put(" \""); bp_put(btpad.devices[i].name); bp_put("\" cod="); bp_hex(btpad.devices[i].cod, 6); }
    }
    bp_line(" ...");
    bp_save();
    uint32_t r = bp_command(HIDH_OP_OPEN);
    bp_kv("open", r);
    bp_flush(1);
    bp_hid_line();
    btpad.retry_at = z50_ms() + BTPAD_CONNECT_MS;
    if (btpad.dead) { btpad.failure = 0x301u; btpad.state = BTPAD_FAILED; return; }
    if (r != 0 && r != 2u) { btpad.state = BTPAD_ON; btpad.hint = 1; }
}

/* Call often from the application's task: answers pairing questions, follows the HID state. */
static void btpad_tick(void)
{
    if (btpad.state < BTPAD_ON || btpad.state == BTPAD_FAILED) { return; }
    if (btpad.confirm_pending) {
        btpad.confirm_pending = 0;
        int32_t r = BT_SSPCONFIRM(btpad.confirm_device, 1, (void *)bp_on_answer);
        btpad.confirms++;
        bp_time(); bp_put("ssp confirm ret="); bp_dec(r); bp_line("");
        bp_flush(1);
    }
    if (btpad.state == BTPAD_SEARCHING && (btpad.inquiry_done || z50_ms() - btpad.inquiry_at > 20000u)) {
        btpad.state = BTPAD_ON;
    }
    if (btpad.state == BTPAD_CONNECTING && btpad.hid_state == HIDH_READY) { btpad.state = BTPAD_CONNECTED; btpad.hint = 0; bp_time(); bp_line("connected"); bp_flush(1); }
    if (btpad.state == BTPAD_CONNECTED && btpad.hid_state != HIDH_READY) { btpad.state = BTPAD_ON; bp_time(); bp_line("lost"); }
    if (btpad.state == BTPAD_CONNECTING && (btpad.hid_state == HIDH_IDLE || btpad.hid_state == HIDH_ERROR) && btpad.hid_events != btpad.want) {
        btpad.want = btpad.hid_events;                              /* the stack closed or refused: this attempt is over */
        btpad.state = BTPAD_ON;
        bp_flush(0);
        bp_time(); bp_line("connection attempt ended by the stack");
        bp_hid_line();
        btpad.hint = 1;
        bp_flush(1);
    }
    if (btpad.state == BTPAD_CONNECTING && (int32_t)(z50_ms() - btpad.retry_at) > 0 && btpad.hid_state != HIDH_READY) {
        btpad.state = BTPAD_ON;                                     /* gave up for now; the caller may retry */
        bp_flush(0);
        bp_time(); bp_kv("connect timeout, hid state", btpad.hid_state | btpad.hid_status << 16);
        bp_hid_line();
        if (!btpad.dead) { bp_kv("close", bp_command(HIDH_OP_CLOSE)); }   /* no request left waiting in the stack */
        btpad.hint = 1;
        bp_flush(1);
    }
    bp_flush(0);
}

static void btpad_end(void)
{
    uint32_t request[2] = { 1, 0 };
    if (btpad.state == BTPAD_OFF) { return; }
    if (btpad.dead) {                                               /* the ARM926 does not answer: any call would block */
        bp_handlers(0);
        bp_line("end: no answer before, Bluetooth left as it is (restart the camera)");
        bp_save();
        btpad.state = BTPAD_OFF;
        return;
    }
    if (btpad.installed && btpad.state != BTPAD_FAILED) {
        if (btpad.state == BTPAD_SEARCHING) { BT_CANCEL((void *)bp_on_answer); }
        bp_kv("close", bp_command(HIDH_OP_CLOSE));
        btpad.api->tk_dly_tsk(500);
    }
    for (uint32_t i = 0; i < 40u && BT_PENDING_CODE != 0xffffu; i++) { btpad.api->tk_dly_tsk(100); }
    if (btpad.installed) { bp_handlers(0); }
    bp_stack_log();                                                 /* before the stop: the ARM926 may be reset */
    bp_done = 0;
    BT_STOP(request, (void *)bp_on_service);
    bp_wait(100);
    if (BT_SVC_CALLBACK == (uint32_t)(uintptr_t)bp_on_service) { BT_SVC_CALLBACK = 0; }
    if (BT_MODE_CALLBACK == (uint32_t)(uintptr_t)bp_on_service) { BT_MODE_CALLBACK = 0; }
    bp_kv("stopped", bp_done);
    bp_kv("arm926 reset", ARM926_RESET);
    bp_kv("reports", btpad.report_seq / 2u);
    bp_flush(1);
    bp_save();
    btpad.state = BTPAD_OFF;
}
#endif
