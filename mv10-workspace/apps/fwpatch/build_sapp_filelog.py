"""Card logger + optional RAM recovery, using the dumped DSC BootLoader API.

Bootstrap is below one sector; stage two is read in 128-byte requests to avoid
direct full-sector DMA to the payload. Hardware reinitialization is unverified.
PIO writes only the single preallocated BOOTLOG.BIN sector identified by a nonce
and the actual successful ROM read command. No FAT metadata or NOR writes.

r2: the loader's deinit 0xa17c ends in 0x5bc -> 0x454, which clears the GIC
distributor/CPU-interface enables and every IRQ enable. The card driver waits for
its IRQ 0xE6 and for timer ticks (IRQ 0x1D, delay 0x740), so r1 hung inside
0x9bd8 with the LED left on. r2 repeats the loader's own start-up (0xa26c-0xa2a4,
0xa2ec) before card init and reports progress on the LED (LED-off pulses):
  1 code runs | 2 card init | 3 mounted | 4 DIAGSTG.BIN checked | 5 BOOTLOG.BIN located
  then slow endless blink = diagnostic complete, fast endless blink = stopped on an error,
  LED steady = hang after the last group.

r3: r2 on camera showed about 1, 2, (3), 4 groups and left BOOTLOG.BIN untouched, so card
re-init and mount work. The sector is now proven by a PIO read (sapp_pio_log.py), and an
error repeats its code forever (the same group again and again, long pause):
  1 card init | 2 mount | 3 DIAGSTG.BIN read/checksum | 4 BOOTLOG.BIN open/read |
  5 BOOTLOG sector not seen by the ROM read | 6 PIO read at that sector != file |
  7 PIO write/read-back failed | 8 WN/DDR mismatch (details in BOOTLOG.BIN)

r3 worked on camera (stage 6 in BOOTLOG.BIN). resume = the same diagnostic prefix, then log stage 7 and
the hand-over in resume_asm(); the diagnostic build stays byte-identical. resume-r1 hung after LED group 6;
r2 (+WN prologue) also stopped after group 6, without log stage 8; r3 drops 0xa838 and follows the
camera-proven SAPPSTEP order; r3 stopped in 0x10023cc4(1) (DDR PLL never relocks), so r4 keeps the
loader's DDR set-up (see resume_asm). r4 reached the jump (LED off) but no screen; r5 first maps
which DDR the loader set-up really provides: only 0xA0000000-0xDFFFFFFF. r6 runs WN's DDR set-up
the way WN does (after 0xa838, I-cache on), logs every step, skips the progress LED and the first copy.
r6 sat in 0xa838's uncached poll time-outs; r7 caches before it and shows the phase on core 1.
r7: LED off for 15 min, log 8 only -> 0xa838 wedges the bus; r8 runs 0x854 before it (loader order).
r8: log 0x55 -> parts 1-6 of 0xa838 pass, part 7 (0xa778 on 0x2002c800) hangs; r9 skips the c800 blocks.
r9: log 0x5A, then steady -> 0x7F1xxxxx dies at 0xa838's tail writes; r10 continues from boot SRAM.
r10: log 0x40 (whole WN DDR set-up ran), DDR still 0xA0-0xDF; WN opens 2 GiB with its address windows
right after 0x10020394 (from NOR on a normal boot) - r11 sets them before the scan and the copy.
r11: scan all 32 points good (2 GiB), then steady: 0x15bc reads the loader's pin table at 0x7F00000C,
dead after the tail; r12 uses no loader ROM/data after the tail (GPIO register, own core-1 park in SRAM).
r12 BOOTED the camera (18.11), but the menu update failed: the copy's map-back (0x101aaac0) kept 0x100-0x106
on RAM, so the updater never reached NOR (NOR verified unchanged over USB). r13 runs WN unmodified apart from
the hand-over patches and makes the S155 ring section cacheable so its ldrex/strex can complete.
"""
import hashlib
import json
import struct
from pathlib import Path
import keystone
import build_sapp_recovery as recovery
from sapp_pio_log import PIO_ASM

HERE = Path(__file__).resolve().parent
OUT = recovery.b.OUT_DIR / 'resume-r13'
LOAD = 0x7F100000
STAGE2 = 0x7F104000
STACK = 0x7F103000
BOOT = HERE.parents[1] / 'evidence/camera/HWBOOT-4-2026-11-14.BIN'
# Count-loop lengths from SAPPSTEP (read on camera): pulse half-period, group pause.
# code_half is the error-code pulse; equal to half on the card, distinct only in tests.
# 0xa838 = 0xa7f0 on both DDR controllers, 0xa778 on five blocks of each, then four writes.
A838_PARTS = [(0x2002e000, 0xa7f0), (0x2004e000, 0xa7f0)] + [
    (ctrl + block, 0xa778) for ctrl in (0x20020000, 0x20040000) for block in (0x8800, 0x9800, 0xa800, 0xb800, 0xc800)]
