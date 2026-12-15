/* SPDX-License-Identifier: GPL-3.0-or-later
 * BTSCAN.NKA v7 - probe: classic Bluetooth device discovery on the Nikon Z50 (C2.60) from an NKA application.
 *
 * Stock EG functions used (mv10/ARM926-BT-LAB-RU.md, sections 6-8); the Nikon firmware never calls the inquiry ones:
 *   0x102e77b0(request, 0)             BluetoothService start, request {classic = 1, le = 0, ...}; 0 = wait
 *   0x102e77f8(request, callback)      BluetoothService stop
 *   0x102fa2ca(code, handler)          register a Bluetooth event handler, handler(code, p1, p2)
 *   0x102fa50a(length, max, accept)    CAM_Inquiry  -> ARM926 command 14, answer event 0x100e
 *   0x102fa52c(accept)                 CAM_CancelInquiry -> 0x100f
 *   0x102fa544(addr, accept)           CAM_GetRemoteName -> ARM926 command 16, answer event 0x1010
 * Events: 0x4006 INQUIRY_DEVICE (p1 = record of 0x110 bytes), 0x4007 INQUIRY_COMPLETE (p1 = status),
 *         0x4008 GETNAME_COMPLETE (p1 = status, p2 = name string).
 *
 * Camera run of v2 (2026-11-13): start returned 1, CAM_Inquiry returned 2 (accepted), then no event at all.
 * v3 therefore: records the answer event of every command (the ARM926 puts the real status there: 0x16 = stack
 * not ready, 0x12 = bad argument), listens on every free 0x40xx slot, and scans without end - a new inquiry
 * starts as soon as the previous one ends, a refused one is repeated after a second.
 * The ARM926 flag 0xc1241104 is NOT used any more: its memory is cached on the ARM926 side, the EG reads stale 0.
 *
 * Camera run of v3 (2026-11-13): every inquiry answered 0x100e status 0x16 - the classic stack never became ready
 * (ARM926 CAM_Init 0xc104bc62 did not finish: context 0xc1240f18 +0xc / +0x10). The service request returns 1 in
 * any case; the real result goes to the callback as (0x040b0002, &ok). v4 therefore starts with a callback, logs
 * the real result, the time taken, the service state and the last init answer (0xc1f96b8c: code, status), and
 * tries three ways: A = classic only, C = LE first and classic on top (what the camera itself does), B = both.
 *
 * Camera run of v4 (2026-11-13): every way failed before CAM_Init - the UART open (channel 3 command 0) was refused
 * three times (classic flag never set, no init answer), and LE init answered 0x7000 status 1. The camera itself
 * sends BluetoothService operation 0 with mode 0 (0x102e762c, firmware callers 0x102a33xx through 0x102e879e) before
 * any start: Bluetooth task operation 0 (0x102ec5dc) asks the system listener to bring the module up and stamps
 * the time at 0xc1817214; the start handler then waits until 300 ms have passed since that stamp. v5 does it first.
 *
 * Camera run of v5 (2026-11-13): prepare + classic start worked, inquiry found the 8BitDo Pro 2 six times.
 * v6 adds the connection: RIGHT on a device = cancel inquiry, then up to three attempts of an SDP query to it
 *   1) plain QUERYSDP (connection only); 2) SETSECURITY(1,1) as the camera does for its own pairing (0x102e6466);
 *   3) SETSECURITY(3,1). Each CONFIRM_REQ 0x4002 is answered SSPCONFIRM(p1, 1) as the firmware does (0x102e5666).
 * The firmware handler 0x102e6a8b of 0x4002/0x4005/0x400a/0x400b is replaced during the run (so the bond is NOT
 * stored by the camera) and put back at exit.
 *
 * Camera run of v6 (2026-11-13): the gamepad was found six times, but no pairing was started (no key reached the
 * probe, or RIGHT was not pressed). v7: pairing starts BY ITSELF for the first gamepad found (class of device: major
 * class 5 = peripheral), OK or RIGHT start it again for the selected device; every key press is logged.
 *
 * Keys: UP/DOWN = select, RIGHT = ask the name of the selected device, MENU or touch = exit.
 * Everything goes to A:\BTSCAN.TXT; the file is written BEFORE each call that may hang.
 */
