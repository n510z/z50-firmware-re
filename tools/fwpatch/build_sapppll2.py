"""SAPPPLL2.BIN - which way does PLL 0x20024000 lock after the boot loader's card path?

SAPPPLL: firmware values on top of the loader's -> no lock. v12 (enable bit cleared first, then the
firmware's 0x10023CC4) -> still no progress. This probe tries, on PLL 0x20024000 only, with a short
poll (8 000 000 turns, ~2 s):

LED-off pulse groups (~2 s pause between groups):
  group 1: 1 pulse - code runs
  group 2: lock bit [0x20024300] bit 0 as the loader left it: 2 = set, 4 = clear
  group 3: the loader's own sequence (0x0ad68): [base]=0, [+0x400..+0x40C]=0, [+0x100]=1, poll
           (enable bit cleared first): 2 = locked, 4 = no
  group 4: the firmware's sequence: [+0x100]=0, [base]=0, [+0x400]=3, [+0x404]=1, [+0x408]=0x44444,
           [+0x100]=1, poll: 2 = locked, 4 = no
  group 5: lock bit written 1 (clear), then read: 2 = set, 4 = clear
  end:     fast blinking forever
Writes only PLL 0x20024000 registers and the LED. Core 1 parks in WFE.
"""
import hashlib, json, struct
from pathlib import Path
import keystone

LOAD = 0x7F100000
OUT = Path(__file__).resolve().parent.parent / 'out' / 'sapp' / 'SAPPPLL2.BIN'
BASE = 0x20024000
TIMEOUT = 8000000


def li(reg, v):
    return f'movw {reg}, #{v & 0xFFFF}\n    movt {reg}, #{v >> 16}'


ASM = f"""
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne park
    {li('r8', BASE)}
    add r5, r8, #0x400
    mov r0, #1
    bl group
    ldr r4, [r8, #0x300]
    bl bit_code
    bl group
@ loader's sequence
    mov r4, #0
    str r4, [r8, #0x100]
    str r4, [r8]
    str r4, [r5]
    str r4, [r5, #4]
    str r4, [r5, #8]
    str r4, [r5, #12]
    bl enable_poll
    bl group
@ firmware's sequence
    mov r4, #0
    str r4, [r8, #0x100]
    str r4, [r8]
    mov r4, #3
    str r4, [r5]
    mov r4, #1
    str r4, [r5, #4]
    {li('r4', 0x44444)}
    str r4, [r5, #8]
    bl enable_poll
    bl group
    mov r4, #1
    str r4, [r8, #0x300]
    ldr r4, [r8, #0x300]
    bl bit_code
    bl group
done:
    mov r0, #1
    {li('r9', 0x40000)}
    bl pulses
    b done

@ r4 -> r0 = 2 if bit 0 set, else 4
bit_code:
    tst r4, #1
    moveq r0, #4
    movne r0, #2
    bx lr

@ [+0x100]=1, poll [+0x300] bit 0 -> r0 = 2 locked / 4 not
enable_poll:
    mov r4, #1
    str r4, [r8, #0x100]
    {li('r6', TIMEOUT)}
poll:
    ldr r4, [r8, #0x300]
    tst r4, #1
    movne r0, #2
    bxne lr
    subs r6, r6, #1
    bne poll
    mov r0, #4
    bx lr

group:
    mov r11, lr
    {li('r9', 0x1E8480)}
    bl pulses
    {li('r1', 0x7A1200)}
pause:
    subs r1, r1, #1
    bne pause
    mov lr, r11
    bx lr

@ r0 = count, r9 = half-period; uses r1-r3, r10
pulses:
    mov r10, lr
    {li('r2', 0x04282020)}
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
               groups='1 run | lock bit as left 2 set/4 clear | loader seq 2 lock/4 no | firmware seq 2 lock/4 no | after clear 2 set/4 clear | fast blink')
    OUT.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
