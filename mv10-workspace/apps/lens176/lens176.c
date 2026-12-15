/* SPDX-License-Identifier: GPL-3.0-or-later
 * Nikon Z50 C2.60, existing Apps loader. Fixed RAM snapshots only.
 * No device access, task suspension, firmware modification or lens commands.
 */
#include <stdint.h>
#include <stddef.h>
#include "z50.h"

enum { N = 64, GAP = 60 };
typedef struct {
    uint8_t mount[4], service[2], transport[8], lv[8], svc15[40];
    uint8_t ready[4], lock[4], queue[4], capture[1], valid[1];
    uint8_t stream[2][4], status[2][258], short_status[2][24], history[42];
} Sample;
static struct {
    uint32_t magic, version, count, stride, gap;
    Sample sample[N];
    uint32_t checksum;
} report;

static void read_ram(uint8_t *out, uintptr_t src, unsigned size)
{
    const volatile uint8_t *p = (const volatile uint8_t *)src;
    for (unsigned i = 0; i < size; ++i) { out[i] = p[i]; }
}

/* Only retain marker/checksum-valid lens packets. DMA can race a sample. */
static unsigned packet(uint8_t *out, uintptr_t src, unsigned size)
{
    read_ram(out, src, size);
    uint8_t sum = 0;
    for (unsigned i = 0; i < size; ++i) { sum += out[i]; }
    if (out[0] == 0x55 && !sum) { return 1; }
    for (unsigned i = 0; i < size; ++i) { out[i] = 0; }
    return 0;
}

static void sample(Sample *s)
{
#define TAKE(field, addr) read_ram(s->field, addr, sizeof s->field)
    TAKE(mount, 0xc18dd5c2);
    TAKE(service, 0xc18dd8f8);
    TAKE(transport, 0xc18fafc0);
    TAKE(lv, 0xc23879a4);
    TAKE(svc15, 0xc18c05f8);
    TAKE(ready, 0xc18c0658);
    TAKE(lock, 0xc182c8dc);
    TAKE(queue, 0xc237f730);
    TAKE(capture, 0xc18db25c);
#undef TAKE
    s->valid[0] = 0;
    for (unsigned i = 0; i < 2; ++i) {
        s->valid[0] |= packet(s->stream[i], 0xc286b340 + 64*i, 4) << i;
        s->valid[0] |= packet(s->status[i], 0xc286b5c0 + 320*i, 258) << (2+i);
        s->valid[0] |= packet(s->short_status[i], 0xc286b880 + 64*i, 24) << (4+i);
    }
    s->valid[0] |= packet(s->history, 0xc2188c80, 42) << 6;
}

int32_t lens176_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    (void)argc; (void)arg;
    if (!api || api->version != 1 || api->size < offsetof(app_api_t, stop_request) + 4 ||
        !api->stop_request) { return -1; }
    /* C2.60 Thumb RX checks. Reject mismatched code before sampling RAM. */
    const volatile uint16_t *a = (const volatile uint16_t *)0x1008e7b4;
    const volatile uint16_t *b = (const volatile uint16_t *)0x1008da02;
    if (a[0] != 0xb510 || a[1] != 0x7801 || a[2] != 0x2300 || a[3] != 0x2201 ||
        b[0] != 0xb530 || b[1] != 0x780a || b[2] != 0x2401 || b[3] != 0x4de7) {
        return -2;
    }
    report.magic = 0x3637314c; /* L176 */
    report.version = 1;
    report.count = N;
    report.stride = sizeof(Sample);
    report.gap = GAP;
    for (unsigned i = 0; i < N; ++i) {
        if (*api->stop_request) { return -3; }
        sample(&report.sample[i]);
        if (i + 1 < N) { api->tk_dly_tsk(GAP); }
    }
    uint32_t hash = 2166136261u;
    for (unsigned i = 0; i < sizeof(report) - 4; ++i) {
        hash = (hash ^ ((const uint8_t *)&report)[i]) * 16777619u;
    }
    report.checksum = hash;
    for (unsigned attempt = 0; attempt < 3 && !*api->stop_request; ++attempt) {
        if (z50_save(api, "A:\\LENS176.BIN", &report, sizeof report)) { return 0; }
        api->tk_dly_tsk(300);
    }
    return -4;
}
