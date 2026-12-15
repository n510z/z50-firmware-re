/* SPDX-License-Identifier: GPL-3.0-or-later
 * HIDH926: Bluetooth HID host for the Z50 ARM926 (C2.60 blob, runs at 0xc1000000), put into the ARM926 RAM by an
 * NKA application while the ARM926 is held in reset (EG loader 0x102f9874 copies the stock blob before every start).
 * Nothing of this is in the flash: the next ARM926 start runs the stock blob again.
 *
 * Stock functions (static, mv10/BT-HID-RU.md):
 *   0xc1076a08 L2CAP_RegisterPsm(psm)       psm {+0 callback(cid, info), +4 psm, +6 localMtu, +8 minRemoteMtu, +0xc, +0x10}
 *   0xc1076a4a L2CAP_ConnectReq(psm, remote psm, remDev, settings, &cid)   2 = pending
 *   0xc1076ac6 L2CAP_ConnectRsp(cid, result, settings)
 *   0xc1076af6 L2CAP_DisconnectReq(cid)
 *   0xc1054090 CMGR_RegisterHandler(h, cb)  cb(h, event, status): 1 = data link up (SPP 0xc1057d74)
 *   0xc105444c CMGR_CreateDataLink(h, addr) 0 = link exists, 2 = pending
 *   0xc1053c3e CMGR_GetRemoteDevice(h)
 *   0xc1096c06 answer of a CAM command (channel 2), 0xc1096c1e event to the EG (code, p1, p2)
 * L2CAP callback info (RFCOMM 0xc108840c): +0 event (1 connect ind, 2 connected, 4 disconnected, 5 data),
 *   +2 status, +4 remDev, +0x10 data length, +0x1c data.
 * Entry: the stack-task handler of CAM_SetDebugMode (class 1 code 0x0b, table word 0xc110a420); the parameter is the
 * operation, its arguments are in the command line of the shared block, written by the EG before the call.
 * Log: every call of the disabled stack log 0xc11047ec (566 BL sites) is pointed to hidh_log.
 */
#include <stdint.h>
#include "hidh926.h"

#define FW(a) ((uintptr_t)(a) | 1u)
#define REGISTER_PSM   ((int32_t (*)(void *))FW(0xc1076a08))
#define CONNECT_REQ    ((int32_t (*)(void *, uint32_t, void *, void *, uint16_t *))FW(0xc1076a4a))
#define CONNECT_RSP    ((int32_t (*)(uint32_t, uint32_t, void *))FW(0xc1076ac6))
#define DISCONNECT_REQ ((int32_t (*)(uint32_t))FW(0xc1076af6))
#define CMGR_REGISTER  ((int32_t (*)(void *, void *))FW(0xc1054090))
#define CMGR_LINK      ((int32_t (*)(void *, const uint8_t *))FW(0xc105444c))
#define CMGR_DEVICE    ((void *(*)(void *))FW(0xc1053c3e))
#define CAM_ANSWER     ((void (*)(uint32_t, uint32_t, uint32_t, const uint32_t *))FW(0xc1096c06))
#define CAM_EVENT      ((void (*)(uint32_t, uint32_t, uint32_t))FW(0xc1096c1e))

#define PSM_HID_CONTROL   0x11u
#define PSM_HID_INTERRUPT 0x13u

static uint32_t psm[16];            /* L2capPsm; the stack keeps the pointer */
static uint32_t cmgr[0xb4 / 4];     /* CmgrHandler */
static uint8_t device[8];           /* BD_ADDR, stack order (least significant byte first) */
static void *remote;
static uint32_t registered;

__attribute__((section(".shared"), used)) hidh_shared_t hidh = {
    .magic = HIDH_MAGIC, .version = HIDH_VERSION,
};

