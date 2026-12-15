/* SPDX-License-Identifier: GPL-3.0-or-later
 * S155-LOG: passive boot/power-on journal in RAM, read over USB after the camera is on.
 *
 * Every hook trampoline (build_log155.py) saves r0-r3, r12, lr on the stack and calls
 * log155_entry(id, saved, spec) before replaying the displaced instructions. This function only
 * READS registers and memory and writes into its own ring; it changes nothing the camera uses.
 *
 * Ring: 0xd0388000, 32 KB, in the unused frame-buffer pool 0x1f (written by the S36/S47/S48 diag
 * loggers on the camera; never changed in the S31/S32 logs). Header 128 bytes, then 510 records of
 * 64 bytes; at most 48 per hook (calls are still counted). When full, logging stops (the boot
 * sequence is what we want); the PC re-arms it by writing 0 to the magic word (FEE3).
 *
 * Record: +0 seq (1..), +4 id | flags << 16 (bit0 = memory copied),
 *         +8 r0 r1 r2 r3, +0x18 lr (caller), +0x1c sp at entry,
 *         +0x20 32 bytes at regs[spec & 3] + (spec >> 8) if that lies inside known RAM.
 */
#include <stdint.h>

#define RING_BASE   0xd0388000u
#define RING_BYTES  0x8000u
#define HDR_WORDS   32u
#define REC_BYTES   64u
#define CAPACITY    ((RING_BYTES - HDR_WORDS * 4u) / REC_BYTES)
#define MAGIC       0x35353153u                 /* 'S155' */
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

void log155_entry(uint32_t id, const uint32_t *saved, uint32_t spec)
{
    /* saved: r0 r1 r2 r3 r12 lr as pushed by the trampoline */
    if (HDR[0] != MAGIC) {
        HDR[1] = 0;
        HDR[2] = CAPACITY;
        HDR[3] = 0;
        HDR[4] = REC_BYTES;
        HDR[5] = 1;
        HDR[6] = 0;
        for (uint32_t i = 8; i < HDR_WORDS; i++) {
            HDR[i] = 0;
        }
        __atomic_thread_fence(__ATOMIC_SEQ_CST);
        HDR[0] = MAGIC;
    }
    if (id >= MAX_ID) {
        return;
    }
    uint32_t seen = __atomic_fetch_add((uint32_t *)&HDR[8 + id], 1u, __ATOMIC_RELAXED);
    if (seen >= PER_ID) {
        __atomic_fetch_add((uint32_t *)&HDR[6], 1u, __ATOMIC_RELAXED);
        return;
    }
    uint32_t index = __atomic_fetch_add((uint32_t *)&HDR[1], 1u, __ATOMIC_SEQ_CST);
    if (index >= CAPACITY) {
        __atomic_fetch_add((uint32_t *)&HDR[3], 1u, __ATOMIC_RELAXED);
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
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    r[0] = index + 1u;                          /* seq last: a record with seq is complete */
}
