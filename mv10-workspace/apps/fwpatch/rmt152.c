/* SPDX-License-Identifier: GPL-3.0-or-later
 * S152-RMT: remote screen and keys over the Nikon service channel, on top of S148-USBW.
 *
 * Three handlers, reached from the operation-table dispatchers emitted by build_rmt152.py.
 * The transport object for the response and data calls is the CONTAINER (r1), exactly as in
 * the camera-verified S70R/S148 handlers; r0 is not used (S152 WK passed r0 and the camera
 * aborted the transaction, 2026-11-16).
 *
 *   FEE6  0x94FD  rmt_screen_info(index)        display-controller geometry, four words per index
 *   FEE5  0x94FF  rmt_screen_begin / _data      one decimated slice of a live display plane
 *   FEE8  0x94FD  rmt_key(masks, op)            press/release bits of the live key state, stock notify
 *
 * No static data: the image is read-only and this build adds no RAM block of its own.
 * Keys change the firmware's own key state in place; the screen slice is staged in the transport
 * receive buffer, which is idle during a data-to-host operation (the stock F02E path uses it the
 * other way round).
 *
 * Addresses are Nikon Z50 C2.60 (base 0x10020000). Evidence classes in docs/04-USB-RU.md.
 */
#include <stdint.h>

/* ---------------- firmware entry points ---------------- */
#define SETTING_GET   ((uint32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t))0x10172413u)
#define SEND_RESP     ((int32_t (*)(void *, uint32_t, uint32_t, uint32_t *, uint32_t))0x1041998bu)
#define SEND_DATA     ((int32_t (*)(void *, const void *, uint32_t, uint32_t))0x104198fdu)
#define GET_RXBUF     ((uint8_t * (*)(void))0x10419811u)
#define GET_RXCAP     ((uint32_t (*)(void))0x10419825u)
#define KEY_FAMILY2   ((void (*)(volatile void *))0x101acc7bu)
#define KEY_STATE     ((volatile uint32_t *)0xc25565e8u)   /* what NKA applications read */
#define KEY_MSG       ((volatile uint32_t *)0xc18db06cu)   /* the codec's own {type, &state} */

#define GATE_SETTING  0x158eu
#define OK            0x2001u
#define ERR_GATE      0xa001u
#define ERR_PARAM     0x201du
#define ERR_SEND      0x2007u

/* ---------------- display controller (firewere/firmware/include/hw/hw_map_ext.h) ---------- */
#define LCD           0x20144000u
#define R(off)        (*(const volatile uint32_t *)(LCD + (off)))
#define SRC_ENABLE    0x0110u
#define SRC_FORMAT    0x0200u
#define SRC_SIZE      0x0204u
#define SRC_Y(bank)   (0x0210u + 4u * (bank))
#define SRC_UV(bank)  (0x0220u + 4u * (bank))
#define SRC_Y_STRIDE  0x0240u
#define SRC_UV_STRIDE 0x0250u
#define SRC_BANK      0x0260u
#define OSD_ENABLE    0x2110u
#define OSD_FORMAT    0x2200u
#define OSD_SIZE      0x2204u
#define OSD_COLOR     0x2440u
#define OSD_ALPHA     0x24c0u
#define OSD_COLOR_STR 0x2500u
#define OSD_ALPHA_STR 0x2540u

#define MAX_SLICE     0x8000u
#define KEY_PRESS     1u
#define KEY_RELEASE   2u

typedef struct {
    uint32_t base, stride, rows, groups, group;   /* group = bytes per sampled unit */
} plane_t;

typedef struct {
    plane_t plane;
    uint32_t first, rows, col_shift, row_shift, out_groups, out_rows, bytes;
} slice_t;

static uint32_t container_word(const uint32_t *ctx, uint32_t index)
{
    return ctx[4u + index];                       /* +0x10 = param2, +0x14 = param3, ... */
}

static uint32_t gate(void)
{
    return SETTING_GET(GATE_SETTING, 0, 0, 0);
}

static void respond(void *ctx, uint32_t status, uint32_t a, uint32_t b, uint32_t c, uint32_t d,
                    uint32_t abort)
{
    uint32_t params[5];
    params[0] = status;
    params[1] = a;
    params[2] = b;
    params[3] = c;
    params[4] = d;
    SEND_RESP(ctx, OK, 5u, params, abort);
}

/* step must be 1, 2, 4 or 8 so that decimation needs no division; 0xff rejects anything else */
static uint32_t step_shift(uint32_t step)
{
    if (step == 0u || step == 1u) { return 0u; }
    if (step == 2u) { return 1u; }
    if (step == 4u) { return 2u; }
    if (step == 8u) { return 3u; }
    return 0xffu;
}

/* The live geometry of one display plane, or 0 when the registers cannot be trusted.
 * Nothing here comes from the request: the base addresses are read from the registers the
 * display controller is scanning out right now, so a request can only ever reach a real frame. */
