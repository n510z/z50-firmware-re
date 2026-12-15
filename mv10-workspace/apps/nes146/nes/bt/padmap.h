/* SPDX-License-Identifier: GPL-3.0-or-later
 * Gamepad report -> NES buttons, without the HID report descriptor (the camera has no SDP path for it).
 *
 * Rest picture: the first report after the connection (no button held). Automatic part, from the rest values:
 *   hat switch = a byte whose low nibble rests at 8 or 15 (null); 0..7 = up, up-right, ... (HID convention);
 *   stick      = the first two bytes resting at 0x60..0xa0 (X, then Y), 8-bit axes.
 * Learned part: one binding per NES button (bit, inverted bit, hat position, axis side), learned by pressing the
 * button on the pad (pad_learn). The D-pad works from the automatic part when nothing is learned for it.
 * Learned bindings live in NES.CFG (16 x 4 bytes). The format of the 8BitDo Pro 2 report is NOT known here.
 */
#ifndef NKA_PADMAP_H
#define NKA_PADMAP_H
#include <stdint.h>

#define PAD_BYTES  30u
#define PAD_KEYS   8u
enum { PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT, PAD_A, PAD_B, PAD_SELECT, PAD_START };
enum { BIND_NONE, BIND_BIT, BIND_BIT_LOW, BIND_HAT, BIND_AXIS_LOW, BIND_AXIS_HIGH };

typedef struct { uint8_t kind, byte, mask, value; } pad_bind_t;

typedef struct {
    uint8_t rest[PAD_BYTES], rest_length, have_rest;
    int16_t hat, stick_x, stick_y;          /* byte index, -1 = none */
} pad_auto_t;

static const uint8_t PAD_HAT_DIRECTION[PAD_KEYS] = { 0, 4, 6, 2, 0, 0, 0, 0 };   /* up, down, left, right */

static int pad_hat_rest(uint8_t v) { return (v & 15u) == 8u || (v & 15u) == 15u; }
static int pad_axis_rest(uint8_t v) { return v >= 0x60u && v <= 0xa0u; }

static void pad_calibrate(pad_auto_t *p, const uint8_t *r, uint32_t n)
{
    p->hat = p->stick_x = p->stick_y = -1;
    for (uint32_t i = 0; i < n && i < PAD_BYTES; i++) {
        p->rest[i] = r[i];
        if (i && p->hat < 0 && pad_hat_rest(r[i])) { p->hat = (int16_t)i; }
        else if (i && pad_axis_rest(r[i])) {
            if (p->stick_x < 0) { p->stick_x = (int16_t)i; } else if (p->stick_y < 0) { p->stick_y = (int16_t)i; }
        }
    }
    p->rest_length = (uint8_t)(n < PAD_BYTES ? n : PAD_BYTES);
    p->have_rest = 1;
}

static int pad_bound(const pad_bind_t *b, const uint8_t *r, uint32_t n)
{
    if (b->kind == BIND_NONE || b->byte >= n) { return 0; }
    uint8_t v = r[b->byte];
    switch (b->kind) {
    case BIND_BIT: return (v & b->mask) != 0;
    case BIND_BIT_LOW: return (v & b->mask) == 0;
    case BIND_HAT: {
        uint32_t h = v & 15u, d = b->value;
        return h < 8u && (h == d || h == ((d + 1u) & 7u) || h == ((d + 7u) & 7u));
    }
    case BIND_AXIS_LOW: return v < 0x40u;
    case BIND_AXIS_HIGH: return v > 0xc0u;
    default: return 0;
    }
}

/* Bit k of the result = PAD_<k> held. */
static uint32_t pad_decode(const pad_auto_t *p, const pad_bind_t bind[PAD_KEYS], const uint8_t *r, uint32_t n)
{
    uint32_t held = 0;
    for (uint32_t k = 0; k < PAD_KEYS; k++) {
        int on = pad_bound(&bind[k], r, n);
        if (!on && k <= PAD_RIGHT && bind[k].kind == BIND_NONE && p->have_rest) {
            pad_bind_t a = { BIND_NONE, 0, 0, 0 };
            if (p->hat >= 0) { a.kind = BIND_HAT; a.byte = (uint8_t)p->hat; a.value = PAD_HAT_DIRECTION[k]; on = pad_bound(&a, r, n); }
            if (!on && (k == PAD_LEFT || k == PAD_RIGHT) && p->stick_x >= 0) {
                a.kind = k == PAD_LEFT ? BIND_AXIS_LOW : BIND_AXIS_HIGH; a.byte = (uint8_t)p->stick_x; on = pad_bound(&a, r, n);
            }
            if (!on && (k == PAD_UP || k == PAD_DOWN) && p->stick_y >= 0) {
                a.kind = k == PAD_UP ? BIND_AXIS_LOW : BIND_AXIS_HIGH; a.byte = (uint8_t)p->stick_y; on = pad_bound(&a, r, n);
            }
        }
        if (on) { held |= 1u << k; }
    }
    return held;
}

/* What changed against the rest picture: a binding for the control that was pressed, kind NONE = nothing yet. */
static pad_bind_t pad_learn(const pad_auto_t *p, const uint8_t *r, uint32_t n)
{
    pad_bind_t b = { BIND_NONE, 0, 0, 0 };
    for (uint32_t i = 1; i < n && i < p->rest_length; i++) {
        uint8_t was = p->rest[i], now = r[i];
        if (was == now) { continue; }
        if ((int32_t)i == p->hat && (now & 15u) < 8u) {
            b.kind = BIND_HAT; b.byte = (uint8_t)i; b.value = (uint8_t)((now & 15u) & ~1u);   /* cardinal */
            if ((now & 1u)) { continue; }                           /* a diagonal: wait for a clean direction */
            return b;
        }
        if (pad_axis_rest(was)) {
            if (now < 0x40u) { b.kind = BIND_AXIS_LOW; b.byte = (uint8_t)i; return b; }
            if (now > 0xc0u) { b.kind = BIND_AXIS_HIGH; b.byte = (uint8_t)i; return b; }
            continue;                                               /* stick noise */
        }
        uint8_t up = (uint8_t)(now & ~was), down = (uint8_t)(was & ~now);
        uint8_t bits = up ? up : down;
        b.kind = up ? BIND_BIT : BIND_BIT_LOW;
        b.byte = (uint8_t)i;
        b.mask = (uint8_t)(bits & (uint8_t)-bits);                  /* lowest changed bit */
        return b;
    }
    b.kind = BIND_NONE;
    return b;
}
#endif
