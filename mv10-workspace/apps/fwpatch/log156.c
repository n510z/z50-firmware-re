/* SPDX-License-Identifier: GPL-3.0-or-later
 * S156-LOG: the S155-LOG power-on journal (log155.c) without exclusive accesses.
 *
 * S155 (EG1630WN) bricked the camera at power-on and booted again once the 18 hooks were taken out
 * of a RAM copy (SAPP resume-r12, 18.11.2026). Its __atomic_fetch_add calls compile to ldrex/strex
 * retry loops on the ring header. The firmware maps the ring (section 0xd03) Normal, non-cacheable,
 * shareable (0x14422): exclusives there need a global monitor in the interconnect, and the camera
 * evidently answers STREX "failed" every time, so the first hooked call spun forever. QEMU always
 * lets STREX succeed, which is why the bench and the QEMU boot passed.
 *
 * Here every header update is a plain load and store. Two cores may rarely race on a counter, which
 * at worst loses or overwrites one record; nothing in this file loops except the bounded 32-byte copy
 * and the 24-word header clear. Same ring, header, record layout and magic as S155 (HDR[5] = 2), so
 * apps/usb/z50_bootlog.py reads it unchanged.
 */
#include <stdint.h>

#define RING_BASE   0xd0388000u
#define RING_BYTES  0x8000u
#define HDR_WORDS   32u
#define REC_BYTES   64u
#define CAPACITY    ((RING_BYTES - HDR_WORDS * 4u) / REC_BYTES)
#define MAGIC       0x35353153u                 /* 'S155': the reader's format */
#define MAX_ID      24u
#define PER_ID      48u                         /* records per hook, so frequent hooks cannot flood */

#define HDR         ((volatile uint32_t *)RING_BASE)
/* HDR[0] magic, [1] next index, [2] capacity, [3] dropped (full), [4] record size, [5] version,
 * [6] dropped (per-hook limit), [8 + id] calls seen per hook id */

static int ram_ok(uint32_t p, uint32_t n)
{
    uint32_t e = p + n;
    if (e < p) {
        return 0;
    }
    return (p >= 0xc0000000u && e <= 0xce9e0000u) || (p >= 0xcea00000u && e <= 0xd4dcb400u);
}

/* Plain read-modify-write; returns the old value. Deliberately not atomic (see above). */
static uint32_t bump(volatile uint32_t *word)
{
    uint32_t old = *word;
    *word = old + 1u;
    return old;
}

void log155_entry(uint32_t id, const uint32_t *saved, uint32_t spec)
{
    /* saved: r0 r1 r2 r3 r12 lr as pushed by the trampoline */
    if (HDR[0] != MAGIC) {
        HDR[1] = 0;
        HDR[2] = CAPACITY;
        HDR[3] = 0;
        HDR[4] = REC_BYTES;
        HDR[5] = 2;
        HDR[6] = 0;
        for (uint32_t i = 8; i < HDR_WORDS; i++) {
            HDR[i] = 0;
        }
        HDR[0] = MAGIC;
    }
    if (id >= MAX_ID) {
        return;
    }
    if (bump(&HDR[8 + id]) >= PER_ID) {
        bump(&HDR[6]);
        return;
    }
    uint32_t index = bump(&HDR[1]);
    if (index >= CAPACITY) {
        bump(&HDR[3]);
        return;
    }
    volatile uint32_t *r = (volatile uint32_t *)(RING_BASE + HDR_WORDS * 4u + index * REC_BYTES);
    uint32_t flags = 0;
    uint32_t pointer = saved[spec & 3u] + (spec >> 8);
    r[1] = id;          /* no core number: an mrc in a user-mode task would trap */
    r[2] = saved[0];
    r[3] = saved[1];
    r[4] = saved[2];
    r[5] = saved[3];
    r[6] = saved[5];
    r[7] = (uint32_t)saved + 24u;
    if ((spec & 0x80u) && ram_ok(pointer, 32u)) {
        volatile uint8_t *dst = (volatile uint8_t *)&r[8];
        const volatile uint8_t *src = (const volatile uint8_t *)pointer;
        for (uint32_t i = 0; i < 32u; i++) {
            dst[i] = src[i];
        }
        flags |= 1u;
    } else {
        for (uint32_t i = 8; i < 16u; i++) {
            r[i] = 0;
        }
    }
    r[1] |= flags << 16;
    r[0] = index + 1u;                          /* seq last: a record with seq is complete */
}