static int plane_of(uint32_t selector, plane_t *p)
{
    uint32_t size, width, height, format, bank;

    if (selector < 2u) {                          /* 0 = OSD colour, 1 = OSD alpha */
        if (!(R(OSD_ENABLE) & 1u)) { return 0; }
        size = R(OSD_SIZE);
        width = size & 0xffffu;
        height = (size >> 16) & 0xffffu;
        if (selector == 0u) {
            p->base = R(OSD_COLOR);
            p->stride = R(OSD_COLOR_STR) & 0xffffu;
            p->group = 4u;                        /* [Y0, Y1, U, V] for a pair of pixels */
            p->groups = width >> 1;
        } else {
            p->base = R(OSD_ALPHA);
            p->stride = R(OSD_ALPHA_STR) & 0xffffu;
            p->group = 1u;
            p->groups = width;
        }
        p->rows = height;
    } else if (selector < 4u) {                   /* 2 = live Y, 3 = live UV */
        if (!(R(SRC_ENABLE) & 1u)) { return 0; }
        size = R(SRC_SIZE);
        width = size & 0xffffu;
        height = (size >> 16) & 0xffffu;
        format = R(SRC_FORMAT);
        bank = (R(SRC_BANK) >> 8) & 3u;
        if (selector == 2u) {
            p->base = R(SRC_Y(bank));
            p->stride = R(SRC_Y_STRIDE) & 0xffffu;
            p->group = 1u;
            p->groups = width;
            p->rows = height;
        } else {
            p->base = R(SRC_UV(bank));
            p->stride = R(SRC_UV_STRIDE) & 0xffffu;
            p->group = 2u;                        /* interleaved U, V */
            p->groups = width >> 1;
            /* NV12 (format byte 4) keeps half the chroma rows, NV16 keeps all of them */
            p->rows = ((format & 0xffu) == 4u) ? (height >> 1) : height;
        }
    } else {
        return 0;
    }

    if (p->base < 0x40000000u || p->base >= 0xff000000u || (p->base & 3u)) { return 0; }
    if (p->stride < 4u || p->stride > 8192u) { return 0; }
    if (p->rows < 16u || p->rows > 2048u) { return 0; }
    if (p->groups < 8u || p->groups > 4096u) { return 0; }
    if (p->groups * p->group > p->stride) { return 0; }
    return 1;
}

/* The request shape shared by the begin and the data slot (the S70R lesson: validate in both). */
static int slice_of(const uint32_t *ctx, slice_t *s)
{
    uint32_t request = container_word(ctx, 0);

    s->col_shift = step_shift((request >> 8) & 0xffu);
    s->row_shift = step_shift((request >> 16) & 0xffu);
    if (s->col_shift == 0xffu || s->row_shift == 0xffu) { return 0; }
    if (!plane_of(request & 0xffu, &s->plane)) { return 0; }

    s->first = container_word(ctx, 1);
    s->rows = container_word(ctx, 2);
    if (s->first >= s->plane.rows || s->rows == 0u) { return 0; }
    if (s->rows > s->plane.rows - s->first) { s->rows = s->plane.rows - s->first; }

    s->out_groups = (s->plane.groups + (1u << s->col_shift) - 1u) >> s->col_shift;
    s->out_rows = (s->rows + (1u << s->row_shift) - 1u) >> s->row_shift;
    s->bytes = s->out_groups * s->plane.group * s->out_rows;
    if (s->bytes == 0u || s->bytes > MAX_SLICE) { return 0; }
    return 1;
}

/* ---------------- FEE5: one slice of a display plane, on 0x94FF ---------------- */
int rmt_screen_begin(void *unused, uint32_t *ctx)
{
    slice_t s;

    (void)unused;

    if (gate() != 1u) {
        respond(ctx, ERR_GATE, gate(), 0, 0, 0, 0);
        return 0;
    }
    if (!slice_of(ctx, &s)) {
        respond(ctx, ERR_PARAM, container_word(ctx, 0), container_word(ctx, 1),
                container_word(ctx, 2), 0, 0);
        return 0;
    }
    return 1;                                     /* accepted: the data phase may start */
}

