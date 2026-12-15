/* SPDX-License-Identifier: GPL-3.0-or-later
 * NES.NKA: NES (Dendy) cartridges on the Nikon Z50. Core: nes_core.c. No game is part of this program:
 * the owner puts iNES files (mappers 0-3, names NAME.NES) into A:\NES\ or the root of the card.
 *
 * Screens: the list of games; the settings (also the pause menu: MENU while a game runs); the gamepad page.
 * Settings are kept in A:\NES.CFG: volume, sound on/off, which camera button is A, B, Select and Start, the last
 * game, the Bluetooth gamepad (on/off, address, learned buttons).
 * The camera UI tasks are suspended while it runs (exclusive.h). Picture: 256x240 doubled to 512x480 in the
 * middle of the 720x480 overlay. Pace: 60.1 frames/s by the kernel clock; frames are skipped when late.
 * Sound: z50_audio.h (the camera speaker; the microphone stream is stopped for the time of a game).
 * Bluetooth gamepad: bt/btpad.h (HID host put into the ARM926 RAM) + bt/padmap.h (report -> buttons). The D-pad
 * and the left stick are found by themselves; A, B, Select, Start are learned once by pressing them on the pad.
 * On the pad, A or Start = OK and B = back in the menus; Select + Start in a game = the pause menu.
 * A touch of the screen leaves the program from anywhere. A:\NESLOG.TXT gets the sound steps of the last run,
 * A:\BTPAD.TXT the Bluetooth steps and the ARM926 stack log.
 *
 * Verified on the camera: the core, the picture, the keys, the pace (S140). NOT verified on the camera:
 * sound, the list of files, file access while the camera UI is stopped, writing the two files, the gamepad.
 */
#include <stdint.h>
#include "z50.h"
#include "z50_text.h"
#include "z50_audio.h"
#include "nes_core.h"
#include "bt/btpad.h"
#include "bt/padmap.h"

#define ROM_LIMIT    (16u + 512u + 32u * 0x4000u + 32u * 0x2000u)   /* largest image of mappers 0-3 */
#define FRAME_US     16639u                                         /* NTSC 60.0988 Hz */
#define GAMES_MAX    60u
#define PATH_BYTES   24u                                            /* "A:\NES\12345678.NES" */
#define VISIBLE      11u
#define CONFIG_PATH  "A:\\NES.CFG"
#define LOG_PATH     "A:\\NESLOG.TXT"
#define CONFIG_MAGIC 0x3246434eu                                    /* "NCF2" */
#define CONFIG_OLD   0x3146434eu                                    /* "NCF1": the first 36 bytes are the same */
#define CONFIG_OLD_SIZE 36u
#define SOUND_GAIN   3
#define PAD_BACK     (1u << 20)                                     /* key bit: B on the pad (back in menus) */

typedef struct {
    uint32_t magic;
    uint8_t volume, sound, key[4], pad_on, pad_known;
    char last[PATH_BYTES];
    uint8_t pad_address[6], pad_spare[2];
    pad_bind_t bind[PAD_KEYS];
} config_t;

typedef struct { const char *name; uint32_t mask; } key_choice_t;
static const key_choice_t KEYS[] = {
    {"FN1 OR AE-L", Z50_FN1 | Z50_AEL}, {"FN2 OR ISO", Z50_FN2 | Z50_ISO}, {"FN1", Z50_FN1}, {"FN2", Z50_FN2},
    {"AE-L", Z50_AEL}, {"ISO", Z50_ISO}, {"+/-", Z50_EXPCOMP}, {"I", Z50_I}, {"OK", Z50_OK}, {"DELETE", Z50_DELETE},
};
#define KEY_CHOICES (sizeof KEYS / sizeof KEYS[0])
static const uint8_t KEY_DEFAULT[4] = { 0, 1, 7, 8 };
static const uint8_t KEY_BIT[4] = { NES_A, NES_B, NES_SELECT, NES_START };
static const char *const KEY_LABEL[4] = { "BUTTON A", "BUTTON B", "SELECT", "START" };
static const uint8_t PAD_NES[PAD_KEYS] = { NES_UP, NES_DOWN, NES_LEFT, NES_RIGHT, NES_A, NES_B, NES_SELECT, NES_START };
static const char *const PAD_NAME[PAD_KEYS] = { "UP", "DOWN", "LEFT", "RIGHT", "A", "B", "SELECT", "START" };

enum { ITEM_CONTINUE, ITEM_VOLUME, ITEM_SOUND, ITEM_KEY, ITEM_GAMEPAD = ITEM_KEY + 4, ITEM_LIST, ITEM_EXIT, ITEMS };
enum { GO_BACK, GO_LIST, GO_EXIT };

static nes_t nes;
static config_t config, config_on_card;
static uint32_t pair[64], ink, paper, mark, dim, black;
static int32_t ui[UI_TASK_COUNT];
static char games[GAMES_MAX][PATH_BYTES];
static const char *volatile scan_folder;
static volatile uint32_t game_count;
static uint32_t held, touch_seen, frames_run;
static uint8_t *rom;
static char report[400];
static uint32_t reported;
static pad_auto_t pad_auto;
static uint32_t pad_was_connected, pad_next_try, pad_wizard_due;