#include <stdint.h>
#include "z50.h"
#include "z50_text.h"

#define BT_REGISTER   ((void (*)(uint32_t, void *))0x102fa2cbu)
#define BT_INQUIRY    ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa50bu)
#define BT_CANCEL     ((int32_t (*)(void *))0x102fa52du)
#define BT_GETNAME    ((int32_t (*)(const uint8_t *, void *))0x102fa545u)
#define BT_START      ((int32_t (*)(const uint32_t *, void *))0x102e77b1u)
#define BT_STOP       ((int32_t (*)(const uint32_t *, void *))0x102e77f9u)
#define SVC_CALLBACK       (*(volatile uint32_t *)0xc2963f24u)   /* BluetoothService: completion callback of a request */
#define SVC_FLAGS          (*(volatile uint8_t *)0xc18171ecu)    /* bit0 classic started, bit1 LE started */
#define SVC_POWER          (*(volatile uint32_t *)0xc1817210u)
#define INIT_ANSWER        ((volatile uint32_t *)0xc1f96b8cu)    /* last answer of an init step: code, p1, p2 */
#define ARM926_CONTEXT     ((volatile uint32_t *)0xc1240f18u)    /* cached on the ARM926 side: may be stale here */
#define BT_MODE       ((int32_t (*)(const uint8_t *, void *))0x102e762du)   /* service operation 0: mode 0 = bring up */
#define MODE_CALLBACK      (*(volatile uint32_t *)0xc2963f18u)   /* BluetoothService: callback of the mode request */
#define PREPARE_STAMP      ((volatile uint32_t *)0xc1817214u)    /* time of the last "bring up" (two words) */
#define BT_QUERYSDP   ((int32_t (*)(const uint8_t *, void *))0x102fa59du)            /* cmd 19 -> 0x1013, 0x400a */
#define BT_SSPCONFIRM ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa4a5u)           /* cmd 11 -> 0x100b */
#define BT_SETSECURITY ((int32_t (*)(uint32_t, uint32_t, void *))0x102fa441u)          /* cmd 8  -> 0x1008 */
#define FW_PAIR_HANDLER ((void *)0x102e6a8bu)
#define BT_PENDING_CODE    (*(volatile uint16_t *)0xc180e824u)   /* answer the EG layer waits for, 0xffff = none */

#define INQUIRY_LENGTH 8u       /* 1..48, x 1.28 s (ARM926 0xc104c48a refuses 0 and 49) */
#define INQUIRY_MAX    20u      /* 1..255 */
#define STATUS_PENDING 2u       /* Blue SDK "pending" = the operation has started */
#define RECORD 0x110u
#define MAX_DEVICES 5u
#define LOG_SIZE 12000u
#define RING 24u

static const app_api_t *volatile services;
static uint8_t devices[MAX_DEVICES][RECORD];
static volatile uint32_t found, events, complete, complete_status, name_events, name_status, stop_done, start_done, start_ok, mode_done, mode_ok;
static volatile uint32_t answers, answer_code, answer_p1, answer_p2;
static volatile uint32_t ring[RING][3], ring_used;
static char name_text[40];
static char log_text[LOG_SIZE];
static uint32_t log_used;
static int32_t ui[UI_TASK_COUNT];
static const uint16_t PAIR_EVENTS[] = { 0x4002, 0x4005, 0x400a, 0x400b };   /* the firmware's own, put back at exit */
static volatile uint32_t confirm_req, confirm_dev, confirm_num, paired, pair_status, pair_dev, sdp_done, sdp_status, sdp_flags, ddb;
static const uint16_t SPARE[] = { 0x4001, 0x4003, 0x4004, 0x4009, 0x400d, 0x400e };   /* slots the firmware leaves empty */

static int ram_pointer(uint32_t p) { return p >= 0xc0000000u && p < 0xd0000000u - RECORD; }

static void note(uint32_t code, uint32_t p1, uint32_t p2)
{
    uint32_t n = ring_used;
    if (n < RING) { ring[n][0] = code; ring[n][1] = p1; ring[n][2] = p2; ring_used = n + 1u; }
}

