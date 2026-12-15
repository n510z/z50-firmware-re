/* SPDX-License-Identifier: GPL-3.0-or-later
 * NES core, see nes_core.h. Timing unit: one scanline = 341 PPU dots = 113.67 CPU cycles; the picture is
 * drawn a whole line at a time before the CPU runs that line, so a scroll change takes effect on the next line.
 */
#include "nes_core.h"

enum { FC = 1, FZ = 2, FI = 4, FD = 8, FB = 0x10, FU = 0x20, FV = 0x40, FN = 0x80 };

const uint8_t NES_RGB[64][3] = {
    {84,84,84},{0,30,116},{8,16,144},{48,0,136},{68,0,100},{92,0,48},{84,4,0},{60,24,0},
    {32,42,0},{8,58,0},{0,64,0},{0,60,0},{0,50,60},{0,0,0},{0,0,0},{0,0,0},
    {152,150,152},{8,76,196},{48,50,236},{92,30,228},{136,20,176},{160,20,100},{152,34,32},{120,60,0},
    {84,90,0},{40,114,0},{8,124,0},{0,118,40},{0,102,120},{0,0,0},{0,0,0},{0,0,0},
    {236,238,236},{76,154,236},{120,124,236},{176,98,236},{228,84,236},{236,88,180},{236,106,100},{212,136,32},
    {160,170,0},{116,196,0},{76,208,32},{56,204,108},{56,180,204},{60,60,60},{0,0,0},{0,0,0},
    {236,238,236},{168,204,236},{188,188,236},{212,178,236},{236,174,236},{236,174,212},{236,180,176},{228,196,144},
    {204,210,120},{180,222,120},{168,226,144},{152,226,180},{160,214,228},{160,162,160},{0,0,0},{0,0,0},
};

static const uint8_t CYCLES[256] = {
    7,6,2,8,3,3,5,5,3,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    6,6,2,8,3,3,5,5,4,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    6,6,2,8,3,3,5,5,3,2,2,2,3,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    6,6,2,8,3,3,5,5,4,2,2,2,5,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4, 2,6,2,6,4,4,4,4,2,5,2,5,5,5,5,5,
    2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4, 2,5,2,5,4,4,4,4,2,4,2,4,4,4,4,4,
    2,6,2,8,3,3,5,5,2,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    2,6,2,8,3,3,5,5,2,2,2,2,4,4,6,6, 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
};

/* ---------- cartridge ---------- */

static void set_prg16(nes_t *n, int slot, uint32_t bank)
{
    uint32_t at = (bank * 0x4000u) % n->prg_size;
    n->prg_map[slot * 2] = n->prg + at;
    n->prg_map[slot * 2 + 1] = n->prg + at + 0x2000;
}

static void set_chr4(nes_t *n, int slot, uint32_t bank)
{
    uint32_t at = (bank * 0x1000u) % n->chr_size;
    for (int i = 0; i < 4; i++) { n->chr_map[slot * 4 + i] = n->chr + at + i * 0x400; }
}

static void set_mirror(nes_t *n, uint8_t mode)
{
    static const uint8_t MAP[5][4] = { {0,0,1,1}, {0,1,0,1}, {0,0,0,0}, {1,1,1,1}, {0,1,2,3} };
    n->mirror = mode;
    for (int i = 0; i < 4; i++) { n->nt_map[i] = n->nt + MAP[mode][i] * 0x400; }
}

static void mmc1_update(nes_t *n)
{
    static const uint8_t MIRROR[4] = { 2, 3, 1, 0 };
    uint32_t last = n->prg_size / 0x4000u - 1, bank = n->mmc1_prg & 0x0f;
    set_mirror(n, MIRROR[n->mmc1_ctrl & 3]);
    switch ((n->mmc1_ctrl >> 2) & 3) {
    case 2:  set_prg16(n, 0, 0); set_prg16(n, 1, bank); break;
    case 3:  set_prg16(n, 0, bank); set_prg16(n, 1, last); break;
    default: set_prg16(n, 0, bank & 0x0e); set_prg16(n, 1, bank | 1); break;
    }
    if (n->mmc1_ctrl & 0x10) { set_chr4(n, 0, n->mmc1_chr0); set_chr4(n, 1, n->mmc1_chr1); }
    else { set_chr4(n, 0, n->mmc1_chr0 & 0x1e); set_chr4(n, 1, n->mmc1_chr0 | 1); }
}

static void mapper_write(nes_t *n, uint16_t addr, uint8_t value)
{
    switch (n->mapper) {
    case 1:
        if (value & 0x80) { n->mmc1_shift = n->mmc1_count = 0; n->mmc1_ctrl |= 0x0c; mmc1_update(n); break; }
        n->mmc1_shift |= (uint8_t)((value & 1) << n->mmc1_count);
        if (++n->mmc1_count < 5) { break; }
        switch ((addr >> 13) & 3) {
        case 0: n->mmc1_ctrl = n->mmc1_shift; break;
        case 1: n->mmc1_chr0 = n->mmc1_shift; break;
        case 2: n->mmc1_chr1 = n->mmc1_shift; break;
        default: n->mmc1_prg = n->mmc1_shift; break;
        }
        n->mmc1_shift = n->mmc1_count = 0;
        mmc1_update(n);
        break;
    case 2: n->bank = value; set_prg16(n, 0, value); break;
    case 3: n->bank = value; set_chr4(n, 0, (uint32_t)value * 2); set_chr4(n, 1, (uint32_t)value * 2 + 1); break;
    default: break;
    }
}