# Camera r8: part 6 (0xa778 on 0x2002c800) hangs the bus on the card path; skip it and its twin on controller 2.
A838_SKIP = (6, 11)
# 0xa838's tail (0xa89c-0xa8c0): (register, value, log stage after the write).
A838_TAIL = [(0x20021004, 0, 0x5c), (0x20041004, 0, 0x5d), (0x20020000, 1, 0x5e), (0x20040000, 1, 9)]
# r10: boot SRAM for the code after the tail writes (the loader's stacks are at 0x04008E00/0x04008F00,
# its mailbox at 0x04008FF0); TRAMP = DDR section right after the code copy, identity and executable
# in WN's table (section 0x040 is XN there).
POST, POST_LIMIT = 0x04008000, 0x04008C00
TRAMP = 0xCCB00000
# WN 0x1002bdc4-0x1002be40, right after its DDR set-up: two 1 GiB DDR windows, 0x80000000 and 0xC0000000
# (r5/r10 scans: 0xA0000000-0xDFFFFFFF before them). WN runs them from NOR; a copy running in DDR must not.
WINDOW_WRITES = [(0x20016020, 0x40000000), (0x20016024, 0x80000000), (0x20016028, 0x40000000),
                 (0x2001602c, 0xc0000000), (0x20016030, 0x80000000), (0x20016034, 0), (0x20016038, 0x30000),
                 (0x2001603c, 0x80000000), (0x20016d50, 0x40000000), (0x20016d54, 0x80000000),
                 (0x20016d58, 0x40000000), (0x20016d5c, 0xc0000000), (0x20016000, 1), (0x20016d40, 1)]
WINDOWS_END = 0x1002be44
# Card power = loader pin 0xA9 (ROM pin table 0x19274: bit 9 of 0x04282028, write-mask bit 25), as 0x15f4 writes it.
CARD_POWER = 0x04282028
# r13: S155 ring 0xd0388000 lies in section 0xd03, mapped Normal non-cacheable shareable by WN (0x14422);
# 0x14426 = inner write-back, as WN maps its own code.
RING_SECTION, RING_ATTR_WN, RING_ATTR = 0xd0300000, 0x14422, 0x14426
LED_TIMING = dict(half=0x1E8480, pause=0x7A1200, code_half=0x1E8480, slow=0x7A1200)

# GPIO 0x89 = 0x04282020 bit 9 (write-mask bit 25); LED on when bit 9 is set.
LED_PULSES = '''
    led_pulses:
        movw r2,#0x2020
        movt r2,#0x0428
    lp_next:
        mov.w r3,#0x2000000
        str r3,[r2]
        mov r3,r1
    lp_off:
        subs r3,#1
        bne lp_off
        movw r3,#0x200
        movt r3,#0x200
        str r3,[r2]
        mov r3,r1
    lp_on:
        subs r3,#1
        bne lp_on
        subs r0,#1
        bne lp_next
        bx lr
'''


def led_asm(t):
    """led_group(r0 pulses), led_pulses(r0 count, r1 half-period), fail_code(r0 code); uses r0-r4."""
    return f'''
    led_group:
        push {{lr}}
        ldr r1,={t['half']:#x}
        bl led_pulses
        ldr r3,={t['pause']:#x}
    lg_pause:
        subs r3,#1
        bne lg_pause
        pop {{pc}}
    fail_code:
        cpsid i
        mov r4,r0
    fc_loop:
        mov r0,r4
        ldr r1,={t['code_half']:#x}
        bl led_pulses
        ldr r3,={t['pause']*2:#x}
    fc_pause:
        subs r3,#1
        bne fc_pause
        b fc_loop
''' + LED_PULSES


def assemble(text, address, thumb=True):
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_THUMB if thumb else keystone.KS_MODE_ARM)
    return bytes(ks.asm(text, address)[0])


def call(address):
    return f'movw r3, #{address & 0xffff}; movt r3, #{address >> 16}; blx r3'


def string(label, text):
    return label + ':\n.byte ' + ','.join(str(b) for b in text.encode('ascii')+b'\0') + '\n.align 2\n'


def legacy_resume_asm(candidate):
    """Unreached in diagnostic mode; kept so the camera-proven filelog-r3 DIAGSTG.BIN stays byte-identical."""
    return f'''
    resume:
        adr.w r0, handoff
        movs r1,#7
        bl checkpoint
        adr.w r1, recovery_blob
        ldr r0, ={LOAD:#x}
        movw r2, #{len(candidate)-16}
    install:
        ldrb r3,[r1],#1
        strb r3,[r0],#1
        subs r2,#1
        bne install
        dsb sy
        {call(0xa17c)}
        cmp r0,#1
        bne done
        cpsid if
        ldr r0, ={LOAD:#x}
        {call(0x12a5c)}
        b done
'''