/* ---- handlers: run in the task that receives ARM926 messages - copy and return ---- */
static void on_answer(uint32_t code, uint32_t p1, uint32_t p2)
{
    note(code, p1, p2);
    answer_code = code; answer_p1 = p1; answer_p2 = p2;
    answers++;
}

static void on_device(uint32_t code, uint32_t p1, uint32_t p2)
{
    note(code, p1, p2);
    events++;
    if (!ram_pointer(p1)) { return; }
    const uint8_t *r = (const uint8_t *)(uintptr_t)p1;
    uint32_t at = 0, count = found;
    for (; at < count; at++) {                                    /* same address: refresh the record */
        uint32_t k = 1;
        while (k <= 6 && devices[at][k] == r[k]) { k++; }
        if (k > 6) { break; }
    }
    if (at >= MAX_DEVICES) { return; }
    services->memcpy(devices[at], r, RECORD);
    if (at == count) { found = count + 1u; }
}

static void on_complete(uint32_t code, uint32_t p1, uint32_t p2)
{
    note(code, p1, p2);
    complete_status = p1;
    complete = 1;
}

static void on_name(uint32_t code, uint32_t p1, uint32_t p2)
{
    note(code, p1, p2);
    name_status = p1;
    if (!(p1 & 0xffffu) && ram_pointer(p2)) {
        const char *s = (const char *)(uintptr_t)p2;
        uint32_t i = 0;
        for (; i < sizeof name_text - 1 && s[i]; i++) { name_text[i] = s[i]; }
        name_text[i] = 0;
    }
    name_events++;
}

static void on_other(uint32_t code, uint32_t p1, uint32_t p2) { note(code, p1, p2); }
static void on_pair(uint32_t code, uint32_t p1, uint32_t p2)   /* only copies: commands are sent from the main loop */
{
    note(code, p1, p2);
    if (code == 0x4002u) { confirm_dev = p1; confirm_num = p2; confirm_req++; }
    else if (code == 0x4005u) { pair_dev = p1; pair_status = p2; paired++; }
    else if (code == 0x400au) { sdp_status = p1; sdp_flags = p2; sdp_done++; }
    else if (code == 0x400bu) { ddb++; }
}
static void on_stop(uint32_t code, const uint32_t *result) { (void)code; (void)result; stop_done = 1; }
static void on_mode(uint32_t code, const uint32_t *result)
{
    (void)code;
    mode_ok = ram_pointer((uint32_t)(uintptr_t)result) ? *result : 0xbadu;
    mode_done = 1;
}
static void on_start(uint32_t code, const uint32_t *result)
{
    (void)code;
    start_ok = ram_pointer((uint32_t)(uintptr_t)result) ? *result : 0xbadu;
    start_done = 1;
}

/* ---- tiny text helpers ---- */
static char *put_s(char *o, const char *s) { while (*s) { *o++ = *s++; } *o = 0; return o; }
static char *put_x(char *o, uint32_t v, uint32_t digits)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (uint32_t i = digits; i-- > 0;) { *o++ = HEX[(v >> (i * 4u)) & 15u]; }
    *o = 0;
    return o;
}
static char *put_d(char *o, int32_t v)
{
    char t[12]; uint32_t n = 0, u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    if (v < 0) { *o++ = '-'; }
    do { t[n++] = (char)('0' + u % 10u); u /= 10u; } while (u);
    while (n) { *o++ = t[--n]; }
    *o = 0;
    return o;
}