int nes_load(nes_t *n, const uint8_t *rom, uint32_t size)
{
    uint8_t *p = (uint8_t *)n;
    for (uint32_t i = 0; i < sizeof *n; i++) { p[i] = 0; }
    if (size < 16 || rom[0] != 'N' || rom[1] != 'E' || rom[2] != 'S' || rom[3] != 0x1a) { return -1; }
    uint32_t prg = rom[4] * 0x4000u, chr = rom[5] * 0x2000u, at = 16 + ((rom[6] & 4) ? 512u : 0u);
    n->mapper = (uint8_t)((rom[6] >> 4) | (rom[7] & 0xf0));
    if (n->mapper > 3) { return -2; }
    if (!prg || size < at + prg + chr) { return -3; }
    n->prg = rom + at;
    n->prg_size = prg;
    n->chr = chr ? (uint8_t *)(uintptr_t)(rom + at + prg) : n->chr_ram;   /* CHR ROM is never written (ppu_write) */
    n->chr_size = chr ? chr : sizeof n->chr_ram;
    set_mirror(n, (rom[6] & 8) ? 4 : (rom[6] & 1));
    set_prg16(n, 0, 0);
    set_prg16(n, 1, prg / 0x4000u - 1);
    set_chr4(n, 0, 0);
    set_chr4(n, 1, 1);
    if (n->mapper == 1) { n->mmc1_ctrl = 0x0c; mmc1_update(n); set_mirror(n, rom[6] & 1); }
    nes_reset(n);
    return 0;
}

/* ---------- PPU memory and registers ---------- */

static uint8_t ppu_read(nes_t *n, uint16_t addr)
{
    addr &= 0x3fff;
    if (addr < 0x2000) { return n->chr_map[addr >> 10][addr & 0x3ff]; }
    if (addr < 0x3f00) { return n->nt_map[(addr >> 10) & 3][addr & 0x3ff]; }
    addr &= 0x1f;
    return n->pal[(addr & 0x13) == 0x10 ? addr & 0x0f : addr];
}

static void ppu_write(nes_t *n, uint16_t addr, uint8_t value)
{
    addr &= 0x3fff;
    if (addr < 0x2000) { if (n->chr == n->chr_ram) { n->chr_map[addr >> 10][addr & 0x3ff] = value; } }
    else if (addr < 0x3f00) { n->nt_map[(addr >> 10) & 3][addr & 0x3ff] = value; }
    else { addr &= 0x1f; n->pal[(addr & 0x13) == 0x10 ? addr & 0x0f : addr] = value & 0x3f; }
}

static uint8_t reg_read(nes_t *n, uint16_t addr)
{
    uint8_t r = 0;
    switch (addr & 7) {
    case 2: r = (uint8_t)((n->status & 0xe0) | (n->read_buffer & 0x1f)); n->status &= 0x7f; n->toggle = 0; break;
    case 4: r = n->oam[n->oam_addr]; break;
    case 7:
        if ((n->v & 0x3fff) < 0x3f00) { r = n->read_buffer; n->read_buffer = ppu_read(n, n->v); }
        else { r = ppu_read(n, n->v); n->read_buffer = ppu_read(n, n->v - 0x1000); }
        n->v += (n->ctrl & 4) ? 32 : 1;
        break;
    default: break;
    }
    return r;
}

static void reg_write(nes_t *n, uint16_t addr, uint8_t value)
{
    switch (addr & 7) {
    case 0:
        if (!(n->ctrl & 0x80) && (value & 0x80) && (n->status & 0x80)) { n->nmi = 1; }
        n->ctrl = value;
        n->t = (uint16_t)((n->t & 0xf3ff) | ((value & 3) << 10));
        break;
    case 1: n->mask = value; break;
    case 3: n->oam_addr = value; break;
    case 4: n->oam[n->oam_addr++] = value; break;
    case 5:
        if (!n->toggle) { n->t = (uint16_t)((n->t & 0xffe0) | (value >> 3)); n->fine_x = value & 7; }
        else { n->t = (uint16_t)((n->t & 0x8c1f) | ((value & 7) << 12) | ((value & 0xf8) << 2)); }
        n->toggle ^= 1;
        break;
    case 6:
        if (!n->toggle) { n->t = (uint16_t)((n->t & 0x00ff) | ((value & 0x3f) << 8)); }
        else { n->t = (uint16_t)((n->t & 0xff00) | value); n->v = n->t; }
        n->toggle ^= 1;
        break;
    case 7: ppu_write(n, n->v, value); n->v += (n->ctrl & 4) ? 32 : 1; break;
    default: break;
    }
}

/* ---------- sound ----------
 * Channels are stepped in CPU cycles; the output is sampled OVERSAMPLE times per output sample and averaged
 * (a square wave sampled once per output sample aliases audibly). Mixer: the linear approximation of the
 * NES DAC (pulse 0.00752, triangle 0.00851, noise 0.00494, DMC 0.00335 per unit), then a DC-blocking filter. */

