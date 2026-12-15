"""Experimental single-sector SDHCI logger; deliberately no filesystem writer.

Register/command definitions checked against Linux sdhci.h and mmc.h.
Actual host base 0x2a100000 is taken from the Z50 boot dump (literal 0x1b3c, 0x6c44).
A sector becomes a write target only if the ROM filesystem read it as BOOTLOG.BIN
(nonce at +496) and our own PIO CMD17 at that address returns the same 512 bytes.
r3: no command-register check (r2 read it with LDRH; the loader only writes it as a
word at 0x299c), SDHC/SDSC addressing is chosen by that PIO read, failed transfers
reset the CMD/DAT lines. locate_log returns 0 or LED code 4 (filesystem), 5 (sector
not seen), 6 (no address reads back the file).
"""
PIO_ASM = '''
    locate_log:
        push {r4-r6,lr}
        adr.w r0, drive_name
        movw r3,#0xe799
        blx r3
        adr.w r0,drive_name
        ldr r1,=0x7f003850
        ldr r1,[r1]
        adr.w r2,callbacks
        movw r3,#0xe6e7
        blx r3
        cmp r0,#0
        bne locate_bad
        adr.w r0,bin_name
        movs r1,#0
        movs r2,#0x20
        movw r3,#0xd2f5
        blx r3
        cmp r0,#0
        blt locate_bad
        mov r4,r0
        adr.w r5,report
        movs r6,#4
        sub sp,#8
    locate_read:
        mov r0,r4
        mov r1,r5
        movs r2,#128
        mov r3,sp
        movw r12,#0xd38f
        blx r12
        cmp r0,#0
        bne locate_close_bad
        ldr r0,[sp]
        cmp r0,#128
        bne locate_close_bad
        adds r5,#128
        subs r6,#1
        bne locate_read
        mov r0,r4
        movw r3,#0xd4e1
        blx r3
        add sp,#8
        cmp r0,#0
        bne locate_bad
        adr.w r1,captured
        ldr r0,[r1]
        cmp r0,#1
        bne locate_unseen
        ldr r4,[r1,#8]
        mov r0,r4
        bl pio_verify
        cmp r0,#0
        beq locate_proven
        lsrs r0,r4,#23
        bne locate_unproven
        lsls r4,r4,#9
        mov r0,r4
        bl pio_verify
        cmp r0,#0
        bne locate_unproven
    locate_proven:
        adr.w r1,captured
        str r4,[r1,#4]
        movs r0,#2
        str r0,[r1]
        movs r0,#0
        pop {r4-r6,pc}
    locate_close_bad:
        mov r0,r4
        movw r3,#0xd4e1
        blx r3
        add sp,#8
    locate_bad:
        movs r0,#4
        pop {r4-r6,pc}
    locate_unseen:
        movs r0,#5
        pop {r4-r6,pc}
    locate_unproven:
        movs r0,#6
        pop {r4-r6,pc}

    read_watch:
        push {r4-r8,lr}
        mov r4,r3
        mov r5,r2
        ldr r6,[r0]
        add r6,r1
        movw r12,#0x9b58
        blx r12
        mov r8,r0
        cmp r0,#0
        bne watch_end
        cmp r5,#1
        bne watch_end
        cmp r6,#0
        beq watch_end
        adr.w r1,captured
        ldr r0,[r1]
        cmp r0,#0
        bne watch_end
        add.w r1,r4,#496
        adr.w r2,nonce
        movs r3,#4
    token_compare:
        ldr r0,[r1],#4
        ldr r5,[r2],#4
        cmp r0,r5
        bne watch_end
        subs r3,#1
        bne token_compare
        adr.w r1,captured
        str r6,[r1,#8]
        movs r0,#1
        str r0,[r1]
    watch_end:
        mov r0,r8
        pop {r4-r8,pc}

    @ r0 = report (512 bytes); write with CMD24 at the proven address, then read back
    pio_write:
        push {r3-r11,lr}
        mov r4,r0
        adr.w r1,captured
        ldr r0,[r1]
        cmp r0,#2
        bne pio_not_ready
        ldr r6,[r1,#4]
        mov r11,r6
        bl sd_open
        cmp r0,#0
        bne pio_fail
        ldr r0,=0x00010200
        str r0,[r5,#4]
        str r6,[r5,#8]
        ldr r0,=0x183a0000
        str r0,[r5,#12]
        movs r0,#1
        bl poll_status
        cmp r0,#0
        bne pio_fail
        ldr r0,[r5,#0x10]
        ldr r1,=0xfdffe008
        tst r0,r1
        bne pio_fail
        movs r0,#0x10
        bl poll_status
        cmp r0,#0
        bne pio_fail
        movs r0,#0x10
        str r0,[r5,#0x30]
        movs r1,#128
    fifo:
        ldr r0,[r4],#4
        str r0,[r5,#0x20]
        subs r1,#1
        bne fifo
        dsb sy
        movs r0,#2
        bl poll_status
        cmp r0,#0
        bne pio_fail
        bl wait_idle
        cmp r0,#0
        bne pio_fail
        movs r6,#0
        bl sd_close
        mov r0,r11
        bl pio_verify
        pop {r3-r11,pc}
    pio_fail:
        bl sd_reset
        movs r6,#1
        bl sd_close
        movs r0,#1
        pop {r3-r11,pc}
    pio_not_ready:
        movs r0,#1
        pop {r3-r11,pc}

    @ r0 = card address; CMD17 by PIO, all 512 bytes drained; r0 = 0 if equal to report
    pio_verify:
        push {r3-r11,lr}
        mov r6,r0
        bl sd_open
        cmp r0,#0
        bne verify_fail
        ldr r0,=0x00010200
        str r0,[r5,#4]
        str r6,[r5,#8]
        ldr r0,=0x113a0010
        str r0,[r5,#12]
        movs r0,#1
        bl poll_status
        cmp r0,#0
        bne verify_fail
        ldr r0,[r5,#0x10]
        ldr r1,=0xfdffe008
        tst r0,r1
        bne verify_fail
        movs r0,#0x20
        bl poll_status
        cmp r0,#0
        bne verify_fail
        movs r0,#0x20
        str r0,[r5,#0x30]
        adr.w r4,report
        movs r1,#128
        movs r7,#0
    verify_fifo:
        ldr r0,[r5,#0x20]
        ldr r2,[r4],#4
        eors r0,r2
        orrs r7,r0
        subs r1,#1
        bne verify_fifo
        movs r0,#2
        bl poll_status
        cmp r0,#0
        bne verify_fail
        mov r6,r7
        bl sd_close
        mov r0,r6
        pop {r3-r11,pc}
    verify_fail:
        bl sd_reset
        movs r6,#1
        bl sd_close
        movs r0,#1
        pop {r3-r11,pc}

    @ r5 = host; r8/r9 = saved signal/status enables; r10 = CPSR; IRQs masked; r0 = 0 when idle
    sd_open:
        mrs r10,cpsr
        cpsid i
        ldr r5,=0x2a100000
        ldr r8,[r5,#0x38]
        ldr r9,[r5,#0x34]
        movs r0,#0
        str r0,[r5,#0x38]
        mov.w r0,#-1
        str r0,[r5,#0x34]
        str r0,[r5,#0x30]
    wait_idle:
        mov.w r1,#0x200000
    idle_loop:
        ldr r0,[r5,#0x24]
        ands r0,r0,#3
        beq idle_ok
        subs r1,#1
        bne idle_loop
        movs r0,#1
    idle_ok:
        bx lr
    sd_close:
        mov.w r0,#-1
        str r0,[r5,#0x30]
        str r9,[r5,#0x34]
        str r8,[r5,#0x38]
        dsb sy
        msr cpsr_c,r10
        bx lr
    @ software reset of the CMD and DAT lines (0x2F bits 1-2)
    sd_reset:
        ldr r0,[r5,#0x2c]
        orr r0,r0,#0x06000000
        str r0,[r5,#0x2c]
        mov.w r1,#0x200000
    reset_wait:
        ldr r0,[r5,#0x2c]
        tst r0,#0x06000000
        beq reset_done
        subs r1,#1
        bne reset_wait
    reset_done:
        mov.w r0,#-1
        str r0,[r5,#0x30]
        bx lr
    poll_status:
        mov.w r1,#0x200000
    poll_loop:
        ldr r2,[r5,#0x30]
        ldr r3,=0xffff8000
        tst r2,r3
        bne poll_fail
        tst r2,r0
        bne poll_ok
        subs r1,#1
        bne poll_loop
    poll_fail:
        movs r0,#1
        bx lr
    poll_ok:
        movs r0,#0
        bx lr
'''