static void log_line(const char *s)
{
    if (log_used > LOG_SIZE - 200u) { return; }
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static void log_kv(const char *key, uint32_t value)
{
    char b[64]; char *o = put_s(b, key); o = put_s(o, "=0x"); put_x(o, value, 8);
    log_line(b);
}
#ifndef BT_DISCOVERY_ONLY
#define BT_DISCOVERY_ONLY 0
#endif
static void log_save(const app_api_t *api) { z50_save(api, "A:\\BTSCAN.TXT", log_text, log_used); }

static uint32_t ring_logged;
static void log_ring(void)                         /* every message from the ARM926 seen since the last call */
{
    char b[64];
    for (; ring_logged < ring_used; ring_logged++) {
        char *o = put_s(b, " msg "); o = put_x(o, ring[ring_logged][0], 4);
        o = put_s(o, " p1="); o = put_x(o, ring[ring_logged][1], 8);
        o = put_s(o, " p2="); put_x(o, ring[ring_logged][2], 8);
        log_line(b);
    }
}

static void log_devices(void)
{
    char b[180];
    for (uint32_t i = 0; i < found; i++) {
        char *o = put_s(b, "dev"); o = put_d(o, (int32_t)i); o = put_s(o, " raw:");
        for (uint32_t k = 0; k < 0x30u; k++) { *o++ = ' '; o = put_x(o, devices[i][k], 2); }
        log_line(b);
    }
}

/* ---- BluetoothService requests with the real result ---- */
static void log_state(void)
{
    char b[96]; char *o = put_s(b, "  svc flags="); o = put_x(o, SVC_FLAGS, 2); o = put_s(o, " power="); o = put_x(o, SVC_POWER, 1);
    o = put_s(o, " last init answer="); o = put_x(o, INIT_ANSWER[0] & 0xffffu, 4); o = put_s(o, " p1=");
    o = put_x(o, INIT_ANSWER[1], 8); o = put_s(o, " p2="); put_x(o, INIT_ANSWER[2], 8);
    log_line(b);
    o = put_s(b, "  prepare stamp="); o = put_x(o, PREPARE_STAMP[0], 8); o = put_s(o, " "); put_x(o, PREPARE_STAMP[1], 8);
    log_line(b);
    o = put_s(b, "  arm926 ctx(may be stale) open="); o = put_x(o, ARM926_CONTEXT[3], 8); o = put_s(o, " ready=");
    o = put_x(o, ARM926_CONTEXT[4], 8); o = put_s(o, " flags="); put_x(o, ARM926_CONTEXT[5], 8);
    log_line(b);
}

static uint32_t bt_start(const app_api_t *api, uint32_t classic, uint32_t le, const char *label)
{
    uint32_t request[6] = { classic, le, 0, 0, 0, 0 };
    char b[64]; char *o;
    log_line(label); log_save(api);
    start_done = 0; start_ok = 0xffffffffu;
    uint32_t t = z50_ms();
    BT_START(request, on_start);
    for (int i = 0; i < 450 && !start_done; i++) { api->tk_dly_tsk(100); }
    o = put_s(b, "  callback="); o = put_d(o, (int32_t)start_done); o = put_s(o, " ok="); o = put_x(o, start_ok, 8);
    o = put_s(o, " ms="); put_d(o, (int32_t)(z50_ms() - t));
    log_line(b); log_state(); log_ring(); log_save(api);
    return start_done && start_ok == 1u;
}

static uint32_t bt_prepare(const app_api_t *api)
{
    static const uint8_t mode = 0;
    char b[64]; char *o;
    log_line("prepare: BluetoothService mode 0"); log_save(api);
    mode_done = 0; mode_ok = 0xffffffffu;
    uint32_t t = z50_ms();
    BT_MODE(&mode, on_mode);
    for (int i = 0; i < 100 && !mode_done; i++) { api->tk_dly_tsk(100); }
    o = put_s(b, "  callback="); o = put_d(o, (int32_t)mode_done); o = put_s(o, " ok="); o = put_x(o, mode_ok, 8);
    o = put_s(o, " ms="); put_d(o, (int32_t)(z50_ms() - t));
    log_line(b); log_state(); log_save(api);
    return mode_done && mode_ok == 1u;
}

static void bt_stop(const app_api_t *api, uint32_t classic, uint32_t le)
{
    uint32_t request[2] = { classic, le };
    log_line("call BluetoothService stop"); log_save(api);
    stop_done = 0;
    BT_STOP(request, on_stop);
    for (int i = 0; i < 100 && !stop_done; i++) { api->tk_dly_tsk(100); }
    log_kv("stop done", stop_done); log_state(); log_save(api);
}

static int32_t wait_answer(const app_api_t *api, uint32_t seen, uint32_t ms)
{
    for (uint32_t t = 0; t < ms && answers == seen; t += 50u) { api->tk_dly_tsk(50); }
    return answers != seen ? (int32_t)answer_p1 : -1;
}

static void log_cmd(const char *what, int32_t ret, int32_t ans)
{
    char b[80]; char *o = put_s(b, what); o = put_s(o, " ret="); o = put_d(o, ret); o = put_s(o, " answer=");
    o = put_x(o, answer_code, 4); o = put_s(o, ":"); put_d(o, ans);
    log_line(b);
}

/* one connection attempt: optional security change, then the SDP query (opens the ACL link to the device) */
static uint32_t attempt;
static int is_gamepad(const uint8_t *r) { return ((r[9] >> 0) & 0x1fu) == 5u; }   /* COD bits 8..12: major class */
static int32_t connect_start(const app_api_t *api, const uint8_t *address)
{
    char b[64]; char *o = put_s(b, "connect attempt "); put_d(o, (int32_t)attempt + 1);
    log_line(b);
    if (attempt > 0) {
        uint32_t mode = attempt == 1 ? 1u : 3u, seen = answers;
        int32_t r = BT_SETSECURITY(mode, 1, on_answer);
        log_cmd(mode == 1 ? "SETSECURITY(1,1)" : "SETSECURITY(3,1)", r, r == 2 ? wait_answer(api, seen, 3000) : -1);
    }
    api->cache_clean((void *)address, 8);
    uint32_t seen = answers;
    int32_t r = BT_QUERYSDP(address, on_answer);
    int32_t a = r == 2 ? wait_answer(api, seen, 4000) : -1;
    log_cmd("QUERYSDP", r, a); log_ring(); log_save(api);
    return r == 2 && a == 2 ? 1 : 0;
}

/* ---- screen ---- */
static uint32_t ink, paper, mark;

static void device_lines(const uint8_t *r, char *l1, char *l2)
{
    char *o = l1;
    if (r[0] & 1u) {
        for (uint32_t i = 0; i < 28u && r[0x10 + i]; i++) { *o++ = (char)r[0x10 + i]; }
    } else {
        o = put_s(o, "(NO NAME)");
    }
    *o = 0;
    o = l2;
    for (uint32_t i = 1; i <= 6; i++) { o = put_x(o, r[i], 2); if (i < 6) { *o++ = ':'; } }
    o = put_s(o, " "); o = put_x(o, *(const uint32_t *)(const void *)(r + 8), 6);
    o = put_s(o, " "); put_d(o, *(const int32_t *)(const void *)(r + 12));
}

enum { IDLE, WAIT_ANSWER, SCANNING, NAME, CONNECT };

static void draw(const app_api_t *api, int32_t ret, uint32_t state, uint32_t seconds, uint32_t cursor, uint32_t scans,
                 uint32_t way)
{
    static const char *const STATE[] = { "WAIT", "ASKED", "SCANNING", "NAME", "CONNECT" };
    z50_osd_t s;
    char b[64], b2[64]; char *o;
    if (!z50_osd(api, &s)) { return; }
    for (uint32_t y = 0; y < s.h; y++) {
        uint8_t *row = s.alpha + y * s.alpha_stride;
        for (uint32_t x = 0; x < s.w; x++) { row[x] = 255; }
    }
    text_line(&s, 0, 0, " BT PAIR 7  Z50", TEXT_COLUMNS, paper, ink);
    o = put_s(b, "RET="); o = put_d(o, ret); o = put_s(o, " ANS="); o = put_x(o, answer_code, 4);
    o = put_s(o, ":"); o = put_x(o, answer_p1, 4); o = put_s(o, " ST="); *o++ = (char)(way >> 8); *o++ = (char)('0' + (way & 1u)); *o = 0;
    text_line(&s, 0, 1, b, TEXT_COLUMNS, ink, paper);
    o = put_s(b, STATE[state]); o = put_s(o, " "); o = put_d(o, (int32_t)seconds); o = put_s(o, "S #");
    o = put_d(o, (int32_t)scans); o = put_s(o, " N="); o = put_d(o, (int32_t)found);
    o = put_s(o, " EV="); put_d(o, (int32_t)ring_used);
    text_line(&s, 0, 2, b, TEXT_COLUMNS, ink, paper);
    for (uint32_t i = 0; i < MAX_DEVICES; i++) {
        b[0] = 0; b2[0] = 0;
        if (i < found) { device_lines(devices[i], b + 1, b2 + 1); b[0] = i == cursor ? '>' : ' '; b2[0] = ' '; }
        text_line(&s, 0, 3 + i * 2, b, TEXT_COLUMNS, i == cursor && i < found ? mark : ink, paper);
        text_line(&s, 0, 4 + i * 2, b2, TEXT_COLUMNS, ink, paper);
    }
    o = put_s(b, "TRY"); o = put_d(o, (int32_t)attempt + 1); o = put_s(o, " CF="); o = put_d(o, (int32_t)confirm_req);
    o = put_s(o, " PR="); o = put_d(o, (int32_t)paired); o = put_s(o, ":"); o = put_x(o, pair_status, 4);
    o = put_s(o, " SDP="); o = put_d(o, (int32_t)sdp_done); o = put_s(o, ":"); put_x(o, sdp_status, 4);
    text_line(&s, 0, 13, b, TEXT_COLUMNS, paired && !(pair_status & 0xffffu) ? mark : ink, paper);
    text_line(&s, 0, 14, BT_DISCOVERY_ONLY ? " DISCOVERY   MENU=EXIT" : " ^v=SELECT  OK=PAIR  MENU=EXIT", TEXT_COLUMNS, paper, ink);
    z50_osd_flush(api, &s);
}

int32_t btscan_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    (void)argc; (void)arg;
    if (api->version < NKA_API_VERSION) { return -1; }
    services = api;
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    api->tk_dly_tsk(300);
    if (!z50_osd(api, &saved.s)) { api->log("btscan: overlay state not recognised"); return -2; }

    log_line("BTSCAN v7");
    log_kv("pending code", BT_PENDING_CODE);
    BT_REGISTER(0x4006, on_device);
    BT_REGISTER(0x4007, on_complete);
    BT_REGISTER(0x4008, on_name);
    for (uint32_t i = 0; !BT_DISCOVERY_ONLY && i < sizeof SPARE / sizeof SPARE[0]; i++) { BT_REGISTER(SPARE[i], on_other); }
    for (uint32_t i = 0; !BT_DISCOVERY_ONLY && i < sizeof PAIR_EVENTS / sizeof PAIR_EVENTS[0]; i++) { BT_REGISTER(PAIR_EVENTS[i], on_pair); }
    log_state();
    bt_prepare(api);
    uint32_t le = 0, letter = 'A';
    uint32_t ok = bt_start(api, 1, 0, "start A: classic only");
    if (!ok) {                                       /* what the camera does: LE is up before classic is asked for */
        bt_stop(api, 1, 0);
        api->tk_dly_tsk(500);
        le = 1; letter = 'C';
        bt_start(api, 0, 1, "start C1: LE only");
        ok = bt_start(api, 1, 0, "start C2: classic on top of LE");
    }
    if (!ok) {
        bt_stop(api, 1, 1);
        api->tk_dly_tsk(500);
        letter = 'B';
        ok = bt_start(api, 1, 1, "start B: classic and LE in one request");
    }
    uint32_t way = letter << 8 | ok;
    api->tk_dly_tsk(2000);                           /* the chip loads its patch after power on */

    /* the first inquiry call is made before the camera UI is stopped: if it hangs, the camera stays usable */
    log_line("call CAM_Inquiry"); log_save(api);
    uint32_t seen = answers;
    int32_t ret = BT_INQUIRY(INQUIRY_LENGTH, INQUIRY_MAX, on_answer);
    log_kv("inquiry ret", (uint32_t)ret); log_save(api);
    uint32_t state = ret == 2 ? WAIT_ANSWER : IDLE, since = z50_ms(), scans = 1, cursor = 0, previous = 0;
    uint32_t logged_scans = 0, logged_found = 0, logged_names = 0, confirmed = 0, sdp_seen = 0, auto_done = 0, keys_logged = 0;

    ui_suspend(ui);
    z50_osd_save(api, &saved);
    for (int i = 0; i < 90 && z50_keys(api); i++) { api->tk_dly_tsk(33); }

    uint32_t touch = api->touch[0];
    uint32_t scan_started = z50_ms();
    while (!*api->stop_request && (BT_DISCOVERY_ONLY ? z50_ms()-scan_started < 30000u : api->touch[0] == touch)) {
        uint32_t keys = z50_keys(api), pressed = keys & ~previous, now = z50_ms(), waited = now - since;
        previous = keys;
        if (state == WAIT_ANSWER && answers != seen) {            /* the ARM926 answered the command */
            if (answer_code == 0x100eu && answer_p1 == STATUS_PENDING) { state = SCANNING; complete = 0; }
            else if (answer_code == 0x1010u && answer_p1 == STATUS_PENDING) { state = NAME; }
            else { state = IDLE; }
            since = now;
        } else if (state == WAIT_ANSWER && waited > 4000u) {
            state = IDLE; since = now;
            if (logged_scans < 12u) { log_line(" no answer event in 4 s"); }
        } else if (state == SCANNING && (complete || waited > INQUIRY_LENGTH * 1500u + 8000u)) {
            state = IDLE; since = now - 1000u;                    /* next inquiry at once */
        } else if (state == NAME && (name_events != logged_names || waited > 12000u)) {
            state = IDLE; since = now - 1000u;
        } else if (state == CONNECT) {
            if (confirm_req != confirmed) {                       /* answer the numeric comparison: yes */
                confirmed = confirm_req;
                char b[64]; char *o = put_s(b, "CONFIRM_REQ dev="); o = put_x(o, confirm_dev, 8); o = put_s(o, " number=");
                put_d(o, (int32_t)confirm_num);
                log_line(b);
                uint32_t sa = answers;
                int32_t r = BT_SSPCONFIRM(confirm_dev, 1, on_answer);
                log_cmd("SSPCONFIRM(yes)", r, r == 2 ? wait_answer(api, sa, 3000) : -1);
                log_ring(); log_save(api);
            }
            if (sdp_done != sdp_seen || waited > 40000u) {
                char b[80]; char *o = put_s(b, "attempt end: sdp="); o = put_d(o, (int32_t)(sdp_done - sdp_seen));
                o = put_s(o, " status="); o = put_x(o, sdp_status, 8); o = put_s(o, " flags="); o = put_x(o, sdp_flags, 2);
                o = put_s(o, " paired="); o = put_d(o, (int32_t)paired); o = put_s(o, " pair status="); o = put_x(o, pair_status, 8);
                o = put_s(o, " ddb="); put_d(o, (int32_t)ddb);
                log_line(b); log_ring(); log_save(api);
                sdp_seen = sdp_done;
                if ((!paired || (pair_status & 0xffffu)) && attempt < 2u) {
                    attempt++;
                    api->tk_dly_tsk(1000);
                    if (connect_start(api, devices[cursor] + 1)) { since = z50_ms(); } else { state = IDLE; since = z50_ms(); }
                } else {
                    state = IDLE; since = now;                    /* back to scanning */
                }
            }
        } else if (state == IDLE && waited >= 1000u) {            /* scanning never stops */
            seen = answers;
            ret = BT_INQUIRY(INQUIRY_LENGTH, INQUIRY_MAX, on_answer);
            scans++;
            state = ret == 2 ? WAIT_ANSWER : IDLE; since = now;
        }
        if (state == IDLE && (logged_scans < 12u || found != logged_found) && logged_scans != scans) {
            char b[64]; char *o = put_s(b, "scan "); o = put_d(o, (int32_t)scans); o = put_s(o, " ret=");
            o = put_d(o, ret); o = put_s(o, " complete="); o = put_d(o, (int32_t)complete);
            o = put_s(o, " status="); o = put_x(o, complete_status, 8); o = put_s(o, " devices="); put_d(o, (int32_t)found);
            log_line(b); log_ring();
            if (found != logged_found) { log_devices(); }
            logged_scans = scans; logged_found = found;
            log_save(api);
        }
        if (name_events != logged_names) {
            logged_names = name_events;
            log_kv("name status", name_status); log_line(name_text); log_ring(); log_save(api);
        }
        if (pressed && keys_logged < 20u) { keys_logged++; log_kv("key", pressed); log_save(api); }
        if (pressed & Z50_MENU) { break; }
        uint32_t go = pressed & (Z50_RIGHT | Z50_OK);
        if (!BT_DISCOVERY_ONLY && !go && !auto_done && state == IDLE) {                 /* the first gamepad found is paired without a key */
            for (uint32_t i = 0; i < found; i++) {
                if (is_gamepad(devices[i])) { cursor = i; go = 1; auto_done = 1; log_line("auto pair: gamepad found"); break; }
            }
        }
        if ((pressed & Z50_UP) && cursor) { cursor--; }
        if ((pressed & Z50_DOWN) && cursor + 1u < found) { cursor++; }
        if (!BT_DISCOVERY_ONLY && go && cursor < found && state != NAME && state != CONNECT) {
            auto_done = 1;
            if (state == SCANNING || state == WAIT_ANSWER) {      /* a name request needs the inquiry stopped */
                for (int i = 0; i < 30 && BT_PENDING_CODE != 0xffffu; i++) { api->tk_dly_tsk(100); }
                BT_CANCEL(on_answer);
                for (int i = 0; i < 30 && BT_PENDING_CODE != 0xffffu; i++) { api->tk_dly_tsk(100); }
                api->tk_dly_tsk(500);
            }
            log_ring();
            attempt = 0; sdp_seen = sdp_done;
            state = connect_start(api, devices[cursor] + 1) ? CONNECT : IDLE; since = z50_ms();
        }
        draw(api, ret, state, (z50_ms() - since) / 1000u, cursor, scans, way);
        api->tk_dly_tsk(100);
    }

    log_line("leaving"); log_ring();
    for (int i = 0; i < 40 && BT_PENDING_CODE != 0xffffu; i++) { api->tk_dly_tsk(100); }   /* our answer handler is still wanted */
    if (state == SCANNING || state == WAIT_ANSWER) {
        log_kv("cancel ret", (uint32_t)BT_CANCEL(on_answer));
        for (int i = 0; i < 40 && BT_PENDING_CODE != 0xffffu; i++) { api->tk_dly_tsk(100); }
        api->tk_dly_tsk(500);
    }
    log_kv("pending code", BT_PENDING_CODE);
    BT_REGISTER(0x4006, 0);                          /* our code is freed after exit: no handler may stay */
    BT_REGISTER(0x4007, 0);
    BT_REGISTER(0x4008, 0);
    for (uint32_t i = 0; !BT_DISCOVERY_ONLY && i < sizeof SPARE / sizeof SPARE[0]; i++) { BT_REGISTER(SPARE[i], 0); }
    for (uint32_t i = 0; !BT_DISCOVERY_ONLY && i < sizeof PAIR_EVENTS / sizeof PAIR_EVENTS[0]; i++) { BT_REGISTER(PAIR_EVENTS[i], FW_PAIR_HANDLER); }
    api->tk_dly_tsk(200);
    bt_stop(api, 1, le);                             /* leave Bluetooth as the camera menu has it: off */
    if (SVC_CALLBACK == (uint32_t)(uintptr_t)on_start || SVC_CALLBACK == (uint32_t)(uintptr_t)on_stop) {
        MODE_CALLBACK = MODE_CALLBACK == (uint32_t)(uintptr_t)on_mode ? 0 : MODE_CALLBACK;
        SVC_CALLBACK = 0;                            /* our code is freed after exit */
        log_line("service callback cleared by hand");
    }
    if (MODE_CALLBACK == (uint32_t)(uintptr_t)on_mode) { MODE_CALLBACK = 0; log_line("mode callback cleared by hand"); }
    log_ring();
    log_line("exit");
    for (int i = 0; i < 60 && (z50_keys(api) & Z50_MENU); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    log_save(api);
    return (int32_t)found;
}