#define CPU_HZ     1789773u
#define OVERSAMPLE 4

static const uint8_t LENGTH[32] = { 10,254,20,2,40,4,80,6,160,8,60,10,14,12,26,14, 12,16,24,18,48,20,96,22,192,24,72,26,16,28,32,30 };
static const uint8_t DUTY[4] = { 0x02, 0x06, 0x1e, 0xf9 };            /* bit i = output at sequencer step i */
static const uint16_t NOISE_PERIOD[16] = { 4,8,16,32,64,96,128,160,202,254,380,508,762,1016,2034,4068 };
static const uint16_t DMC_PERIOD[16] = { 428,380,340,320,286,254,226,214,190,160,142,128,106,84,72,54 };
static const uint16_t FRAME_STEP[5] = { 3729, 7457, 11186, 14915, 18641 };

static uint8_t rd(nes_t *n, uint16_t addr);

static void envelope(nes_tone_t *t)
{
    if (t->env_start) { t->env_start = 0; t->env_decay = 15; t->env_div = t->volume; }
    else if (t->env_div) { t->env_div--; }
    else {
        t->env_div = t->volume;
        if (t->env_decay) { t->env_decay--; } else if (t->halt) { t->env_decay = 15; }
    }
}

static int sweep_target(const nes_tone_t *t, int second)
{
    int change = t->timer >> t->sweep_shift;
    return t->sweep_negate ? t->timer - change - (second ? 0 : 1) : t->timer + change;
}

static void sweep(nes_tone_t *t, int second)
{
    int target = sweep_target(t, second);
    if (!t->sweep_div && t->sweep_on && t->sweep_shift && t->timer >= 8 && target <= 0x7ff) {
        t->timer = (uint16_t)(target < 0 ? 0 : target);
    }
    if (!t->sweep_div || t->sweep_reload) { t->sweep_div = t->sweep_period; t->sweep_reload = 0; }
    else { t->sweep_div--; }
}

static void quarter_frame(nes_apu_t *a)
{
    envelope(&a->pulse[0]);
    envelope(&a->pulse[1]);
    envelope(&a->noise);
    if (a->tri_reload_flag) { a->tri_linear = a->tri_reload; } else if (a->tri_linear) { a->tri_linear--; }
    if (!a->tri_control) { a->tri_reload_flag = 0; }
}

static void half_frame(nes_apu_t *a)
{
    nes_tone_t *tone[3] = { &a->pulse[0], &a->pulse[1], &a->noise };
    for (int i = 0; i < 3; i++) { if (tone[i]->length && !tone[i]->halt) { tone[i]->length--; } }
    if (a->tri_length && !a->tri_control) { a->tri_length--; }
    sweep(&a->pulse[0], 0);
    sweep(&a->pulse[1], 1);
}

static void frame_step(nes_apu_t *a)
{
    int last = a->five_step ? 4 : 3;
    if (!(a->five_step && a->step == 3)) { quarter_frame(a); }
    if (a->step == 1 || a->step == last) { half_frame(a); }
    if (!a->five_step && a->step == 3 && !a->irq_off) { a->frame_irq = 1; }
    if (a->step++ == last) { a->step = 0; a->frame_count = 0; }
}

static void dmc_step(nes_t *n)
{
    nes_apu_t *a = &n->apu;
    if (!a->dmc_silent) {
        if (a->dmc_shift & 1) { if (a->dmc_level <= 125) { a->dmc_level += 2; } }
        else if (a->dmc_level >= 2) { a->dmc_level -= 2; }
    }
    a->dmc_shift >>= 1;
    if (!--a->dmc_bits) {
        a->dmc_bits = 8;
        a->dmc_silent = !a->dmc_full;
        if (a->dmc_full) { a->dmc_shift = a->dmc_buffer; a->dmc_full = 0; }
    }
    if (!a->dmc_full && a->dmc_left) {
        a->dmc_buffer = rd(n, a->dmc_addr);
        a->dmc_full = 1;
        a->dmc_addr = a->dmc_addr == 0xffff ? 0x8000 : (uint16_t)(a->dmc_addr + 1);
        if (!--a->dmc_left) {
            if (a->dmc_loop) { a->dmc_addr = a->dmc_start; a->dmc_left = a->dmc_length; }
            else if (a->dmc_irq_on) { a->dmc_irq = 1; }
        }
    }
}

/* Sequencers of all channels by c CPU cycles. A silent pulse or noise is not stepped (its phase is not heard). */
static void tone_clock(nes_t *n, int32_t c)
{
    nes_apu_t *a = &n->apu;
    for (int i = 0; i < 2; i++) {
        nes_tone_t *p = &a->pulse[i];
        if (p->length && (p->count -= c) < 0) {
            int32_t period = (p->timer + 1) * 2;
            do { p->count += period; p->seq = (p->seq + 1) & 7; } while (p->count < 0);
        }
    }
    if (a->tri_length && a->tri_linear && a->tri_timer >= 2 && (a->tri_count -= c) < 0) {
        do { a->tri_count += a->tri_timer + 1; a->tri_seq = (a->tri_seq + 1) & 31; } while (a->tri_count < 0);
    }
    if (a->noise.length && (a->noise.count -= c) < 0) {
        nes_tone_t *t = &a->noise;
        do {
            uint16_t bit = (t->lfsr ^ (t->lfsr >> (t->mode ? 6 : 1))) & 1;
            t->lfsr = (uint16_t)((t->lfsr >> 1) | (bit << 14));
            t->count += t->timer;
        } while (t->count < 0);
    }
    if ((!a->dmc_silent || a->dmc_full || a->dmc_left) && (a->dmc_count -= c) < 0) {
        do { a->dmc_count += DMC_PERIOD[a->dmc_rate]; dmc_step(n); } while (a->dmc_count < 0);
    }
}

