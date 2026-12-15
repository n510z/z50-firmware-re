/* SPDX-License-Identifier: GPL-3.0-or-later
 * S153-TCH: a touch event from the PC through the touch-panel service's own publisher,
 * on top of S152-RMT revision 2 (EG1630WL).
 *
 *   FEE9  0x94FD  rmt_touch()   publish the event the PC wrote (FEE3) into the service's
 *                               current-event buffer 0xc1f94f04
 *
 * The service (TPIS, object 0xc1f94e88) recognises gestures and then does exactly two things
 * with a finished event: 0x10214634(0, event) hands it to every subscriber under the service
 * lock 0xc1f950a4, and 0x1021472a(event) appends it to its 100-entry log 0xc1f95130. This handler
 * does the same two calls with an event the PC built, so the event reaches every subscriber under
 * the stock lock and shows up in the log. The service's own gesture recogniser is NOT involved:
 * the PC builds the touch/slide/flick/pinch events in the recorded format (docs/04-USB-RU.md 8.8).
 *
 * As in S152 rev. 2 the transport object for the response is the container (r1), and the
 * handler keeps no data of its own. Addresses: Nikon Z50 C2.60 (base 0x10020000), camera
 * evidence 2026-11-16.
 */
#include <stdint.h>

#define SETTING_GET   ((uint32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t))0x10172413u)
#define SEND_RESP     ((int32_t (*)(void *, uint32_t, uint32_t, uint32_t *, uint32_t))0x1041998bu)
#define TOUCH_PUBLISH ((int32_t (*)(uint32_t, volatile uint8_t *))0x10214635u)
#define TOUCH_LOG     ((int32_t (*)(volatile uint8_t *))0x1021472bu)

#define GATE_SETTING  0x158eu
#define OK            0x2001u
#define ERR_GATE      0xa001u
#define ERR_PARAM     0x201du

#define W32(a)        (*(volatile uint32_t *)(a))
#define TOUCH_OBJ     0xc1f94e88u          /* service object: +4 = 'TPIS' */
#define TOUCH_MAGIC   0x53495054u
#define TOUCH_EVENT   ((volatile uint8_t *)0xc1f94f04u)   /* the service's current event */
#define TOUCH_COUNTER 0xc1f95018u          /* touch number, +1 after each release */
#define TOUCH_WIDTH   0xc1f9501cu          /* panel config: 720 */
#define TOUCH_HEIGHT  0xc1f95020u          /* 480 */
#define TOUCH_STATE   0xc18171a4u          /* +1 = log entries */
#define EVENT_LEN     0x3cu
#define GESTURE_MAX   10u                  /* 0 none .. 10 error, names at 0x106461b8 */
#define DIRECTION_MAX 10u

static void respond(uint32_t *ctx, uint32_t status, uint32_t a, uint32_t b, uint32_t c, uint32_t d)
{
    uint32_t params[5];
    params[0] = status;
    params[1] = a;
    params[2] = b;
    params[3] = c;
    params[4] = d;
    SEND_RESP(ctx, OK, 5u, params, 0u);
}

static uint32_t half(uint32_t offset)
{
    return (uint32_t)TOUCH_EVENT[offset] | ((uint32_t)TOUCH_EVENT[offset + 1u] << 8);
}

/* 0 when the event in the buffer is not one the service itself could have produced */
static int event_ok(uint32_t width, uint32_t height)
{
    uint32_t down = TOUCH_EVENT[8], gesture = TOUCH_EVENT[9], direction = TOUCH_EVENT[10];

    if (down > 1u || gesture == 0u || gesture > GESTURE_MAX || direction > DIRECTION_MAX) { return 0; }
    if (half(0x12) >= width || half(0x14) >= height) { return 0; }        /* the point */
    if (half(0x28) >= width || half(0x2a) >= height) { return 0; }        /* where it started */
    if ((gesture == 7u || gesture == 8u) && (half(0x1a) >= width || half(0x1c) >= height)) {
        return 0;                                                         /* the second finger */
    }
    return 1;
}

int rmt_touch(void *unused, uint32_t *ctx)
{
    uint32_t width, height, number, down;

    (void)unused;
    if (SETTING_GET(GATE_SETTING, 0, 0, 0) != 1u) {
        respond(ctx, ERR_GATE, 0, 0, 0, 0);
        return 0;
    }
    width = W32(TOUCH_WIDTH);
    height = W32(TOUCH_HEIGHT);
    if (W32(TOUCH_OBJ + 4u) != TOUCH_MAGIC || width != 720u || height != 480u) {
        respond(ctx, ERR_PARAM, W32(TOUCH_OBJ + 4u), width, height, 1u);    /* not the image we know */
        return 0;
    }
    if (!event_ok(width, height)) {
        respond(ctx, ERR_PARAM, TOUCH_EVENT[8], TOUCH_EVENT[9], half(0x12) | (half(0x14) << 16), 2u);
        return 0;
    }

    number = W32(TOUCH_COUNTER);
    down = TOUCH_EVENT[8];
    TOUCH_EVENT[4] = (uint8_t)number;
    TOUCH_EVENT[5] = (uint8_t)(number >> 8);
    TOUCH_EVENT[6] = (uint8_t)(number >> 16);
    TOUCH_EVENT[7] = (uint8_t)(number >> 24);

    TOUCH_PUBLISH(0u, TOUCH_EVENT);           /* every subscriber, under the service lock */
    TOUCH_LOG(TOUCH_EVENT);                   /* the 100-entry log */
    if (!down) {
        W32(TOUCH_COUNTER) = number + 1u;     /* as the service does after a release */
    }
    respond(ctx, OK, number, *(volatile uint8_t *)(TOUCH_STATE + 1u), TOUCH_EVENT[9], down);
    return 0;
}
