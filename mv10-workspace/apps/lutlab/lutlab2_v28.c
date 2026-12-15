/* SPDX-License-Identifier: GPL-3.0-or-later
 * LUTLAB 2.8: tone curves (Log, looks, your own .cube) for the video of the Nikon Z50 C2.60.
 * NKA application (Apps line, movie mode). Nothing is written to flash; switching the camera off removes all.
 *
 * How it works (docs/11-LUT-LOG-PLUGINS-RU.md, sections 9-14):
 * the firmware loads six tables (3 channels x 2 sets) into its image processor through
 *     0x100e271e (handle, S)            S = six source pointers, 0 = leave that table alone
 * which is six calls of  0x10112a10 (handle, set, channel, source)  - a copy of 103 words into the table memory.
 * LUTLAB replaces the whole of 0x100e271e by a stub in a heap block that is never freed (a 10-byte jump at the
 * entry). The stub does what the function did, keeps a copy of the firmware's tables (the curve of the current
 * Picture Control) and gives the loader our table instead.
 *
 * Found on the camera 2026-11-15 (section 14): only processor 0 is loaded in movie mode and only table set 0
 * reaches the picture; the screen and the file get the same table. So there is nothing to choose there and the
 * TARGET of 2.0/2.1 is gone.
 *
 * 2.2:
 *   MODE: ALL PICTURE CONTROLS  - one curve whatever Picture Control is set (as before).
 *   MODE: BY PICTURE CONTROL    - a curve is BOUND to the Picture Control that is set at the moment (it is
 *         recognised by its own tone table: four knots, with a tolerance). Up to 8 bindings. After that the
 *         curves are switched in the camera's own Picture Control menu, on live view, and an unbound Picture
 *         Control stays stock.
 *   The mode, the curve and the bindings are kept in A:\LUT\LUTLAB.CFG. The first start after power-on installs
 *   the hook and loads everything again; a binding whose file is gone from the card is dropped.
 *   LIVE APPLY writes the tables at once with the firmware's own loader (only a processor that the firmware
 *   itself has loaded since the hook was installed).
 *   HOTKEYS: BACKGROUND gives the screen and the keys back to the camera and stays running: DELETE, or OK held
 *   for 0.7 s, switches OFF -> the Log curves -> the chosen curve.
 *   SAVE CAPTURE also saves the curve memory of the LCD controller (A:\LUTLAB.LCD) - the place where a
 *   "normal picture on the screen, Log in the file" can be made; its format is not known yet.
 *
 * 2.3: PICTURE CONTROL FILES. Every curve is also written as a custom Picture Control of the camera:
 *   A:\NIKON\CUSTOMPC\PICCONnn.NP3, with its name, in the layout the firmware itself writes (0x101e97ea).
 *   The camera loads them in  Manage Picture Control > Load/save > Copy to camera; after that the curve is an
 *   item of the camera's own Picture Control menu (C-1..C-9), with live view, and needs no application.
 *   Written at the first start (when PICCON01.NP3 is not there) and by WRITE PIC.CONTROL FILES.
 * 2.4: LOAD 9 INTO PIC.CONTROL does what the camera menu "Copy to camera" does, by the same firmware calls
 *   (handler 0x1047da62): C-1..C-9 = LOG10, LOG8, LOG12, NLOG, FLAT, PUNCH, FADE, CINE and the curve chosen last
 *   (GAMMA22 when none). This writes the camera's own settings (the nine custom Picture Controls).
 *   The live view window test of 2.2 is gone: the video layer was on, the camera gives no live view under its menu.
 * 2.8: COLOUR. The firmware loads the colour of a Picture Control right before the curves:
 *     0x100e279a (handle, G)    G = a record of 0xb0 bytes; G+0 = ten u16 for 0x10112960 (handle, G): the matrix
 *                               R'G'B' -> Y, Cb, Cr of the image processor (registers 0x20380b00..b10, 512 = 1.0)
 *   A second hook keeps a copy of G (and does what the function did). After the curves the matrix is written
 *   again as  C * (the firmware's matrix),  C = the colour matrix of the LUT in Y, Cb, Cr. So a 3D .cube is
 *   three curves AND a matrix: saturation, hue and channel mixing come through; what a matrix cannot say
 *   (a change of one hue only) does not.
 *   COLOR FROM LUT: ON/OFF. COLOR TEST: MONO / X2 writes a known C whatever the curve is (a check of the model
 *   on the camera: MONO must give a black-and-white picture).
 *   PREVIEW ON LIVE VIEW: the camera has its screen back, DELETE = the next LUT, DELETE held = the one before,
 *   OK held = the picture without the LUT and back.
 *   In the menu two rows of patches show the curve under the cursor: ORG = the patches, LUT = through the LUT.
 *
 * V28 (round 2, agent B6; sources: b3-lut-static REPORT-RU.md, verified against the image):
 *   FROM ZERO. The firmware builds the whole configuration of the image processor in imp_config
 *   0x100e19f2 (handle, P, init, p4), P = 53 pointers; on the camera the order of its loads is
 *   imp_applier (0x100e1a2a) -> P[0x10/11] -> G (0x100e1c9c) -> curves (0x100e1ca4) -> P[0x19]
 *   -> P[0x22] -> P[0x23..27]. V28 adds a third hook at the ENTRY of imp_config: the stub executes the
 *   displaced prologue itself, then edits P before everything, then calls 0x100e19fe (the first
 *   instruction after the prologue). (The B3 sketch put the hook on the site 0x100e1c9c, but in the
 *   image the bl stands FIRST there and a 10-byte patch would cut the next bl in half.)
 *   SET BASE A / SET BASE B: at the next job the stub keeps a copy of the fields of the Picture Control
 *   that is set: G (0xb0 by P[0x15]), the six curve tables (P[0x17]), the six applier bytes P[0]+0x26..0x2b
 *   (they go to the registers 0x203800f8..10c by 0x101111c2), the tables P[0x22] (257 u16), P[0x19]
 *   (6 x 65), P[0x23..27] (5 x 129, 1024 = 1.0), P[0x10]/P[0x11] (162/130 x 2 sets), and the mono status
 *   register 0x20380018. Put BASE A on NEUTRAL and BASE B on FLAT.
 *   FROM ZERO: ON: the chosen Picture Control does not reach the picture at all. Every job the stub puts
 *   BASE instead of its fields: the applier bytes, G = our G (the BASE one with the first matrix replaced
 *   by C x the BASE matrix, C = the colour matrix of the LUT in Y, Cb, Cr), the table slots (BASE, or
 *   identity for the five 129-point gain tables: FLAT TABLES), and writes 0 to 0x20380018 (the mono status;
 *   the firmware writer of that register is not in the image [S] - NOT VERIFIED ON THE CAMERA). The curves
 *   come through the old hook: the slot-0 curve, whatever Picture Control is set.
 *   HASSEY: the built-in film look of agent B5 (a tanh S-curve) with the matrix Nikon Z50 -> X2D
 *   (1024 = 1.0). Without FROM ZERO set the Picture Control to NEUTRAL or FLAT (the hint is in the log).
 *   ADD LUTS TO PIC.CONTROL: the hook is disarmed for the test (the camera's own C-1..C-9 must be visible),
 *   every file and curve is read back (CURVE REJECTED in the log), one probe file with the sliders 01 01
 *   (A/B against our ff/80), stale PICCON files of the older runs are blanked, and when the signature of
 *   the Picture Control never changes the log says BY PIC.CTRL NOT WORKING (SIG CONSTANT).
 *   VIEW: BOTH/FILE and DISP LUT TEST: RAMP/LOG10 - a careful experiment with the LUT of the LCD controller
 *   (the image has no reference to 0x2014a000 [S]; the format is from the SDK, the LTBLASET address on Z50
 *   is unknown - three candidates are tried one at a time). NOT VERIFIED ON THE CAMERA. VIEW FILE only says
 *   in the log: VIEW FILE: NEEDS LCD LUT.
 *   PC BIND: OFF/SLOTS - the binding of the nine slots C-1..C-9 to nine LUTs by the slot number. The old
 *   signature binding is dead (the signature never changes). A reliable observer of the chosen Picture
 *   Control was not found statically (PC_SET 0x1041e66e has no direct callers) - SLOTS is a stub with TODO.
 *   The file list takes 512 files (was 96) and the menu shows how many were found.
 */
#include <stddef.h>
#include <stdint.h>
#include "z50_text.h"
#include "lut_core_v28.h"
#include "lut_builtin.h"

#define TARGET      0x100e271eu
#define TARGET2     0x100e279au          /* (handle, G): the colour of a Picture Control */
#define IMPCFG      0x100e19f2u          /* imp_config (handle, P, init, p4) */
#define IMPCFG_GO   0x100e19ffu          /* its first instruction after the prologue (Thumb) */
#define MONO_REG    0x20380018u          /* 0 = Standard, 7 = Monochrome [K]; no firmware writer [S] */
#define MATRIX_LOADER 0x10112961u        /* (handle, ten u16) */
#define G_BYTES     0xb0u
#define LOADER      0x10112a11u          /* (handle, set, channel, source), Thumb */
#define PROCESSORS  0xc180afc4u          /* literal 0x100e2760: the processor objects at +4 and +8 */
#define PATCH_BYTES 10u
#define CELL_MAGIC  0xd0395ef0u
#define CELL_BLOCK  0xd0395ef4u
#define MAGIC_CELL  0x3854344cu          /* 'L4T8': v28, so a resident block of 2.8 is never reused */
#define MAGIC_BLOCK 0x3852344cu          /* 'L4R8' */
#define TABLES      6u
#define TABLE_WORDS 103u
#define TABLE_STEP  0x1a0u
#define BINDS       8u
#define SLOTS       (1u + BINDS)         /* slot 0 = the curve for every Picture Control, 1.. = bound curves */
#define SIG_NEAR    64                   /* tolerance of a signature value (of 29271) */
#define LOG_SIZE    0x4000u
#define LOG_KEEP    0x2000u              /* of the previous runs */
#define IO_BYTES    0x4000u
#define FILES_MAX   512u
#define FOLDER      "A:\\LUT\\"
#define NAME_BYTES  28u                  /* a file name of the card with its zero */
#define T257_WORDS  258u                    /* 257 u16 + the zero tail the loader copies */
#define T65_WORDS   66u                     /* 65 u16 + the zero tail */
#define T129_WORDS  130u                    /* 129 u16 + the zero tail; 1024 = 1.0 */
#define T162_WORDS  162u
#define T130_WORDS  130u
#define G_WORDS     (G_BYTES / 2u)
#define LTBL_CANDIDATES 3u                  /* LTBLASET candidates, tried one at a time */

typedef struct { uint16_t sig[4]; uint32_t used; } bind_t;

/* A captured BASE: the fields of the Picture Control that was set, as imp_config received them. */
typedef struct {
    uint8_t g[G_BYTES];                      /* P[0x15] */
    uint8_t applier[6];                      /* P[0]+0x26..+0x2b -> 0x203800f8..10c */
    uint16_t s[TABLES][LUT_WORDS];           /* P[0x17]: the six curve tables (206 u16 = the 103 words) */
    uint8_t s_null;                          /* bit k = that source was 0 */
    uint16_t t257[T257_WORDS];               /* P[0x22] */
    uint16_t t65[TABLES][T65_WORDS];         /* P[0x19][0..5] */
    uint16_t t129[5][T129_WORDS];            /* P[0x23..0x27] */
    uint16_t t10[2][T162_WORDS];             /* P[0x10][0] = 162, [1] = 130 (in the first words) */
    uint16_t t11[2][T162_WORDS];             /* P[0x11] */
    uint32_t mono_reg;                       /* 0x20380018 at the capture */
    uint32_t p_ptr;                          /* the P itself (diagnostics) */
} base_t;                                    /* 0x19c0 = 6592 bytes */

typedef struct {
    uint32_t magic;                      /* +0x00 */
    uint32_t mode;                       /* +0x04 0 = slot 0 for every Picture Control, 1 = by Picture Control */
    uint32_t calls;                      /* +0x08 stub: every call of the function */
    uint32_t loads[2];                   /* +0x0c stub: calls with tables, per processor */
    uint32_t handle[2];                  /* +0x14 stub: handle of each processor */
    uint32_t source[TABLES];             /* +0x1c stub: source pointers of the last call */
    uint32_t have;                       /* +0x34 stub: bit k = captured[k] holds a firmware table */
    uint32_t armed;                      /* +0x38 slot 0 holds a curve */
    uint32_t live;                       /* +0x3c LIVE APPLY */
    uint16_t sig_now[4];                 /* +0x40 stub: signature of the firmware's table 0 = the Picture Control */
    uint32_t sig_changes;                /* +0x48 stub: how often it changed */
    int32_t slot_now;                    /* +0x4c stub: the slot given at the last load, -1 = stock */
    bind_t bind[BINDS];                  /* +0x50 bind[i] belongs to slot i + 1 */
    char name[SLOTS][NAME_BYTES];        /* +0xb0 */
    uint8_t pad[0x200u - 0xb0u - SLOTS * NAME_BYTES];
    uint8_t stub[0x200];                 /* +0x200 */
    uint8_t captured[TABLES][TABLE_STEP];    /* +0x400 */
    uint8_t curve[SLOTS][3][TABLE_STEP];     /* +0xdc0 R, G, B of each slot */
    uint8_t stub2[0x180];                /* +0x39a0 the colour function */
    uint8_t stub3[0x200];                /* +0x3b20 colour_apply */
    uint8_t g[2][G_BYTES];               /* +0x3d20 stub2: the firmware's colour record, per processor */
    uint32_t g_have;                     /* +0x3e80 bit p = g[p] is filled */
    uint32_t g_calls;                    /* +0x3e84 */
    uint32_t colour;                     /* +0x3e88 1 = the colour matrices of the LUTs are used */
    uint32_t test;                       /* +0x3e8c 0, 1 = no colour, 2 = double saturation; whatever the curve is */
    uint32_t cm_used;                    /* +0x3e90 bit slot = cm[slot] holds a matrix */
    uint32_t colour_writes;              /* +0x3e94 */
    int16_t cm[SLOTS][6];                /* +0x3e98 C01 C02 C11 C12 C21 C22 of each slot, 1024 = 1.0 */
    uint32_t zero;                       /* +0x3f04 1 = FROM ZERO: the chosen Picture Control is put aside */
    uint32_t zero_flat;                  /* +0x3f08 0 = BASE tables, 1 = identity where it is defined (129 only) */
    uint32_t base_use;                   /* +0x3f0c 0 = BASE A, 1 = BASE B */
    int32_t base_pending;                /* +0x3f10 -1 = none, else the stub captures into base[] at the next job */
    uint32_t base_have;                  /* +0x3f14 bit 0 = A, bit 1 = B */
    uint32_t base_done;                  /* +0x3f18 captures completed */
    uint32_t mono_writes;                /* +0x3f1c stub: how often 0x20380018 = 0 was written */
    uint32_t zero_jobs;                  /* +0x3f20 stub: jobs edited in FROM ZERO */
    uint32_t g_zero_ready;               /* +0x3f24 g_zero holds the G of the active LUT over BASE */
    uint32_t pcbind;                     /* +0x3f28 0 = off, 1 = slots (a stub, see the menu) */
    uint32_t view;                       /* +0x3f2c 0 = BOTH, 1 = FILE (the log only) */
    uint32_t zero_reject;                /* +0x3f30 counters of the readbacks of ADD LUTS */
    uint32_t file_reject;
    uint32_t zero_capture_ok;            /* +0x3f38 what the last capture could read (see zero_edit) */
    uint8_t pad28[0x4000u - 0x3f3cu];
    uint8_t stub4[0x100];                /* +0x4000 the trampoline of imp_config */
    uint8_t stub5[0x600];                /* +0x4100 zero_edit (it is about 0x4e0) */
    uint8_t g_zero[G_BYTES];             /* +0x4300 the G of the active LUT: BASE with the matrix C x BASE */
    uint16_t ident129[5][T129_WORDS];    /* +0x43b0 identity 129: i * 1024 / 128 (1024 = 1.0) */
    base_t base[2];                      /* +0x48c4 BASE A and BASE B */
    uint32_t ptr19[TABLES];              /* +0x7c14 the cells P[0x19] points at in FROM ZERO */
    uint32_t ptr10[2];
    uint32_t ptr11[2];
    uint32_t cell257;                    /* the cell P[0x22] points at */
    uint32_t cell129[5];                 /* the cells P[0x23..27] point at */
} lut_block_t;
#define BLOCK_SIZE ((uint32_t)sizeof(lut_block_t))
_Static_assert(offsetof(lut_block_t, bind) == 0x50 && offsetof(lut_block_t, name) == 0xb0, "block layout");
_Static_assert(offsetof(lut_block_t, stub) == 0x200 && offsetof(lut_block_t, captured) == 0x400, "block layout");
_Static_assert(offsetof(lut_block_t, curve) == 0xdc0, "block layout");
_Static_assert(offsetof(lut_block_t, stub2) == 0x39a0 && offsetof(lut_block_t, g) == 0x3d20, "block layout");
_Static_assert(offsetof(lut_block_t, g_have) == 0x3e80 && offsetof(lut_block_t, cm) == 0x3e98, "block layout");
_Static_assert(offsetof(lut_block_t, zero) == 0x3f04, "block layout");
_Static_assert(offsetof(lut_block_t, stub4) == 0x4000 && offsetof(lut_block_t, stub5) == 0x4100, "block layout");
_Static_assert(offsetof(lut_block_t, g_zero) == 0x4700 && offsetof(lut_block_t, ident129) == 0x47b0, "block layout");
_Static_assert(offsetof(lut_block_t, base) == 0x4cc4, "base off");
_Static_assert(sizeof(base_t) == 0x19a8, "base_t size");
_Static_assert(offsetof(lut_block_t, ptr19) == 0x8014, "ptr19 off");
_Static_assert(offsetof(lut_block_t, cell257) == 0x803c, "cell257 off");