/* ---------- small text helpers (no libc) ---------- */
static uint32_t length(const char *s) { uint32_t n = 0; while (s[n]) { n++; } return n; }
static char capital(char c) { return c >= 'a' && c <= 'z' ? (char)(c - 32) : c; }
static const char *file_name(const char *path) { const char *n = path; for (; *path; path++) { if (*path == '\\') { n = path + 1; } } return n; }

static int before(const char *a, const char *b)
{
    for (; *a && *a == *b; a++, b++) { }
    return (uint8_t)*a < (uint8_t)*b;
}

static int same(const char *a, const char *b)
{
    for (; *a && *a == *b; a++, b++) { }
    return *a == *b;
}

static void put(char *to, uint32_t room, const char *from)
{
    uint32_t i = 0;
    for (; i + 1u < room && from[i]; i++) { to[i] = from[i]; }
    to[i] = 0;
}

static void note(const char *s) { for (; *s && reported + 1u < sizeof report; s++) { report[reported++] = *s; } }

static void note_number(uint32_t value, uint32_t base)
{
    char digits[11];
    uint32_t n = 0;
    do { digits[n++] = "0123456789ABCDEF"[value % base]; value /= base; } while (value);
    while (n && reported + 1u < sizeof report) { report[reported++] = digits[--n]; }
}

static char *hex_to(char *o, uint32_t v, uint32_t digits)
{
    for (uint32_t i = digits; i-- > 0;) { *o++ = "0123456789ABCDEF"[(v >> (i * 4u)) & 15u]; }
    *o = 0;
    return o;
}

static void address_text(char *o, const uint8_t *a)
{
    for (uint32_t i = 0; i < 6u; i++) { o = hex_to(o, a[i], 2); if (i < 5u) { *o++ = ':'; } }
    *o = 0;
}

/* ---------- card ---------- */
static int32_t found(const uint8_t *entry)                           /* runs in the file service task */
{
    uint32_t n = 0, count = game_count, at = 0;
    const char *folder = scan_folder;
    while (n < 13u && entry[n]) { n++; }
    if ((entry[Z50_ENTRY_ATTRIBUTES] & 0x10u) || count >= GAMES_MAX || n < 5u || n > 12u || entry[n - 4u] != '.'
        || capital((char)entry[n - 3u]) != 'N' || capital((char)entry[n - 2u]) != 'E' || capital((char)entry[n - 1u]) != 'S') {
        return 0;
    }
    for (; folder[at]; at++) { games[count][at] = folder[at]; }
    for (uint32_t i = 0; i < n; i++) { games[count][at + i] = capital((char)entry[i]); }
    games[count][at + n] = 0;
    game_count = count + 1u;
    return 0;
}

static void scan(void)
{
    static const char *const FOLDERS[2] = { "A:\\NES\\", "A:\\" };
    game_count = 0;
    for (uint32_t i = 0; i < 2u; i++) {
        scan_folder = FOLDERS[i];
        z50_list(FOLDERS[i], found);
    }
    for (uint32_t i = 1; i < game_count; i++) {                      /* by name */
        char moved[PATH_BYTES];
        uint32_t k = i;
        put(moved, PATH_BYTES, games[i]);
        for (; k && before(file_name(moved), file_name(games[k - 1u])); k--) { put(games[k], PATH_BYTES, games[k - 1u]); }
        put(games[k], PATH_BYTES, moved);
    }
}

static void config_defaults(void)
{
    uint8_t *c = (uint8_t *)&config;
    for (uint32_t i = 0; i < sizeof config; i++) { c[i] = 0; }
    config.magic = CONFIG_MAGIC;
    config.volume = 5;
    config.sound = 1;
    for (uint32_t i = 0; i < 4u; i++) { config.key[i] = KEY_DEFAULT[i]; }
}

static int config_valid(const config_t *c)
{
    if (c->volume > AUDIO_VOLUME_MAX || c->sound > 1u || c->pad_on > 1u || c->pad_known > 1u) { return 0; }
    for (uint32_t i = 0; i < 4u; i++) { if (c->key[i] >= KEY_CHOICES) { return 0; } }
    for (uint32_t i = 0; i < PAD_KEYS; i++) { if (c->bind[i].kind > BIND_AXIS_HIGH || c->bind[i].byte >= PAD_BYTES) { return 0; } }
    return 1;
}

static void config_read(const app_api_t *api)
{
    z50_file_t f;
    config_t *read = api->malloc(128, 0);
    config_defaults();
    if (read && z50_open_read(api, &f, CONFIG_PATH)) {
        uint8_t *r = (uint8_t *)read;
        for (uint32_t i = 0; i < sizeof *read; i++) { r[i] = 0; }
        uint32_t n = z50_read(api, &f, read, sizeof config);
        if (n == CONFIG_OLD_SIZE && read->magic == CONFIG_OLD) { read->magic = CONFIG_MAGIC; n = sizeof config; }
        if (n == sizeof config && read->magic == CONFIG_MAGIC && config_valid(read)) {
            api->memcpy(&config, read, sizeof config);
            config.last[PATH_BYTES - 1u] = 0;
        }
        api->file_close(&f);
    }
    if (read) { api->free(read); }
    api->memcpy(&config_on_card, &config, sizeof config);
}

