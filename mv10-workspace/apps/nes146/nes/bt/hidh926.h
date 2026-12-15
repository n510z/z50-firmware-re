/* SPDX-License-Identifier: GPL-3.0-or-later
 * HIDH926 shared block: one layout for the ARM926 code (hidh926.c) and the EG application (btpad.h).
 * Lines of 32 bytes; each line has one writer: the command line the EG, every other line the ARM926.
 * The EG cleans the command line before the command; the ARM926 cleans its lines after each change.
 */
#ifndef HIDH926_H
#define HIDH926_H
#include <stdint.h>

#define HIDH_BASE          0xc1235d00u     /* stock blob: zero padding up to the page table 0xc1238000 */
#define HIDH_LIMIT         0xc1238000u
#define HIDH_MAGIC         0x48444948u     /* "HIDH" */
#define HIDH_VERSION       3u              /* 2 = S150 (cache by kernel svc), 3 = S151 */
#define HIDH_COMMAND_MAGIC 0x434d4448u     /* "HDMC" */
#define HIDH_EVENT         0x4009u         /* CAM_GETRSSI_COMPLETE slot: free on the EG, never sent by the stack here */
#define HIDH_TAG_STATUS    0x53000000u     /* p2 of HIDH_EVENT: 'S' | detail; p1 = state | status << 16 */
#define HIDH_TAG_REPORT    0x52000000u     /* p2: 'R' | seq << 8 | length; p1 = report slot */
#define HIDH_RING          16u
#define HIDH_REPORT_MAX    30u
#define HIDH_LOG           128u   /* power of two */

enum { HIDH_OP_OPEN = 1, HIDH_OP_CLOSE = 2, HIDH_OP_STATUS = 3 };
enum { HIDH_IDLE, HIDH_LINKING, HIDH_CONTROL, HIDH_INTERRUPT, HIDH_READY, HIDH_CLOSING, HIDH_ERROR = 14 };

typedef struct {                  /* EG writes */
    uint32_t magic, seq, op;
    uint8_t address[6];           /* as in the inquiry record +1..+6 (most significant first) */
    uint8_t pad[14];
} hidh_command_t;

typedef struct {                  /* ARM926 writes */
    uint32_t state, status, result, stamp;
    uint16_t cid_control, cid_interrupt;
    uint32_t reports, commands, last_command;
    uint32_t link_events, last_link, channel_events, last_channel;
    uint32_t spare[4];
} hidh_status_t;

typedef struct {
    uint8_t length, seq, data[HIDH_REPORT_MAX];
} hidh_report_t;

typedef struct {
    uint32_t lr, tag, format, arg[5];
} hidh_log_t;

typedef struct __attribute__((aligned(32))) {
    uint32_t magic, version;
    uint32_t entry_command, entry_log;    /* Thumb addresses, read by the patcher */
    uint32_t spare[4];
    hidh_command_t command;               /* +0x20 */
    hidh_status_t status_line;            /* +0x40 (64 bytes: two lines) */
    hidh_report_t ring[HIDH_RING];        /* +0x80 */
    uint32_t log_count, log_spare[7];     /* +0x280 */
    hidh_log_t log[HIDH_LOG];             /* +0x2a0 */
} hidh_shared_t;

#define HIDH_OFFSET_COMMAND 0x20u
#define HIDH_OFFSET_STATUS  0x40u
#define HIDH_OFFSET_RING    0x80u
#define HIDH_OFFSET_LOGN    0x280u
#define HIDH_OFFSET_LOG     0x2a0u
_Static_assert(sizeof(hidh_status_t) == 64, "status: two lines");
_Static_assert(sizeof(hidh_report_t) == 32, "report: one line");
_Static_assert(__builtin_offsetof(hidh_shared_t, command) == HIDH_OFFSET_COMMAND, "layout");
_Static_assert(__builtin_offsetof(hidh_shared_t, status_line) == HIDH_OFFSET_STATUS, "layout");
_Static_assert(__builtin_offsetof(hidh_shared_t, ring) == HIDH_OFFSET_RING, "layout");
_Static_assert(__builtin_offsetof(hidh_shared_t, log_count) == HIDH_OFFSET_LOGN, "layout");
_Static_assert(__builtin_offsetof(hidh_shared_t, log) == HIDH_OFFSET_LOG, "layout");
#endif