static const uint8_t ORIGINAL[PATCH_BYTES] = { 0x70, 0xb5, 0x0c, 0x00, 0x05, 0x46, 0x38, 0xd0, 0x23, 0x68 };
static const uint8_t ORIGINAL2[PATCH_BYTES] = { 0x70, 0xb5, 0x0c, 0x00, 0x05, 0x46, 0x3a, 0xd0, 0x30, 0xf0 };
static const uint8_t ORIGINAL3[PATCH_BYTES] = { 0x2d, 0xe9, 0xf0, 0x41, 0x0d, 0x46, 0x04, 0x46, 0x4f, 0xf0 };
static const uint8_t JUMP[6] = { 0xdf, 0xf8, 0x04, 0xf0, 0x00, 0xbf };       /* ldr.w pc, [pc, #4]; nop */

/* Signature of a tone table: four knots (inputs 368, 3584, 14336, 29184 of 32767). */
#define SIG0 40u
#define SIG1 90u
#define SIG2 132u
#define SIG3 190u

/* ---------------------------------------------------------------- the stub
 * The whole of 0x100e271e, copied into the block and run there: it must not refer to anything of this
 * application (no data, no other function), only to its arguments and to absolute addresses. */
__attribute__((section(".text.lutstub_a"), noinline, used, optimize("no-tree-loop-distribute-patterns")))
void lut_stub(uint32_t handle, const uint32_t *s)
{
    lut_block_t *b = (lut_block_t *)*(volatile uint32_t *)CELL_BLOCK;
    void (*load)(uint32_t, uint32_t, uint32_t, const void *) = (void (*)(uint32_t, uint32_t, uint32_t, const void *))LOADER;
    b->calls++;
    if (!s) { return; }
    uint32_t processor = *(const volatile uint8_t *)(handle + 4u);
    if (processor < 2u) { b->handle[processor] = handle; b->loads[processor]++; }
    for (uint32_t k = 0; k < TABLES; k++) {
        const uint32_t *source = (const uint32_t *)s[k];
        b->source[k] = (uint32_t)source;
        if (!source) { continue; }
        if ((uint32_t)source - (uint32_t)b >= sizeof *b) {            /* a table of the firmware, not one of ours */
            const uint16_t *t = (const uint16_t *)(const void *)source;
            uint32_t *copy = (uint32_t *)(void *)b->captured[k];
            int32_t slot = -1;
            for (uint32_t i = 0; i < TABLE_WORDS; i++) { copy[i] = source[i]; }
            b->have |= 1u << k;
            if (b->zero) {
                if (b->armed) { slot = 0; }                               /* FROM ZERO: the slot-0 curve, whatever PC */
            } else if (!b->mode) {
                if (b->armed) { slot = 0; }
            } else {
                for (uint32_t i = 0; i < BINDS; i++) {
                    const bind_t *n = &b->bind[i];
                    int32_t d0 = (int32_t)t[SIG0] - n->sig[0], d1 = (int32_t)t[SIG1] - n->sig[1];
                    int32_t d2 = (int32_t)t[SIG2] - n->sig[2], d3 = (int32_t)t[SIG3] - n->sig[3];
                    if (n->used && d0 >= -SIG_NEAR && d0 <= SIG_NEAR && d1 >= -SIG_NEAR && d1 <= SIG_NEAR
                        && d2 >= -SIG_NEAR && d2 <= SIG_NEAR && d3 >= -SIG_NEAR && d3 <= SIG_NEAR) { slot = (int32_t)i + 1; }
                }
            }
            if (k == 0) {
                if (b->sig_now[0] != t[SIG0] || b->sig_now[1] != t[SIG1] || b->sig_now[2] != t[SIG2] || b->sig_now[3] != t[SIG3]) {
                    b->sig_changes++;
                }
                b->sig_now[0] = t[SIG0]; b->sig_now[1] = t[SIG1]; b->sig_now[2] = t[SIG2]; b->sig_now[3] = t[SIG3];
                b->slot_now = slot;
            }
            if (slot >= 0) { source = (const uint32_t *)(const void *)b->curve[slot][k >> 1]; }
        }
        load(handle, k & 1u, k >> 1, source);
    }
    if (b->test || (b->colour && b->cm_used)) {                      /* the matrix again, with the colour of the LUT */
        ((void (*)(lut_block_t *, uint32_t, int32_t))((uint32_t)b->stub3 | 1u))(b, handle, b->slot_now);
    }
}

/* The whole of 0x100e279a: eleven loaders of the parts of G and one of its last byte. Keeps a copy of G. */
__attribute__((section(".text.lutstub_c"), noinline, used, optimize("no-tree-loop-distribute-patterns")))
void colour_stub(uint32_t handle, const uint8_t *g)
{
    typedef void (*part_t)(uint32_t, const void *);
    lut_block_t *b = (lut_block_t *)*(volatile uint32_t *)CELL_BLOCK;
    b->g_calls++;
    if (!g) { return; }
    uint32_t processor = *(const volatile uint8_t *)(handle + 4u);
    if (processor < 2u && (uint32_t)g - (uint32_t)b >= sizeof *b) {     /* not our own g_zero */
        uint8_t *copy = b->g[processor];
        for (uint32_t i = 0; i < G_BYTES; i++) { copy[i] = g[i]; }
        b->g_have |= 1u << processor;
    }
    ((part_t)0x10112961u)(handle, g);
    ((part_t)0x10112c93u)(handle, g + 0x14);
    ((part_t)0x101129e7u)(handle, g + 0x26);
    ((part_t)0x10112dbfu)(handle, g + 0x2e);
    ((part_t)0x10112bd5u)(handle, g + 0x36);
    ((part_t)0x10112a43u)(handle, g + 0x3c);
    ((part_t)0x10112ac7u)(handle, g + 0x54);
    ((part_t)0x10112cf9u)(handle, g + 0x78);
    ((part_t)0x10112e15u)(handle, g + 0x88);
    ((part_t)0x10112ea9u)(handle, g + 0x9a);
    ((part_t)0x10112f13u)(handle, g + 0x9e);
    ((void (*)(uint32_t, uint32_t))0x10112e7du)(handle, g[0xae]);
}

/* The matrix of processor `handle`: C * the firmware's one for the slot (or for the test), else the firmware's.
 * G+0: u16[0..2] = the Y row, [3..5] = Cb, [6..8] = Cr (12 bits, signed), [9] kept. Runs in the block. */
__attribute__((section(".text.lutstub_e"), noinline, used, optimize("no-tree-loop-distribute-patterns")))
void colour_apply(lut_block_t *b, uint32_t handle, int32_t slot)
{
    void (*load)(uint32_t, const void *) = (void (*)(uint32_t, const void *))MATRIX_LOADER;
    uint32_t processor = *(const volatile uint8_t *)(handle + 4u);
    if (processor >= 2u || !((b->g_have >> processor) & 1u)) { return; }
    if (b->zero && b->g_zero_ready) {                                   /* FROM ZERO: our G is already C x BASE */
        load(handle, b->g_zero);
        return;
    }
    const uint16_t *s = (const uint16_t *)(const void *)b->g[processor];
    int32_t c0, c1, c2, c3, c4, c5, v[9];
    uint16_t m[10];
    if (b->test) {
        c0 = c1 = c3 = c4 = 0;
        c2 = c5 = b->test == 1u ? 0 : 2048;
    } else if (b->colour && slot >= 0 && ((b->cm_used >> slot) & 1u)) {
        const int16_t *c = b->cm[slot];
        c0 = c[0]; c1 = c[1]; c2 = c[2]; c3 = c[3]; c4 = c[4]; c5 = c[5];
    } else {
        load(handle, s);
        return;
    }
    for (uint32_t i = 0; i < 9u; i++) {
        int32_t x = s[i] & 0xfff;
        v[i] = x & 0x800 ? x - 0x1000 : x;
    }
    for (uint32_t i = 0; i < 3u; i++) {
        int32_t y = v[i] + ((c0 * v[3u + i] + c1 * v[6u + i] + 512) >> 10);
        int32_t cb = (c2 * v[3u + i] + c3 * v[6u + i] + 512) >> 10;
        int32_t cr = (c4 * v[3u + i] + c5 * v[6u + i] + 512) >> 10;
        y = y < -2047 ? -2047 : y > 2047 ? 2047 : y;
        cb = cb < -2047 ? -2047 : cb > 2047 ? 2047 : cb;
        cr = cr < -2047 ? -2047 : cr > 2047 ? 2047 : cr;
        m[i] = (uint16_t)(y & 0xfff); m[3u + i] = (uint16_t)(cb & 0xfff); m[6u + i] = (uint16_t)(cr & 0xfff);
    }
    m[9] = s[9];
    load(handle, m);
    b->colour_writes++;
}

/* ---------------------------------------------------------------- the FROM ZERO hook
 * The entry of imp_config 0x100e19f2, replaced by a jump into the block. The displaced prologue is
 *     push.w {r4, r5, r6, r7, lr}; mov r5, r1; mov r4, r0; mov.w r7, #0
 * (bytes 2d e9 f0 41 0d 46 04 46 4f f0 00 07, verified against the image). The trampoline executes it,
 * lets zero_edit change P (it may clobber r0-r3, r12 - the call below sets r0-r3 again), then calls the
 * first instruction of imp_config after the prologue: imp_config runs and comes back through the call. */
void zero_edit(uint32_t handle, uint32_t *P);
__attribute__((naked, section(".text.lutstub_g"), noinline, used))
void imp_trampoline(void)
{
    /* The whole trampoline is naked assembler: the compiler may use r7 as a frame pointer, and the
     * displaced prologue itself puts the arguments of imp_config into r4/r5/r7. ip = the continuation
     * address 0x100e19ff (Thumb), the arguments r0-r3 are restored for imp_config. */
                    __asm__ volatile(                     "push {r4, r5, r6, r7, r8, r10, r11, lr}\n"
                     "mov r10, r2\n"
                     "mov r11, r3\n"
                     "mov r4, r0\n"
                     "mov r5, r1\n"
                     "mov.w r7, #0\n"
                     "adr ip, Lresume\n"
                     "adds ip, #1\n"
                     "push {ip}\n"
                     "push {r4, r5, r6, r7, r8}\n"
                     "movw r6, #0x5ef4\n"
                     "movt r6, #0xd039\n"
                     "ldr r6, [r6]\n"
                     "add.w r6, r6, #0x4100\n"
                     "adds r6, #1\n"
                     "mov r0, r4\n"
                     "mov r1, r5\n"
                     "blx r6\n"
                     "mov r0, r4\n"
                     "mov r1, r5\n"
                     "mov r2, r10\n"
                     "mov r3, r11\n"
                     "movw ip, #0x19ff\n"
                     "movt ip, #0x100e\n"
                     "bx ip\n"
                     "Lresume:\n"
                     "pop {r4, r5, r6, r7, r8, r10, r11, lr}\n"
                     "bx lr\n");
}

/* P of this job: capture the fields of the Picture Control that is set (SET BASE A/B), and in FROM ZERO put
 * the BASE of the chosen slot in place of them and write 0 to the mono status register. Runs in the task of
 * imp_config, before every load of this job (imp_applier is its first call). */
__attribute__((section(".text.lutstub_i"), noinline, used, optimize("no-tree-loop-distribute-patterns")))
void zero_edit(uint32_t handle, uint32_t *P)
{
    lut_block_t *b = (lut_block_t *)*(volatile uint32_t *)CELL_BLOCK;
    (void)handle;
    if (!b || !P) { return; }
    const uint8_t *ap = (const uint8_t *)(const void *)P[0];
    const uint8_t *g = (const uint8_t *)(const void *)P[0x15];
    const uint32_t *s = (const uint32_t *)(const void *)P[0x17];
    const uint32_t *s19 = (const uint32_t *)(const void *)P[0x19];
    const uint32_t *s10 = (const uint32_t *)(const void *)P[0x10];
    const uint32_t *s11 = (const uint32_t *)(const void *)P[0x11];
    if (b->base_pending >= 0 && b->base_pending <= 1) {                 /* SET BASE A/B: keep what the PC has */
        base_t *to = &b->base[b->base_pending];
        uint32_t ok = 0;
        {                                                                /* no library in the stub */
            uint16_t *z = (uint16_t *)(void *)to;
            for (uint32_t i = 0; i < sizeof *to / 2u; i++) { z[i] = 0; }
        }
        if (g && (uint32_t)g - (uint32_t)b >= sizeof *b) {
            for (uint32_t i = 0; i < G_BYTES; i++) { to->g[i] = g[i]; }
            ok |= 1u;
        }
        if (ap && (uint32_t)ap - (uint32_t)b >= sizeof *b) {
            for (uint32_t i = 0; i < 6u; i++) { to->applier[i] = ap[0x26u + i]; }
            ok |= 2u;
        }
        if (s && (uint32_t)s - (uint32_t)b >= sizeof *b) {
            for (uint32_t k = 0; k < TABLES; k++) {
                const uint16_t *t = (const uint16_t *)(const void *)s[k];
                if (!t || (uint32_t)t - (uint32_t)b < sizeof *b) { to->s_null |= (uint8_t)(1u << k); continue; }
                for (uint32_t i = 0; i < LUT_WORDS; i++) { to->s[k][i] = t[i]; }
            }
            ok |= 4u;
        }
        if (P[0x22] && (uint32_t)P[0x22] - (uint32_t)b >= sizeof *b) {    /* P[0x22] -> a cell with the pointer */
            const uint32_t *cell = (const uint32_t *)(const void *)P[0x22];
            const uint16_t *t = (const uint16_t *)(const void *)cell[0];
            if (t && (uint32_t)t - (uint32_t)b >= sizeof *b) {
                for (uint32_t i = 0; i < T257_WORDS; i++) { to->t257[i] = t[i]; }
                ok |= 8u;
            }
        }
        if (s19 && (uint32_t)s19 - (uint32_t)b >= sizeof *b) {            /* P[0x19] -> six table pointers */
            for (uint32_t k = 0; k < TABLES; k++) {
                const uint16_t *t = (const uint16_t *)(const void *)s19[k];
                if (!t || (uint32_t)t - (uint32_t)b < sizeof *b) { continue; }
                for (uint32_t i = 0; i < T65_WORDS; i++) { to->t65[k][i] = t[i]; }
            }
            ok |= 16u;
        }
        for (uint32_t k = 0; k < 5u; k++) {                               /* P[0x23..27] -> one cell each */
            const uint32_t *cell = (const uint32_t *)(const void *)P[0x23u + k];
            if (!cell || (uint32_t)cell - (uint32_t)b < sizeof *b) { continue; }
            const uint16_t *t = (const uint16_t *)(const void *)cell[0];
            if (!t || (uint32_t)t - (uint32_t)b < sizeof *b) { continue; }
            for (uint32_t i = 0; i < T129_WORDS; i++) { to->t129[k][i] = t[i]; }
            ok |= 32u;
        }
        for (uint32_t w = 0; w < 2u; w++) {
            const uint32_t *sw = w ? s11 : s10;
            uint16_t (*tw)[T162_WORDS] = w ? to->t11 : to->t10;
            if (!sw || (uint32_t)sw - (uint32_t)b < sizeof *b) { continue; }
            const uint16_t *t0 = (const uint16_t *)(const void *)sw[0];
            const uint16_t *t1 = (const uint16_t *)(const void *)sw[1];
            if (t0 && (uint32_t)t0 - (uint32_t)b >= sizeof *b) {
                for (uint32_t i = 0; i < T162_WORDS; i++) { tw[0][i] = t0[i]; }
            }
            if (t1 && (uint32_t)t1 - (uint32_t)b >= sizeof *b) {
                for (uint32_t i = 0; i < T130_WORDS; i++) { tw[1][i] = t1[i]; }
            }
            ok |= 64u;
        }
        to->mono_reg = *(const volatile uint32_t *)MONO_REG;
        to->p_ptr = (uint32_t)P;
        b->base_have |= 1u << b->base_pending;
        b->base_pending = -1;
        b->base_done++;
        b->zero_capture_ok = ok;
        return;                                                          /* this job stays stock */
    }
    if (!b->zero || !((b->base_have >> b->base_use) & 1u)) { return; }
    const base_t *from = &b->base[b->base_use];
    b->zero_jobs++;
    if (ap && (uint32_t)ap - (uint32_t)b >= sizeof *b) {
        for (uint32_t i = 0; i < 6u; i++) { ((uint8_t *)(void *)ap)[0x26u + i] = from->applier[i]; }
    }
    if (b->g_zero_ready && g && (uint32_t)g - (uint32_t)b >= sizeof *b) { P[0x15] = (uint32_t)b->g_zero; }
    if (P[0x22] && (uint32_t)P[0x22] - (uint32_t)b >= sizeof *b) {      /* the cells of the P slots */
        b->cell257 = (uint32_t)from->t257;
        P[0x22] = (uint32_t)&b->cell257;
    }
    if (s19 && (uint32_t)s19 - (uint32_t)b >= sizeof *b) {
        for (uint32_t k = 0; k < TABLES; k++) { b->ptr19[k] = (uint32_t)from->t65[k]; }
        P[0x19] = (uint32_t)b->ptr19;
    }
    for (uint32_t k = 0; k < 5u; k++) {
        uint32_t was = P[0x23u + k];
        if (!was || (uint32_t)was - (uint32_t)b < sizeof *b) { continue; }
        b->cell129[k] = b->zero_flat ? (uint32_t)b->ident129[k] : (uint32_t)from->t129[k];
        P[0x23u + k] = (uint32_t)&b->cell129[k];
    }
    if (s10 && (uint32_t)s10 - (uint32_t)b >= sizeof *b) {
        b->ptr10[0] = (uint32_t)from->t10[0]; b->ptr10[1] = (uint32_t)from->t10[1];
        P[0x10] = (uint32_t)b->ptr10;
    }
    if (s11 && (uint32_t)s11 - (uint32_t)b >= sizeof *b) {
        b->ptr11[0] = (uint32_t)from->t11[0]; b->ptr11[1] = (uint32_t)from->t11[1];
        P[0x11] = (uint32_t)b->ptr11;
    }
    *(volatile uint32_t *)MONO_REG = 0;                                  /* NOT VERIFIED ON THE CAMERA */
    b->mono_writes++;
}