def resume_asm(candidate, timing=LED_TIMING):
    """Start WN after its own DDR set-up, in the loader's own order (0x854 before 0xa838).

    r8: camera r7 logged stage 8 only; the LED went off and stayed off for 15 min. Only core 1's
    monitor could switch it off, and the first thing it does in phase 1 is exactly that, so core 1
    ran and then stopped inside a register-only count loop: the bus itself hung (instruction fetch),
    i.e. 0xa838 does not time out slowly on this path, it wedges. The loader's EG start (0xa1ec) runs
    0xa17c first, which ends in 0x854 ([0x28000000]=0; start-up 0x82c writes 7); r6/r7 postponed 0x854
    until after the DDR set-up to keep the log. r8 keeps the loader order: light deinit (log 8), I-cache
    on, 0x854 (log 0x10), 0xa838 as its twelve ROM parts A838_PARTS (logs 0x50+i, word 14 bit i = that
    part's last poll timed out). Every log write sets [0x28000000]=7 for the write only (checkpoint_soft).
    Core 1 stays in the loader's park loop until 0x12a5c. No LED change until the jump.

    Camera: r4 jumped (LED off) but no screen; r5's scan showed that the loader's card path
    brings up DDR only at 0xA0000000-0xDFFFFFFF (0x80000000-0x9FFFFFFF and 0xE0000000+ dead),
    while WN uses 2 GiB, so 0x10020394 is required. Without 0xa838 its PLL never locks (r3);
    r1/r2 with 0xa838 stopped somewhere unlogged (r2's log died at 0x854), r6/r7 inside 0xa838.

    r9: camera r8 logged 0x55: 0x854 and the gated log work, parts 1-6 of 0xa838 return without
    time-outs, part 7 (0xa778 on 0x2002c800/0x2002cc00/0x2002c000) never returns. r9 skips the
    A838_SKIP parts (the c800 blocks of both controllers; stages 0x56 and 0x5B are never logged)
    and stops with LED code 1 when a log write fails, so a steady LED always means a hang.

    r10: camera r9 logged 0x5A (every part returned) and then hung with the LED steady, so not even
    the failure blink ran: the code at 0x7F1xxxxx does not survive 0xa838's tail writes. The loader
    itself moves its stack to boot SRAM (0x154: sp 0x04008E00) before 0xa838 and then only runs ROM
    and NOR code. r10 copies the rest of the hand-over (post_asm) to boot SRAM POST and continues
    there; the firmware entry trampoline goes to DDR (TRAMP) because WN's table maps 0x040xxxxx XN.
    """
    parts = [(base, fn, i) for i, (base, fn) in enumerate(A838_PARTS) if i not in A838_SKIP]
    table = ','.join(f'{base:#x},{fn:#x},{i}' for base, fn, i in parts)
    post, entry = build_post(timing)
    return f'''
    resume:
        adr.w r0, handoff
        movs r1,#7
        bl checkpoint
        cpsid if
        movs r0,#0
        mcr p15,0,r0,c8,c7,0
        dsb sy
        isb sy
        {call(0x6ec)}
        movs r0,#1
        {call(0x5bc)}
        cpsid if
        ldr sp,={recovery.b.DDR_INIT_SP:#x}
        movs r1,#8
        bl checkpoint_soft
        movs r0,#0
        mcr p15,0,r0,c7,c5,0
        mrc p15,0,r0,c1,c0,0
        orr r0,r0,#0x1000
        mcr p15,0,r0,c1,c0,0
        isb sy
        {call(0x854)}
        movs r1,#0x10
        bl checkpoint_soft
        ldr sp,=0x04008E00
        bl a838_parts
        @ 0x7F1xxxxx does not survive the tail writes: the rest runs from boot SRAM with this report
        ldr r0,={POST:#x}
        ldr r1,=post_blob
        movw r2,#{len(post)//4}
    move_post:
        ldr r3,[r1],#4
        str r3,[r0],#4
        subs r2,#1
        bne move_post
        ldr r0,={POST:#x}
        ldr r1,=post_blob
        movw r2,#{len(post)//4}
    check_post:
        ldr r3,[r1],#4
        ldr r4,[r0],#4
        cmp r3,r4
        bne post_bad
        subs r2,#1
        bne check_post
        ldr r0,={POST:#x}
        mov r1,r7
        movs r2,#{(512+12)//4}
    move_report:
        ldr r3,[r1],#4
        str r3,[r0],#4
        subs r2,#1
        bne move_report
        dsb sy
        movs r0,#0
        mcr p15,0,r0,c7,c5,0
        dsb sy
        isb sy
        ldr r0,={entry|1:#x}
        bx r0
    post_bad:
        movs r1,#0x1f
        bl checkpoint_soft
        movs r0,#9
        b fail_code

    @ 0xa838 as its ROM parts (A838_SKIP left out), same stack as the loader (0x04008E00);
    @ log 0x50+i after part i, [r7,#56] bit i = part i's last poll (0xbea8) timed out
    a838_parts:
        push {{r4-r6,lr}}
        movs r0,#0
        str r0,[r7,#56]
        adr.w r4, a838_table
        movs r6,#{len(parts)}
    a838_next:
        ldr r0,[r4],#4
        ldr r3,[r4],#4
        ldr r5,[r4],#4
        blx r3
        cbz r0, a838_logged
        ldr r1,[r7,#56]
        movs r2,#1
        lsls r2,r2,r5
        orrs r1,r2
        str r1,[r7,#56]
    a838_logged:
        add.w r1,r5,#0x50
        bl checkpoint_soft
        subs r6,#1
        bne a838_next
        pop {{r4-r6,pc}}
        .align 2
    a838_table:
        .word {table}
''' + CHECKPOINT_SOFT


