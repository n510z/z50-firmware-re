/* SPDX-License-Identifier: GPL-3.0-or-later
 * NES (Dendy) core for NKA applications: 6502, scanline PPU, pad 1, sound (two pulses, triangle, noise, DMC,
 * frame counter with its interrupt), mappers 0 (NROM), 1 (MMC1), 2 (UxROM), 3 (CNROM).
 * Plain C without libc; host-tested (tools/nka/nes/test_nes_host.py).
 */
#ifndef NKA_NES_CORE_H
#define NKA_NES_CORE_H
#include <stdint.h>

#define NES_W 256
#define NES_H 240
#define NES_AUDIO_MAX 1024           /* samples of one frame: 800 at 48 kHz */
enum { NES_A = 1, NES_B = 2, NES_SELECT = 4, NES_START = 8, NES_UP = 16, NES_DOWN = 32, NES_LEFT = 64, NES_RIGHT = 128 };

typedef struct {                     /* pulse 1, pulse 2, noise share the envelope and length fields */
    uint8_t duty, halt, constant, volume, env_start, env_div, env_decay, length;
    uint8_t sweep_on, sweep_period, sweep_negate, sweep_shift, sweep_reload, sweep_div, seq, mode;
    uint16_t timer, lfsr;
    int32_t count;                   /* CPU cycles to the next step of the sequencer */
} nes_tone_t;

typedef struct {
    nes_tone_t pulse[2], noise;
    uint8_t tri_control, tri_reload, tri_reload_flag, tri_linear, tri_length, tri_seq;
    uint16_t tri_timer;
    int32_t tri_count;
    uint8_t dmc_irq_on, dmc_loop, dmc_rate, dmc_level, dmc_buffer, dmc_full, dmc_shift, dmc_bits, dmc_silent;
    uint16_t dmc_start, dmc_addr, dmc_length, dmc_left;
    int32_t dmc_count;
    uint8_t enable, five_step, irq_off, frame_irq, dmc_irq, step;
    int32_t frame_count;             /* CPU cycles since the frame sequencer restarted */
    uint32_t rate, phase;            /* output rate (0 = sound off), sample phase in units of 1/CPU_HZ */
    uint32_t cycles;                 /* n->cycles up to which the sound is computed */
    int32_t sum, parts, last_in, last_out;
} nes_apu_t;

typedef struct {
    /* CPU */
    uint16_t pc;
    uint8_t a, x, y, s, p;
    uint8_t nmi, jam;
    int32_t dots;                    /* PPU dots the CPU is behind (3 per cycle) */
    uint32_t cycles;
    /* cartridge */
    const uint8_t *prg;
    uint8_t *chr;                    /* CHR ROM, or chr_ram */
    uint32_t prg_size, chr_size;
    uint8_t mapper, mirror;          /* mirror: 0 horizontal, 1 vertical, 2 one-screen low, 3 one-screen high, 4 four-screen */
    const uint8_t *prg_map[4];       /* 8 KiB pages of 0x8000..0xffff */
    uint8_t *chr_map[8];             /* 1 KiB pages of the pattern tables */
    uint8_t *nt_map[4];
    uint8_t mmc1_shift, mmc1_count, mmc1_ctrl, mmc1_chr0, mmc1_chr1, mmc1_prg, bank;
    /* PPU */
    uint8_t ctrl, mask, status, oam_addr, read_buffer, fine_x, toggle;
    uint16_t v, t;
    int16_t scanline;
    uint32_t frame;
    /* pad 1 */
    uint8_t pad, pad_shift, pad_strobe;
    /* sound */
    nes_apu_t apu;
    uint32_t audio_count;            /* samples of the last frame in audio[] */
    int16_t audio[NES_AUDIO_MAX];    /* mono, signed */
    /* memory */
    uint8_t ram[0x800], prg_ram[0x2000], chr_ram[0x2000], nt[0x1000], pal[32], oam[256];
    uint8_t fb[NES_W * NES_H];       /* colour numbers 0..63 */
} nes_t;

/* rom = whole iNES file. 0 ok, -1 not iNES, -2 mapper not supported, -3 size. The file must stay allocated. */
int  nes_load(nes_t *n, const uint8_t *rom, uint32_t size);
void nes_reset(nes_t *n);
/* Sound output rate in Hz, 0 = no sound is computed (the default after nes_load). */
void nes_audio(nes_t *n, uint32_t rate);
/* One video frame. pad = NES_* mask. draw = 0 skips pixel output (sprite 0 hit is still computed). */
void nes_frame(nes_t *n, uint8_t pad, int draw);
/* One CPU instruction; returns its cycles. For tests. */
int  nes_step(nes_t *n);
extern const uint8_t NES_RGB[64][3];
#endif