static int config_changed(void)
{
    const uint8_t *a = (const uint8_t *)&config, *b = (const uint8_t *)&config_on_card;
    for (uint32_t i = 0; i < sizeof config; i++) { if (a[i] != b[i]) { return 1; } }
    return 0;
}

/* Whole cartridge file into heap memory; < 0 = failure code. */
static int32_t load(const app_api_t *api, const char *path)
{
    z50_file_t f;
    uint8_t *head = api->malloc(64, 0);
    int32_t result = -3;
    if (rom) { api->free(rom); rom = 0; }
    if (!head) { return -3; }
    if (!z50_open_read(api, &f, path)) { api->free(head); return -1; }
    if (z50_read(api, &f, head, 16) == 16 && head[0] == 'N' && head[1] == 'E' && head[2] == 'S' && head[3] == 0x1a) {
        uint32_t size = 16u + ((head[6] & 4) ? 512u : 0u) + head[4] * 0x4000u + head[5] * 0x2000u;
        rom = size <= ROM_LIMIT ? api->malloc(size, 0) : 0;
        if (rom) {
            api->memcpy(rom, head, 16);
            result = z50_read(api, &f, rom + 16, size - 16) == size - 16 ? (int32_t)size : -4;
        }
    } else {
        result = -2;
    }
    api->file_close(&f);
    api->free(head);
    if (result > 0 && nes_load(&nes, rom, (uint32_t)result)) { result = -2; }
    if (result < 0 && rom) { api->free(rom); rom = 0; }
    return result;
}

/* ---------- screen ---------- */
static void fill(const app_api_t *api, const z50_osd_t *s, uint32_t word)
{
    for (uint32_t y = 0; y < s->h; y++) {
        uint32_t *c = (uint32_t *)(s->color + y * s->color_stride);
        uint8_t *a = s->alpha + y * s->alpha_stride;
        for (uint32_t x = 0; x < s->w / 2u; x++) { c[x] = word; }
        for (uint32_t x = 0; x < s->w; x++) { a[x] = 255; }
    }
    z50_osd_flush(api, s);
}

static void blit(const app_api_t *api, const z50_osd_t *s)
{
    uint32_t x0 = ((s->w - NES_W * 2u) / 2u) & ~1u, y0 = (s->h - NES_H * 2u) / 2u;
    const uint8_t *src = nes.fb;
    for (uint32_t y = 0; y < NES_H; y++, src += NES_W) {
        uint32_t *a = (uint32_t *)(s->color + (y0 + y * 2u) * s->color_stride + x0 * 2u);
        uint32_t *b = (uint32_t *)((uint8_t *)a + s->color_stride);
        for (uint32_t x = 0; x < NES_W; x++) { a[x] = b[x] = pair[src[x]]; }
    }
    api->cache_clean(s->color + y0 * s->color_stride, (uint32_t)s->color_stride * NES_H * 2u);
}

/* ---------- the Bluetooth gamepad ---------- */
/* PAD_* bits held now; 0 when no pad is connected. The first report after a connection is the rest picture. */
static uint32_t pad_bits(void)
{
    uint8_t r[HIDH_REPORT_MAX];
    uint32_t n;
    btpad_tick();
    if (btpad.state != BTPAD_CONNECTED) { pad_was_connected = 0; return 0; }
    n = btpad_report(r);
    if (!n) { return 0; }
    if (!pad_was_connected) {
        pad_was_connected = 1;
        pad_calibrate(&pad_auto, r, n);
        if (config.bind[PAD_A].kind == BIND_NONE) { pad_wizard_due = 1; }
        return 0;
    }
    return pad_decode(&pad_auto, config.bind, r, n);
}

static uint8_t pad_nes(uint32_t bits)
{
    uint8_t buttons = 0;
    for (uint32_t k = 0; k < PAD_KEYS; k++) { if (bits & (1u << k)) { buttons |= PAD_NES[k]; } }
    return buttons;
}

/* Pad in the menus as camera keys. */
static uint32_t pad_keys(uint32_t bits)
{
    uint32_t keys = 0;
    if (bits & (1u << PAD_UP)) { keys |= Z50_UP; }
    if (bits & (1u << PAD_DOWN)) { keys |= Z50_DOWN; }
    if (bits & (1u << PAD_LEFT)) { keys |= Z50_LEFT; }
    if (bits & (1u << PAD_RIGHT)) { keys |= Z50_RIGHT; }
    if (bits & (1u << PAD_A | 1u << PAD_START)) { keys |= Z50_OK; }
    if (bits & (1u << PAD_B)) { keys |= PAD_BACK; }
    return keys;
}

/* S146: after a search the first gamepad found (class of device: major class 5) is chosen and connected without
 * a key, once per search, when no pad is saved yet. */