static int32_t pulse_out(const nes_tone_t *t, int second)
{
    if (!t->length || t->timer < 8 || sweep_target(t, second) > 0x7ff || !((DUTY[t->duty] >> t->seq) & 1)) { return 0; }
    return t->constant ? t->volume : t->env_decay;
}

static void sample(nes_t *n)
{
    nes_apu_t *a = &n->apu;
    int32_t noise = (!a->noise.length || (a->noise.lfsr & 1)) ? 0 : a->noise.constant ? a->noise.volume : a->noise.env_decay;
    int32_t triangle = a->tri_seq < 16 ? 15 - a->tri_seq : a->tri_seq - 16;
    a->sum += 752 * (pulse_out(&a->pulse[0], 0) + pulse_out(&a->pulse[1], 1)) + 851 * triangle + 494 * noise + 335 * a->dmc_level;
    if (++a->parts < OVERSAMPLE) { return; }
    int32_t in = a->sum * 21 / (64 * OVERSAMPLE);                     /* 100000 units = full scale 32767 */
    int32_t state = (in - a->last_in) * 256 + a->last_out - a->last_out / 256;   /* last_out = output * 256 */
    a->sum = a->parts = 0;
    a->last_in = in;
    state = state > 32767 * 256 ? 32767 * 256 : state < -32767 * 256 ? -32767 * 256 : state;
    a->last_out = state;
    int32_t out = state / 256;
    if (n->audio_count < NES_AUDIO_MAX) { n->audio[n->audio_count++] = (int16_t)out; }
}

/* Sound and frame sequencer up to the CPU cycle counter. */
static void apu_run(nes_t *n)
{
    nes_apu_t *a = &n->apu;
    int32_t todo = (int32_t)(n->cycles - a->cycles);
    uint32_t sub = a->rate * OVERSAMPLE;
    a->cycles = n->cycles;
    while (todo > 0) {
        int32_t next = FRAME_STEP[a->step], c = next - a->frame_count;
        if (c > todo) { c = todo; }
        if (sub) {
            int32_t to_sample = (int32_t)((CPU_HZ - a->phase + sub - 1) / sub);
            if (c > to_sample) { c = to_sample; }
            tone_clock(n, c);
            a->phase += (uint32_t)c * sub;
            if (a->phase >= CPU_HZ) { a->phase -= CPU_HZ; sample(n); }
        }
        a->frame_count += c;
        todo -= c;
        if (a->frame_count >= next) { frame_step(a); }
    }
}

static void apu_write(nes_t *n, uint16_t addr, uint8_t v)
{
    nes_apu_t *a = &n->apu;
    nes_tone_t *t = addr < 0x4004 ? &a->pulse[0] : addr < 0x4008 ? &a->pulse[1] : &a->noise;
    apu_run(n);
    switch (addr) {
    case 0x4000: case 0x4004: case 0x400c:
        t->duty = v >> 6; t->halt = (v >> 5) & 1; t->constant = (v >> 4) & 1; t->volume = v & 15;
        break;
    case 0x4001: case 0x4005:
        t->sweep_on = v >> 7; t->sweep_period = (v >> 4) & 7; t->sweep_negate = (v >> 3) & 1; t->sweep_shift = v & 7;
        t->sweep_reload = 1;
        break;
    case 0x4002: case 0x4006: t->timer = (uint16_t)((t->timer & 0x700) | v); break;
    case 0x4003: case 0x4007:
        t->timer = (uint16_t)((t->timer & 0xff) | ((v & 7) << 8));
        if (a->enable & (addr == 0x4003 ? 1 : 2)) { t->length = LENGTH[v >> 3]; }
        t->seq = 0;
        t->env_start = 1;
        break;
    case 0x4008: a->tri_control = v >> 7; a->tri_reload = v & 0x7f; break;
    case 0x400a: a->tri_timer = (uint16_t)((a->tri_timer & 0x700) | v); break;
    case 0x400b:
        a->tri_timer = (uint16_t)((a->tri_timer & 0xff) | ((v & 7) << 8));
        if (a->enable & 4) { a->tri_length = LENGTH[v >> 3]; }
        a->tri_reload_flag = 1;
        break;
    case 0x400e: t->mode = v >> 7; t->timer = NOISE_PERIOD[v & 15]; break;
    case 0x400f:
        if (a->enable & 8) { t->length = LENGTH[v >> 3]; }
        t->env_start = 1;
        break;
    case 0x4010:
        a->dmc_irq_on = v >> 7; a->dmc_loop = (v >> 6) & 1; a->dmc_rate = v & 15;
        if (!a->dmc_irq_on) { a->dmc_irq = 0; }
        break;
    case 0x4011: a->dmc_level = v & 0x7f; break;
    case 0x4012: a->dmc_start = (uint16_t)(0xc000 | (v << 6)); break;
    case 0x4013: a->dmc_length = (uint16_t)((v << 4) | 1); break;
    case 0x4015:
        a->enable = v & 0x1f;
        if (!(v & 1)) { a->pulse[0].length = 0; }
        if (!(v & 2)) { a->pulse[1].length = 0; }
        if (!(v & 4)) { a->tri_length = 0; }
        if (!(v & 8)) { a->noise.length = 0; }
        if (!(v & 16)) { a->dmc_left = 0; }
        else if (!a->dmc_left) { a->dmc_addr = a->dmc_start; a->dmc_left = a->dmc_length; }
        a->dmc_irq = 0;
        break;
    case 0x4017:
        a->five_step = v >> 7;
        a->irq_off = (v >> 6) & 1;
        if (a->irq_off) { a->frame_irq = 0; }
        a->frame_count = 0;
        a->step = 0;
        if (a->five_step) { quarter_frame(a); half_frame(a); }
        break;
    default: break;
    }
}