/* ---- ARM926 cache ----
 * S150. The tasks of the ARM926 kernel (REALOS) run in USER mode (Unicorn boot of the stock blob: CPSR 0x10 in
 * every task, kernel calls by svc). "mcr p15" is an undefined instruction there: S148/S149 on the camera died on
 * their first cache command (journal: hidh step=0, no answer, error 301). The kernel has the cache services for
 * tasks (handler 0xc11035f0, r0 = address, r1 = bytes, r0/r1 kept):
 *   svc 11 = invalidate lines (0xc11036b8), svc 12 = clean lines (0xc11036dc), svc 13 = clean + invalidate (0xc1103704).
 * hidh_cache(address, bytes, what): what 0 = clean, 1 = drop, 2 = clean + drop. In user mode it asks the kernel;
 * in any privileged mode (the stack log may be called from there; svc would destroy lr_svc) it does it itself. */
void hidh_cache(const volatile void *address, uint32_t bytes, uint32_t what);
__asm__(
    ".section .text.hidh_cache,\"ax\",%progbits\n"
    ".align 2\n"
    ".global hidh_cache\n"
    ".arm\n"
    ".type hidh_cache,%function\n"
    "hidh_cache:\n"
    "    mrs r3, cpsr\n"
    "    bic r0, r0, #31\n"
    "    tst r3, #15\n"
    "    bne 2f\n"
    "    cmp r2, #1\n"
    "    svclo 12\n"
    "    svceq 11\n"
    "    svchi 13\n"
    "    bx lr\n"
    "2:  add r1, r1, #31\n"
    "    mov r1, r1, lsr #5\n"
    "3:  cmp r2, #1\n"
    "    mcrlo p15, 0, r0, c7, c10, 1\n"
    "    mcreq p15, 0, r0, c7, c6, 1\n"
    "    mcrhi p15, 0, r0, c7, c14, 1\n"
    "    add r0, r0, #32\n"
    "    subs r1, r1, #1\n"
    "    bne 3b\n"
    "    mcr p15, 0, r1, c7, c10, 4\n"
    "    bx lr\n"
    ".thumb\n"
    ".text\n");

static void line_clean(const volatile void *p) { hidh_cache(p, 32, 0); }
static void line_drop(const volatile void *p) { hidh_cache(p, 32, 1); }

static void publish(void)
{
    hidh.status_line.stamp++;
    hidh_cache(&hidh.status_line, sizeof hidh.status_line, 0);     /* both lines of the status */
}

static void status_event(uint32_t detail)
{
    publish();
    CAM_EVENT(HIDH_EVENT, hidh.status_line.state | hidh.status_line.status << 16, HIDH_TAG_STATUS | (detail & 0xffffu));
}

static void fail(uint32_t status, uint32_t detail)
{
    hidh.status_line.state = HIDH_ERROR;
    hidh.status_line.status = status;
    status_event(detail);
}

static void connect_control(void)
{
    uint16_t cid = 0;
    int32_t r;
    remote = CMGR_DEVICE(cmgr);
    if (!remote) { fail(0x11, 0x101); return; }
    r = CONNECT_REQ(psm, PSM_HID_CONTROL, remote, 0, &cid);
    if (r != 2) { fail((uint32_t)r, 0x102); return; }
    hidh.status_line.cid_control = cid;
    hidh.status_line.state = HIDH_CONTROL;
    status_event(0x103);
}

static void on_link(void *handler, uint32_t event, uint32_t status)
{
    (void)handler;
    hidh.status_line.link_events++;
    hidh.status_line.last_link = event | status << 16;
    if (event == 1u) {
        if (status) { fail(status, 0x201); } else if (hidh.status_line.state == HIDH_LINKING) { connect_control(); }
    } else {
        status_event(0x220u | (event & 0xfu));             /* S151: other link events go to the journal too */
    }
}

static void report(const uint8_t *data, uint32_t length)
{
    uint32_t seq = hidh.status_line.reports, i;
    hidh_report_t *slot = &hidh.ring[seq & (HIDH_RING - 1u)];
    if (length > HIDH_REPORT_MAX) { length = HIDH_REPORT_MAX; }
    slot->length = (uint8_t)length;
    slot->seq = (uint8_t)seq;
    for (i = 0; i < length; i++) { slot->data[i] = data[i]; }
    line_clean(slot);
    hidh.status_line.reports = seq + 1u;
    CAM_EVENT(HIDH_EVENT, (uint32_t)(uintptr_t)slot, HIDH_TAG_REPORT | (seq & 0xffffu) << 8 | length);
}