int rmt_screen_data(void *unused, uint32_t *ctx)
{
    slice_t s;
    uint8_t *out;
    const uint8_t *row;
    const uint8_t *from;
    uint32_t r, c, g, n, written = 0u;
    int32_t sent;

    (void)unused;

    if (gate() != 1u) {
        respond(ctx, ERR_GATE, 0, 0, 0, 0, 1u);
        return 0;
    }
    if (!slice_of(ctx, &s)) {
        respond(ctx, ERR_PARAM, 0, 0, 0, 0, 1u);
        return 0;
    }
    out = GET_RXBUF();
    if (out == 0 || GET_RXCAP() < s.bytes) {
        respond(ctx, ERR_PARAM, (uint32_t)out, GET_RXCAP(), s.bytes, 0, 1u);
        return 0;
    }

    g = s.plane.group;
    for (r = 0u; r < s.rows; r += (1u << s.row_shift)) {
        row = (const uint8_t *)(s.plane.base + (s.first + r) * s.plane.stride);
        for (c = 0u; c < s.plane.groups; c += (1u << s.col_shift)) {
            from = row + c * g;
            if (written + g > s.bytes) { break; }
            for (n = 0u; n < g; n++) { out[written + n] = from[n]; }
            written += g;
        }
    }

    sent = SEND_DATA(ctx, out, written, 0x1388u);
    if (!sent) {
        respond(ctx, ERR_SEND, written, 0, 0, 0, 1u);
        return 0;
    }
    respond(ctx, OK, written, s.out_groups, s.out_rows, s.plane.group, 0);
    return sent;
}

/* ---------------- FEE6: display geometry, on 0x94FD ---------------- */
int rmt_screen_info(void *unused, uint32_t *ctx)
{
    uint32_t index = container_word(ctx, 0);
    uint32_t bank = (R(SRC_BANK) >> 8) & 3u;
    uint32_t a = 0, b = 0, c = 0, d = 0;

    (void)unused;

    if (gate() != 1u) {
        respond(ctx, ERR_GATE, gate(), 0, 0, 0, 0);
        return 0;
    }
    if (index == 0u) {
        a = R(OSD_ENABLE); b = R(OSD_FORMAT); c = R(OSD_SIZE); d = R(OSD_COLOR_STR);
    } else if (index == 1u) {
        a = R(OSD_COLOR); b = R(OSD_ALPHA); c = R(OSD_ALPHA_STR); d = R(OSD_SIZE);
    } else if (index == 2u) {
        a = R(SRC_ENABLE); b = R(SRC_FORMAT); c = R(SRC_SIZE); d = R(SRC_BANK);
    } else if (index == 3u) {
        a = R(SRC_Y(bank)); b = R(SRC_UV(bank)); c = R(SRC_Y_STRIDE); d = R(SRC_UV_STRIDE);
    } else {
        respond(ctx, ERR_PARAM, index, 0, 0, 0, 0);
        return 0;
    }
    respond(ctx, OK, a, b, c, d, 0);
    return 0;
}

/* ---------------- FEE8: key press / release, on 0x94FD ----------------
 * param2, param3, param4 = bit masks for key-state words 0, 1 and 2
 * param5 = op | sub-dial delta << 8 | main-dial delta << 16   (op 1 = press, 2 = release;
 *          the deltas are signed bytes and land in words 4 and 5, release zeroes them)
 *
 * The CURRENT 0x30-byte state at 0xc25565e8 (what NKA applications read) is taken as it is and
 * only the requested bits change, so the fields the external MCU reports besides the keys
 * (words 8/9 are 3 and 0x10000 on the camera, a zero frame gives 2 and 0) are never disturbed.
 * Then the stock family-2 handler gets the codec's own message {0, &state}: it copies the state
 * into the key service and notifies the interface task, exactly as after a real MCU frame.
 * On the camera (2026-11-16, S148 FEE3 + FEE4) exactly this opened and closed the menu.
 */
int rmt_key(void *unused, uint32_t *ctx)
{
    uint32_t op = container_word(ctx, 3) & 0xffu;
    uint32_t i, mask;
    int32_t sub = (int8_t)((container_word(ctx, 3) >> 8) & 0xffu);
    int32_t main_ = (int8_t)((container_word(ctx, 3) >> 16) & 0xffu);

    (void)unused;
    if (gate() != 1u) {
        respond(ctx, ERR_GATE, gate(), 0, 0, 0, 0);
        return 0;
    }
    if (op != KEY_PRESS && op != KEY_RELEASE) {
        respond(ctx, ERR_PARAM, op, 0, 0, 0, 0);
        return 0;
    }
    if ((KEY_MSG[0] & 0xffu) != 0u || KEY_MSG[1] != (uint32_t)KEY_STATE) {
        respond(ctx, ERR_PARAM, KEY_MSG[0], KEY_MSG[1], 0, 0, 0);   /* not the image we know */
        return 0;
    }
    for (i = 0u; i < 3u; i++) {
        mask = container_word(ctx, i);
        if (op == KEY_PRESS) { KEY_STATE[i] |= mask; } else { KEY_STATE[i] &= ~mask; }
    }
    KEY_STATE[4] = (op == KEY_PRESS) ? (uint32_t)sub : 0u;
    KEY_STATE[5] = (op == KEY_PRESS) ? (uint32_t)main_ : 0u;
    KEY_FAMILY2(KEY_MSG);
    respond(ctx, OK, KEY_STATE[0], KEY_STATE[1], KEY_STATE[2], (uint32_t)KEY_MSG, 0);
    return 0;
}