# r1 = stage; refresh PLL words, write; a failed write stops here with LED code 1;
# [0x28000000] is 7 for the write only (0x854 clears it before 0xa838, as the loader does)
CHECKPOINT_SOFT = '''
    checkpoint_soft:
        push {r4-r6,lr}
        adr.w r0,captured
        ldr r0,[r0]
        cmp r0,#2
        bne soft_done
        mov.w r5,#0x28000000
        ldr r6,[r5]
        movs r0,#7
        str r0,[r5]
        dsb sy
        ldr r0,=0x20024100
        ldr r2,[r0]
        str r2,[r7,#24]
        ldr r2,[r0,#0x200]
        str r2,[r7,#28]
        ldr r0,=0x20044100
        ldr r2,[r0]
        str r2,[r7,#32]
        ldr r2,[r0,#0x200]
        str r2,[r7,#36]
        str r1,[r7,#4]
        mov r0,r7
        movs r2,#15
        movs r3,#0
    soft_sum:
        ldr r4,[r0],#4
        add r3,r4
        subs r2,#1
        bne soft_sum
        rsbs r3,r3,#0
        str r3,[r7,#60]
        mov r0,r7
        bl pio_write
        str r6,[r5]
        dsb sy
        cmp r0,#0
        beq soft_done
        movs r0,#1
        b fail_code
    soft_done:
        pop {r4-r6,pc}
'''


def fw_enter_asm():
    """Both cores, MMU off: firmware table (TTBR0 = PT_RAM), MMU on, enter the repaired copy."""
    b = recovery.b
    return f'''
        movs r0,#0
        mcr p15,0,r0,c8,c7,0
        mcr p15,0,r0,c7,c5,0
        mcr p15,0,r0,c7,c5,6
        mcr p15,0,r0,c2,c0,2
        mov.w r0,#-1
        mcr p15,0,r0,c3,c0,0
        ldr r0,={b.PT_RAM:#x}
        mcr p15,0,r0,c2,c0,0
        dsb sy
        isb sy
        mrc p15,0,r0,c1,c0,0
        bic r0,r0,#2
        orr r0,r0,#1
        mcr p15,0,r0,c1,c0,0
        isb sy
        ldr r0,={b.FW_ENTRY:#x}
        bx r0
        .align 2
        .ltorg
'''