static void on_channel(uint32_t cid, const uint8_t *info)
{
    uint32_t event = info[0], status = *(const uint16_t *)(const void *)(info + 2);
    hidh_status_t *s = &hidh.status_line;
    s->channel_events++;
    s->last_channel = event | cid << 16;
    if (event == 1u) {                                     /* the pad opens a channel itself (reconnection) */
        if (!s->cid_control) { s->cid_control = (uint16_t)cid; } else { s->cid_interrupt = (uint16_t)cid; }
        remote = *(void *const *)(const void *)(info + 4);
        CONNECT_RSP(cid, 0, 0);
        status_event(0x301);
    } else if (event == 2u) {
        if (cid == s->cid_control && !s->cid_interrupt) {
            uint16_t intr = 0;
            int32_t r;
            if (!remote) { remote = *(void *const *)(const void *)(info + 4); }
            r = CONNECT_REQ(psm, PSM_HID_INTERRUPT, remote, 0, &intr);
            if (r != 2) { fail((uint32_t)r, 0x302); return; }
            s->cid_interrupt = intr;
            s->state = HIDH_INTERRUPT;
            status_event(0x303);
        } else if (cid == s->cid_interrupt) {
            s->state = HIDH_READY;
            s->status = 0;
            status_event(0x304);
        }
    } else if (event == 4u) {
        if (cid == s->cid_interrupt) { s->cid_interrupt = 0; }
        if (cid == s->cid_control) { s->cid_control = 0; }
        if (!s->cid_control && !s->cid_interrupt) { s->state = HIDH_IDLE; }
        s->status = status;
        status_event(0x305);
    } else if (event == 5u) {
        uint32_t length = *(const uint16_t *)(const void *)(info + 0x10);
        const uint8_t *data = *(const uint8_t *const *)(const void *)(info + 0x1c);
        if (cid == s->cid_interrupt && data && length >= 2u && data[0] == 0xa1u) { report(data + 1, length - 1u); }
    } else {
        s->status = status;
        status_event(0x3e0u | (event & 0x1fu));            /* S151: an event this code does not know: journal */
    }
}

/* S149 entry. S148 on the camera: the first command got no answer at all (the stock handler always answers), so
 * this code was entered and did not reach its answer. The ARM926 caches its own RAM and the image was written by
 * the other processor, so a data line of this area still held in the ARM926 cache (zeros of the stock padding)
 * gives zero literals and zero variables. The entry therefore first writes back and drops every data cache line
 * of the area, using no data of its own (addresses built from immediates), and only then runs the C handler.
 * S150: S149 did that with "mcr p15" - undefined in the user mode of the stack task, the real cause of the silence.
 * Now the kernel service svc 13 (clean + invalidate, r0 = address, r1 = bytes; r2, r3, r12, lr untouched). */
__asm__(
    ".section .text.hidh_command,\"ax\",%progbits\n"
    ".align 2\n"
    ".global hidh_command\n"
    ".thumb\n"
    ".thumb_func\n"
    ".type hidh_command,%function\n"
    "hidh_command:\n"
    "    bx pc\n"
    "    nop\n"
    ".arm\n"
    "    mov r2, r0\n"
    "    mov r3, r1\n"
    "    mov r0, #0xc1000000\n"
    "    orr r0, r0, #0x230000\n"
    "    orr r0, r0, #0x5d00\n"
    "    mov r1, #0x2300\n"
    "    svc 13\n"
    "    mov r0, r2\n"
    "    mov r1, r3\n"
    "    ldr r12, =hidh_command_c\n"
    "    bx r12\n"
    ".ltorg\n"
    ".thumb\n"
    ".text\n");

/* Step marker for the EG (status line, second cache line): where the last command is. */
static void stage(uint32_t n)
{
    hidh.status_line.spare[0] = n;
    line_clean(&hidh.status_line.spare[0]);
}