static uint32_t pad_auto_armed;
static int pad_auto_connect(void)
{
    if (!pad_auto_armed || config.pad_known || btpad.state != BTPAD_ON || !btpad.inquiry_done) { return 0; }
    for (uint32_t i = 0; i < btpad.device_count; i++) {
        if (((btpad.devices[i].cod >> 8) & 0x1fu) != 5u) { continue; }
        pad_auto_armed = 0;
        for (uint32_t k = 0; k < 6u; k++) { config.pad_address[k] = btpad.devices[i].address[k]; }
        config.pad_known = 1;
        btpad_connect(config.pad_address);
        pad_next_try = z50_ms() + 15000u;
        return 1;
    }
    return 0;
}

/* Saved pad, Bluetooth on, not connected: try again now and then (only from the menus: it waits ~1 s). */
static void pad_reconnect(void)
{
    if (!config.pad_on || !config.pad_known || btpad.state != BTPAD_ON || (int32_t)(z50_ms() - pad_next_try) < 0) { return; }
    btpad_connect(config.pad_address);
    pad_next_try = z50_ms() + 15000u;
}

static uint8_t pad_nes_buttons;

static uint8_t pad(uint32_t keys)
{
    uint8_t buttons = (uint8_t)(((keys & Z50_UP) ? NES_UP : 0) | ((keys & Z50_DOWN) ? NES_DOWN : 0)
        | ((keys & Z50_LEFT) ? NES_LEFT : 0) | ((keys & Z50_RIGHT) ? NES_RIGHT : 0));
    for (uint32_t i = 0; i < 4u; i++) { if (keys & KEYS[config.key[i]].mask) { buttons |= KEY_BIT[i]; } }
    return buttons | pad_nes_buttons;
}

/* Keys that went down since the last call (camera and pad). */
static uint32_t pressed(const app_api_t *api)
{
    uint32_t keys = z50_keys(api) | pad_keys(pad_bits()), down = keys & ~held;
    held = keys;
    return down;
}

static int leaving(const app_api_t *api) { return *api->stop_request || api->touch[0] != touch_seen; }

static void message(const app_api_t *api, const z50_osd_t *s, const char *first, const char *second)
{
    fill(api, s, paper);
    text_line(s, 1, 5, first, TEXT_COLUMNS - 2u, mark, paper);
    text_line(s, 1, 7, second, TEXT_COLUMNS - 2u, ink, paper);
    z50_osd_flush(api, s);
    for (uint32_t i = 0; i < 80u && !leaving(api); i++) { api->tk_dly_tsk(30); }
    pressed(api);
}

static const char *pad_state_text(char *b)
{
    static const char *const TEXT[] = { "OFF", "STARTING", "ON, NO PAD", "SEARCHING", "CONNECTING", "CONNECTED", "FAILED " };
    put(b, 24, TEXT[btpad.state <= BTPAD_FAILED ? btpad.state : BTPAD_FAILED]);
    if (btpad.state == BTPAD_FAILED) { hex_to(b + 7, btpad.failure, 3); }
    return b;
}

static const char *pad_failure_text(void)
{
    if (btpad.failure == 0x103u) { return "ARM926 AREA NOT EMPTY: RESTART"; }
    if (btpad.failure > 0x100u && btpad.failure < 0x200u) { return "ARM926 CODE NOT AS EXPECTED"; }
    if (btpad.failure == 0x200u) { return "BLUETOOTH DID NOT START"; }
    if (btpad.failure == 0x300u) { return "HID CODE DOES NOT ANSWER"; }
    if (btpad.failure == 0x301u) { return "BT CPU SILENT: RESTART CAMERA"; }
    return "";
}

/* Learns the pad buttons: each prompt waits for one control (hat, stick or button) and its release.
 * Camera OK = keep the old binding, MENU = stop. Only the keys in mask are asked. */
static void pad_wizard(const app_api_t *api, const z50_osd_t *s, uint32_t mask)
{
    uint8_t r[HIDH_REPORT_MAX];
    uint32_t n = btpad_report(r);
    if (btpad.state != BTPAD_CONNECTED || !n) { return; }
    pad_calibrate(&pad_auto, r, n);                                 /* rest: nothing is held now */
    for (uint32_t k = 0; k < PAD_KEYS; k++) {
        char line[TEXT_COLUMNS + 1u];
        if (!(mask & (1u << k))) { continue; }
        fill(api, s, paper);
        text_line(s, 1, 0, "GAMEPAD BUTTONS", TEXT_COLUMNS - 2u, mark, paper);
        put(line, sizeof line, "PRESS ON THE PAD: ");
        put(line + 18, sizeof line - 18u, PAD_NAME[k]);
        text_line(s, 1, 5, line, TEXT_COLUMNS - 2u, mark, paper);
        text_line(s, 1, 8, "CAMERA OK: KEEP AS IT IS", TEXT_COLUMNS - 2u, dim, paper);
        text_line(s, 1, 9, "CAMERA MENU: STOP", TEXT_COLUMNS - 2u, dim, paper);
        z50_osd_flush(api, s);
        uint32_t start = z50_ms();
        held = z50_keys(api);
        for (;;) {
            uint32_t keys = z50_keys(api), down = keys & ~held;
            held = keys;
            api->tk_dly_tsk(20);
            btpad_tick();
            if (leaving(api) || (down & Z50_MENU) || btpad.state != BTPAD_CONNECTED) { return; }
            if ((down & Z50_OK) || z50_ms() - start > 20000u) { break; }
            n = btpad_report(r);
            pad_bind_t b = pad_learn(&pad_auto, r, n);
            if (b.kind == BIND_NONE) { continue; }
            config.bind[k] = b;
            for (uint32_t i = 0; i < 150u && pad_bound(&b, r, n); i++) { api->tk_dly_tsk(20); n = btpad_report(r); }
            break;
        }
    }
    pressed(api);
}