static uint8_t apu_status(nes_t *n)
{
    nes_apu_t *a = &n->apu;
    apu_run(n);
    uint8_t r = (uint8_t)((a->pulse[0].length ? 1 : 0) | (a->pulse[1].length ? 2 : 0) | (a->tri_length ? 4 : 0)
        | (a->noise.length ? 8 : 0) | (a->dmc_left ? 16 : 0) | (a->frame_irq ? 0x40 : 0) | (a->dmc_irq ? 0x80 : 0));
    a->frame_irq = 0;
    return r;
}

static void apu_reset(nes_t *n)
{
    nes_apu_t *a = &n->apu;
    uint32_t rate = a->rate;
    uint8_t *p = (uint8_t *)a;
    for (uint32_t i = 0; i < sizeof *a; i++) { p[i] = 0; }
    a->rate = rate;
    a->cycles = n->cycles;
    a->noise.lfsr = 1;
    a->noise.timer = NOISE_PERIOD[0];
    a->dmc_silent = 1;
    a->dmc_bits = 8;
    a->last_in = 851 * 15 * 21 / 64;                                  /* the resting triangle: no click at the start */
}

void nes_audio(nes_t *n, uint32_t rate)
{
    apu_run(n);
    n->apu.rate = rate;
    n->apu.phase = 0;
    n->apu.sum = n->apu.parts = 0;
}

/* ---------- CPU bus ---------- */

#ifdef NES_FLAT_BUS                  /* CPU test build: 64 KiB of plain memory, no devices */
uint8_t nes_flat[0x10000];
static uint8_t rd(nes_t *n, uint16_t addr) { (void)n; return nes_flat[addr]; }
static void wr(nes_t *n, uint16_t addr, uint8_t value) { (void)n; nes_flat[addr] = value; }
#else
static uint8_t rd(nes_t *n, uint16_t addr)
{
    if (addr < 0x2000) { return n->ram[addr & 0x7ff]; }
    if (addr >= 0x8000) { return n->prg_map[(addr >> 13) & 3][addr & 0x1fff]; }
    if (addr < 0x4000) { return reg_read(n, addr); }
    if (addr == 0x4016) {
        uint8_t bit = n->pad_strobe ? (n->pad & 1) : (n->pad_shift & 1);
        if (!n->pad_strobe) { n->pad_shift = (uint8_t)((n->pad_shift >> 1) | 0x80); }
        return (uint8_t)(0x40 | bit);
    }
    if (addr >= 0x6000) { return n->prg_ram[addr & 0x1fff]; }
    if (addr == 0x4015) { return apu_status(n); }
    return addr == 0x4017 ? 0x40 : 0;
}

static void wr(nes_t *n, uint16_t addr, uint8_t value)
{
    if (addr < 0x2000) { n->ram[addr & 0x7ff] = value; }
    else if (addr >= 0x8000) { mapper_write(n, addr, value); }
    else if (addr < 0x4000) { reg_write(n, addr, value); }
    else if (addr == 0x4014) {
        for (int i = 0; i < 256; i++) { n->oam[(uint8_t)(n->oam_addr + i)] = rd(n, (uint16_t)((value << 8) | i)); }
        n->dots -= 513 * 3;
        n->cycles += 513;
    } else if (addr == 0x4016) {
        if (n->pad_strobe && !(value & 1)) { n->pad_shift = n->pad; }
        n->pad_strobe = value & 1;
    } else if (addr < 0x4018) { apu_write(n, addr, value); }
    else if (addr >= 0x6000) { n->prg_ram[addr & 0x1fff] = value; }
}
#endif

