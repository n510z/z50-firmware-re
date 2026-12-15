"""SAPPPLL.BIN - does the first PLL of 0x10023CC4 lock after the boot loader's card path?

SAPPNOR on the camera: 1,2,2,2 then fast blink - NOR reads back right at 0x10000000. So v11 (0
pulses) stopped inside 0x10023CC4 itself. That routine only writes registers and polls them with
a count-loop helper (0x100208D4, timeout 40 000 000 turns). This probe repeats, by hand, the first
step of each channel exactly as the firmware does it, with the same poll, and reports.

Per channel (base 0x20024000, then 0x20044000), LED-off pulse groups (~2 s pause between groups):
  group A: 1 pulse  - [base] = 0 written (PLL switched off) and the CPU still runs
  then [base+0x400]=3, [base+0x404]=1, [base+0x408]=0x44444, [base+0x100]=1, poll [base+0x300] bit 0
  (LED stays on while polling; the length of that steady phase is the poll time)
  group B: 2 pulses = locked, 4 = timed out (then, like the firmware, it goes on anyway)
Start: 1 pulse (code runs). End: fast blinking forever.
"""
import hashlib, json, struct
from pathlib import Path
import keystone

LOAD = 0x7F100000
OUT = Path(__file__).resolve().parent.parent / 'out' / 'sapp' / 'SAPPPLL.BIN'
BASES = (0x20024000, 0x20044000)
TIMEOUT = 0x2625A00   # same as the firmware


def li(reg, v):
    return f'movw {reg}, #{v & 0xFFFF}\n    movt {reg}, #{v >> 16}'


def asm():
    chans = ''
    for base in BASES:
        chans += f"""
    {li('r8', base)}
    bl pll
    bl group"""
    return f"""
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne park
    mov r0, #1
    bl group{chans}
done:
    mov r0, #1
    {li('r9', 0x40000)}
    bl pulses
    b done

@ r8 = PLL base; returns r0 = 2 locked / 4 timed out
pll:
    mov r12, lr
    mov r4, #0
    str r4, [r8]
    dsb sy
    mov r0, #1
    bl group
    add r5, r8, #0x400
    mov r4, #3
    str r4, [r5]
    mov r4, #1
    str r4, [r5, #4]
    {li('r4', 0x44444)}
    str r4, [r5, #8]
    mov r4, #1
    str r4, [r8, #0x100]
    {li('r6', TIMEOUT)}
poll:
    ldr r4, [r8, #0x300]
    tst r4, #1
    bne locked
    subs r6, r6, #1
    bne poll
    mov r0, #4
    mov lr, r12
    bx lr
locked:
    mov r4, #1
    str r4, [r8, #0x300]
    mov r0, #2
    mov lr, r12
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
    code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(asm(), LOAD)[0])
    assert len(code) <= 495, len(code)
    data = code + b'SAPP' + struct.pack('<I', LOAD) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    OUT.write_bytes(data)
    rep = dict(file=OUT.name, load=hex(LOAD), size=len(data), payload=len(code),
               sha256=hashlib.sha256(data).hexdigest(),
               groups='1 run | per PLL 0x20024000, 0x20044000: 1 = switched off and alive, steady = polling, 2 locked / 4 timed out | fast blink = done')
    OUT.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