static void pad_line(const z50_osd_t *s, uint32_t row, const char *label, const char *value, int chosen)
{
    text_line(s, 1, row, chosen ? ">" : " ", 2, mark, paper);
    text_line(s, 3, row, label, 13, chosen ? mark : ink, paper);
    text_line(s, 16, row, value, 14, chosen ? mark : ink, paper);
}

/* The gamepad page: Bluetooth on/off, search, choose the pad, learn its buttons, forget it. */
static void gamepad_page(const app_api_t *api, const z50_osd_t *s)
{
    enum { ROW_POWER, ROW_SEARCH, ROW_BUTTONS, ROW_FORGET, ROW_DEVICES };
    uint32_t at = 0, shown = 0xffffffffu, redraw = 2;
    pressed(api);
    for (;;) {
        uint32_t rows = ROW_DEVICES + btpad.device_count, now = z50_ms();
        char b[32], c[32];
        if (leaving(api)) { return; }
        if (redraw == 2 || (now / 500u) != shown) {
            shown = now / 500u;
            fill(api, s, paper);
            text_line(s, 1, 0, "GAMEPAD (BLUETOOTH) S151", TEXT_COLUMNS - 2u, mark, paper);
            put(b, sizeof b, "STATE: ");
            pad_state_text(b + 7);
            text_line(s, 1, 1, b, TEXT_COLUMNS - 2u, ink, paper);
            text_line(s, 1, 2, btpad.state == BTPAD_FAILED ? pad_failure_text() : "", TEXT_COLUMNS - 2u, dim, paper);
            pad_line(s, 3, "BLUETOOTH", config.pad_on ? "ON" : "OFF", at == ROW_POWER);
            pad_line(s, 4, "SEARCH", btpad.state == BTPAD_SEARCHING ? "..." : "", at == ROW_SEARCH);
            pad_line(s, 5, "SET BUTTONS", config.bind[PAD_A].kind ? "LEARNED" : "NOT YET", at == ROW_BUTTONS);
            c[0] = 0;
            if (config.pad_known) { address_text(c, config.pad_address); }
            pad_line(s, 6, "FORGET PAD", config.pad_known ? c + 6 : "NONE", at == ROW_FORGET);
            for (uint32_t i = 0; i < btpad.device_count && i < 5u; i++) {
                const btpad_device_t *d = &btpad.devices[i];
                address_text(c, d->address);
                text_line(s, 1, 7u + i, at == ROW_DEVICES + i ? ">" : " ", 2, mark, paper);
                text_line(s, 3, 7u + i, d->name[0] ? d->name : c, 27, at == ROW_DEVICES + i ? mark : ink, paper);
            }
            text_line(s, 1, 12, btpad.hint ? "NO ANSWER: PRESS PAIR 3 S AGAIN" : "PAD: START+B, THEN PAIR 3 S",
                      TEXT_COLUMNS - 2u, btpad.hint ? mark : dim, paper);
            text_line(s, 1, 13, "OK: DO IT. MENU: BACK", TEXT_COLUMNS - 2u, dim, paper);
            z50_osd_flush(api, s);
            redraw = 0;
        }
        api->tk_dly_tsk(30);
        uint32_t down = pressed(api);
        if (pad_auto_connect()) { redraw = 2; }
        if (pad_wizard_due) { pad_wizard_due = 0; pad_wizard(api, s, pad_auto.hat < 0 && pad_auto.stick_x < 0 ? 0xffu : 0xf0u); redraw = 2; }
        if (!down) { continue; }
        redraw = 2;
        if (down & (Z50_MENU | PAD_BACK)) { return; }
        if (down & Z50_UP) { at = at ? at - 1u : rows - 1u; }
        if (down & Z50_DOWN) { at = at + 1u < rows ? at + 1u : 0; }
        if (!(down & Z50_OK)) { continue; }
        if (at == ROW_POWER) {
            config.pad_on ^= 1u;
            if (config.pad_on) {
                message(api, s, "BLUETOOTH STARTS", "WAIT A FEW SECONDS");
                btpad_begin(api);
            } else {
                btpad_end();
            }
        } else if (at == ROW_SEARCH) {
            if (!config.pad_on) { config.pad_on = 1; message(api, s, "BLUETOOTH STARTS", "WAIT A FEW SECONDS"); btpad_begin(api); }
            btpad.device_count = 0;
            pad_auto_armed = 1;
            btpad_scan();
        } else if (at == ROW_BUTTONS) {
            if (btpad.state == BTPAD_CONNECTED) { pad_wizard(api, s, 0xffu); }
            else { message(api, s, "CONNECT THE PAD FIRST", "SEARCH, THEN CHOOSE IT BELOW"); }
        } else if (at == ROW_FORGET) {
            config.pad_known = 0;
            for (uint32_t k = 0; k < PAD_KEYS; k++) { config.bind[k].kind = BIND_NONE; }
            btpad_end();
            if (config.pad_on) { btpad_begin(api); }
        } else if (at >= ROW_DEVICES) {
            const btpad_device_t *d = &btpad.devices[at - ROW_DEVICES];
            for (uint32_t i = 0; i < 6u; i++) { config.pad_address[i] = d->address[i]; }
            config.pad_known = 1;
            btpad_connect(config.pad_address);
            pad_next_try = z50_ms() + 15000u;
        }
    }
}