static uint16_t rd16(nes_t *n, uint16_t addr) { return (uint16_t)(rd(n, addr) | (rd(n, (uint16_t)(addr + 1)) << 8)); }
static void push(nes_t *n, uint8_t value) { wr(n, 0x100 | n->s--, value); }
static uint8_t pop(nes_t *n) { return rd(n, 0x100 | ++n->s); }
static void nz(nes_t *n, uint8_t value) { n->p = (uint8_t)((n->p & ~(FZ | FN)) | (value ? 0 : FZ) | (value & FN)); }
static void flag(nes_t *n, uint8_t f, int on) { n->p = (uint8_t)(on ? n->p | f : n->p & ~f); }

void nes_reset(nes_t *n)
{
    n->s = 0xfd;
    n->p = FI | FU;
    n->a = n->x = n->y = 0;
    n->ctrl = n->mask = n->toggle = 0;
    n->nmi = 0;
    apu_reset(n);
    n->pc = rd16(n, 0xfffc);
}

static void adc(nes_t *n, uint8_t m)
{
    uint32_t sum = (uint32_t)n->a + m + (n->p & FC);
    flag(n, FC, sum > 0xff);
    flag(n, FV, ~(n->a ^ m) & (n->a ^ sum) & 0x80);
    n->a = (uint8_t)sum;
    nz(n, n->a);
}

static void compare(nes_t *n, uint8_t reg, uint8_t m)
{
    flag(n, FC, reg >= m);
    nz(n, (uint8_t)(reg - m));
}

static int branch(nes_t *n, int taken)
{
    int8_t rel = (int8_t)rd(n, n->pc++);
    if (!taken) { return 0; }
    uint16_t to = (uint16_t)(n->pc + rel);
    int extra = 1 + (((to ^ n->pc) & 0xff00) ? 1 : 0);
    n->pc = to;
    return extra;
}

static uint8_t shift(nes_t *n, int op, uint8_t m)
{
    uint8_t carry = n->p & FC, out;
    switch (op) {
    case 0: flag(n, FC, m & 0x80); out = (uint8_t)(m << 1); break;                      /* ASL */
    case 1: flag(n, FC, m & 0x80); out = (uint8_t)((m << 1) | carry); break;            /* ROL */
    case 2: flag(n, FC, m & 1); out = m >> 1; break;                                    /* LSR */
    default: flag(n, FC, m & 1); out = (uint8_t)((m >> 1) | (carry << 7)); break;       /* ROR */
    }
    nz(n, out);
    return out;
}

static void interrupt(nes_t *n, uint16_t vector, int brk)
{
    push(n, (uint8_t)(n->pc >> 8));
    push(n, (uint8_t)n->pc);
    push(n, (uint8_t)((n->p & ~FB) | FU | (brk ? FB : 0)));
    n->p |= FI;
    n->pc = rd16(n, vector);
}