def post_asm(timing=LED_TIMING):
    """The hand-over after 0xa838's parts, run from boot SRAM POST (r10).

    POST starts with the moved report (512 bytes) and captured (12), then: log 0x11 (running from
    SRAM), 0xa838's four tail writes with logs 0x5C, 0x5D, 0x5E, 9, WN prologue (A), the four calls of
    0x10020394 (B-E), WN's DDR windows (0x13), DDR scan (0x20-0x40), card power off, copy, verify, patch, trampoline to TRAMP,
    LED off, TRAMP|1 for both cores. r12: core 1 is moved from the loader's park loop to core1_wait at
    once, the card is powered off through its GPIO register: nothing of the loader is used after the tail.
    """
    b = recovery.b
    patches = resume_patches()
    steps = []
    for stage, (fn, r0, r1) in zip((0xb, 0xc, 0xd, 0xe), [(0x100235d0, 0, 1), (0x10023cc4, 1, None),
                                                          (0x100235d0, 0, 2), (0x10023cc4, 2, None)]):
        steps.append(f'''
        movs r0,#{r0}
        {'' if r1 is None else f'movs r1,#{r1}'}
        {call(fn)}
        ldr sp,={b.DDR_INIT_SP:#x}
        movs r1,#{stage}
        bl checkpoint_soft''')
    tail = ''.join(f'''
        ldr r0,={addr:#x}
        movs r1,#{value}
        str r1,[r0]
        dsb sy
        movs r1,#{stage:#x}
        bl checkpoint_soft''' for addr, value, stage in A838_TAIL)
    tramp = assemble(fw_enter_asm(), TRAMP)
    windows = ''.join(f'''
        ldr r0,={addr:#x}
        ldr r1,={value:#x}
        str r1,[r0]''' for addr, value in WINDOW_WRITES)
    return f'''
    report:
        .space 512
    captured:
        .word 0,0,0
    core1_go:
        .word 0
    post_entry:
        ldr sp,=0x04008E00
        ldr r7,={POST:#x}
        @ core 1 leaves the loader's park loop (ROM) now and waits in this SRAM for core1_go
        ldr r0,=0x04008ff0
        adr.w r1, core1_wait
        orr r1,r1,#1
        str r1,[r0]
        dsb sy
        ldr r1,=0xbabebabe
        str r1,[r0,#8]
        dsb sy
        sev
        movs r1,#0x11
        bl checkpoint_soft
        {tail}
        ldr sp,={b.DDR_INIT_SP:#x}
        mrc p15,0,r0,c1,c0,1
        orr r0,r0,#0x40
        bic r0,r0,#0x6000
        mcr p15,0,r0,c1,c0,1
        isb sy
        ldr r0,=0x04264000
        movs r1,#0x21
        str r1,[r0]
        ldr r1,=0x153b0803
        str r1,[r0,#0x20]
        {call(0x100202b8)}
        {call(0x1002d700)}
        ldr sp,={b.DDR_INIT_SP:#x}
        movs r1,#0xa
        bl checkpoint_soft
        {''.join(steps)}
        {windows}
        dsb sy
        movs r1,#0x13
        bl checkpoint_soft
        bl ddr_scan
        ldr r0,={CARD_POWER:#x}
        mov.w r1,#0x2000000
        str r1,[r0]
        dsb sy
        ldr r0,={b.CODE_COPY:#x}
        ldr r1,={b.NOR_BASE:#x}
        mov.w r2,#{b.CODE_SIZE:#x}
    copy2:
        ldm r1!,{{r3-r6}}
        stm r0!,{{r3-r6}}
        subs r2,#16
        bne copy2
        dsb sy
        ldr r0,={b.CODE_COPY:#x}
        ldr r1,={b.NOR_BASE:#x}
        mov.w r2,#{b.CODE_SIZE:#x}
    verify2:
        ldr r3,[r0],#4
        ldr r4,[r1],#4
        cmp r3,r4
        bne copy_bad
        subs r2,#4
        bne verify2
        adr.w r4, patches
        ldr r6,[r4],#4
        ldr r5,={b.CODE_COPY + b.FW_OFF:#x}
    patch_record2:
        ldr r0,[r4],#4
        ldr r1,[r4],#4
        add r0,r5
    patch_byte2:
        ldrb r2,[r4],#1
        strb r2,[r0],#1
        subs r1,#1
        bne patch_byte2
        adds r4,#3
        bic r4,r4,#3
        subs r6,#1
        bne patch_record2
        adr.w r1, tramp_code
        ldr r0,={TRAMP:#x}
        movs r2,#{len(tramp)//4}
    tramp_copy:
        ldr r3,[r1],#4
        str r3,[r0],#4
        subs r2,#1
        bne tramp_copy
        dsb sy
        movs r0,#0
        mcr p15,0,r0,c7,c5,0
        dsb sy
        isb sy
        movw r2,#0x2020
        movt r2,#0x0428
        mov.w r3,#0x2000000
        str r3,[r2]
        ldr r0,={TRAMP|1:#x}
        adr.w r1, core1_go
        str r0,[r1]
        dsb sy
        sev
        bx r0
    copy_bad:
        movs r0,#8
        b fail_code
    core1_wait:
        wfe
        ldr r0, core1_go
        cmp r0,#0
        beq core1_wait
        bx r0

    @ DDR map: 32 points 0x80000100 + i<<26 get a unique pair (addr^0x5A5AA5A5, its inverse);
    @ stage 0x20+i is logged before point i is written, so a bus hang names the point. Then all
    @ are read back: [r7,#40] = good mask, #44 = bad mask, #48 = first bad address, #52 = value
    @ read there; stage 0x40.
    ddr_scan:
        push {{r4-r6,r8-r11,lr}}
        movs r4,#0
    scan_write:
        add.w r1,r4,#0x20
        bl checkpoint_soft
        mov.w r5,#0x80000000
        add.w r5,r5,r4,lsl #26
        adds r5,#0x100
        ldr r0,=0x5a5aa5a5
        eors r0,r5
        mvns r1,r0
        str r0,[r5]
        str r1,[r5,#4]
        dsb sy
        adds r4,#1
        cmp r4,#32
        bne scan_write
        movs r4,#0
        mov.w r8,#0
        mov.w r9,#0
        mov.w r10,#0
        mov.w r11,#0
        movs r6,#1
    scan_read:
        mov.w r5,#0x80000000
        add.w r5,r5,r4,lsl #26
        adds r5,#0x100
        ldr r0,=0x5a5aa5a5
        eors r0,r5
        mvns r1,r0
        ldr r2,[r5]
        ldr r3,[r5,#4]
        cmp r2,r0
        it eq
        cmpeq r3,r1
        bne scan_bad
        orr r8,r8,r6
        b scan_next
    scan_bad:
        orr r9,r9,r6
        cmp r10,#0
        bne scan_next
        mov r10,r5
        mov r11,r2
    scan_next:
        lsls r6,r6,#1
        adds r4,#1
        cmp r4,#32
        bne scan_read
        str r8,[r7,#40]
        str r9,[r7,#44]
        str r10,[r7,#48]
        str r11,[r7,#52]
        movs r1,#0x40
        bl checkpoint_soft
        pop {{r4-r6,r8-r11,pc}}
''' + CHECKPOINT_SOFT + led_asm(timing) + PIO_ASM[PIO_ASM.index('    @ r0 = report (512 bytes)'):] + '''
        .align 2
        .ltorg
    patches:
''' + '.byte ' + ','.join(str(v) for v in recovery.b.encode(patches)) + '''
        .align 2
    tramp_code:
''' + '.byte ' + ','.join(str(v) for v in tramp) + '\n'