/* ---------- settings / pause ---------- */
static void settings_row(const z50_osd_t *s, uint32_t row, uint32_t item, int chosen)
{
    char value[24];
    const char *label = "", *text = "";
    value[0] = 0;
    if (item == ITEM_CONTINUE) { label = "CONTINUE"; }
    else if (item == ITEM_LIST) { label = "GAME LIST"; }
    else if (item == ITEM_EXIT) { label = "EXIT TO CAMERA"; }
    else if (item == ITEM_SOUND) { label = "SOUND"; text = config.sound ? "ON" : "OFF"; }
    else if (item == ITEM_GAMEPAD) { label = "GAMEPAD"; text = config.pad_on ? pad_state_text(value) : "OFF"; }
    else if (item == ITEM_VOLUME) {
        label = "VOLUME";
        value[0] = (char)(config.volume >= 10u ? '1' : ' ');
        value[1] = (char)('0' + config.volume % 10u);
        value[2] = 0;
        text = value;
    } else {
        label = KEY_LABEL[item - ITEM_KEY];
        text = KEYS[config.key[item - ITEM_KEY]].name;
    }
    text_line(s, 1, row, chosen ? ">" : " ", 2, mark, paper);
    text_line(s, 3, row, label, 15, chosen ? mark : ink, paper);
    text_line(s, 18, row, text, 12, chosen ? mark : ink, paper);
}

static void sound_line(const z50_osd_t *s)
{
    char line[TEXT_COLUMNS + 1u];
    if (!config.sound) { put(line, sizeof line, "SOUND IS OFF"); }
    else if (audio.active) { put(line, sizeof line, "SOUND RUNS"); }
    else if (audio.dead || audio.failed) {
        put(line, sizeof line, "NO SOUND: STEP   ");
        line[15] = "0123456789ABCDEF"[audio.failed >> 4];
        line[16] = "0123456789ABCDEF"[audio.failed & 15u];
    } else { put(line, sizeof line, "SOUND STARTS WITH A GAME"); }
    text_line(s, 1, 12, line, TEXT_COLUMNS - 2u, dim, paper);
}

/* in_game: the pause menu of a running game. Returns GO_*. */
static int settings(const app_api_t *api, const z50_osd_t *s, int in_game)
{
    uint8_t items[ITEMS];
    uint32_t count = 0, at = 0, shown_state = btpad.state;
    int redraw = 2;
    for (uint32_t i = 0; i < ITEMS; i++) {
        if (in_game || (i != ITEM_CONTINUE && i != ITEM_LIST)) { items[count++] = (uint8_t)i; }
    }
    pressed(api);
    for (;;) {
        if (leaving(api)) { return GO_EXIT; }
        if (redraw == 2) {
            fill(api, s, paper);
            text_line(s, 1, 0, in_game ? "PAUSE" : "SETTINGS", TEXT_COLUMNS - 2u, mark, paper);
            text_line(s, 1, 14, "ARROWS, OK. MENU = BACK", TEXT_COLUMNS - 2u, dim, paper);
        }
        if (redraw) {
            for (uint32_t i = 0; i < count; i++) { settings_row(s, 2u + i, items[i], i == at); }
            sound_line(s);
            z50_osd_flush(api, s);
            redraw = 0;
        }
        api->tk_dly_tsk(30);
        if (!in_game) { pad_reconnect(); }
        if (btpad.state != shown_state) { shown_state = btpad.state; redraw = 1; }
        uint32_t down = pressed(api), item = items[at];
        int step = (down & Z50_RIGHT) ? 1 : (down & Z50_LEFT) ? -1 : 0;
        if (!down) { continue; }
        redraw = 1;
        if (down & (Z50_MENU | PAD_BACK)) { return GO_BACK; }
        if (down & Z50_UP) { at = at ? at - 1u : count - 1u; }
        if (down & Z50_DOWN) { at = at + 1u < count ? at + 1u : 0; }
        if ((down & Z50_OK) && item == ITEM_CONTINUE) { return GO_BACK; }
        if ((down & Z50_OK) && item == ITEM_LIST) { return GO_LIST; }
        if ((down & Z50_OK) && item == ITEM_EXIT) { return GO_EXIT; }
        if ((down & (Z50_OK | Z50_RIGHT)) && item == ITEM_GAMEPAD) {
            gamepad_page(api, s);
            redraw = 2;
            continue;
        }
        if ((down & Z50_OK) && item != ITEM_VOLUME) { step = 1; }
        if (!step) { continue; }
        if (item == ITEM_VOLUME) {
            uint32_t volume = config.volume + (uint32_t)step;
            if (volume <= AUDIO_VOLUME_MAX) {
                config.volume = (uint8_t)volume;
                if (audio.active) { audio_volume(api, volume); }
            }
        } else if (item == ITEM_SOUND) {
            config.sound ^= 1u;
            if (in_game && config.sound) { audio_start(api, config.volume); }
            if (in_game && !config.sound) { audio_stop(api); }
        } else if (item >= ITEM_KEY && item < ITEM_KEY + 4u) {
            uint8_t *key = &config.key[item - ITEM_KEY];
            *key = (uint8_t)((*key + KEY_CHOICES + (uint32_t)step) % KEY_CHOICES);
        }
    }
}