int nes_step(nes_t *n)
{
    uint8_t op = rd(n, n->pc++), m;
    int cycles = CYCLES[op], group = op & 3, mode = (op >> 2) & 7, kind = op >> 5, cross = 0;
    uint16_t addr = 0, base;

    /* single-byte and control instructions */
    switch (op) {
    case 0x00: n->pc++; interrupt(n, 0xfffe, 1); return cycles;
    case 0x20: addr = rd16(n, n->pc); n->pc++; push(n, (uint8_t)(n->pc >> 8)); push(n, (uint8_t)n->pc); n->pc = addr; return cycles;
    case 0x40: n->p = (uint8_t)((pop(n) & ~FB) | FU); n->pc = pop(n); n->pc |= (uint16_t)(pop(n) << 8); return cycles;
    case 0x60: n->pc = pop(n); n->pc |= (uint16_t)(pop(n) << 8); n->pc++; return cycles;
    case 0x4c: n->pc = rd16(n, n->pc); return cycles;
    case 0x6c: addr = rd16(n, n->pc);
               n->pc = (uint16_t)(rd(n, addr) | (rd(n, (uint16_t)((addr & 0xff00) | ((addr + 1) & 0xff))) << 8)); return cycles;
    case 0x08: push(n, n->p | FB | FU); return cycles;
    case 0x28: n->p = (uint8_t)((pop(n) & ~FB) | FU); return cycles;
    case 0x48: push(n, n->a); return cycles;
    case 0x68: n->a = pop(n); nz(n, n->a); return cycles;
    case 0x88: nz(n, --n->y); return cycles;
    case 0xa8: n->y = n->a; nz(n, n->y); return cycles;
    case 0xc8: nz(n, ++n->y); return cycles;
    case 0xe8: nz(n, ++n->x); return cycles;
    case 0x18: n->p &= ~FC; return cycles;
    case 0x38: n->p |= FC; return cycles;
    case 0x58: n->p &= ~FI; return cycles;
    case 0x78: n->p |= FI; return cycles;
    case 0x98: n->a = n->y; nz(n, n->a); return cycles;
    case 0xb8: n->p &= ~FV; return cycles;
    case 0xd8: n->p &= ~FD; return cycles;
    case 0xf8: n->p |= FD; return cycles;
    case 0x8a: n->a = n->x; nz(n, n->a); return cycles;
    case 0x9a: n->s = n->x; return cycles;
    case 0xaa: n->x = n->a; nz(n, n->x); return cycles;
    case 0xba: n->x = n->s; nz(n, n->x); return cycles;
    case 0xca: nz(n, --n->x); return cycles;
    case 0xea: return cycles;
    case 0x0a: case 0x2a: case 0x4a: case 0x6a: n->a = shift(n, kind, n->a); return cycles;
    case 0x10: return cycles + branch(n, !(n->p & FN));
    case 0x30: return cycles + branch(n, n->p & FN);
    case 0x50: return cycles + branch(n, !(n->p & FV));
    case 0x70: return cycles + branch(n, n->p & FV);
    case 0x90: return cycles + branch(n, !(n->p & FC));
    case 0xb0: return cycles + branch(n, n->p & FC);
    case 0xd0: return cycles + branch(n, !(n->p & FZ));
    case 0xf0: return cycles + branch(n, n->p & FZ);
    default: break;
    }

    /* operand address; group 3 (unofficial) decodes like group 1 */
    if (group & 1) {
        switch (mode) {
        case 0: m = (uint8_t)(rd(n, n->pc++) + n->x); addr = (uint16_t)(rd(n, m) | (rd(n, (uint8_t)(m + 1)) << 8)); break;
        case 1: addr = rd(n, n->pc++); break;
        case 2: addr = n->pc++; break;
        case 3: addr = rd16(n, n->pc); n->pc += 2; break;
        case 4: m = rd(n, n->pc++); base = (uint16_t)(rd(n, m) | (rd(n, (uint8_t)(m + 1)) << 8));
                addr = (uint16_t)(base + n->y); cross = (addr ^ base) & 0xff00; break;
        case 5: addr = (uint8_t)(rd(n, n->pc++) + n->x); break;
        case 6: base = rd16(n, n->pc); n->pc += 2; addr = (uint16_t)(base + n->y); cross = (addr ^ base) & 0xff00; break;
        default: base = rd16(n, n->pc); n->pc += 2; addr = (uint16_t)(base + n->x); cross = (addr ^ base) & 0xff00; break;
        }
    } else {
        int by_y = group == 2 && (kind == 4 || kind == 5);            /* STX / LDX index with Y */
        switch (mode) {
        case 0: addr = n->pc++; break;
        case 1: addr = rd(n, n->pc++); break;
        case 3: addr = rd16(n, n->pc); n->pc += 2; break;
        case 5: addr = (uint8_t)(rd(n, n->pc++) + (by_y ? n->y : n->x)); break;
        case 7: base = rd16(n, n->pc); n->pc += 2; addr = (uint16_t)(base + (by_y ? n->y : n->x)); cross = (addr ^ base) & 0xff00; break;
        default: return cycles;                                       /* unofficial single-byte: no operation */
        }
    }

    if (group == 1) {
        switch (kind) {
        case 0: n->a |= rd(n, addr); nz(n, n->a); break;
        case 1: n->a &= rd(n, addr); nz(n, n->a); break;
        case 2: n->a ^= rd(n, addr); nz(n, n->a); break;
        case 3: adc(n, rd(n, addr)); break;
        case 4: if (mode != 2) { wr(n, addr, n->a); } return cycles;
        case 5: n->a = rd(n, addr); nz(n, n->a); break;
        case 6: compare(n, n->a, rd(n, addr)); break;
        default: adc(n, (uint8_t)~rd(n, addr)); break;
        }
        return cycles + (cross ? 1 : 0);
    }
    if (group == 2) {
        switch (kind) {
        case 4: if (mode != 0 && mode != 7) { wr(n, addr, n->x); } return cycles;
        case 5: n->x = rd(n, addr); nz(n, n->x); return cycles + (cross ? 1 : 0);
        case 6: if (mode == 0) { return cycles; } m = (uint8_t)(rd(n, addr) - 1); wr(n, addr, m); nz(n, m); return cycles;
        case 7: if (mode == 0) { return cycles; } m = (uint8_t)(rd(n, addr) + 1); wr(n, addr, m); nz(n, m); return cycles;
        default: if (mode == 0) { return cycles; } wr(n, addr, shift(n, kind, rd(n, addr))); return cycles;
        }
    }
    if (group == 0) {
        switch (op) {
        case 0x24: case 0x2c: m = rd(n, addr); flag(n, FZ, !(n->a & m)); n->p = (uint8_t)((n->p & 0x3f) | (m & 0xc0)); break;
        case 0x84: case 0x94: case 0x8c: wr(n, addr, n->y); break;
        case 0xa0: case 0xa4: case 0xb4: case 0xac: n->y = rd(n, addr); nz(n, n->y); break;
        case 0xbc: n->y = rd(n, addr); nz(n, n->y); cycles += cross ? 1 : 0; break;
        case 0xc0: case 0xc4: case 0xcc: compare(n, n->y, rd(n, addr)); break;
        case 0xe0: case 0xe4: case 0xec: compare(n, n->x, rd(n, addr)); break;
        default: break;                                               /* unofficial: operand skipped */
        }
    }
    return cycles;                                                    /* group 3: unofficial, operand skipped */
}

/* ---------- picture ---------- */