def resume_patches():
    """Patches of the copy WN runs from (r13): only what the hand-over needs, plus a cacheable ring.

    Kept from the recovery set: MMU-off MCR -> NOP, TTBR literal -> PT_RAM, sections 0x100-0x106 -> the copy,
    the stub's section identity. The copy's reset path jumps from 0x1002bdc0 (bl 0x10020394) over the window
    writes to WINDOWS_END: both are done before the copy is made.

    Dropped (r13): the 18 hook restorations and the flash re-read/map-back edits. The firmware copies the
    table at VA 0x10030000 (this copy) into its live table (0x10020270 -> 0xc29a4000), so the edited ring
    section reaches the live table; map-back then lets the menu updater reach NOR as on a normal boot.
    Ring section 0xd03 (S155 ring 0xd0388000) 0x14422 -> 0x14426: Normal inner write-back like the code
    sections, where ldrex/strex complete in the core's own monitor (WN's logger spun on them at power-on).
    """
    b = recovery.b
    _, _, patches = recovery.build()
    hooks = {off for off, _ in b.HOOK_SITES}
    edits = {off for off, _, _ in b.CODE_EDITS}
    at = 0x1002bdc0 - b.FW_ENTRY
    assert at in edits and len(edits) == 3
    keep = [(off, data) for off, data in patches if off not in hooks and off not in edits]
    assert len(keep) == len(patches) - len(hooks) - len(edits)
    skip = struct.pack('<I', 0xea000000 | ((WINDOWS_END - 0x1002bdc0 - 8) >> 2))
    wn = b.WN_PATH.read_bytes()
    ring = b.STATIC_PT_OFF + (RING_SECTION >> 20) * 4
    old = struct.unpack_from('<I', wn, ring)[0]
    assert old == RING_SECTION | RING_ATTR_WN, hex(old)
    return keep + [(at, skip), (ring, struct.pack('<I', RING_SECTION | RING_ATTR))]


def build_post(timing=LED_TIMING):
    """(bytes for POST, address of post_entry); must leave boot SRAM above POST_LIMIT to the stacks."""
    post = assemble(post_asm(timing), POST)
    entry = POST + 512 + 12 + 4
    assert len(post) % 4 == 0 and POST + len(post) <= POST_LIMIT, hex(len(post))
    return post, entry