static const app_api_t *volatile services;
static char log_text[LOG_SIZE];
static uint32_t log_used;
static uint32_t ink, paper, mark, dim, green;

static char *put_s(char *o, const char *s) { while (*s) { *o++ = *s++; } *o = 0; return o; }
static char *put_d(char *o, uint32_t v)
{
    char t[12];
    uint32_t n = 0;
    do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (n) { *o++ = t[--n]; }
    *o = 0;
    return o;
}
static char *put_xn(char *o, uint32_t v, int digits)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (int i = digits - 1; i >= 0; i--) { *o++ = HEX[(v >> (i * 4)) & 15u]; }
    *o = 0;
    return o;
}
static char *put_x(char *o, uint32_t v) { return put_xn(o, v, 8); }
static char *put_n(char *o, const char *s, uint32_t room)
{
    uint32_t i = 0;
    for (; i + 1u < room && s[i]; i++) { o[i] = s[i]; }
    o[i] = 0;
    return o + i;
}
static int equal(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}
static void log_line(const char *s)
{
    if (log_used > LOG_SIZE - 200u) {                                 /* full: the newer half stays */
        uint32_t from = log_used / 2u;
        while (from < log_used && log_text[from - 1u] != '\n') { from++; }
        for (uint32_t i = from; i < log_used; i++) { log_text[i - from] = log_text[i]; }
        log_used -= from;
    }
    while (*s && log_used < LOG_SIZE - 3u) { log_text[log_used++] = *s++; }
    log_text[log_used++] = '\r'; log_text[log_used++] = '\n';
}
static void log_save(void) { z50_save(services, "A:\\LUTLAB.TXT", log_text, log_used); }
static void log_value(const char *name, uint32_t v) { char b[64]; put_x(put_s(put_s(b, name), " "), v); log_line(b); }
static void log_two(const char *a, const char *b) { char t[96]; put_n(put_s(t, a), b, 56); log_line(t); }

/* ---------------------------------------------------------------- the hook */
/* Writable view of a code address: its physical address when that is mapped to itself as a writable section. */
static int section_writable(uint32_t l1) { return (l1 & 0x40003u) == 2u && !(l1 & 0x8000u) && (l1 & 0xc00u); }
static volatile uint8_t *code_view(uint32_t va)
{
    uint32_t ttbr0, ttbcr;
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 0" : "=r"(ttbr0));
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 2" : "=r"(ttbcr));
    if (ttbcr & 7u) { return 0; }
    const volatile uint32_t *root = (const volatile uint32_t *)(ttbr0 & 0xffffc000u);
    uint32_t l1 = root[va >> 20];
    if ((l1 & 0x40003u) != 2u) { return 0; }
    uint32_t pa = (l1 & 0xfff00000u) | (va & 0x000fffffu);
    uint32_t id = root[pa >> 20];
    if (section_writable(id) && (id & 0xfff00000u) == (pa & 0xfff00000u)) { return (volatile uint8_t *)pa; }
    return section_writable(l1) ? (volatile uint8_t *)va : 0;
}
static void code_sync(volatile uint8_t *view, uint32_t length)
{
    services->cache_clean((void *)(uintptr_t)view, length);
    __asm__ volatile("dsb\n"
                     "mcr p15, 0, %0, c7, c1, 0\n"            /* ICIALLUIS: every core refetches */
                     "mcr p15, 0, %0, c7, c1, 6\n"            /* BPIALLIS */
                     "dsb\n"
                     "isb\n" : : "r"(0) : "memory");
}
static int same(const volatile uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; i++) { if (a[i] != b[i]) { return 0; } }
    return 1;
}
static void patch_to(uint32_t entry, uint8_t out[PATCH_BYTES])
{
    for (uint32_t i = 0; i < 6u; i++) { out[i] = JUMP[i]; }          /* the literal is at +6 */
    out[6] = (uint8_t)entry; out[7] = (uint8_t)(entry >> 8); out[8] = (uint8_t)(entry >> 16); out[9] = (uint8_t)(entry >> 24);
}
static void patch_bytes(const lut_block_t *block, uint8_t out[PATCH_BYTES]) { patch_to((uint32_t)block->stub | 1u, out); }
/* The first n bytes of a function, for the resident block (see install). */
static void copy_stub(uint8_t *to, const void *fn, uint32_t n)
{
    const uint8_t *code = (const uint8_t *)((uint32_t)fn & ~1u);
    for (uint32_t i = 0; i < n; i++) { to[i] = code[i]; }
}
static int heap_pointer(uint32_t p) { return p >= 0xc0000000u && p < 0xd0000000u && !(p & 3u); }

/* The resident block of an earlier run, 0 when there is none (the cells hold garbage after power-on). */
static lut_block_t *resident(void)
{
    if (*(volatile uint32_t *)CELL_MAGIC != MAGIC_CELL) { return 0; }
    uint32_t p = *(volatile uint32_t *)CELL_BLOCK;
    if (!heap_pointer(p)) { return 0; }
    lut_block_t *block = (lut_block_t *)p;
    return block->magic == MAGIC_BLOCK ? block : 0;
}
static int stock_code(void) { return same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES); }
static int jump_code(void) { return same((const volatile uint8_t *)TARGET, JUMP, sizeof JUMP); }
static int hooked(const lut_block_t *block)
{
    uint8_t want[PATCH_BYTES];
    if (!block) { return 0; }
    patch_bytes(block, want);
    return same((const volatile uint8_t *)TARGET, want, PATCH_BYTES);
}
static int colour_stock(void) { return same((const volatile uint8_t *)TARGET2, ORIGINAL2, PATCH_BYTES); }
static int colour_hooked(const lut_block_t *block)
{
    uint8_t want[PATCH_BYTES];
    if (!block) { return 0; }
    patch_to((uint32_t)block->stub2 | 1u, want);
    return same((const volatile uint8_t *)TARGET2, want, PATCH_BYTES);
}
static int impcfg_stock(void) { return same((const volatile uint8_t *)IMPCFG, ORIGINAL3, PATCH_BYTES); }
static int impcfg_hooked(const lut_block_t *block)
{
    uint8_t want[PATCH_BYTES];
    if (!block) { return 0; }
    patch_to((uint32_t)block->stub4 | 1u, want);
    return same((const volatile uint8_t *)IMPCFG, want, PATCH_BYTES);
}
static void code_write(volatile uint8_t *view, const uint8_t *bytes)
{
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(cpsr));
    for (uint32_t i = PATCH_BYTES; i-- > 4u;) { view[i] = bytes[i]; }       /* the literal first, the jump last */
    for (uint32_t i = 0; i < 4u; i++) { view[i] = bytes[i]; }
    code_sync(view, PATCH_BYTES);
    if (!(cpsr & 0x80u)) { __asm__ volatile("cpsie i"); }
}