/* ---------- list of games ---------- */
/* Returns the index of the chosen game, -1 to leave the program. */
static int32_t list(const app_api_t *api, const z50_osd_t *s)
{
    uint32_t at = 0, top = 0, shown_state = 0xffu;
    int redraw = 2;
    for (uint32_t i = 0; i < game_count; i++) { if (same(games[i], config.last)) { at = i; } }
    pressed(api);
    for (;;) {
        if (leaving(api)) { return -1; }
        if (redraw == 2) {
            fill(api, s, paper);
            text_line(s, 1, 0, "NES - CHOOSE A GAME", TEXT_COLUMNS - 2u, mark, paper);
            text_line(s, 1, 14, game_count ? "OK PLAY > SETTINGS MENU EXIT" : "> SETTINGS  MENU EXIT", TEXT_COLUMNS - 2u, dim, paper);
            if (!game_count) {
                text_line(s, 1, 5, "NO GAMES ON THE CARD", TEXT_COLUMNS - 2u, ink, paper);
                text_line(s, 1, 7, "PUT NAME.NES FILES INTO", TEXT_COLUMNS - 2u, ink, paper);
                text_line(s, 1, 8, "THE FOLDER NES", TEXT_COLUMNS - 2u, ink, paper);
            }
        }
        if (btpad.state != shown_state) {
            char b[TEXT_COLUMNS + 1u];
            shown_state = btpad.state;
            put(b, sizeof b, "PAD: ");
            pad_state_text(b + 5);
            text_line(s, 1, 13, config.pad_on ? b : "", TEXT_COLUMNS - 2u, dim, paper);
            if (!redraw) { z50_osd_flush(api, s); }
        }
        if (redraw) {
            if (at < top) { top = at; }
            if (at >= top + VISIBLE) { top = at + 1u - VISIBLE; }
            for (uint32_t i = 0; i < VISIBLE && game_count; i++) {
                uint32_t game = top + i;
                text_line(s, 1, 2u + i, game == at ? ">" : " ", 2, mark, paper);
                text_line(s, 3, 2u + i, game < game_count ? file_name(games[game]) : "", 14, game == at ? mark : ink, paper);
            }
            z50_osd_flush(api, s);
            redraw = 0;
        }
        api->tk_dly_tsk(30);
        pad_reconnect();
        uint32_t down = pressed(api);
        if (pad_wizard_due) {
            pad_wizard_due = 0;
            pad_wizard(api, s, pad_auto.hat < 0 && pad_auto.stick_x < 0 ? 0xffu : 0xf0u);
            redraw = 2; shown_state = 0xffu;
            continue;
        }
        if (down & Z50_MENU) { return -1; }
        if (down & (Z50_RIGHT | Z50_I)) {
            if (settings(api, s, 0) == GO_EXIT) { return -1; }
            redraw = 2; shown_state = 0xffu;
        }
        if (!game_count) { continue; }
        if (down & Z50_UP) { at = at ? at - 1u : game_count - 1u; redraw = 1; }
        if (down & Z50_DOWN) { at = at + 1u < game_count ? at + 1u : 0; redraw = 1; }
        if (down & Z50_OK) { return (int32_t)at; }
    }
}