def build_stage2(resume, timing=LED_TIMING):
    candidate, manifest, patches = recovery.build()
    # Ordinary offset/length records, all aligned, less clever than the 508-byte stub.
    table = recovery.b.encode(patches)
    wn = recovery.b.WN_PATH.read_bytes()
    # Guard all original hook windows plus every technical patch's original bytes.
    guards = recovery.b.encode([(off, wn[off:off+len(data)]) for off,data in patches])
    asm = f'''
        bl locate_log
        cmp r0,#0
        bne fail_code
        {'' if resume else 'movs r0,#5'}
        {'' if resume else 'bl led_group'}
        adr.w r7, report
        adr.w r0, stage_loaded
        movs r1,#2
        bl checkpoint
        mrc p15,0,r0,c1,c0,0
        str r0, [r7,#8]
        mrc p15,0,r0,c2,c0,0
        str r0, [r7,#12]
        mrs r0, cpsr
        str r0, [r7,#16]
        mrc p15,0,r0,c1,c0,1
        str r0, [r7,#20]
        ldr r0, =0x20024100
        ldr r1, [r0]
        str r1, [r7,#24]
        ldr r1, [r0,#0x200]
        str r1, [r7,#28]
        ldr r0, =0x20044100
        ldr r1, [r0]
        str r1, [r7,#32]
        ldr r1, [r0,#0x200]
        str r1, [r7,#36]
        adr.w r0, stage_loaded
        movs r1, #0x12
        bl checkpoint

        adr.w r4, guards
        ldr r6, [r4],#4
        ldr r5, =0x10020000
    guard_record:
        ldr r0, [r4],#4
        ldr r1, [r4],#4
        add r0,r5
    guard_byte:
        ldrb r2,[r4],#1
        ldrb r3,[r0],#1
        cmp r2,r3
        bne mismatch
        subs r1,#1
        bne guard_byte
        adds r4,#3
        bic r4,r4,#3
        subs r6,#1
        bne guard_record
        adr.w r0, before_copy
        movs r1,#3
        bl checkpoint
        {'b resume' if resume else ''}
        ldr r0, =0xCC400000
        ldr r1, =0x10000000
        mov.w r2,#0x700000
    copy:
        ldm r1!,{{r3-r6}}
        stm r0!,{{r3-r6}}
        subs r2,#16
        bne copy
        dsb sy
        adr.w r0, after_copy
        movs r1,#4
        bl checkpoint
        ldr r0,=0xCC400000
        ldr r1,=0x10000000
        mov.w r2,#0x700000
    verify:
        ldr r3,[r0],#4
        ldr r4,[r1],#4
        cmp r3,r4
        bne mismatch
        subs r2,#4
        bne verify
        adr.w r0, after_verify
        movs r1,#5
        bl checkpoint
        adr.w r4, patches
        ldr r6,[r4],#4
        ldr r5,=0xCC420000
    patch_record:
        ldr r0,[r4],#4
        ldr r1,[r4],#4
        add r0,r5
    patch_byte:
        ldrb r2,[r4],#1
        strb r2,[r0],#1
        subs r1,#1
        bne patch_byte
        adds r4,#3
        bic r4,r4,#3
        subs r6,#1
        bne patch_record
        dsb sy
        adr.w r0, after_patch
        movs r1,#6
        bl checkpoint
        {'b resume' if resume else 'b finish'}
    mismatch:
        str r0,[r7,#40]
        str r1,[r7,#44]
        str r2,[r7,#48]
        str r3,[r7,#52]
        str r4,[r7,#56]
        adr.w r0, error
        movs r1,#0xee
        bl checkpoint
        movs r0,#8
        b fail_code
    finish:
        cpsid i
    finish_loop:
        movs r0,#1
        ldr r1,={timing['slow']:#x}
        bl led_pulses
        b finish_loop
    done:
        cpsid i
    halt:
        wfe
        b halt
{resume_asm(candidate, timing) if resume else legacy_resume_asm(candidate)}
    checkpoint:
        push {{r4,lr}}
        str r1,[r7,#4]
        mov r0,r7
        movs r2,#15
        movs r3,#0
    report_sum:
        ldr r1,[r0],#4
        add r3,r1
        subs r2,#1
        bne report_sum
        rsbs r3,r3,#0
        str r3,[r7,#60]
        mov r0,r7
        bl pio_write
        cmp r0,#0
        bne write_failed
        pop {{r4,pc}}
    write_failed:
        movs r0,#7
        b fail_code
+LED+
+PIO+
        .align 2
        .ltorg
    report:
        .word 0x31474c53
        .space 492
    nonce:
        .word 0xc7461e9a,0x40d258b3,0xb9a17562,0x8ec034df
    captured:
        .word 0,0,0
    callbacks:
        .word 0x9b14
        .word read_watch+1
        .word 0x9b8c
    '''
    asm += string('bin_name', 'A:\\BOOTLOG.BIN')
    asm += string('drive_name','A:')
    asm += string('text_name', 'A:\\BOOTLOG.TXT')
    for label,text in [
        ('stage_loaded','02 STAGE2 LOADED. Boot filesystem write/close works.\r\n'),
        ('before_copy','03 WN GUARDS OK. Starting 7 MiB NOR to DDR copy.\r\n'),
        ('after_copy','04 COPY RETURNED. Starting full DDR/NOR comparison.\r\n'),
        ('after_verify','05 DDR COPY VERIFIED. Applying RAM recovery patches.\r\n'),
        ('after_patch','06 RAM PATCHES APPLIED. Diagnostic complete; no firmware start in diagnostic mode.\r\n'),
        ('handoff','07 HANDOFF. Closing filesystem, stopping loader services, entering recovery.\r\n'),
        ('error','EE MISMATCH. Stopped; see BOOTLOG.BIN registers. NOR unchanged.\r\n')]:
        asm += string(label,text)
    for label, data in [('guards',guards),('patches',table),('recovery_blob',candidate[:-16])]:
        asm += label+':\n.byte '+','.join(str(v) for v in data)+'\n.align 2\n'
    if resume:
        asm += 'post_blob:\n.byte '+','.join(str(v) for v in build_post(timing)[0])+'\n.align 2\n'
    asm += ('.word 0x534d5953, locate_log, read_watch, pio_write, done, report, captured, callbacks,'
            ' led_group, led_pulses, fail_code, finish\n')
    asm = asm.replace('+PIO+', PIO_ASM).replace('+LED+', led_asm(timing))
    stage = assemble(asm,STAGE2)
    assert len(stage)<0x8000 and len(stage)%4==0
    return stage


