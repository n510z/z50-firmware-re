"""SAPPSTEP.BIN - step probe (one sector, copied by the loader's CPU path like SAPPBLNK).

Core 0, LED answers in groups of LED-off pulses (~0.5 s each, ~2 s pause between groups):
  group 1: 1 pulse  - code from the card runs
  group 2: DDR check by the CPU right after the loader: 2 pulses = good, 4 = wrong data
  group 3: 3 pulses - the firmware's clock/DDR set-up 0x10020394 (from NOR, stack 0x04008F00) returned
  group 4: DDR check again: 2 = good, 4 = wrong data
  end:     fast blinking forever
A hang leaves the LED as it was after the last group. Core 1 parks in WFE. Nothing is written
anywhere except the DDR test words and the LED register.
DDR check: words at 0xCC400000 (firmware code copy area) and 0xC29E0000 (firmware stacks).
"""
import hashlib, json, struct
from pathlib import Path
import keystone

LOAD = 0x7F100000
OUT = Path(__file__).resolve().parent.parent / 'out' / 'sapp' / 'SAPPSTEP.BIN'
ASM = """
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne park
    mov r0, #1
    bl group
    bl ddr_check
    bl group
    movw sp, #0x8F00
    movt sp, #0x0400
    movw r12, #0x0394
    movt r12, #0x1002
    blx r12
    mov r0, #3
    bl group
    bl ddr_check
    bl group
done:
    mov r0, #1
    movw r9, #0x0000
    movt r9, #0x0004
    bl pulses
    b done

@ r0 = 2 if DDR reads back what was written, else 4
ddr_check:
    movw r4, #0x0000
    movt r4, #0xCC40
    movw r5, #0x0000
    movt r5, #0xC29E
    movw r6, #0x5AA5
    movt r6, #0xC33C
    mvn r7, r6
    str r6, [r4]
    str r7, [r4, #4]
    str r7, [r5]
    str r6, [r5, #4]
    dsb sy
    ldr r0, [r4]
    cmp r0, r6
    ldreq r0, [r4, #4]
    cmpeq r0, r7
    ldreq r0, [r5]
    cmpeq r0, r7
    ldreq r0, [r5, #4]
    cmpeq r0, r6
    moveq r0, #2
    movne r0, #4
    bx lr

@ r0 pulses of ~0.5 s, then ~2 s pause (count loops: the loader stops the system counter)
group:
    mov r11, lr
    movw r9, #0x8480
    movt r9, #0x001E
    bl pulses
    movw r1, #0x1200
    movt r1, #0x007A
pause:
    subs r1, r1, #1
    bne pause
    mov lr, r11
    bx lr

@ r0 = count, r9 = half-period; uses r1-r3, r10
pulses:
    mov r10, lr
    movw r2, #0x2020
    movt r2, #0x0428
p_loop:
    mov r1, #0x2000000
    str r1, [r2]
    mov r3, r9
p_off:
    subs r3, r3, #1
    bne p_off
    add r1, r1, #0x200
    str r1, [r2]
    mov r3, r9
p_on:
    subs r3, r3, #1
    bne p_on
    subs r0, r0, #1
    bne p_loop
    mov lr, r10
    bx lr
park:
    wfe
    b park
"""


def main():
    code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(ASM, LOAD)[0])
    assert len(code) <= 495, len(code)
    data = code + b'SAPP' + struct.pack('<I', LOAD) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    OUT.write_bytes(data)
    rep = dict(file=OUT.name, load=hex(LOAD), size=len(data), payload=len(code),
               sha256=hashlib.sha256(data).hexdigest(),
               groups='1 run | DDR 2 ok/4 bad | 3 = 0x10020394 returned | DDR 2 ok/4 bad | fast blink = done')
    OUT.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
