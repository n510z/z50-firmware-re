/* SPDX-License-Identifier: GPL-3.0-or-later
 * Nikon Z50 C2.60, existing Apps loader. Live-view snapshot and transient overlay.
 * No lens/ISP register access, task suspension, firmware modification or lens commands.
 */
#include <stdint.h>
#include <stddef.h>
#include "z50_text.h"

enum { N = 64, GAP = 60 };
typedef struct {
    uint16_t width, height;
    uint8_t enabled, format, clear, points;
} View;
typedef struct {
    uint8_t mount[4], service[2], transport[8], lv[8], svc15[40];
    uint8_t ready[4], lock[4], queue[4], capture[1], valid[1];
    uint8_t stream[2][4], status[2][258], short_status[2][24], history[42];
    View view;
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

/* LCD offsets from Z50 C2.60 captures, mv10/docs/04-USB-RU.md 8.8-8.9.
 * 15 alpha probes below the notification distinguish opaque menus from
 * the LCD shooting overlay. No camera picture is stored in the report. */
static int overlay(const app_api_t *api, z50_osd_t *s)
{
    return z50_osd(api, s) && s->w == 720 && s->h == 480 &&
        s->color != s->alpha && (uintptr_t)s->color <= 0xffe00000u &&
        (uintptr_t)s->alpha <= 0xffe00000u;
}

static int live(const app_api_t *api, View *v)
{
    z50_osd_t s;
    volatile uint32_t *lcd = api->disp_lcd;
    uint32_t size = lcd[0x204/4];
    v->width = size;
    v->height = size >> 16;
    v->enabled = lcd[0x110/4] & 1u;
    v->format = lcd[0x200/4] & 0xffu;
    if (!v->enabled || v->format != 4 || v->width != 720 ||
        v->height < 360 || v->height > 480 || !overlay(api, &s)) { return 0; }
    v->points = v->clear = 0;
    for (unsigned y = 144; y <= 336; y += 96) {
        for (unsigned x = 100; x <= 620; x += 130) {
            ++v->points;
            if (((volatile uint8_t *)s.alpha)[y*s.alpha_stride+x] < 128) { ++v->clear; }
        }
    }
    return v->clear >= 6;
}

/* A small temporary banner on the current OSD. Keep the camera tasks
 * running. Restore only pairs we still own, preserving any UI redraw. */
enum { COLS = 20, W = COLS * TEXT_CELL_W, H = TEXT_CELL_H, X = 120, Y = 64 };
static uint32_t before[H][W/2], painted[H][W/2];
static uint8_t alpha[H][W];
static z50_osd_t last;
static int shown;

static void banner(const app_api_t *api, const char *msg, unsigned kind)
{
    z50_osd_t s;
    if (!overlay(api, &s)) { shown = 0; return; }
    int same = shown && s.color == last.color && s.alpha == last.alpha &&
               s.color_stride == last.color_stride && s.alpha_stride == last.alpha_stride;
    if (!same && !msg) { shown = 0; return; }
    uint32_t bg = kind == 1 ? z50_yuv_pair(0,96,42) :
                  kind == 2 ? z50_yuv_pair(150,12,10) : z50_yuv_pair(8,35,95);
    for (unsigned y = 0; y < H; ++y) {
        uint32_t *c = (uint32_t *)(s.color + (Y+y)*s.color_stride + 2*X);
        uint8_t *a = s.alpha + (Y+y)*s.alpha_stride + X;
        for (unsigned i = 0; i < W/2; ++i) {
            if (same && c[i] == painted[y][i] && a[2*i] == 255 && a[2*i+1] == 255) {
                if (!msg) {
                    c[i] = before[y][i];
                    a[2*i] = alpha[y][2*i];
                    a[2*i+1] = alpha[y][2*i+1];
                }
            } else if (msg) {
                before[y][i] = c[i];
                alpha[y][2*i] = a[2*i];
                alpha[y][2*i+1] = a[2*i+1];
            }
        }
    }
    if (msg) {
        z50_osd_t tile = { .w = W, .h = H, .color_stride = W*2, .color = (uint8_t *)painted };
        text_line(&tile, 0, 0, msg, COLS, z50_yuv_pair(255,255,255), bg);
        for (unsigned y = 0; y < H; ++y) {
            api->memcpy(s.color + (Y+y)*s.color_stride + 2*X, painted[y], 2*W);
            uint8_t *a = s.alpha + (Y+y)*s.alpha_stride + X;
            for (unsigned i = 0; i < W; ++i) { a[i] = 255; }
        }
    }
    api->cache_clean(s.color + Y*s.color_stride, H*s.color_stride);
    api->cache_clean(s.alpha + Y*s.alpha_stride, H*s.alpha_stride);
    last = s;
    shown = !!msg;
}

static int finish(const app_api_t *api, int result, const char *msg)
{
    for (unsigned i = 0; i < 20 && !*api->stop_request; ++i) {
        banner(api, msg, result ? 2 : 1);
        api->tk_dly_tsk(250);
    }
    banner(api, 0, 0);
    return result;
}

static const char path[] = "A:\\LENS177.BIN";
static int verified(const app_api_t *api)
{
    z50_file_t f;
    uint8_t *buf = api->malloc(4096, 0);
    if (!buf) { return 0; }
    unsigned at = 0;
    if (z50_open_read(api, &f, path)) {
        while (at < sizeof report) {
            unsigned n = sizeof report - at;
            if (n > 4096) { n = 4096; }
            if (z50_read(api, &f, buf, n) != n) { break; }
            unsigned i = 0;
            while (i < n && buf[i] == ((const uint8_t *)&report)[at+i]) { ++i; }
            if (i < n) { break; }
            at += n;
        }
        api->file_close(&f);
    }
    api->free(buf);
    return at == sizeof report;
}

int32_t lens177_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    (void)argc; (void)arg;
    if (!api || api->version != 1 || api->size < offsetof(app_api_t, stop_request) + 4 ||
        !api->stop_request || !api->disp_lcd) { return -1; }
    const volatile uint16_t *a = (const volatile uint16_t *)0x1008e7b4;
    const volatile uint16_t *b = (const volatile uint16_t *)0x1008da02;
    if (a[0] != 0xb510 || a[1] != 0x7801 || a[2] != 0x2300 || a[3] != 0x2201 ||
        b[0] != 0xb530 || b[1] != 0x780a || b[2] != 0x2401 || b[3] != 0x4de7) {
        return finish(api, -2, "WRONG FIRMWARE");
    }
    report.magic = 0x3737314c; /* L177 */
    report.version = 1;
    report.count = N;
    report.stride = sizeof(Sample);
    report.gap = GAP;
    unsigned count = 0, stable = 0;
    api->tk_dly_tsk(300);
    for (unsigned tick = 0; tick < 500; ++tick) {
        if (*api->stop_request) { banner(api, 0, 0); return -3; }
        View v;
        if (!live(api, &v)) {
            if (stable || tick % 6 == 0) { banner(api, "EXIT MENU TO LIVE", 0); }
            count = stable = 0;
        } else if (++stable <= 8) {
            if (stable == 1) { banner(api, "LIVE VIEW DETECTED", 0); }
        } else {
            if (count % 8 == 0) {
                char msg[] = "SAMPLING 00/64";
                msg[9] = '0' + (count+1)/10;
                msg[10] = '0' + (count+1)%10;
                banner(api, msg, 0);
            }
            report.sample[count].view = v;
            sample(&report.sample[count]);
            if (++count == N) { break; }
        }
        api->tk_dly_tsk(GAP);
    }
    if (count != N) { return finish(api, -5, "NO LV - NOT SAVED"); }
    banner(api, "CHECKING CARD", 0);
    uint32_t hash = 2166136261u;
    for (unsigned i = 0; i < sizeof report - 4; ++i) {
        hash = (hash ^ ((const uint8_t *)&report)[i]) * 16777619u;
    }
    report.checksum = hash;
    for (unsigned attempt = 0; attempt < 3 && !*api->stop_request; ++attempt) {
        if (z50_save(api, path, &report, sizeof report)) {
            if (verified(api)) { return finish(api, 0, "DONE - LENS177.BIN"); }
            return finish(api, -6, "VERIFY FAILED");
        }
        api->tk_dly_tsk(300);
    }
    return finish(api, -4, "CARD WRITE FAILED");
}