def build_bootstrap(stage, timing=LED_TIMING, progress=True):
    def group(n):
        return f'movs r0,#{n}\n        bl led_group' if progress else ''
    checksum = sum(struct.unpack('<'+'I'*(len(stage)//4),stage)) & 0xffffffff
    entry = assemble('add r0,pc,#1; bx r0',LOAD,False)
    asm = f'''
        mrc p15,0,r0,c0,c0,5
        ands r0,r0,#15
        beq primary
        movw r0,#0x27ac
        movt r0,#1
        bx r0
    primary:
        ldr sp, ={STACK:#x}
        {group(1)}
        movs r0,#0
        {call(0x588)}
        movs r0,#0x1d
        movw r1,#0x714
        {call(0x600)}
        {call(0x6cc)}
        movs r0,#0xa9
        {call(0x15bc)}
        movs r1,#1
        {call(0x15f4)}
        {call(0x82c)}
        {call(0x9bd8)}
        cmp r0,#0
        bne fail1
        {group(2)}
        ldr r1, =0x7f000000
        ldr r1,[r1]
        movs r0,#0
        str r0,[r1]
        {call(0x9c04)}
        cmp r0,#0
        bne fail2
        {group(3)}
        adr.w r0, stage_name
        movs r1,#0
        movs r2,#0x20
        {call(0xd2f5)}
        cmp r0,#0
        blt fail3
        mov r4,r0
        ldr r5, ={STAGE2:#x}
        movw r6, #{len(stage)}
        sub sp,#8
    read:
        mov r0,r4
        mov r1,r5
        movs r2,#128
        cmp r6,#128
        it lo
        movlo r2,r6
        mov r8,r2
        mov r3,sp
        movw r12,#0xd38f
        blx r12
        cmp r0,#0
        bne fail3
        ldr r0,[sp]
        cmp r0,r8
        bne fail3
        add r5,r0
        subs r6,r0
        bne read
        mov r0,r4
        {call(0xd4e1)}
        cmp r0,#0
        bne fail3
        add sp,#8
        ldr r4, ={STAGE2:#x}
        movw r5, #{len(stage)//4}
        movs r6,#0
    sum:
        ldr r0,[r4],#4
        add r6,r0
        subs r5,#1
        bne sum
        ldr r0, ={checksum:#x}
        cmp r0,r6
        bne fail3
        {group(4)}
        dsb sy
        ldr r0, ={STAGE2|1:#x}
        bx r0
    fail1:
        movs r0,#1
        b fail_code
    fail2:
        movs r0,#2
        b fail_code
    fail3:
        movs r0,#3
        b fail_code
{led_asm(timing)}
        .align 2
        .ltorg
    '''
    asm += string('stage_name','A:\\DIAGSTG.BIN')
    payload = entry+assemble(asm,LOAD+len(entry))
    if len(payload)+16>=512:
        raise ValueError(f'bootstrap too big: {len(payload)+16}')
    return payload+b'SAPP'+struct.pack('<I',LOAD)+bytes([3,0])+bytes(6)


def led_pulses_offset(code):
    """Offset of led_pulses inside an assembled unit (it is position-independent)."""
    pattern = assemble(LED_PULSES, 0)
    at = code.find(pattern)
    assert at > 0 and code.find(pattern, at+1) < 0
    return at


LED_LEGEND = {
    'diagnostic': '1 runs | 2 card init | 3 mounted | 4 DIAGSTG ok | 5 BOOTLOG located | '
                  'slow endless = complete, repeating group N = error code N (1 card init, 2 mount, 3 DIAGSTG, '
                  '4 BOOTLOG open/read, 5 sector unseen, 6 PIO read != file, 7 PIO write, 8 WN/DDR mismatch), '
                  'steady = hang after last group',
    'resume': 'LED stays on until the jump, off = copy verified and both cores jumped (0x12a5c -> DDR '
              'trampoline 0xCCB00000); steady = hang; '
              'repeating single pulse = a log write after stage 7 failed (stopped), other repeating group N = '
              'error code N (2-7 as diagnostic, 8 copy != NOR); progress only in the log '
              '(2, 0x12, 3, 7, 8 deinit, 0x10 after 0x854, 0x50-0x5B 0xa838 parts without 0x56/0x5B, '
              '0x11 running from boot SRAM, 0x5C-0x5E tail writes, 9 0xa838 done, 0x13 DDR windows, '
              'A prologue, B-E 0x10020394 parts, 0x20-0x40 DDR scan)',
}
# Kit folder and card sub-folder per mode. filelog-r3 is the camera-proven diagnostic (17.11.2026).
KITS = [('filelog-r3', 'diagnostic', False), ('resume-r13', 'resume', True)]


def main():
    boot_hash=hashlib.sha256(BOOT.read_bytes()).hexdigest()
    if boot_hash != '18aa90ad5bddcce62ba934fdeb15424e1e26d7e23f90630f79751d6447fcb7e8':
        raise ValueError('Unsupported bootloader dump')
    for kit,mode,resume in KITS:
        folder=recovery.b.OUT_DIR/kit/mode
        folder.mkdir(parents=True,exist_ok=True)
        stage=build_stage2(resume)
        stub=build_bootstrap(stage,progress=not resume)
        files={'SAPP.BIN':stub,'DIAGSTG.BIN':stage}
        for name,data in files.items():
            (folder/name).write_bytes(data)
        report=dict(mode=mode,hardware_verified=False,boot_dump_sha256=boot_hash,led=LED_LEGEND[mode],
                    files={n:dict(size=len(d),sha256=hashlib.sha256(d).hexdigest()) for n,d in files.items()})
        seed = struct.pack('<I',0x31474c53)+bytes(492)+struct.pack('<4I',0xc7461e9a,0x40d258b3,0xb9a17562,0x8ec034df)
        (folder/'BOOTLOG.BIN').write_bytes(seed)
        report['files']['BOOTLOG.BIN']=dict(size=512,sha256=hashlib.sha256(seed).hexdigest())
        (folder/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