static void render_line(nes_t *n, int line, int draw)
{
    uint8_t bg[NES_W + 16], sprite[NES_W];
    int show_bg = n->mask & 0x08, show_sprites = n->mask & 0x10;
    for (int i = 0; i < NES_W; i++) { sprite[i] = 0; }
    if (show_bg) {
        uint16_t v = n->v, table = (n->ctrl & 0x10) ? 0x1000 : 0;
        int fine_y = (v >> 12) & 7;
        for (int tile = 0; tile < 33; tile++) {
            uint8_t id = ppu_read(n, (uint16_t)(0x2000 | (v & 0x0fff)));
            uint8_t attr = ppu_read(n, (uint16_t)(0x23c0 | (v & 0x0c00) | ((v >> 4) & 0x38) | ((v >> 2) & 7)));
            uint8_t high = (uint8_t)(((attr >> (((v >> 4) & 4) | (v & 2))) & 3) << 2);
            const uint8_t *row = n->chr_map[(table + id * 16) >> 10] + ((id * 16) & 0x3ff) + fine_y;
            uint8_t lo = row[0], hi = row[8];
            for (int b = 0; b < 8; b++) {
                uint8_t px = (uint8_t)(((lo >> (7 - b)) & 1) | (((hi >> (7 - b)) & 1) << 1));
                bg[tile * 8 + b] = px ? (uint8_t)(high | px) : 0;
            }
            if ((v & 0x1f) == 31) { v = (uint16_t)((v & ~0x1f) ^ 0x400); } else { v++; }
        }
    }
    if (show_sprites) {
        int height = (n->ctrl & 0x20) ? 16 : 8, count = 0;
        uint8_t found[8];
        for (int i = 0; i < 64; i++) {
            int row = line - (n->oam[i * 4] + 1);
            if (row < 0 || row >= height) { continue; }
            if (count == 8) { n->status |= 0x20; break; }
            found[count++] = (uint8_t)i;
        }
        while (count--) {                                             /* lower OAM index is drawn last = in front */
            const uint8_t *o = n->oam + found[count] * 4;
            int row = line - (o[0] + 1);
            uint16_t tile = o[1], table = (n->ctrl & 0x08) ? 0x1000 : 0;
            if (o[2] & 0x80) { row = height - 1 - row; }
            if (height == 16) { table = (tile & 1) ? 0x1000 : 0; tile = (uint16_t)((tile & 0xfe) + (row >> 3)); row &= 7; }
            const uint8_t *data = n->chr_map[(table + tile * 16) >> 10] + ((tile * 16) & 0x3ff) + row;
            uint8_t lo = data[0], hi = data[8];
            uint8_t info = (uint8_t)(((o[2] & 3) << 2) | ((o[2] & 0x20) ? 0x20 : 0) | (found[count] ? 0 : 0x40));
            for (int b = 0; b < 8; b++) {
                int bit = (o[2] & 0x40) ? b : 7 - b, x = o[3] + b;
                uint8_t px = (uint8_t)(((lo >> bit) & 1) | (((hi >> bit) & 1) << 1));
                if (px && x < NES_W) { sprite[x] = info | px; }
            }
        }
    }
    uint8_t *out = n->fb + line * NES_W;
    for (int x = 0; x < NES_W; x++) {
        uint8_t b = (show_bg && (x >= 8 || (n->mask & 0x02))) ? bg[x + n->fine_x] : 0;
        uint8_t s = (x >= 8 || (n->mask & 0x04)) ? sprite[x] : 0;
        uint8_t colour = n->pal[b];
        if (s) {
            if ((s & 0x40) && b && x != 255) { n->status |= 0x40; }
            if (!(b && (s & 0x20))) { colour = n->pal[0x10 | (s & 0x0f)]; }
        }
        if (draw) { out[x] = colour & 0x3f; }
    }
}

void nes_frame(nes_t *n, uint8_t pad, int draw)
{
    n->pad = pad;
    n->audio_count = 0;
    for (int line = 0; line < 262; line++) {
        int rendering = n->mask & 0x18;
        n->scanline = (int16_t)line;
        if (line < NES_H) {
            if (rendering) { n->v = line ? (uint16_t)((n->v & ~0x041f) | (n->t & 0x041f)) : n->t; }
            render_line(n, line, draw);
            if (rendering) {                                          /* next row of the picture */
                if ((n->v & 0x7000) != 0x7000) { n->v += 0x1000; }
                else {
                    uint16_t y = (n->v >> 5) & 0x1f;
                    n->v &= ~0x7000;
                    if (y == 29) { y = 0; n->v ^= 0x0800; } else if (y == 31) { y = 0; } else { y++; }
                    n->v = (uint16_t)((n->v & ~0x03e0) | (y << 5));
                }
            }
        } else if (line == 241) {
            n->status |= 0x80;
            if (n->ctrl & 0x80) { n->nmi = 1; }
        } else if (line == 261) {
            n->status &= 0x1f;
        }
        n->dots += 341;
        while (n->dots > 0) {
            int cycles;
            if (n->nmi) { n->nmi = 0; interrupt(n, 0xfffa, 0); cycles = 7; }
            else if ((n->apu.frame_irq | n->apu.dmc_irq) && !(n->p & FI)) { interrupt(n, 0xfffe, 0); cycles = 7; }
            else { cycles = nes_step(n); }
            n->dots -= cycles * 3;
            n->cycles += (uint32_t)cycles;
        }
        apu_run(n);
    }
    n->frame++;
}