/* ---------- a game ---------- */
static int play(const app_api_t *api, z50_osd_t *s)
{
    uint32_t start = z50_ms(), due = 0, micro = 0, skipped = 0, pad_held = 0;
    if (config.sound) { audio_start(api, config.volume); }
    nes_audio(&nes, audio.active ? AUDIO_RATE : 0);
    fill(api, s, black);
    pressed(api);
    for (;;) {
        uint32_t keys = z50_keys(api), now = z50_ms() - start, bits = pad_bits();
        uint32_t pause = (1u << PAD_SELECT) | (1u << PAD_START);
        if (leaving(api)) { return GO_EXIT; }
        if ((keys & Z50_MENU & ~held) || ((bits & pause) == pause && (pad_held & pause) != pause)) {
            audio_silence(api);
            int go = settings(api, s, 1);
            if (go != GO_BACK) { return go; }
            for (int i = 0; i < 40 && (z50_keys(api) & (Z50_MENU | Z50_OK)); i++) { api->tk_dly_tsk(25); }
            for (int i = 0; i < 40 && pad_bits(); i++) { api->tk_dly_tsk(25); }   /* the pad key that closed the menu */
            nes_audio(&nes, audio.active ? AUDIO_RATE : 0);
            fill(api, s, black);
            start = z50_ms(); due = 0; micro = 0; skipped = 0;
            keys = z50_keys(api);
            bits = pad_bits();
            now = 0;
        }
        held = keys;
        pad_held = bits;
        pad_nes_buttons = pad_nes(bits);
        micro += FRAME_US;                                        /* due = when this frame should be on the screen */
        due += micro / 1000u;
        micro %= 1000u;
        int draw = now <= due + 17u || skipped >= 3;              /* late by more than a frame: skip the picture */
        nes_frame(&nes, pad(keys), draw);
        frames_run++;
        audio_feed(api, nes.audio, nes.audio_count, SOUND_GAIN);
        if (!draw) { skipped++; continue; }
        skipped = 0;
        if (!z50_osd(api, s) || s->w < NES_W * 2 || s->h < NES_H * 2) { return GO_EXIT; }
        blit(api, s);
        now = z50_ms() - start;
        if (now > due + 250u) { start += now - due; }             /* far behind: give up catching up */
        api->tk_dly_tsk(now < due ? (int32_t)(due - now) : 1);   /* never spin without a wait: lower tasks must run */
    }
}

static void report_write(const app_api_t *api)
{
    note("NES S151\r\nGAMES "); note_number(game_count, 10);
    note("\r\nFRAMES "); note_number(frames_run, 10);
    note("\r\nSOUND STEP:STATE");
    for (uint32_t i = 0; i + 1u < audio.traced; i += 2u) {
        note(" "); note_number(audio.trace[i], 16); note(":"); note_number(audio.trace[i + 1u], 16);
    }
    note("\r\nFAILED "); note_number(audio.failed, 16);
    note(" DEAD "); note_number(audio.dead, 10);
    note(" BLOCKS "); note_number(audio.reports, 10);
    note(" RESYNC "); note_number(audio.resyncs, 10);
    note("\r\nPAD ON "); note_number(config.pad_on, 10);
    note(" FAILURE "); note_number(btpad.failure, 16);
    note(" REPORTS "); note_number(btpad.report_seq / 2u, 10);
    note("\r\n");
    z50_save(api, LOG_PATH, report, reported);
}

int32_t nes_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    z50_osd_save_t saved;
    (void)argc; (void)arg;
    if (api->version < NKA_API_VERSION) { return -1; }
    api->tk_dly_tsk(300);                                         /* the menu handler that started us returns first */
    if (!z50_osd(api, &saved.s) || saved.s.w < NES_W * 2 || saved.s.h < NES_H * 2) {
        api->log("nes: overlay state not recognised");
        return -2;
    }
    config_read(api);                                             /* card access before the UI tasks stop */
    scan();
    ui_suspend(ui);
    z50_osd_save(api, &saved);
    for (uint32_t i = 0; i < 64; i++) { pair[i] = z50_yuv_pair(NES_RGB[i][0], NES_RGB[i][1], NES_RGB[i][2]); }
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(16, 24, 72); mark = z50_yuv_pair(255, 220, 40);
    dim = z50_yuv_pair(150, 160, 200); black = z50_yuv_pair(0, 0, 0);
    touch_seen = api->touch[0];
    held = z50_keys(api);

    z50_osd_t s = saved.s;
    if (config.pad_on) {                                          /* S148: Bluetooth only after the screen is ours */
        message(api, &s, "BLUETOOTH STARTS", "WAIT, UP TO 40 SECONDS");
        if (btpad_begin(api) && config.pad_known) {
            btpad_connect(config.pad_address);
            pad_next_try = z50_ms() + 15000u;
        }
    }
    for (;;) {
        int32_t game = list(api, &s);
        if (game < 0) { break; }
        int32_t size = load(api, games[game]);
        if (size < 0) {
            message(api, &s, size == -1 ? "THE FILE DOES NOT OPEN" : size == -2 ? "NOT A MAPPER 0-3 CARTRIDGE"
                    : size == -3 ? "NOT ENOUGH MEMORY" : "THE FILE IS CUT SHORT", file_name(games[game]));
            continue;
        }
        put(config.last, PATH_BYTES, games[game]);
        int go = play(api, &s);
        audio_stop(api);
        pad_nes_buttons = 0;
        if (go == GO_EXIT) { break; }
    }
    audio_stop(api);
    btpad_end();
    for (int i = 0; i < 60 && (z50_keys(api) & (Z50_MENU | Z50_OK)); i++) { api->tk_dly_tsk(33); }
    z50_osd_restore(api, &saved);
    ui_resume(ui);
    audio_free(api);
    if (rom) { api->free(rom); rom = 0; }
    if (config_changed()) { z50_save(api, CONFIG_PATH, &config, sizeof config); }
    report_write(api);
    api->log("nes: exit");
    return (int32_t)frames_run;
}