static uint32_t open_link(void)
{
    hidh_command_t *c = &hidh.command;
    int32_t r;
    /* S151. S150 on the camera: the second OPEN came while the first channel request was still waiting (security),
     * made a second channel and lost the first cid. A request on its way is not repeated; the EG closes first. */
    if (hidh.status_line.state == HIDH_LINKING || hidh.status_line.state == HIDH_CONTROL
        || hidh.status_line.state == HIDH_INTERRUPT) { return 2; }
    if (hidh.status_line.state == HIDH_READY) { return 0; }
    for (uint32_t i = 0; i < 6; i++) { device[i] = c->address[5 - i]; }   /* EG order: most significant first */
    if (!(registered & 1u)) {
        psm[0] = (uint32_t)(uintptr_t)on_channel;
        psm[1] = PSM_HID_CONTROL | 672u << 16;             /* psm, localMtu */
        psm[2] = 48u;                                       /* minRemoteMtu */
        stage(0x10);
        r = REGISTER_PSM(psm);
        if (r) { return (uint32_t)r | 0x1000u; }
        registered |= 1u;
    }
    if (!(registered & 2u)) {
        stage(0x11);
        r = CMGR_REGISTER(cmgr, (void *)on_link);
        if (r) { return (uint32_t)r | 0x2000u; }
        registered |= 2u;
    }
    hidh.status_line.cid_control = hidh.status_line.cid_interrupt = 0;
    remote = 0;
    hidh.status_line.state = HIDH_LINKING;
    stage(0x12);
    r = CMGR_LINK(cmgr, device);
    stage(0x13);
    if (r == 0) { connect_control(); return 0; }
    if (r != 2) { hidh.status_line.state = HIDH_ERROR; return (uint32_t)r | 0x3000u; }
    return 2;
}

static uint32_t close_link(void)
{
    hidh_status_t *s = &hidh.status_line;
    if (s->cid_interrupt) { DISCONNECT_REQ(s->cid_interrupt); }
    if (s->cid_control) { DISCONNECT_REQ(s->cid_control); }
    s->cid_control = s->cid_interrupt = 0;                 /* S151: free for the next OPEN at once */
    s->state = HIDH_IDLE;
    return 0;
}

/* Handler of the stack message class 1 code 0x0b: body[0] = -1 when the stack refused, body[1] = parameter. */
__attribute__((used, noinline)) int32_t hidh_command_c(uint32_t unused, const uint32_t *body)
{
    uint32_t result = 1, op = body[1];
    uint32_t answer[2];
    (void)unused;
    stage(1);
    line_drop(&hidh.command);
    if (op == 0u) { op = hidh.command.op; }   /* S148: the EG sends 0 (harmless for the stock SetDebugMode), the op is in the line */
    if (body[0] + 1u && hidh.command.magic == HIDH_COMMAND_MAGIC && hidh.command.op == op) {
        if (op == HIDH_OP_OPEN) { result = open_link(); }
        else if (op == HIDH_OP_CLOSE) { result = close_link(); }
        else if (op == HIDH_OP_STATUS) { result = 0; }
        else { result = 0x12; }
    }
    stage(2);
    hidh.status_line.commands++;
    hidh.status_line.last_command = op | hidh.command.seq << 8;
    hidh.status_line.result = result;
    publish();
    answer[0] = (uint32_t)(uintptr_t)&result;
    answer[1] = 4;
    stage(3);
    CAM_ANSWER(2, 0x0b, 1, answer);
    stage(4);
    return 0;
}

/* Stack log: log(tag, format, ...) from 566 sites. Arguments beyond r3 are read from the caller's stack. */
void hidh_log(const char *tag, const char *format, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e)
{
    uint32_t n = hidh.log_count;
    hidh_log_t *l = &hidh.log[n & (HIDH_LOG - 1u)];
    l->lr = (uint32_t)(uintptr_t)__builtin_return_address(0);
    l->tag = (uint32_t)(uintptr_t)tag;
    l->format = (uint32_t)(uintptr_t)format;
    l->arg[0] = a; l->arg[1] = b; l->arg[2] = c; l->arg[3] = d; l->arg[4] = e;
    line_clean(l);
    hidh.log_count = n + 1u;
    line_clean(&hidh.log_count);
}