static lut_block_t *install(void)
{
    volatile uint8_t *view = code_view(TARGET), *view2 = code_view(TARGET2), *view3 = code_view(IMPCFG);
    log_value("CODE VIEW", (uint32_t)view);
    if (!view || !view3) { log_line("INSTALL REFUSED: NO WRITABLE MAPPING OF THE CODE"); return 0; }
    {                                                                    /* a hook of an older LUTLAB: stock bytes back */
        uint8_t have[PATCH_BYTES];
        for (uint32_t i = 0; i < PATCH_BYTES; i++) { have[i] = view[i]; }
        if (!same((const volatile uint8_t *)TARGET, ORIGINAL, PATCH_BYTES) && same((const volatile uint8_t *)TARGET, JUMP, sizeof JUMP)) {
            code_write(view, ORIGINAL);
            log_line("AN OLD HOOK AT 100E271E WAS REPLACED BY THE STOCK BYTES");
        }
        if (view2 && !colour_stock() && same((const volatile uint8_t *)TARGET2, JUMP, sizeof JUMP)) {
            code_write(view2, ORIGINAL2);
            log_line("AN OLD HOOK AT 100E279A WAS REPLACED BY THE STOCK BYTES");
        }
        if (!impcfg_stock() && same((const volatile uint8_t *)IMPCFG, JUMP, sizeof JUMP)) {
            code_write(view3, ORIGINAL3);
            log_line("AN OLD HOOK AT 100E19F2 WAS REPLACED BY THE STOCK BYTES");
        }
        (void)have;
    }
    if (!stock_code() || !same(view, ORIGINAL, PATCH_BYTES)) {
        log_line("INSTALL REFUSED: THE 10 BYTES AT 100E271E ARE NOT THE STOCK ONES");
        return 0;
    }
    if (!impcfg_stock() || !same(view3, ORIGINAL3, PATCH_BYTES)) {
        log_line("INSTALL REFUSED: THE 10 BYTES AT 100E19F2 ARE NOT THE STOCK ONES");
        return 0;
    }
    lut_block_t *block = resident();
    if (!block) {
        /* The whole fields are copied: the bytes of the neighbouring functions in the image are dead, the
         * stub never runs past its own code. The sizes of the functions themselves are not measured: the
         * order of two functions inside one section is not guaranteed by the compiler. */
        block = services->malloc(BLOCK_SIZE, 0);
        if (!block || !heap_pointer((uint32_t)block)) { log_value("INSTALL REFUSED: NO MEMORY FOR", BLOCK_SIZE); return 0; }
        services->bzero(block, BLOCK_SIZE);
        copy_stub(block->stub, lut_stub, sizeof block->stub);
        copy_stub(block->stub2, colour_stub, sizeof block->stub2);
        copy_stub(block->stub3, colour_apply, sizeof block->stub3);
        copy_stub(block->stub4, imp_trampoline, sizeof block->stub4);
        copy_stub(block->stub5, zero_edit, sizeof block->stub5);
        for (uint32_t k = 0; k < 5u; k++) {                                              /* identity 129: 1024 = 1.0 */
            for (uint32_t i = 0; i < T129_WORDS - 1u; i++) { block->ident129[k][i] = (uint16_t)(i * 1024u / 128u); }
            block->ident129[k][T129_WORDS - 1u] = 0;
        }
        block->colour = 1;
        block->live = 1;
        block->slot_now = -1;
        block->base_pending = -1;
        block->magic = MAGIC_BLOCK;
        *(volatile uint32_t *)CELL_BLOCK = (uint32_t)block;
        *(volatile uint32_t *)CELL_MAGIC = MAGIC_CELL;
    }
    services->cache_clean(block, BLOCK_SIZE);
    code_sync((volatile uint8_t *)block->stub, sizeof block->stub);
    code_sync((volatile uint8_t *)block->stub2, sizeof block->stub2 + sizeof block->stub3);
    code_sync((volatile uint8_t *)block->stub4, sizeof block->stub4 + sizeof block->stub5);
    uint8_t patch[PATCH_BYTES];
    if (colour_stock() && same(view2, ORIGINAL2, PATCH_BYTES)) {          /* the colour first: it changes nothing */
        patch_to((uint32_t)block->stub2 | 1u, patch);
        code_write(view2, patch);
    }
    log_line(colour_hooked(block) ? "INSTALLED: COLOUR HOOK AT 100E279A" : "NO COLOUR HOOK: THE BYTES AT 100E279A ARE NOT THE STOCK ONES");
    if (impcfg_stock()) {                                                /* then imp_config: it changes nothing while FROM ZERO is off */
        patch_to((uint32_t)block->stub4 | 1u, patch);
        code_write(view3, patch);
    }
    log_line(impcfg_hooked(block) ? "INSTALLED: IMPCONFIG HOOK AT 100E19F2" : "NO IMPCONFIG HOOK: READ-BACK DIFFERS");
    patch_bytes(block, patch);
    code_write(view, patch);
    log_value("BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "INSTALLED: HOOK AT 100E271E" : "INSTALL FAILED: READ-BACK DIFFERS");
    return hooked(block) ? block : 0;
}

/* Stock bytes back. Also removes the hook of an older LUTLAB (the same jump to another block). */
static int uninstall(void)
{
    volatile uint8_t *view = code_view(TARGET), *view2 = code_view(TARGET2), *view3 = code_view(IMPCFG);
    if (view2 && same((const volatile uint8_t *)TARGET2, JUMP, sizeof JUMP)) {
        code_write(view2, ORIGINAL2);
        log_line(colour_stock() ? "REMOVED: COLOUR HOOK" : "COLOUR HOOK: READ-BACK DIFFERS");
    }
    if (view3 && same((const volatile uint8_t *)IMPCFG, JUMP, sizeof JUMP)) {
        code_write(view3, ORIGINAL3);
        log_line(impcfg_stock() ? "REMOVED: IMPCONFIG HOOK" : "IMPCONFIG HOOK: READ-BACK DIFFERS");
    }
    if (!view || !jump_code()) { log_line("REMOVE: NO HOOK"); return 0; }
    code_write(view, ORIGINAL);
    log_line(stock_code() ? "REMOVED: STOCK BYTES BACK" : "REMOVE FAILED: READ-BACK DIFFERS");
    return stock_code();
}

/* ---------------------------------------------------------------- curves */
static uint16_t work[3][LUT_WORDS];      /* the curve being prepared: R, G, B */
static cube_t cube;
static uint8_t *io;                      /* heap buffer for the card */
static lut_block_t *block;
static int16_t work_rgb[9];              /* the colour matrix of the curve in work[] (R'G'B', 1024 = 1.0) */
static int work_colour;                  /* 0 = that curve has none */
static uint32_t menu_colour = 1;         /* COLOR FROM LUT while there is no block */
static uint32_t menu_zero, menu_flat, menu_base_use, menu_pcbind, menu_view, menu_ramp;
static uint32_t colour_now(void) { return block ? block->colour : menu_colour; }
static uint32_t zero_now(void) { return block ? block->zero : menu_zero; }
static uint32_t flat_now(void) { return block ? block->zero_flat : menu_flat; }
static uint32_t base_use_now(void) { return block ? block->base_use : menu_base_use; }
static uint32_t pcbind_now(void) { return block ? block->pcbind : menu_pcbind; }
static uint32_t view_now(void) { return block ? block->view : menu_view; }

/* ---------------- HASSEY, the built-in film look of agent B5 (round 2) ---------------- */
#define HASSEY_INDEX BUILTIN_COUNT            /* the row after the 16 of lut_builtin.h */
#define BUILTIN28   (BUILTIN_COUNT + 1u)
static const uint16_t HASSEY_CURVE[LUT_KNOTS] = {
      887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,
      887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,   887,
      888,   888,   888,   889,   889,   890,   891,   893,   894,   896,   899,   901,   904,   908,   911,   915,
      920,   925,   931,   937,   943,   950,   958,   966,   975,   984,   994,  1005,  1016,  1040,  1068,  1098,
     1132,  1168,  1208,  1252,  1299,  1349,  1404,  1462,  1524,  1591,  1661,  1736,  1814,  1985,  2173,  2379,
     2603,  2844,  3104,  3381,  3675,  3986,  4313,  4655,  5012,  5383,  5766,  6162,  6567,  7406,  8274,  9161,
    10059, 10958, 11852, 12732, 13594, 14432, 15242, 16022, 16769, 17482, 18160, 18802, 19411, 19985, 20526, 21035,
    21514, 21963, 22385, 22780, 23151, 23498, 23824, 24129, 24415, 24683, 24934, 25169, 25390, 25598, 25792, 25975,
    26147, 26309, 26461, 26604, 26739, 26866, 26986, 27099, 27206, 27307, 27402, 27492, 27577, 27658, 27735, 27807,
    27876, 27942, 28004, 28063, 28119, 28172, 28223, 28271, 28317, 28361, 28403, 28443, 28481, 28518, 28553, 28586,
    28618, 28648, 28678, 28706, 28732, 28758, 28783, 28806, 28829, 28851, 28872, 28892, 28911, 28930, 28947, 28965,
    28981, 28997, 29013, 29027, 29042, 29055, 29069, 29081, 29094, 29106, 29117, 29128, 29139, 29150, 29160, 29169,
    29179, 29188, 29197, 29205, 29213, 29221, 29229, 29237, 29244, 29251, 29258, 29265, 29271 };
/* Nikon Z50 -> Hasselblad X2D (DNG ColorMatrix1 of rawspeed cameras.xml, grey normalized), rows R, G, B. */
static const int16_t HASSEY_M[9] = { 926, 116, -18, 31, 943, 50, 44, 3, 977 };

/* The screen tables for DISP LUT TEST: LOG10 (agent B5, screen-log-tables.json): 33 points of the LOG10
 * view over the stock screen, scale 0..1023 (u16 = the value << 6). EXPERIMENT, not verified on the camera. */
static const uint16_t SCREEN_LOG10_33[33] = { 0, 28, 40, 52, 60, 72, 84, 92, 104, 120, 132, 148, 164, 184, 204, 228,
    252, 276, 304, 336, 372, 412, 456, 504, 556, 612, 676, 744, 808, 868, 924, 972, 1020 };
static const uint16_t SCREEN_LOG12_33[33] = { 0, 16, 24, 32, 36, 44, 52, 60, 68, 76, 88, 100, 112, 128, 144, 164,
    184, 204, 232, 260, 296, 332, 372, 420, 476, 532, 600, 676, 756, 832, 904, 964, 1020 };
#define LTBL_CAND { 0x20142100u, 0x20144604u, 0x20144770u }   /* LTBLASET candidates, one at a time [S b3] */

/* Our G for FROM ZERO: the G of the BASE with the first matrix replaced by C x the BASE one. Runs in our
 * task on the data of the block (not in the stub). */
static void zero_rebuild(void)
{
    if (!block) { return; }
    uint32_t use = block->base_use;
    if (!((block->base_have >> use) & 1u)) { block->g_zero_ready = 0; return; }
    const uint8_t *from = block->base[use].g;
    for (uint32_t i = 0; i < G_BYTES; i++) { block->g_zero[i] = from[i]; }
    block->g_zero_ready = 1;
    if (block->colour && (block->cm_used & 1u) && block->test == 0u) {   /* the matrix of the slot-0 LUT */
        const int16_t *c = block->cm[0];
        uint16_t *s = (uint16_t *)(void *)block->g_zero;
        int32_t v[9];
        for (uint32_t i = 0; i < 9u; i++) {
            int32_t x = s[i] & 0xfff;
            v[i] = x & 0x800 ? x - 0x1000 : x;
        }
        for (uint32_t i = 0; i < 3u; i++) {
            int32_t y = v[i] + ((c[0] * v[3u + i] + c[1] * v[6u + i] + 512) >> 10);
            int32_t cb = (c[2] * v[3u + i] + c[3] * v[6u + i] + 512) >> 10;
            int32_t cr = (c[4] * v[3u + i] + c[5] * v[6u + i] + 512) >> 10;
            y = y < -2047 ? -2047 : y > 2047 ? 2047 : y;
            cb = cb < -2047 ? -2047 : cb > 2047 ? 2047 : cb;
            cr = cr < -2047 ? -2047 : cr > 2047 ? 2047 : cr;
            s[i] = (uint16_t)(y & 0xfff); s[3u + i] = (uint16_t)(cb & 0xfff); s[6u + i] = (uint16_t)(cr & 0xfff);
        }
    }
    services->cache_clean(block, BLOCK_SIZE);
}

/* what the capture could read (the mask of zero_edit) */
static int ok_input(const base_t *t) { (void)t; return (block->zero_capture_ok & 0x7fu) == 0x7fu; }
/* The log of a captured BASE: what was kept, and the likely class of the Picture Control. The class byte
 * of the chosen record itself is not reachable statically (the selected index was not found in the image),
 * so the mono status register 0x20380018 and the shape of the matrix speak for it. */
static void log_base(uint32_t k)
{
    if (!block || !((block->base_have >> k) & 1u)) { return; }
    const base_t *t = &block->base[k];
    char b[160], *o;
    o = put_s(b, "  BASE "); *o++ = (char)('A' + k);
    o = put_s(o, ok_input(t) ? " CAPTURED G+APPLIER+TABLES" : " CAPTURED, SOME FIELDS MISSING");
    o = put_s(o, " MONO REG "); o = put_d(o, t->mono_reg);
    o = put_s(o, t->mono_reg == 7u ? " CLASS LIKELY MONO" : " CLASS LIKELY COLOUR");
    *o = 0;
    log_line(b);
    o = put_s(b, "   APPLIER +26..+2b:");
    for (uint32_t i = 0; i < 6u; i++) { o = put_s(o, " "); o = put_xn(o, t->applier[i], 2); }
    o = put_s(o, "  G+0 m0..m2:");
    for (uint32_t i = 0; i < 3u; i++) { o = put_s(o, " "); o = put_xn(o, ((const uint16_t *)(const void *)t->g)[i], 3); }
    *o = 0;
    log_line(b);
    o = put_s(b, "   T257 head");
    for (uint32_t i = 0; i < 4u; i++) { o = put_s(o, " "); o = put_d(o, t->t257[i]); }
    o = put_s(o, " T65 head"); o = put_d(o, t->t65[0][0]);
    o = put_s(o, " T129 head"); o = put_d(o, t->t129[0][0]);
    o = put_s(o, " T162 head"); put_d(o, t->t10[0][0]);
    log_line(b);
    log_save();
}

static int sig_near(const uint16_t *a, const uint16_t *b)
{
    for (uint32_t i = 0; i < 4u; i++) {
        int32_t d = (int32_t)a[i] - b[i];
        if (d < -SIG_NEAR || d > SIG_NEAR) { return 0; }
    }
    return 1;
}
/* The binding of the Picture Control that is set now, -1 = none. */
static int32_t bind_now(void)
{
    int32_t found = -1;
    if (!block || !(block->have & 1u)) { return -1; }
    for (uint32_t i = 0; i < BINDS; i++) { if (block->bind[i].used && sig_near(block->sig_now, block->bind[i].sig)) { found = (int32_t)i; } }
    return found;
}
/* The slot the stub gives for the Picture Control that is set now, -1 = stock. */
static int32_t slot_for_now(void)
{
    if (!block) { return -1; }
    if (block->zero) { return block->armed ? 0 : -1; }                  /* FROM ZERO: the slot-0 curve */
    if (!block->mode) { return block->armed ? 0 : -1; }
    return bind_now() < 0 ? -1 : bind_now() + 1;
}
static uint32_t binds_used(void)
{
    uint32_t n = 0;
    for (uint32_t i = 0; block && i < BINDS; i++) { n += block->bind[i].used != 0; }
    return n;
}
static void slot_fill(uint32_t slot, const char *name)
{
    for (uint32_t ch = 0; ch < 3u; ch++) {
        uint16_t *to = (uint16_t *)(void *)block->curve[slot][ch];
        for (uint32_t i = 0; i < LUT_WORDS; i++) { to[i] = work[ch][i]; }
    }
    put_n(block->name[slot], name, NAME_BYTES);
    block->cm_used &= ~(1u << slot);
    if (work_colour) { colour_yc(work_rgb, block->cm[slot]); block->cm_used |= 1u << slot; }
    if (slot == 0) { zero_rebuild(); }                                   /* our G over the BASE, with the new C */
    services->cache_clean(block, BLOCK_SIZE);
}

/* Write the tables now with the firmware's loader: our curve or the captured firmware table.
 * -> number of processors written (a processor the firmware has not loaded yet is left alone). */
static uint32_t apply_live(void)
{
    void (*load)(uint32_t, uint32_t, uint32_t, const void *) = (void (*)(uint32_t, uint32_t, uint32_t, const void *))LOADER;
    const volatile uint32_t *g = (const volatile uint32_t *)PROCESSORS;
    uint32_t done = 0;
    int32_t slot = slot_for_now();
    for (uint32_t p = 0; p < 2u; p++) {
        uint32_t handle = block->handle[p];
        if (!block->loads[p] || !heap_pointer(handle) || ((const volatile uint8_t *)handle)[4] != p
            || (handle != g[1] && handle != g[2])) {
            continue;                                                /* not one of the firmware's two objects */
        }
        for (uint32_t k = 0; k < TABLES; k++) {
            const void *source = slot >= 0 ? block->curve[slot][k >> 1] : (block->have >> k) & 1u ? block->captured[k] : 0;
            if (source) { load(handle, k & 1u, k >> 1, source); }
        }
        ((void (*)(lut_block_t *, uint32_t, int32_t))((uint32_t)block->stub3 | 1u))(block, handle, slot);
        done++;
    }
    block->slot_now = slot;
    return done;
}

static uint32_t pc_id(const uint16_t *sig) { return (sig[0] ^ sig[1] * 3u ^ sig[2] * 5u ^ sig[3] * 7u) & 0xfffu; }

static void log_state(void)
{
    char b[200], *o = put_s(b, "  STATE MODE ");
    const volatile uint32_t *g = (const volatile uint32_t *)PROCESSORS;
    o = put_d(o, block->mode); o = put_s(o, " CALLS "); o = put_d(o, block->calls);
    o = put_s(o, " LOADS "); o = put_d(o, block->loads[0]); o = put_s(o, "/"); o = put_d(o, block->loads[1]);
    o = put_s(o, " HAVE "); o = put_d(o, block->have); o = put_s(o, " SIG");
    for (uint32_t i = 0; i < 4u; i++) { o = put_s(o, " "); o = put_d(o, block->sig_now[i]); }
    o = put_s(o, " CHANGES "); o = put_d(o, block->sig_changes); o = put_s(o, " SLOT "); o = put_d(o, (uint32_t)(block->slot_now + 1));
    o = put_s(o, " H "); o = put_x(o, block->handle[0]); o = put_s(o, " G "); o = put_x(o, g[1]); o = put_s(o, " "); put_x(o, g[2]);
    log_line(b);
    o = put_s(b, "  COLOUR "); o = put_s(o, colour_hooked(block) ? "HOOK ON" : "NO HOOK"); o = put_s(o, " CALLS "); o = put_d(o, block->g_calls);
    o = put_s(o, " HAVE "); o = put_d(o, block->g_have); o = put_s(o, " USE "); o = put_d(o, block->colour);
    o = put_s(o, " TEST "); o = put_d(o, block->test); o = put_s(o, " SLOTS "); o = put_xn(o, block->cm_used, 3);
    o = put_s(o, " WRITES "); put_d(o, block->colour_writes);
    log_line(b);
    o = put_s(b, "  ZERO "); o = put_d(o, block->zero); o = put_s(o, " JOBS "); o = put_d(o, block->zero_jobs);
    o = put_s(o, " MONO WRITES "); o = put_d(o, block->mono_writes); o = put_s(o, " BASE ");
    *o++ = (char)('A' + block->base_use); o = put_s(o, " HAVE "); o = put_d(o, block->base_have);
    o = put_s(o, " DONE "); o = put_d(o, block->base_done); o = put_s(o, " FLAT "); o = put_d(o, block->zero_flat);
    o = put_s(o, " GZ "); o = put_d(o, block->g_zero_ready); o = put_s(o, " REJECTS "); put_d(o, block->zero_reject);
    log_line(b);
    if (block->mode && block->calls > 10u && block->sig_changes <= 1u) {
        log_line("WARN: BY PIC.CTRL NOT WORKING (SIG CONSTANT)");        /* doc 14 s1.4: the signature never changed */
    }
}
static void log_matrix(const char *head, const int16_t *m, uint32_t n)
{
    char b[120], *o = put_s(b, head);
    for (uint32_t i = 0; i < n; i++) {
        int32_t v = m[i];
        o = put_s(o, v < 0 ? " -" : " "); o = put_d(o, (uint32_t)(v < 0 ? -v : v));
    }
    log_line(b);
}
/* The firmware's colour records as the hook saw them: G+0 is the matrix. */
static void log_g(void)
{
    static const char HEX[] = "0123456789ABCDEF";
    for (uint32_t p = 0; block && p < 2u; p++) {
        if (!((block->g_have >> p) & 1u)) { continue; }
        for (uint32_t at = 0; at < G_BYTES; at += 44u) {
            char b[120], *o = put_s(b, "  G"); o = put_d(o, p); o = put_s(o, " +"); o = put_xn(o, at, 2); o = put_s(o, " ");
            for (uint32_t i = at; i < at + 44u && i < G_BYTES; i++) { *o++ = HEX[block->g[p][i] >> 4]; *o++ = HEX[block->g[p][i] & 15u]; }
            *o = 0;
            log_line(b);
        }
    }
}
static void log_binds(void)
{
    for (uint32_t i = 0; i < BINDS; i++) {
        char b[96], *o = put_s(b, "  BIND "); const bind_t *n = &block->bind[i];
        if (!n->used) { continue; }
        o = put_d(o, i + 1u); o = put_s(o, " PC#"); o = put_xn(o, pc_id(n->sig), 3);
        for (uint32_t k = 0; k < 4u; k++) { o = put_s(o, " "); o = put_d(o, n->sig[k]); }
        o = put_s(o, " -> "); put_n(o, block->name[i + 1u], NAME_BYTES);
        log_line(b);
    }
}

static void builtin_curve(uint32_t index)
{
    if (index == HASSEY_INDEX) {                                      /* the film look of B5: colour = Nikon -> X2D */
        for (uint32_t ch = 0; ch < 3u; ch++) {
            for (uint32_t i = 0; i < LUT_KNOTS; i++) { work[ch][i] = HASSEY_CURVE[i]; }
            work[ch][LUT_KNOTS] = 0;
        }
        for (uint32_t i = 0; i < 9u; i++) { work_rgb[i] = HASSEY_M[i]; }
        work_colour = 1;
        return;
    }
    for (uint32_t ch = 0; ch < 3u; ch++) {
        const uint16_t *from = BUILTIN_CURVE[BUILTIN_ROW[index][ch]];
        for (uint32_t i = 0; i < LUT_KNOTS; i++) { work[ch][i] = from[i]; }
        work[ch][LUT_KNOTS] = 0;
    }
    work_colour = 0;
    if (equal(BUILTIN_NAME[index], "MATRIX")) {                       /* the film look: less colour too (saturation 0.8) */
        static const int16_t LOOK[9] = { 863, 146, 15, 44, 965, 15, 44, 146, 834 };
        for (uint32_t i = 0; i < 9u; i++) { work_rgb[i] = LOOK[i]; }
        work_colour = 1;
    }
}

static uint32_t base_length(const char *name)                         /* up to the last dot */
{
    uint32_t n = 0, dot = 0;
    for (; name[n]; n++) { if (name[n] == '.') { dot = n; } }
    return dot ? dot : n;
}
static int same_base(const char *a, const char *b)
{
    uint32_t n = base_length(a);
    if (n != base_length(b)) { return 0; }
    for (uint32_t i = 0; i < n; i++) { if (a[i] != b[i]) { return 0; } }
    return 1;
}
#define PATH_BYTES 48u
static void path_of(char *out, const char *name, const char *extension)
{
    char *o = put_s(out, FOLDER);
    uint32_t n = extension ? base_length(name) : NAME_BYTES;
    for (uint32_t i = 0; i < n && name[i]; i++) { *o++ = name[i]; }
    *o = 0;
    if (extension) { put_s(o, extension); }
}

static int nkc_load(const char *path)
{
    z50_file_t f;
    if (!z50_open_read(services, &f, path)) { return 0; }
    uint32_t got = z50_read(services, &f, io, NKC2_BYTES + 4u);
    services->file_close(&f);
    int kind = nkc_valid(io, got);
    if (!kind) { return 0; }
    nkc_unpack(io, work);
    work_colour = kind == 2 && nkc_colour(io, work_rgb);
    return kind;
}

static void progress(const char *text, uint32_t value);

/* A .cube of the card -> work[] and NAME.NKC next to it. 1 = converted (saved or not is in *saved). */
static int cube_convert(const char *name, uint32_t size, int *saved)
{
    char path[PATH_BYTES];
    z50_file_t f;
    uint32_t total = 0, got;
    path_of(path, name, 0);
    if (!z50_open_read(services, &f, path)) { log_two("CUBE: CANNOT OPEN ", path); return 0; }
    cube_begin(&cube);
    do {
        got = z50_read(services, &f, io, IO_BYTES);
        cube_feed(&cube, io, got);
        total += got;
        progress(" READING ", size ? total / ((size + 99u) / 100u) : 0);
    } while (got == IO_BYTES && !*services->stop_request);
    services->file_close(&f);
    int complete = cube_end(&cube);
    char b[128], *o = put_s(b, "CUBE "); o = put_s(o, name); o = put_s(o, cube.kind == 3u ? " 3D " : " 1D "); o = put_d(o, cube.size);
    o = put_s(o, " ROWS "); o = put_d(o, cube.row); o = put_s(o, " KEPT "); o = put_d(o, cube.kept);
    o = put_s(o, " BAD "); put_d(o, cube.bad);
    log_line(b);
    if (!complete) { log_line("CUBE: NOT A COMPLETE LUT"); return 0; }
    const uint16_t *stock[3];
    for (uint32_t ch = 0; ch < 3u; ch++) {
        stock[ch] = block && ((block->have >> (ch * 2u)) & 1u) ? (const uint16_t *)(const void *)block->captured[ch * 2u]
                                                               : BUILTIN_CURVE[0];
    }
    cube_tables(&cube, stock, work);
    work_colour = cube_colour(&cube, work_rgb);
    log_matrix(work_colour ? "  COLOUR MATRIX (1024 = 1):" : "  NO COLOUR CHANGE, CURVES ONLY:", work_rgb, 9);
    nkc_pack2(io, name, work, work_rgb, work_colour);
    path_of(path, name, ".NKC");
    *saved = z50_save(services, path, io, NKC2_BYTES);
    log_two(*saved ? "SAVED " : "NOT SAVED ", path);
    return 1;
}

/* ---------------------------------------------------------------- the list of the card */
typedef struct { char name[NAME_BYTES]; uint8_t cube; uint32_t size; } card_file_t;
static card_file_t files[FILES_MAX];
static volatile uint32_t file_count, files_skipped;

static char capital(char c) { return c >= 'a' && c <= 'z' ? (char)(c - 32) : c; }
static int32_t found(const uint8_t *entry)                           /* runs in the file service task */
{
    uint32_t n = 0, dot = 0, count = file_count;
    char e[5] = { 0, 0, 0, 0, 0 };
    while (n < 0x200u && entry[n]) { if (entry[n] == '.') { dot = n; } n++; }
    if ((entry[Z50_ENTRY_ATTRIBUTES] & 0x10u) || count >= FILES_MAX || !dot || n - dot < 4u || n - dot > 5u) { return 0; }
    for (uint32_t i = dot + 1u; i < n; i++) { e[i - dot - 1u] = capital((char)entry[i]); }
    int is_cube = e[0] == 'C' && e[1] == 'U' && e[2] == 'B' && (!e[3] || e[3] == 'E');       /* .CUB (8.3) or .cube */
    if (!is_cube && !(e[0] == 'N' && e[1] == 'K' && e[2] == 'C' && !e[3])) { return 0; }
    if (n >= NAME_BYTES) { files_skipped++; return 0; }                /* too long for the menu */
    for (uint32_t i = 0; i < n; i++) { if (entry[i] < 0x20u || entry[i] > 0x7eu) { files_skipped++; return 0; } }
    for (uint32_t i = 0; i < n; i++) { files[count].name[i] = capital((char)entry[i]); }
    files[count].name[n] = 0;
    files[count].cube = (uint8_t)is_cube;
    files[count].size = (uint32_t)entry[Z50_ENTRY_SIZE] | (uint32_t)entry[Z50_ENTRY_SIZE + 1u] << 8
                      | (uint32_t)entry[Z50_ENTRY_SIZE + 2u] << 16 | (uint32_t)entry[Z50_ENTRY_SIZE + 3u] << 24;
    file_count = count + 1u;
    return 0;
}
static int before(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return (uint8_t)*a < (uint8_t)*b;
}
/* Hidden: a curve file that is built in, our own CAPTURE, and the .NKC made from a .cube of the same name. */
static int hidden(uint32_t i)
{
    if (files[i].cube) { return 0; }
    if (same_base(files[i].name, "STOCK")) { return 1; }
    if (same_base(files[i].name, "CAPTURE")) { return 1; }   /* our own CAPTURE (the comment above) */
    for (uint32_t k = 0; k < BUILTIN_COUNT; k++) { if (same_base(files[i].name, BUILTIN_NAME[k])) { return 1; } }
    for (uint32_t k = 0; k < file_count; k++) { if (files[k].cube && same_base(files[i].name, files[k].name)) { return 1; } }
    return 0;
}
static int has_nkc(const char *cube_name)
{
    for (uint32_t k = 0; k < file_count; k++) { if (!files[k].cube && same_base(files[k].name, cube_name)) { return 1; } }
    return 0;
}
static void scan(void)
{
    file_count = files_skipped = 0;
    z50_list(FOLDER, found);
    for (uint32_t i = 1; i < file_count; i++) {                      /* by name */
        card_file_t moved = files[i];
        uint32_t k = i;
        for (; k && before(moved.name, files[k - 1u].name); k--) { files[k] = files[k - 1u]; }
        files[k] = moved;
    }
}

/* ---------------------------------------------------------------- the menu */
enum { E_MODE, E_LIVE, E_BACKGROUND, E_OFF, E_BUILTIN, E_FILE, E_UNBIND, E_CONVERT, E_SAVE, E_WINDOW, E_INSTALL, E_REMOVE,
       E_COLOUR, E_TEST, E_PREVIEW, E_ZERO, E_BASEA, E_BASEB, E_BASEUSE, E_FLAT, E_PCBIND, E_VIEW, E_RAMP, E_EXIT };
typedef struct { uint16_t kind, index; } entry_t;   /* index: up to FILES_MAX = 512, so 16 bits */
#define ENTRIES_MAX (4u + BUILTIN28 + FILES_MAX + 20u)
static entry_t entries[ENTRIES_MAX];
static uint32_t entry_count;
#define LIST_TOP    3u
#define LIST_ROWS   8u
#define PREVIEW_ROW 11u                  /* two rows of patches under the list */

static z50_osd_save_t screen;
static int have_screen;
static char status[40] = " READY";
static uint32_t menu_mode, menu_live = 1;                            /* used while there is no block */

static void add_entry(uint32_t kind, uint32_t index)
{
    if (entry_count < ENTRIES_MAX) { entries[entry_count].kind = (uint16_t)kind; entries[entry_count].index = (uint16_t)index; entry_count++; }
}
static void build_entries(void)
{
    entry_count = 0;
    add_entry(E_MODE, 0); add_entry(E_LIVE, 0); add_entry(E_BACKGROUND, 0); add_entry(E_OFF, 0);
    for (uint32_t i = 0; i < BUILTIN28; i++) { add_entry(E_BUILTIN, i); }
    for (uint32_t i = 0; i < file_count; i++) { if (!hidden(i)) { add_entry(E_FILE, i); } }
    add_entry(E_UNBIND, 0); add_entry(E_CONVERT, 0); add_entry(E_SAVE, 0); add_entry(E_WINDOW, 0); add_entry(E_INSTALL, 0);
    add_entry(E_REMOVE, 0);
    add_entry(E_COLOUR, 0); add_entry(E_TEST, 0); add_entry(E_PREVIEW, 0);
    add_entry(E_ZERO, 0); add_entry(E_BASEA, 0); add_entry(E_BASEB, 0); add_entry(E_BASEUSE, 0);
    add_entry(E_FLAT, 0); add_entry(E_PCBIND, 0); add_entry(E_VIEW, 0); add_entry(E_RAMP, 0);
    add_entry(E_EXIT, 0);
}
static int is_curve(const entry_t *e) { return e->kind == E_BUILTIN || e->kind == E_FILE; }
static const char *entry_name(const entry_t *e)
{
    if (e->kind == E_FILE) { return files[e->index].name; }
    if (e->kind != E_BUILTIN) { return "OFF"; }
    return e->index == HASSEY_INDEX ? "HASSEY" : BUILTIN_NAME[e->index];
}
static uint32_t mode_now(void) { return block ? block->mode : menu_mode; }
static uint32_t live_now(void) { return block ? block->live : menu_live; }
/* 2 = the curve of the Picture Control that is set now, 1 = bound to another one, 0 = not in use. */
static int entry_use(const entry_t *e)
{
    int32_t now = slot_for_now();
    if (!block || !hooked(block) || !is_curve(e)) { return 0; }
    if (now >= 0 && equal(entry_name(e), block->name[now])) { return 2; }
    for (uint32_t i = 0; block->mode && i < BINDS; i++) {
        if (block->bind[i].used && equal(entry_name(e), block->name[i + 1u])) { return 1; }
    }
    return 0;
}
static void row_text(uint32_t row, const char *text, uint32_t width, uint32_t colour)
{
    if (have_screen) { text_line(&screen.s, 0, row, text, width, colour, paper); }
}
static void draw(uint32_t cursor)
{
    static uint32_t first;
    char b[64], *o;
    int32_t now = slot_for_now();
    o = put_s(b, hooked(block) ? " HOOK ON " : jump_code() ? " OLD HOOK" : " HOOK OFF");
    if (block) {
        o = put_s(o, " LOADS:"); o = put_d(o, block->loads[0]);
    }
    o = put_s(o, " FILES:"); o = put_d(o, file_count);                  /* the card, how many were found */
    row_text(1, b, TEXT_COLUMNS, dim);
    if (mode_now() && block && hooked(block) && block->calls > 10u && block->sig_changes <= 1u) {
        put_s(b, " BY PIC.CTRL NOT WORKING (SIG CONSTANT)");            /* the signature never changed [K doc 11 s15] */
    } else if (mode_now()) { o = put_s(b, " THIS PC: "); o = put_n(o, now > 0 ? block->name[now] : "STOCK", 12); o = put_s(o, " BOUND:"); put_d(o, binds_used()); }
    else { o = put_s(b, " NOW: "); put_n(o, now == 0 && hooked(block) ? block->name[0] : "OFF", 23); }
    row_text(2, b, TEXT_COLUMNS, mark);
    if (cursor < first) { first = cursor; }
    if (cursor >= first + LIST_ROWS) { first = cursor + 1u - LIST_ROWS; }
    for (uint32_t r = 0; r < LIST_ROWS; r++) {
        uint32_t i = first + r;
        int use = 0;
        b[0] = 0;
        if (i < entry_count) {
            const entry_t *e = &entries[i];
            use = entry_use(e);
            o = put_s(b, cursor == i ? ">" : use == 2 ? "*" : use == 1 ? "+" : " ");
            switch (e->kind) {
            case E_MODE: put_s(o, mode_now() ? "MODE: BY PICTURE CONTROL" : "MODE: ALL PICTURE CONTROLS"); break;
            case E_LIVE: put_s(o, live_now() ? "LIVE APPLY: ON" : "LIVE APPLY: OFF"); break;
            case E_BACKGROUND: put_s(o, "HOTKEYS: BACKGROUND"); break;
            case E_OFF: put_s(o, mode_now() ? "OFF: UNBIND THIS PC" : "OFF: STOCK CURVE"); break;
            case E_BUILTIN: o = put_s(o, BUILTIN_NAME[e->index]); if (e->index < BUILTIN_LOGS) { put_s(o, "  LOG"); } break;
            case E_FILE: put_s(o, files[e->index].name); break;
            case E_UNBIND: put_s(o, "CLEAR ALL BINDINGS"); break;
            case E_CONVERT: put_s(o, "CONVERT ALL .CUBE"); break;
            case E_SAVE: put_s(o, "SAVE CAPTURE"); break;
            case E_WINDOW: put_s(o, "WRITE PIC.CONTROL FILES"); break;
            case E_INSTALL: put_s(o, "ADD LUTS TO PIC.CONTROL"); break;
            case E_REMOVE: put_s(o, "REMOVE HOOK"); break;
            case E_COLOUR: put_s(o, colour_now() ? "COLOR FROM LUT: ON" : "COLOR FROM LUT: OFF"); break;
            case E_TEST: put_s(o, !block || !block->test ? "COLOR TEST: OFF" : block->test == 1u ? "COLOR TEST: MONO" : "COLOR TEST: X2"); break;
            case E_PREVIEW: put_s(o, "PREVIEW ON LIVE VIEW"); break;
            case E_ZERO: o = put_s(o, zero_now() ? "FROM ZERO: ON" : "FROM ZERO: OFF");
                if (zero_now()) { o = put_s(o, " BASE "); *o++ = (char)('A' + base_use_now()); o = put_s(o, (block && ((block->base_have >> base_use_now()) & 1u)) ? "" : " NONE"); } break;
            case E_BASEA: put_s(o, block && (block->base_have & 1u) ? "SET BASE A AGAIN" : "SET BASE A (AT NEXT JOB)"); break;
            case E_BASEB: put_s(o, block && (block->base_have & 2u) ? "SET BASE B AGAIN" : "SET BASE B (AT NEXT JOB)"); break;
            case E_BASEUSE: o = put_s(o, "BASE USE: "); *o++ = (char)('A' + base_use_now());
                o = put_s(o, block && (block->base_have & (base_use_now() ? 2u : 1u)) ? "" : " (NOT CAPTURED)"); break;
            case E_FLAT: o = put_s(o, flat_now() ? "FLAT TABLES: IDENTITY" : "FLAT TABLES: BASE"); break;
            case E_PCBIND: put_s(o, pcbind_now() ? "PC BIND: SLOTS (TODO)" : "PC BIND: OFF"); break;
            case E_VIEW: put_s(o, view_now() ? "VIEW: FILE" : "VIEW: BOTH"); break;
            case E_RAMP: put_s(o, menu_ramp == 0u ? "DISP LUT TEST: OFF" : menu_ramp == 1u ? "DISP LUT TEST: RAMP" : "DISP LUT TEST: LOG10"); break;
            default: put_s(o, "EXIT"); break;
            }
        }
        row_text(LIST_TOP + r, b, TEXT_COLUMNS, cursor == i ? mark : use ? green : ink);
    }
    row_text(13, status, TEXT_COLUMNS, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}
static void progress(const char *text, uint32_t value)
{
    char b[40], *o = put_s(b, text);
    o = put_d(o, value > 100u ? 100u : value); put_s(o, "%");
    row_text(13, b, TEXT_COLUMNS, mark);
    if (have_screen) { z50_osd_flush(services, &screen.s); }
}
/* ---------------------------------------------------------------- the patches under the list
 * Row ORG: 12 greys and 12 colours as they are. Row LUT: the same through the curve in work[] (over the stock
 * curve, as the camera applies it) and its colour matrix. */
static const uint8_t PATCH[24][3] = {
    { 0, 0, 0 }, { 23, 23, 23 }, { 46, 46, 46 }, { 70, 70, 70 }, { 93, 93, 93 }, { 116, 116, 116 }, { 139, 139, 139 },
    { 162, 162, 162 }, { 185, 185, 185 }, { 209, 209, 209 }, { 232, 232, 232 }, { 255, 255, 255 },
    { 200, 40, 40 }, { 40, 170, 60 }, { 40, 70, 200 }, { 40, 190, 200 }, { 190, 50, 180 }, { 230, 210, 40 },
    { 225, 170, 140 }, { 150, 95, 70 }, { 110, 160, 225 }, { 70, 110, 50 }, { 240, 130, 30 }, { 100, 50, 130 } };
static void fill(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t pair)
{
    if (!have_screen || x + w > screen.s.w || y + h > screen.s.h) { return; }
    for (uint32_t line = 0; line < h; line++) {
        uint32_t *p = (uint32_t *)(void *)(screen.s.color + (y + line) * screen.s.color_stride + x * 2u);
        for (uint32_t i = 0; i < w / 2u; i++) { p[i] = pair; }
    }
}
static uint32_t patch_pair(const uint8_t *rgb, int through)
{
    const uint16_t *stock = BUILTIN_CURVE[0];
    int32_t top = stock[LUT_KNOTS - 1u], v[3], out[3];
    for (uint32_t ch = 0; ch < 3u; ch++) {
        v[ch] = rgb[ch] * 1024 / 255;
        if (through && top > 0) {
            int32_t target = rgb[ch] * top / 255;
            uint32_t k = 0;
            while (k < LUT_KNOTS - 1u && stock[k] < target) { k++; }
            v[ch] = work[ch][k] * 1024 / top;
        }
    }
    for (uint32_t ch = 0; ch < 3u; ch++) {
        int32_t x = v[ch];
        if (through && work_colour && colour_now()) {
            x = (work_rgb[ch * 3u] * v[0] + work_rgb[ch * 3u + 1u] * v[1] + work_rgb[ch * 3u + 2u] * v[2] + 512) >> 10;
        }
        out[ch] = x < 0 ? 0 : x > 1024 ? 255 : x * 255 / 1024;
    }
    return z50_yuv_pair((uint8_t)out[0], (uint8_t)out[1], (uint8_t)out[2]);
}
static int load_shown(const entry_t *e);
static void preview_draw(const entry_t *e)
{
    int ok = load_shown(e);
    if (!have_screen) { return; }
    row_text(PREVIEW_ROW, ok ? " ORG" : "", ok ? 4u : TEXT_COLUMNS, dim);
    row_text(PREVIEW_ROW + 1u, ok ? " LUT" : e->kind == E_FILE ? " OK = READ THIS .CUBE" : "", ok ? 4u : TEXT_COLUMNS, dim);
    for (uint32_t i = 0; ok && i < 24u; i++) {
        fill(96u + i * 26u, PREVIEW_ROW * TEXT_CELL_H, 26u, TEXT_CELL_H - 2u, patch_pair(PATCH[i], 0));
        fill(96u + i * 26u, (PREVIEW_ROW + 1u) * TEXT_CELL_H, 26u, TEXT_CELL_H - 2u, patch_pair(PATCH[i], 1));
    }
    z50_osd_flush(services, &screen.s);
}

static void log_display(const char *when)
{
    volatile uint32_t *lcd = services->disp_lcd;
    char b[160], *o = put_s(b, "  LCD "); o = put_s(o, when);
    o = put_s(o, " SRC EN "); o = put_x(o, lcd[DISP_SRC_ENABLE / 4]); o = put_s(o, " FMT "); o = put_x(o, lcd[DISP_SRC_FORMAT / 4]);
    o = put_s(o, " SIZE "); o = put_x(o, lcd[DISP_SRC_SIZE / 4]); o = put_s(o, " Y "); o = put_x(o, lcd[DISP_SRC_Y(0) / 4]);
    o = put_s(o, " BANK "); o = put_x(o, lcd[DISP_SRC_BANK / 4]); o = put_s(o, " OUT "); put_x(o, lcd[DISP_OUT_ENABLE / 4]);
    log_line(b);
}

/* ---------------------------------------------------------------- settings on the card */
typedef struct { uint16_t sig[4]; uint32_t used; char name[NAME_BYTES]; } config_bind_t;
typedef struct { uint32_t magic, mode, live; char name[NAME_BYTES]; config_bind_t bind[BINDS];
                 uint32_t zero, zero_flat, base_use, pcbind, view, ramp; } config_t;
#define CONFIG_MAGIC 0x3546434cu         /* 'LCF5': v28, an old 'LCF4' is ignored */
#define CONFIG_PATH  FOLDER "LUTLAB.CFG"
static config_t config;

static void config_read(void)
{
    z50_file_t f;
    config.magic = 0;
    if (!z50_open_read(services, &f, CONFIG_PATH)) { return; }
    if (z50_read(services, &f, io, sizeof config + 4u) == sizeof config) {
        services->memcpy(&config, io, sizeof config);
        config.name[NAME_BYTES - 1u] = 0;
        for (uint32_t i = 0; i < BINDS; i++) { config.bind[i].name[NAME_BYTES - 1u] = 0; }
        if (config.magic != CONFIG_MAGIC || config.mode > 1u || config.live > 3u || config.zero > 1u
            || config.zero_flat > 1u || config.base_use > 1u || config.pcbind > 1u || config.view > 1u || config.ramp > 2u) {
            config.magic = 0;                                            /* live: bit 1 = no colour */
            log_line("LUTLAB.CFG: AN OLD OR BROKEN FILE, IGNORED");
        }
    }
    services->file_close(&f);
}
static void config_save(void)
{
    services->bzero(&config, sizeof config);
    config.magic = CONFIG_MAGIC;
    config.mode = mode_now();
    config.live = live_now() | (colour_now() ? 0u : 2u);
    config.zero = zero_now();
    config.zero_flat = flat_now();
    config.base_use = base_use_now();
    config.pcbind = pcbind_now();
    config.view = view_now();
    config.ramp = menu_ramp;
    if (block && block->armed) { put_n(config.name, block->name[0], NAME_BYTES); }
    for (uint32_t i = 0; block && i < BINDS; i++) {
        if (!block->bind[i].used) { continue; }
        for (uint32_t k = 0; k < 4u; k++) { config.bind[i].sig[k] = block->bind[i].sig[k]; }
        config.bind[i].used = 1;
        put_n(config.bind[i].name, block->name[i + 1u], NAME_BYTES);
    }
    services->memcpy(io, &config, sizeof config);
    z50_save(services, CONFIG_PATH, io, sizeof config);
}

/* ---------------------------------------------------------------- actions */
static int need_hook(void)
{
    if (hooked(block)) { return 1; }
    if (jump_code()) { put_s(status, " OLD HOOK: REMOVE HOOK FIRST"); return 0; }
    log_line("INSTALL");
    log_save();                                                      /* the log survives a hang in the next step */
    lut_block_t *made = install();
    log_save();
    if (!made) { put_s(status, " HOOK REFUSED, SEE LUTLAB.TXT"); return 0; }
    block = made;
    block->mode = menu_mode;
    block->live = menu_live;
    block->colour = menu_colour;
    block->zero = menu_zero;
    block->zero_flat = menu_flat;
    block->base_use = menu_base_use;
    block->pcbind = menu_pcbind;
    block->view = menu_view;
    return 1;
}
/* After any change: write the tables if asked, tell what happens next, log, save the settings. */
static void applied(const char *what)
{
    uint32_t done = block->live ? apply_live() : 0;
    char b[128], *o = put_n(put_s(status, " "), what, 13);
    put_s(o, done ? ": ON SCREEN NOW" : block->loads[0] ? ": AT NEXT LOAD" : ": CHANGE PIC.CTRL");
    o = put_n(put_s(b, "SET "), what, 40);
    o = put_s(o, block->live ? " LIVE ON, WRITTEN " : " LIVE OFF, WRITTEN "); put_d(o, done);
    log_line(b);
    log_state();
    config_save();
    log_save();
}
/* The curve of an entry -> work[]. */
static int load_entry(const entry_t *e)
{
    char path[PATH_BYTES];
    const char *name = entry_name(e);
    if (e->kind == E_BUILTIN) { builtin_curve(e->index); return 1; }
    if (!files[e->index].cube) { path_of(path, name, 0); return nkc_load(path); }
    int saved = 0;
    path_of(path, name, ".NKC");
    return (has_nkc(name) && nkc_load(path) == 2) || cube_convert(name, files[e->index].size, &saved);     /* an older .NKC has no colour */
}
/* The curve of an entry -> work[] when that takes no time (no .cube is read). */
static int load_shown(const entry_t *e)
{
    char path[PATH_BYTES];
    if (e->kind == E_BUILTIN) { builtin_curve(e->index); return 1; }
    if (e->kind != E_FILE) { return 0; }
    if (!files[e->index].cube) { path_of(path, files[e->index].name, 0); return nkc_load(path); }
    path_of(path, files[e->index].name, ".NKC");
    return has_nkc(files[e->index].name) && nkc_load(path) == 2;
}
/* ---------------------------------------------------------------- Picture Control files (.NP3)
 * "NCP\0", records tag(4, big endian) length(4) data, four zero bytes. Tags 0x100 version "0300", 0x200 name[20],
 * 0x300 base (0x00c3 = Standard), 0x400, 0x500..0x1600 the sliders (value, kind), 2 the curve block of 0x242
 * bytes: a head of 0x40 and 257 values, big endian. The same as apps/lutlab/make_np3.py. */
#define NP3_BYTES  0x342u
#define NP3_RANGE  32767u
#define NP3_FOLDER "A:\\NIKON\\CUSTOMPC\\"
static uint8_t *np3_record(uint8_t *o, uint32_t tag, uint32_t length)
{
    o[0] = 0; o[1] = 0; o[2] = (uint8_t)(tag >> 8); o[3] = (uint8_t)tag;
    o[4] = 0; o[5] = 0; o[6] = (uint8_t)(length >> 8); o[7] = (uint8_t)length;
    return o + 8;
}
/* work[1] (the green table) -> a file in io. probe = the sliders 01 01 of doc 03 instead of our ff/80
 * (the A/B probe, one extra file, doc 14 s1.4). */
static void np3_build(const char *name, int probe)
{
    static const uint8_t SLIDER[18][2] = { { 0xff, 1 }, { 0x80, 4 }, { 0x80, 4 }, { 0xff, 4 }, { 0xff, 4 }, { 0x80, 4 },
        { 0x80, 4 }, { 0x80, 0 }, { 0x80, 0 }, { 0xff, 4 }, { 0x80, 1 }, { 0x80, 1 }, { 0x80, 1 }, { 0x80, 1 }, { 0x80, 1 },
        { 0x80, 1 }, { 0x80, 10 }, { 0x80, 4 } };
    static const uint8_t SLIDER_AB[18][2] = { { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 },
        { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 }, { 1, 1 } };
    static const uint8_t HEAD[13] = { 0x49, 0x30, 0, 255, 0, 255, 1, 0, 2, 0, 0, 255, 255 };
    const uint8_t (*sliders)[2] = probe ? SLIDER_AB : SLIDER;
    const uint16_t *stock = BUILTIN_CURVE[0], *table = work[1];
    uint32_t top = stock[LUT_KNOTS - 1u], k = 0, length = base_length(name);
    uint8_t *o = io;
    services->bzero(io, NP3_BYTES);
    o[0] = 'N'; o[1] = 'C'; o[2] = 'P';
    o = np3_record(o + 4, 0x100, 4);
    o[0] = '0'; o[1] = '3'; o[2] = '0'; o[3] = '0';
    o = np3_record(o + 4, 0x200, 20);
    for (uint32_t i = 0; i < 19u && i < length; i++) { o[i] = (uint8_t)name[i]; }
    o = np3_record(o + 20, 0x300, 2);
    o[1] = 0xc3;
    o = np3_record(o + 2, 0x400, 2) + 2;
    for (uint32_t i = 0; i < 18u; i++) {
        o = np3_record(o, 0x500u + 0x100u * i, 2);
        o[0] = sliders[i][0]; o[1] = sliders[i][1];
        o += 2;
    }
    o = np3_record(o, 2, 0x242);
    for (uint32_t i = 0; i < sizeof HEAD; i++) { o[i] = HEAD[i]; }
    o += 0x40;
    for (uint32_t i = 0; i <= 256u; i++) {                           /* the table over the stock curve's output */
        int32_t target = (int32_t)(i * top / 256u), span, y;
        while (k < LUT_KNOTS - 2u && stock[k + 1u] < target) { k++; }
        span = (int32_t)stock[k + 1u] - stock[k];
        y = span <= 0 ? table[k] : table[k] + ((int32_t)table[k + 1u] - table[k]) * (target - stock[k]) / span;
        y = y < 0 ? 0 : y > (int32_t)top ? (int32_t)top : y;
        uint32_t v = (uint32_t)y * NP3_RANGE / top;
        o[i * 2u] = (uint8_t)(v >> 8); o[i * 2u + 1u] = (uint8_t)v;
    }
}
/* The stale PICCON files of the older runs: the camera lists up to 30 of them. The loader API has no
 * delete, so every PICCONnn above our current set is overwritten by 4 bytes that the parser rejects - it
 * should drop out of the list. NOT VERIFIED ON THE CAMERA. */
static void cleanup_piccon(uint32_t keep)
{
    uint32_t cleaned = 0;
    for (uint32_t n = keep + 1u; n <= 99u; n++) {          /* up to 99: with a big card keep > 30 */
        char path[PATH_BYTES], *o = put_s(path, NP3_FOLDER "PICCON");
        z50_file_t f;
        *o++ = (char)('0' + n / 10u); *o++ = (char)('0' + n % 10u);
        put_s(o, ".NP3");
        if (!z50_open_read(services, &f, path)) { continue; }
        services->file_close(&f);
        io[0] = 'N'; io[1] = 'C'; io[2] = 'P'; io[3] = 'X';
        if (z50_save(services, path, io, 4u)) { cleaned++; }
    }
    if (cleaned) { log_value("OLD PICCON FILES BLANKED", cleaned); }
}
/* Every curve of the menu -> PICCONnn.NP3 (nn = its place among the curves). convert = also the .cube files
 * that have no .NKC yet (slow). */
static void np3_all(int convert)
{
    uint32_t n = 0, made = 0, failed = 0;
    for (uint32_t i = 0; i < entry_count && n < 97u && !*services->stop_request; i++) {
        const entry_t *e = &entries[i];
        char path[PATH_BYTES], *o;
        if (!is_curve(e)) { continue; }
        n++;
        if (e->kind == E_FILE && files[e->index].cube && !has_nkc(files[e->index].name) && !convert) { continue; }
        if (!load_entry(e)) { failed++; continue; }
        np3_build(entry_name(e), 0);
        o = put_s(path, NP3_FOLDER "PICCON");
        *o++ = (char)('0' + n / 10u); *o++ = (char)('0' + n % 10u);
        put_s(o, ".NP3");
        if (z50_save(services, path, io, NP3_BYTES)) { made++; } else { failed++; }
        progress(" PICTURE CONTROL FILES ", n * 100u / (entry_count - 10u));
    }
    cleanup_piccon(made);
    char *o = put_s(status, " WROTE "); o = put_d(o, made); put_s(o, failed ? " .NP3, SOME FAILED" : " .NP3: LOAD IN PIC.CTRL");
    char b[96]; o = put_s(b, "NP3 FILES IN " NP3_FOLDER " WRITTEN "); o = put_d(o, made); o = put_s(o, " FAILED "); put_d(o, failed);
    log_line(b);
    log_save();
}

/* ---------------------------------------------------------------- the camera's custom Picture Controls
 * What the menu handler 0x1047da62 ("Copy to camera") does, without the menu:
 *   0x101e956a ()                    list NIKON\CUSTOMPC of the card (file id 0xc7 + nn of PICCONnn.NP3)
 *   0x1041e796 (file, record[0x60])  the entry of a listed file, 1 = a valid Picture Control file
 *   0x101ae248 (file)                read its curve block, -> the block, 0 = none
 *   0x101ed302 (slot, block)         the curve of a custom Picture Control (slot id 0x1c = C-1 .. 0x24 = C-9)
 *   0x1041e66e (slot, record)        its name and settings
 * They take the firmware's own locks, so they are called with the camera's tasks running (not from our menu). */
#define PC_SCAN      0x101e956bu
#define PC_RECORD    0x1041e797u
#define PC_CURVE     0x101ae249u
#define PC_SET_CURVE 0x101ed303u
#define PC_SET       0x1041e66fu
#define PC_BUSY      0xc18e86fcu         /* set by 0x101ae248 when a block is loaded */
#define PC_FILE_ID   0xc7u
#define PC_SLOT_ID   0x1cu
#define PC_SLOTS     9u
#define PC_TABLE     0xc292e418u         /* [slot id * 0x58]: 1 = the cell is used, +4 its record (the name first) */
static uint8_t install_file[PC_SLOTS];
static char install_name[PC_SLOTS][20];
static uint32_t install_count;

static void install_add(uint32_t at)
{
    const char *name = entry_name(&entries[at]);
    uint32_t n = 0, length = base_length(name) + 1u < 20u ? base_length(name) + 1u : 20u;
    char path[PATH_BYTES], *o;
    if (install_count >= PC_SLOTS) { return; }
    for (uint32_t i = 0; i <= at; i++) { n += is_curve(&entries[i]); }
    o = put_s(path, NP3_FOLDER "PICCON");
    *o++ = (char)('0' + n / 10u); *o++ = (char)('0' + n % 10u);
    put_s(o, ".NP3");
    if (n > 98u || !load_entry(&entries[at])) { return; }
    np3_build(name, 0);
    if (!z50_save(services, path, io, NP3_BYTES)) { return; }
    {                                                                    /* doc 14 s1.4: the file is read back */
        z50_file_t f;
        uint32_t got = 0;
        if (z50_open_read(services, &f, path)) { got = z50_read(services, &f, io + 0x800, NP3_BYTES); services->file_close(&f); }
        int differ = got != NP3_BYTES;
        for (uint32_t i = 0; !differ && i < NP3_BYTES; i++) { if (io[i] != io[0x800u + i]) { differ = 1; } }
        if (differ) { if (block) { block->file_reject++; } log_two("  FILE READBACK DIFFERS: ", path); }
    }
    install_file[install_count] = (uint8_t)n;
    services->bzero(install_name[install_count], 20);
    put_n(install_name[install_count], name, length);
    install_count++;
    progress(" PICTURE CONTROL FILES ", install_count * 100u / PC_SLOTS);
}
/* In the menu: up to nine curves, the .cube files of the card first (by their own names), then the built-in ones;
 * their files are written again. */
static void install_prepare(uint32_t chosen)
{
    static const char *const WANT[PC_SLOTS] = { "LOG10", "MATRIX", "NLOG", "LOG12", "LOG8", "FLAT", "CINE", "FADE", "PUNCH" };
    uint32_t curves = 0;
    (void)chosen;
    install_count = 0;
    for (uint32_t i = 0; i < entry_count; i++) { if (entries[i].kind == E_FILE && files[entries[i].index].cube) { install_add(i); } }
    for (uint32_t w = 0; w < PC_SLOTS; w++) {
        for (uint32_t i = 0; i < entry_count; i++) {
            if (entries[i].kind == E_BUILTIN && entries[i].index < BUILTIN_COUNT && equal(BUILTIN_NAME[entries[i].index], WANT[w])) { install_add(i); }
        }
    }
    for (uint32_t i = 0; i < entry_count; i++) { curves += is_curve(&entries[i]); }
    cleanup_piccon(curves);
}
static void label_on(const char *text);
static void label_off(void);
static int cell_used(uint32_t k) { return *(const volatile uint8_t *)(PC_TABLE + (PC_SLOT_ID + k) * 0x58u) == 1u; }
static const char *cell_name(uint32_t k) { return (const char *)(PC_TABLE + (PC_SLOT_ID + k) * 0x58u + 4u); }
static int same_name(const char *a, const char *b)
{
    for (uint32_t i = 0; i < 20u; i++) { if (a[i] != b[i]) { return 0; } if (!a[i]) { break; } }
    return 1;
}
static void step(const char *text) { log_line(text); log_save(); }
/* What 0x101adab4 does for an empty cell, one call at a time (2.5 on the camera: that function did not come back):
 *   0x101e642c (slot, &id, &x, &type)  the setting of the cell record (pure)
 *   0x101ad958 (id)                    its second setting (pure)
 *   0x101e69c6 (record)                1 = the record is valid
 *   the record -> both cell tables, the cells marked used
 *   0x101727e4 (id, record, 0x54, 1, file, line), 0x1017294a (1, id, record, 0x54), 0x101727e4 (id2, ...)
 *   0x101ad7f0 ()                      the lists of used cells for the rest of the camera */
#define PC_TABLE2    0xc292fd88u
#define PC_IDS       0x101e642du
#define PC_ID2       0x101ad959u
#define PC_VALID     0x101e69c7u
#define PC_WRITE     0x101727e5u
#define PC_WRITE1    0x1017294bu
#define PC_LISTS     0x101ad7f1u
#define PC_FILE_NAME 0x101ad90cu
static void hex_line(const char *head, const uint8_t *p, uint32_t n)
{
    /* b holds head + 2 * n + 1; the largest call is head 8 + 2 * 0x2e + 1 = 101, so 96 was one
     * dump short and its final nul corrupted the saved r4 of install_run (round 8). */
    char b[120], *o = put_s(b, head);
    for (uint32_t i = 0; i < n; i++) { o = put_xn(o, p[i], 2); }
    log_line(b);
}
/* ---------------------------------------------------------------- the LUT of the LCD (EXPERIMENT)
 * DISP LUT TEST: the careful probe of the display gamma tables (b3 REPORT, task 6). The EG image has NO
 * reference to 0x2014a000; the format is from the SDK: 32 x u16 per channel R/G/B, two surfaces A/B, the
 * register LTBLASET { IGTAEN bit 0, IGEN bit 1, IGTSL bit 2, GTAEN bit 8, GMEN bit 9, GMTSL bit 10 }.
 * The address of LTBLASET on the Z50 is unknown - three candidates, one at a time, every one restored,
 * and the whole table memory is written back at the end. variant: 1 = a linear ramp, 2 = the LOG10 view
 * tables of agent B5. NOT VERIFIED ON THE CAMERA; VIEW: FILE stays off until this is proven. */
static void ramp_test(uint32_t variant)
{
    static const uint32_t LTBLASET[LTBL_CANDIDATES] = LTBL_CAND;
    volatile uint32_t *lcd = services->disp_lcd;
    uint32_t *words = (uint32_t *)(void *)io;
    log_line(variant == 1u ? "DISP LUT TEST: RAMP - EXPERIMENT, NOT VERIFIED ON THE CAMERA"
                           : "DISP LUT TEST: LOG10 - EXPERIMENT, NOT VERIFIED ON THE CAMERA");
    log_save();
    for (uint32_t i = 0; i < 0x400u / 4u; i++) { words[i] = lcd[DISP_LUT / 4u + i]; }   /* the baseline */
    log_line(z50_save(services, "A:\\LUTLAB_LCD.BIN", io, 0x400) ? "BASELINE SAVED A:\\LUTLAB_LCD.BIN" : "BASELINE NOT SAVED");
    volatile uint16_t *lut = (volatile uint16_t *)(void *)((uint8_t *)services->disp_lcd + DISP_LUT);
    for (uint32_t ch = 0; ch < 3u; ch++) {                               /* the payload, one channel every 0x40 bytes */
        for (uint32_t i = 0; i < 32u; i++) {
            lut[0x20u * ch + i] = variant == 1u ? (uint16_t)(i * 2114u)
                                                : (uint16_t)((uint32_t)(ch == 0u ? SCREEN_LOG10_33 : SCREEN_LOG12_33)[i + 1u] << 6);
        }
    }
    hex_line("  WRITTEN +000:", (const uint8_t *)lut, 16);
    hex_line("  WRITTEN +040:", (const uint8_t *)lut + 0x40, 16);
    for (uint32_t k = 0; k < LTBL_CANDIDATES; k++) {
        volatile uint32_t *reg = (volatile uint32_t *)(uintptr_t)LTBLASET[k];
        uint32_t old = *reg;
        char b[80], *o = put_s(b, "  LTBLASET CANDIDATE "); o = put_x(o, LTBLASET[k]);
        o = put_s(o, " WAS "); put_x(o, old);
        log_line(b);
        *reg = old | 0x600u;                                             /* GMEN | GMTSL: the surface B on */
        for (uint32_t t = 0; t < 4u; t++) { services->tk_dly_tsk(500); step("    +500 MS, ALIVE"); }
        log_value("  SET GMEN|GMTSL, NOW", *reg);
        *reg = old;
        log_value("  RESTORED", *reg);
        log_save();
    }
    for (uint32_t i = 0; i < 0x400u / 4u; i++) { lcd[DISP_LUT / 4u + i] = words[i]; }   /* the baseline back */
    log_line("DISP LUT TEST DONE, THE BASELINE IS BACK");
    log_save();
}
#define PC_OWN       0xc28a31ecu         /* the curve blocks of C-1.. as the camera holds them, 0x248 bytes each */
static void wait_logged(uint32_t halves)     /* time for the camera's tasks to act on what was just written */
{
    for (uint32_t i = 0; i < halves; i++) { services->tk_dly_tsk(500); step("      +500 MS, ALIVE"); }
}
static int cell_store(int32_t slot, uint8_t *record, int slow)
{
    uint32_t id = 0, x = 0, type = 0xff, id2;
    char b[96], *o;
    int32_t ok = ((int32_t (*)(int32_t, uint32_t *, uint32_t *, uint32_t *))PC_IDS)(slot, &id, &x, &type);
    id &= 0xffffu; x &= 0xffu; type &= 0xffu;
    id2 = ((uint32_t (*)(uint32_t))PC_ID2)(id);
    record[0x13] = 0;
    record[0x19] = ((int32_t (*)(const void *))PC_VALID)(record) == 1 ? 0 : 2;
    record[0x14] = 1; record[0x15] = 0; record[0x16] = 0; record[0x17] = 0;
    o = put_s(b, "    4 IDS "); o = put_d(o, (uint32_t)ok); o = put_s(o, " "); o = put_xn(o, id, 4); o = put_s(o, " "); o = put_xn(o, id2, 4);
    o = put_s(o, " X "); o = put_xn(o, x, 2); o = put_s(o, " TYPE "); o = put_xn(o, type, 2); o = put_s(o, " VALID "); put_xn(o, record[0x19], 2);
    log_line(b);
    hex_line("      ", record, 0x2c); hex_line("      ", record + 0x2c, 0x28);
    if (!ok || type != 0 || record[0x19] != 0) { step("    NOT A CUSTOM CELL OR A BAD RECORD, LEFT"); return 0; }
    step("    4A TABLES");
    services->memcpy((void *)(PC_TABLE + (uint32_t)slot * 0x58u + 4u), record, 0x54);
    services->memcpy((void *)(PC_TABLE2 + (uint32_t)slot * 0x58u + 4u), record, 0x54);
    *(volatile uint8_t *)(PC_TABLE + (uint32_t)slot * 0x58u) = 1;
    *(volatile uint8_t *)(PC_TABLE2 + (uint32_t)slot * 0x58u) = 1;
    step("    4B SETTING");
    ((int32_t (*)(uint32_t, const void *, uint32_t, uint32_t, uint32_t, uint32_t))PC_WRITE)(id, record, 0x54, 1, PC_FILE_NAME, 0x223);
    if (slow) { wait_logged(2); }
    step("    4C SETTING, STORE 1");
    ((int32_t (*)(uint32_t, uint32_t, const void *, uint32_t))PC_WRITE1)(1, id, record, 0x54);
    if (slow) { wait_logged(2); }
    step("    4D SECOND SETTING");
    ((int32_t (*)(uint32_t, const void *, uint32_t, uint32_t, uint32_t, uint32_t))PC_WRITE)(id2, record, 0x54, 1, PC_FILE_NAME, 0x227);
    if (slow) { wait_logged(2); }
    step("    4E LISTS");
    ((void (*)(void))PC_LISTS)();
    if (slow) { wait_logged(2); }
    return 1;
}   /* the log survives a hang in the next call */
/* With the camera's tasks running: the files -> the free cells of C-1..C-9. A used cell is left as it is, unless it
 * carries the name of one of our curves (then that curve is written to it again). */
static void install_run(void)
{
    uint8_t *record = io, target[PC_SLOTS];
    uint32_t done = 0, taken = 0, kept = 0, tested = 0;
    char b[96], *o;
    log_value("PICTURE CONTROL: STACK AT", (uint32_t)__builtin_frame_address(0));
    for (uint32_t k = 0; k < PC_SLOTS; k++) {
        o = put_s(b, "  C-"); o = put_d(o, k + 1u);
        if (cell_used(k)) {
            o = put_s(o, " USED ");
            for (uint32_t i = 0; i < 19u && cell_name(k)[i]; i++) { char c = cell_name(k)[i]; *o++ = c >= 32 && c < 127 ? c : '?'; }
            *o = 0;
            log_line(b);
            hex_line("    ", (const uint8_t *)cell_name(k) - 4, 0x2c); hex_line("    ", (const uint8_t *)cell_name(k) + 0x28, 0x2c);
            b[0] = 0;
            kept++;
        } else {
            put_s(o, " FREE");
        }
        if (b[0]) { log_line(b); }
    }
    for (uint32_t j = 0; j < install_count; j++) {
        target[j] = 0xff;
        for (uint32_t k = 0; k < PC_SLOTS; k++) {
            if (cell_used(k) && !(taken >> k & 1u) && same_name(cell_name(k), install_name[j])) { target[j] = (uint8_t)k; taken |= 1u << k; kept--; break; }
        }
    }
    for (uint32_t j = 0; j < install_count; j++) {
        for (uint32_t k = 0; target[j] == 0xff && k < PC_SLOTS; k++) {
            if (!cell_used(k) && !(taken >> k & 1u)) { target[j] = (uint8_t)k; taken |= 1u << k; }
        }
    }
    step("PICTURE CONTROL: LISTING THE CARD");
    ((void (*)(void))PC_SCAN)();
    for (uint32_t j = 0; j < install_count; j++) {
        int32_t file = (int32_t)(PC_FILE_ID + install_file[j]), slot = (int32_t)(PC_SLOT_ID + target[j]);
        if (target[j] == 0xff) { log_two("  NO FREE CELL FOR ", install_name[j]); continue; }
        o = put_s(b, "  C-"); o = put_d(o, target[j] + 1u); o = put_s(o, " <- PICCON"); o = put_d(o, install_file[j]);
        o = put_s(o, " "); put_s(o, install_name[j]);
        step(b);
        services->bzero(record, 0x60);
        if (((int32_t (*)(int32_t, void *))PC_RECORD)(file, record) != 1) { step("    THE CAMERA DOES NOT TAKE THIS FILE"); continue; }
        step("    1 ENTRY READ");
        *(volatile uint32_t *)PC_BUSY = 0;
        const void *curve = ((const void *(*)(int32_t))PC_CURVE)(file);
        *(volatile uint32_t *)PC_BUSY = 0;
        if (!curve) { step("    NO CURVE BLOCK READ"); continue; }
        step("    2 CURVE READ");
        int slow = 0;
        if (!tested) {                                               /* the first cell: slowly, one thing at a time */
            const uint8_t *own = (const uint8_t *)(PC_OWN + target[j] * 0x248u);
            tested = slow = 1;
            hex_line("    OWN ", own, 0x2c); hex_line("    OWN ", own + 0x2c, 0x2c); hex_line("    OWN ", own + 0x21a, 0x2e);
            hex_line("    OUR ", (const uint8_t *)curve, 0x2c); hex_line("    OUR ", (const uint8_t *)curve + 0x2c, 0x2c);
            services->memcpy(io + 0x80, own, 0x242);
            step("    T1 THE CAMERA'S OWN CURVE BLOCK IS WRITTEN BACK");
            ((void (*)(int32_t, const void *))PC_SET_CURVE)(slot, io + 0x80);
            step("    T1 DONE");
            wait_logged(4);
        }
        if (!cell_used(target[j])) {
            services->memcpy(record + 0x2c, record + 0x1a, 0x12);
            if (!cell_store(slot, record, slow)) { continue; }
            step("    4 CELL STORED");
        } else {
            step("    THE CELL HAS THIS NAME ALREADY: ITS CURVE ONLY");
        }
        step("    3 THE CURVE OF THE FILE");
        ((void (*)(int32_t, const void *))PC_SET_CURVE)(slot, curve);
        {                                                                /* doc 14 s1.4: does the cell hold the curve? */
            const volatile uint8_t *own = (const volatile uint8_t *)(PC_OWN + (uint32_t)target[j] * 0x248u);
            uint32_t differ = 0;
            for (uint32_t i = 0; i < 0x242u; i++) { if (own[i] != ((const uint8_t *)curve)[i]) { differ = 1; break; } }
            if (differ) {
                if (block) { block->zero_reject++; }
                step("    CURVE REJECTED: THE CELL DOES NOT HOLD THE CURVE OF THE FILE");
            } else {
                step("    3 CURVE READBACK OK");
            }
        }
        if (slow) { wait_logged(4); }
        done++;
    }
    if (install_count) {                                                 /* the A/B probe of the sliders (doc 03 vs s15) */
        np3_build("ZZ TEST 0101", 1);
        log_line(z50_save(services, NP3_FOLDER "PICCON98.NP3", io, NP3_BYTES)
                     ? "PROBE PICCON98.NP3: THE LAST CURVE WITH THE SLIDERS 01 01 (OURS ARE FF/80) - COMPARE ON THE CAMERA"
                     : "PROBE PICCON98.NP3 NOT SAVED");
    }
    o = put_s(b, "PICTURE CONTROL: LOADED "); o = put_d(o, done); o = put_s(o, " OF "); o = put_d(o, install_count);
    o = put_s(o, ", CELLS LEFT AS THEY WERE "); put_d(o, kept);
    step(b);
    o = put_s(b, "PIC.CTRL: "); o = put_d(o, done); o = put_s(o, " LUTS IN, "); o = put_d(o, kept); put_s(o, " KEPT");
    label_on(b);
    services->tk_dly_tsk(2500);
    label_off();
}

/* work[] -> slot 0, or the binding of the Picture Control that is set now. 0 = no place. */
static int place(const char *name)
{
    if (!block->mode) {
        block->armed = 0;
        slot_fill(0, name);
        block->armed = 1;
        return 1;
    }
    if (!(block->have & 1u)) { put_s(status, " CHANGE PIC.CTRL ONCE FIRST"); return 0; }
    int32_t i = bind_now();
    for (uint32_t k = 0; i < 0 && k < BINDS; k++) { if (!block->bind[k].used) { i = (int32_t)k; } }
    if (i < 0) { put_s(status, " ALL 8 BINDINGS ARE IN USE"); return 0; }
    block->bind[i].used = 0;
    slot_fill((uint32_t)i + 1u, name);
    for (uint32_t k = 0; k < 4u; k++) { block->bind[i].sig[k] = block->sig_now[k]; }
    block->bind[i].used = 1;
    return 1;
}
static void choose(const entry_t *e)
{
    if (!load_entry(e)) {
        put_s(status, e->kind == E_FILE && files[e->index].cube ? " CANNOT READ THIS .CUBE" : " BAD .NKC FILE");
        log_two("CANNOT LOAD ", entry_name(e));
        log_save();
        return;
    }
    if (!need_hook() || !place(entry_name(e))) { return; }
    applied(entry_name(e));
    if (e->kind == E_BUILTIN && e->index == HASSEY_INDEX && !zero_now()) {
        log_line("HASSEY: WITHOUT FROM ZERO SET THE PC TO NEUTRAL OR FLAT (THE MATRIX IS NIKON Z50 -> X2D)");
        log_save();
    }
    if (block->mode) { log_binds(); log_save(); }
}
static void turn_off(void)
{
    if (!block || !hooked(block)) { put_s(status, " OFF"); return; }
    if (!block->mode) { block->armed = 0; }
    else if (bind_now() >= 0) { block->bind[bind_now()].used = 0; }
    applied("OFF");
}

/* The first start after power-on: the hook and the curves of the settings file again.
 * A curve that is not on the card any more is dropped. */
static void restore(void)
{
    uint32_t wanted = 0, kept = 0;
    if (block || !config.magic || !stock_code()) { return; }
    for (uint32_t i = 0; i < BINDS; i++) { wanted += config.bind[i].used != 0; }
    wanted += config.name[0] != 0;
    if (!wanted) { return; }
    log_line("RESTORE FROM LUTLAB.CFG");
    if (!need_hook()) { return; }
    for (uint32_t slot = 0; slot < SLOTS; slot++) {
        const char *name = slot ? config.bind[slot - 1u].name : config.name;
        const entry_t *e = 0;
        if (slot ? !config.bind[slot - 1u].used : !name[0]) { continue; }
        for (uint32_t i = 0; i < entry_count; i++) { if (is_curve(&entries[i]) && equal(entry_name(&entries[i]), name)) { e = &entries[i]; } }
        if (!e || !load_entry(e)) { log_two("  DROPPED, NOT ON THE CARD: ", name); continue; }
        slot_fill(slot, name);
        if (slot) {
            for (uint32_t k = 0; k < 4u; k++) { block->bind[slot - 1u].sig[k] = config.bind[slot - 1u].sig[k]; }
            block->bind[slot - 1u].used = 1;
        } else {
            block->armed = 1;
        }
        log_two("  RESTORED ", name);
        kept++;
    }
    char *o = put_s(status, " RESTORED "); o = put_d(o, kept); o = put_s(o, " OF "); put_d(o, wanted);
    log_binds();
    config_save();
}

/* A name on the top row of the camera's own screen for a moment. */
static z50_osd_t label_screen;
static uint8_t *label_copy;
static void label_off(void)
{
    z50_osd_t now;
    if (!label_copy) { return; }
    uint32_t color = (uint32_t)label_screen.color_stride * TEXT_CELL_H, alpha = (uint32_t)label_screen.alpha_stride * TEXT_CELL_H;
    if (z50_osd(services, &now) && now.color == label_screen.color && now.alpha == label_screen.alpha) {
        services->memcpy(label_screen.color, label_copy, color);
        services->memcpy(label_screen.alpha, label_copy + color, alpha);
        services->cache_clean(label_screen.color, color);
        services->cache_clean(label_screen.alpha, alpha);
    }
    services->free(label_copy);
    label_copy = 0;
}
static void label_on(const char *text)
{
    char b[48];
    label_off();
    if (!z50_osd(services, &label_screen)) { return; }
    uint32_t color = (uint32_t)label_screen.color_stride * TEXT_CELL_H, alpha = (uint32_t)label_screen.alpha_stride * TEXT_CELL_H;
    label_copy = services->malloc(color + alpha, 0);
    if (!label_copy) { return; }
    services->memcpy(label_copy, label_screen.color, color);
    services->memcpy(label_copy + color, label_screen.alpha, alpha);
    put_n(put_s(b, " LUT: "), text, 30);
    text_line(&label_screen, 0, 0, b, TEXT_COLUMNS, paper, mark);
    for (uint32_t y = 0; y < TEXT_CELL_H; y++) {
        uint8_t *a = label_screen.alpha + y * label_screen.alpha_stride;
        for (uint32_t x = 0; x < label_screen.w; x++) { a[x] = 255; }
    }
    services->cache_clean(label_screen.color, color);
    services->cache_clean(label_screen.alpha, alpha);
}

/* The camera has its screen and keys back; we stay and switch curves on live view.
 * Hotkeys: DELETE, or OK held for 0.7 s: the next of OFF, the Log curves, the curve chosen in the menu.
 * Preview: every curve of the menu. DELETE = the next one, DELETE held = the one before, OK held = the picture
 * without the LUT and back.
 * Ends when the loader asks (the Apps line of the menu chosen again). */
static void background(uint32_t chosen, int preview)
{
    static uint32_t ring[2u + BUILTIN_COUNT + FILES_MAX];
    uint32_t count = 0, at = 0, back = 0;
    int32_t now = slot_for_now();
    ring[count++] = ~0u;                                             /* OFF */
    for (uint32_t i = 0; i < entry_count; i++) {
        if (preview ? is_curve(&entries[i]) : entries[i].kind == E_BUILTIN && entries[i].index < BUILTIN_LOGS) { ring[count++] = i; }
    }
    if (!preview && chosen < entry_count && !(entries[chosen].kind == E_BUILTIN && entries[chosen].index < BUILTIN_LOGS)) { ring[count++] = chosen; }
    for (uint32_t i = 1; i < count; i++) { if (now >= 0 && equal(entry_name(&entries[ring[i]]), block->name[now])) { at = i; } }
    log_line(preview ? "PREVIEW: DELETE = NEXT, HELD = BACK, LONG OK = WITHOUT THE LUT" : "BACKGROUND: DELETE OR LONG OK = NEXT CURVE");
    log_save();
    uint32_t held = ~0u, ok_since = 0, delete_since = 0, label_until, switches = 0, seen = 0;
    label_on(now >= 0 ? block->name[now] : "OFF");
    label_until = z50_ms() + 2500u;
    while (!*services->stop_request) {
        uint32_t k = z50_keys(services), now_ms = z50_ms(), down = k & ~held, next = 0, before = 0, compare = 0, long_ok = 0;
        if (!(k & Z50_OK)) { ok_since = 0; }
        else if (down & Z50_OK) { ok_since = now_ms | 1u; }
        else if (ok_since && now_ms - ok_since > 700u) { long_ok = 1; ok_since = 0; }
        if (!preview) {
            next = (down & Z50_DELETE) != 0 || long_ok;
        } else {
            compare = long_ok;
            if (held != ~0u && (down & Z50_DELETE)) { delete_since = now_ms | 1u; }
            else if ((k & Z50_DELETE) && delete_since && now_ms - delete_since > 700u) { before = 1; delete_since = 0; }
            else if (!(k & Z50_DELETE) && delete_since) { next = 1; delete_since = 0; }
        }
        if (held != ~0u) { seen |= k; }
        held = k;
        if (next || before) {
            at = (at + (next ? 1u : count - 1u)) % count;
            back = 0;
            if (ring[at] == ~0u) { turn_off(); }
            else {
                if (preview) { label_on(entry_name(&entries[ring[at]])); }       /* a .cube takes a while to read */
                choose(&entries[ring[at]]);
            }
            label_on(status + 1);                                    /* the status says what happened */
            label_until = now_ms + (preview ? 4000u : 1800u);
            switches++;
        }
        if (compare && at) {
            back = at; at = 0;
            turn_off();
            label_on("WITHOUT THE LUT");
            label_until = now_ms + 4000u;
        } else if (compare && back) {
            at = back; back = 0;
            choose(&entries[ring[at]]);
            label_on(status + 1);
            label_until = now_ms + 4000u;
        }
        if (label_copy && (int32_t)(now_ms - label_until) > 0) { label_off(); }
        services->tk_dly_tsk(30);
    }
    label_off();
    log_value(preview ? "PREVIEW END, SWITCHES" : "BACKGROUND END, SWITCHES", switches);
    log_value("  KEYS SEEN IN BACKGROUND", seen);                    /* which of our key bits the camera gave */
}

static void convert_all(void)
{
    uint32_t cubes = 0, made = 0;
    for (uint32_t i = 0; i < file_count && !*services->stop_request; i++) {
        int saved = 0;
        if (!files[i].cube) { continue; }
        cubes++;
        if (cube_convert(files[i].name, files[i].size, &saved) && saved) { made++; }
    }
    char *o = put_s(status, " CONVERTED "); o = put_d(o, made); o = put_s(o, " OF "); put_d(o, cubes);
    log_line(status);
    log_save();
    scan();                                                          /* the new .NKC files: list again */
    build_entries();
}
static void save_capture(void)
{
    char b[128], *o;
    volatile uint32_t *lcd = services->disp_lcd;
    uint32_t *words = (uint32_t *)(void *)io;
    log_line("SAVE CAPTURE: READING THE LCD CURVE MEMORY");
    log_save();                                                      /* the log survives a hang in the next step */
    for (uint32_t i = 0; i < 0x100u; i++) { words[i] = lcd[DISP_LUT / 4 + i]; }       /* 0x6000..0x6400 of the LCD block */
    int lcd_saved = z50_save(services, "A:\\LUTLAB.LCD", io, 0x400);
    for (uint32_t r = 0; r < 3u; r++) {
        o = put_s(b, "  LCD LUT +"); o = put_xn(o, r * 0x20u, 3); o = put_s(o, ":");
        for (uint32_t i = 0; i < 8u; i++) { o = put_s(o, " "); o = put_x(o, words[r * 8u + i]); }
        log_line(b);
    }
    log_display("NOW");
    log_g();
    log_base(0);
    log_base(1);
    log_line(lcd_saved ? "SAVED A:\\LUTLAB.LCD" : "LUTLAB.LCD NOT SAVED");
    if (!block) { log_save(); put_s(status, lcd_saved ? " SAVED LUTLAB.LCD" : " SAVE FAILED"); return; }
    log_state();
    log_binds();
    for (uint32_t k = 0; k < TABLES; k++) {
        const uint16_t *t = (const uint16_t *)(const void *)block->captured[k];
        o = put_s(b, "  T"); o = put_d(o, k); o = put_s(o, " SRC "); o = put_x(o, block->source[k]); o = put_s(o, " :");
        for (uint32_t i = 0; i < 5u; i++) { o = put_s(o, " "); o = put_d(o, t[i]); }
        o = put_s(o, " .. "); o = put_d(o, t[100]); o = put_s(o, " .. "); put_d(o, t[204]);
        log_line(b);
    }
    int ok = z50_save(services, "A:\\LUTLAB.BIN", block, BLOCK_SIZE);
    if (ok && block->have) {                                         /* the curve of this Picture Control as a file */
        for (uint32_t ch = 0; ch < 3u; ch++) {
            const uint16_t *t = (const uint16_t *)(const void *)block->captured[ch * 2u];
            for (uint32_t i = 0; i < LUT_WORDS; i++) { work[ch][i] = i < LUT_KNOTS ? t[i] : 0; }
        }
        nkc_pack(io, "CAPTURE", work);
        z50_save(services, FOLDER "CAPTURE.NKC", io, NKC_BYTES);
    }
    log_line(ok ? "SAVED A:\\LUTLAB.BIN" : "SAVE FAILED");
    log_save();
    put_s(status, ok ? " SAVED LUTLAB.BIN + .LCD" : " SAVE FAILED");
}

int32_t lutlab_main(const app_api_t *api, uint32_t argc, const char *arg)
{
    int32_t ui[UI_TASK_COUNT];
    (void)argc; (void)arg;
    services = api;
    if (api->version < 1u) { return -1; }
    api->tk_dly_tsk(300);
    ink = z50_yuv_pair(235, 235, 235); paper = z50_yuv_pair(0, 0, 60); mark = z50_yuv_pair(255, 220, 0);
    dim = z50_yuv_pair(150, 150, 150); green = z50_yuv_pair(90, 255, 120);
    io = api->malloc(IO_BYTES, 0);
    if (!io) { return -2; }
    {                                                                /* the log of the previous runs */
        z50_file_t f;
        if (z50_open_read(api, &f, "A:\\LUTLAB.TXT")) {
            uint32_t got = z50_read(api, &f, io, IO_BYTES), from = got > LOG_KEEP ? got - LOG_KEEP : 0;
            api->file_close(&f);
            while (from && from < got && io[from - 1u] != '\n') { from++; }
            for (uint32_t i = from; i < got; i++) { log_text[log_used++] = (char)io[i]; }
        }
    }
    log_line("==== LUTLAB V28");
    block = resident();
    log_value("RESIDENT BLOCK", (uint32_t)block);
    log_line(hooked(block) ? "HOOK IS ON" : stock_code() ? "HOOK IS OFF, STOCK BYTES" : jump_code() ? "ANOTHER HOOK (OLDER LUTLAB)"
                                                                                                    : "UNKNOWN BYTES AT 100E271E");
    config_read();
    if (config.magic) { menu_mode = config.mode; menu_live = config.live; }
    if (config.magic) { menu_live = config.live & 1u; menu_colour = !(config.live & 2u); }
    if (config.magic) {
        menu_zero = config.zero; menu_flat = config.zero_flat; menu_base_use = config.base_use;
        menu_pcbind = config.pcbind; menu_view = config.view; menu_ramp = config.ramp;
    }
    if (block) {
        menu_mode = block->mode; menu_live = block->live; menu_colour = block->colour;
        menu_zero = block->zero; menu_flat = block->zero_flat; menu_base_use = block->base_use;
        menu_pcbind = block->pcbind; menu_view = block->view;
    }
    scan();
    build_entries();
    log_value("CARD FILES", file_count);
    if (files_skipped) { log_value("NAMES TOO LONG OR NOT ASCII", files_skipped); }
    if (block && block->base_have) {                                /* the classes of the captured BASEs:
                                                                       the capture may have happened while the menu was closed */
        if (block->base_have & 1u) { log_base(0); }
        if (block->base_have & 2u) { log_base(1); }
    }
    log_display("AT START");
    restore();
    {                                                                /* the Picture Control files, once */
        z50_file_t f;
        if (z50_open_read(api, &f, NP3_FOLDER "PICCON01.NP3")) { api->file_close(&f); } else { np3_all(0); }
    }
    if (block) { log_state(); }
    log_save();

    uint32_t cursor = 3, chosen = ~0u;                               /* OFF */
    int32_t now = slot_for_now();
    for (uint32_t i = 0; i < entry_count; i++) {
        if (is_curve(&entries[i]) && now >= 0 && equal(entry_name(&entries[i]), block->name[now])) { cursor = chosen = i; }
    }

    ui_suspend(ui);
    screen.copy = 0;
    have_screen = z50_osd(api, &screen.s);
    if (have_screen) {
        z50_osd_save(api, &screen);
        for (uint32_t r = 0; r < TEXT_ROWS; r++) { text_line(&screen.s, 0, r, "", TEXT_COLUMNS, ink, paper); }
        text_line(&screen.s, 0, 0, " LUTLAB V28  VIDEO CURVES", TEXT_COLUMNS, paper, ink);
        text_line(&screen.s, 0, 14, " UP/DOWN MOVE  OK CHOOSE  MENU", TEXT_COLUMNS, dim, paper);
        (void)PREVIEW_ROW;
        for (uint32_t i = 0; i < (uint32_t)screen.s.alpha_stride * screen.s.h; i++) { screen.s.alpha[i] = 255; }
    }
    uint32_t held = ~0u, since = z50_ms(), repeat = 0, in_background = 0, install = 0, shown = ~0u, moved = z50_ms();
    uint32_t bases_seen = block ? block->base_done : 0;
    int32_t pending_at = -1;
    draw(cursor);
    for (;;) {
        if (*api->stop_request) { break; }
        uint32_t k = z50_keys(api), now_ms = z50_ms(), down = k & ~held;
        if (k != held) { since = now_ms; repeat = 0; }
        held = k;
        if ((k & (Z50_UP | Z50_DOWN)) && now_ms - since > (repeat ? 110u : 450u)) {      /* a held arrow repeats */
            down |= k & (Z50_UP | Z50_DOWN); since = now_ms; repeat = 1;
        }
        if (!down) {
            if (pending_at >= 0 && block && block->base_pending < 0 && block->base_done != bases_seen) {
                bases_seen = block->base_done;                           /* the stub has captured: tell and rebuild */
                log_base((uint32_t)pending_at);
                zero_rebuild();
                put_s(status, " BASE CAPTURED, SEE LUTLAB.TXT");
                pending_at = -1;
                draw(cursor);
            }
            if (shown != cursor && now_ms - moved > 250u) { shown = cursor; preview_draw(&entries[cursor]); }   /* the cursor rests */
            api->tk_dly_tsk(20);
            continue;
        }
        moved = now_ms;
        shown = ~0u;
        if (down & Z50_MENU) { break; }
        if (down & Z50_UP) { cursor = cursor ? cursor - 1u : entry_count - 1u; }
        if (down & Z50_DOWN) { cursor = (cursor + 1u) % entry_count; }
        
        const entry_t *e = &entries[cursor];
        if (down & Z50_OK) {
            if (e->kind == E_MODE) {
                menu_mode = !mode_now();
                if (block) { block->mode = menu_mode; }
                if (block && hooked(block)) { applied(menu_mode ? "BY PIC.CTRL" : "ALL PIC.CTRL"); }
                else { config_save(); put_s(status, menu_mode ? " CURVES BY PICTURE CONTROL" : " ONE CURVE FOR ALL"); }
            } else if (e->kind == E_LIVE) {
                menu_live = !live_now();
                if (block) { block->live = menu_live; }
                config_save();
                put_s(status, menu_live ? " LIVE APPLY ON" : " APPLY AT NEXT LOAD");
            } else if (e->kind == E_BACKGROUND) {
                if (need_hook()) { in_background = 1; break; }
            } else if (e->kind == E_OFF) {
                turn_off();
            } else if (is_curve(e)) {
                choose(e);
                chosen = cursor;
            } else if (e->kind == E_UNBIND) {
                for (uint32_t i = 0; block && i < BINDS; i++) { block->bind[i].used = 0; }
                if (block && hooked(block)) { applied("UNBOUND ALL"); } else { put_s(status, " NO BINDINGS"); }
            } else if (e->kind == E_CONVERT) {
                convert_all();
                if (cursor >= entry_count) { cursor = entry_count - 1u; }
            } else if (e->kind == E_SAVE) {
                save_capture();
            } else if (e->kind == E_WINDOW) {
                np3_all(1);
            } else if (e->kind == E_INSTALL) {
                if (block && hooked(block)) {                            /* doc 14 s1.4: the hook must not override the test */
                    block->test = 0;
                    block->zero = 0;
                    menu_zero = 0;
                    block->armed = 0;
                    for (uint32_t i = 0; i < BINDS; i++) { block->bind[i].used = 0; }
                    apply_live();
                    put_s(status, " HOOK OFF - TEST C-1..C-9");
                    log_line("ADD LUTS: THE HOOK IS DISARMED (ARMED 0, BINDINGS CLEARED, STOCK TABLES BACK) FOR THE CAMERA'S OWN C-1..C-9");
                    log_state();
                    log_save();
                }
                install_prepare(chosen);
                if (install_count) { install = 1; break; }
                put_s(status, " NO FILES WRITTEN");
            } else if (e->kind == E_REMOVE) {
                log_line("REMOVE");
                log_save();
                if (block && hooked(block)) {                        /* the firmware's tables back first */
                    uint32_t mode = block->mode, armed = block->armed;
                    block->test = 0;
                    block->mode = 0; block->armed = 0;
                    apply_live();
                    block->mode = mode; block->armed = armed;
                }
                int ok = uninstall();
                log_save();
                put_s(status, ok ? " HOOK REMOVED" : " NOT REMOVED");
            } else if (e->kind == E_COLOUR) {
                menu_colour = !colour_now();
                if (block) { block->colour = menu_colour; }
                if (block && hooked(block)) { applied(menu_colour ? "COLOR ON" : "COLOR OFF"); }
                else { config_save(); put_s(status, menu_colour ? " COLOR OF THE LUT IS USED" : " CURVES ONLY"); }
            } else if (e->kind == E_TEST) {
                if (need_hook()) {
                    block->test = (block->test + 1u) % 3u;
                    applied(!block->test ? "TEST OFF" : block->test == 1u ? "TEST MONO" : "TEST X2");
                    log_g();
                    log_save();
                    if (!block->g_have) { put_s(status, " CHANGE PIC.CTRL ONCE FIRST"); }
                }
            } else if (e->kind == E_PREVIEW) {
                if (need_hook()) { in_background = 2; break; }
            } else if (e->kind == E_ZERO) {
                menu_zero = !zero_now();
                if (block) { block->zero = menu_zero; }
                log_line(menu_zero ? "FROM ZERO: ON - THE CHOSEN PICTURE CONTROL IS PUT ASIDE"
                                   : "FROM ZERO: OFF - THE PICTURE CONTROL COMES BACK");
                if (menu_zero && (!block || !(block->base_have & ((1u << base_use_now()) & 3u)))) {
                    put_s(status, " SET BASE A/B FIRST");
                }
                if (block && hooked(block)) { applied(menu_zero ? "FROM ZERO ON" : "FROM ZERO OFF"); }
                else { config_save(); }
            } else if (e->kind == E_BASEA || e->kind == E_BASEB) {
                if (need_hook()) {
                    block->base_pending = e->kind == E_BASEA ? 0 : 1;
                    pending_at = block->base_pending;
                    put_s(status, e->kind == E_BASEA ? " MAKE A PICTURE: BASE A TAKEN" : " MAKE A PICTURE: BASE B TAKEN");
                    log_line(e->kind == E_BASEA ? "SET BASE A: WAITING FOR THE NEXT JOB (PUT THE PC TO NEUTRAL FIRST)"
                                                : "SET BASE B: WAITING FOR THE NEXT JOB (PUT THE PC TO FLAT FIRST)");
                    config_save();
                    log_save();
                }
            } else if (e->kind == E_BASEUSE) {
                menu_base_use = base_use_now() ^ 1u;
                if (block) { block->base_use = menu_base_use; }
                zero_rebuild();
                if (block && hooked(block)) { applied("BASE SWITCH"); } else { config_save(); }
            } else if (e->kind == E_FLAT) {
                menu_flat = !flat_now();
                if (block) { block->zero_flat = menu_flat; }
                if (menu_flat) {
                    log_line("FLAT TABLES: IDENTITY - THE FIVE 129-POINT GAIN TABLES ONLY (1024 = 1.0); THE 257/65/162/130 ONES STAY BASE");
                }
                if (block && hooked(block)) { applied(menu_flat ? "IDENTITY 129" : "TABLES BASE"); } else { config_save(); }
            } else if (e->kind == E_PCBIND) {
                menu_pcbind = !pcbind_now();
                if (block) { block->pcbind = menu_pcbind; }
                log_line(menu_pcbind ? "PC BIND SLOTS: TODO - NO RELIABLE OBSERVER OF THE CHOSEN PICTURE CONTROL WAS FOUND"
                                     : "PC BIND: OFF");
                if (menu_pcbind) {
                    log_line("  (PC_SET 0x1041e66e HAS NO DIRECT CALLERS IN THE IMAGE; THE BINDING BY THE SLOT NUMBER C-1..C-9 IS NOT WIRED YET)");
                }
                put_s(status, menu_pcbind ? " PC BIND SLOTS: TODO, SEE LUTLAB.TXT" : " PC BIND OFF");
                config_save();
                log_save();
            } else if (e->kind == E_VIEW) {
                menu_view = !view_now();
                if (block) { block->view = menu_view; }
                log_line(menu_view ? "VIEW FILE: NEEDS LCD LUT - STAYING BOTH UNTIL THE LCD LUT IS PROVEN"
                                   : "VIEW: BOTH - THE SCREEN AND THE FILE GET THE SAME CURVE");
                put_s(status, menu_view ? " VIEW FILE: NEEDS LCD LUT" : " VIEW BOTH");
                config_save();
                log_save();
            } else if (e->kind == E_RAMP) {
                menu_ramp = (menu_ramp + 1u) % 3u;
                config_save();
                if (menu_ramp) {
                    if (need_hook()) { ramp_test(menu_ramp); }
                    put_s(status, " RAMP TEST DONE, SEE LUTLAB.TXT");
                } else {
                    put_s(status, " DISP LUT TEST OFF");
                }
                log_save();
            } else {
                break;
            }
        }
        draw(cursor);
    }
    if (have_screen) { z50_osd_restore(api, &screen); }
    have_screen = 0;
    ui_resume(ui);
    if (install) { install_run(); }
    if (in_background) { background(chosen, in_background == 2u); }
    log_line("EXIT");
    log_save();
    api->free(io);
    return 0x600d;
}
