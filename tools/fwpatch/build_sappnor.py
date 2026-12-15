"""SAPPNOR.BIN - does the camera's NOR read back at 0x10000000 after the boot loader's card path?

v11 hung inside the firmware's own code 0x10023CC4 called straight from NOR, and SAPPSTEP hung in
0x10020394 the same way. Both hangs are explained if NOR is not readable at 0x10000000 in this
state (then the 7 MB copy of v9/v10 is garbage too). This probe only reads 3 words and blinks.

Core 0, LED-off pulses (~0.5 s each, ~2 s pause between groups):
  group 1: 1 pulse            - code from the card runs
  group 2: word 0x10020000    - 2 = right, 3 = all ones, 5 = zero, 4 = other value
  group 3: word 0x10023CC4    - same code
  group 4: word 0x10600000    - same code
  end:     fast blinking forever (the probe finished)
If the LED stays steady with no group 2, reading NOR itself hangs (bus error / abort).
Writes nothing except the LED register. Core 1 parks in WFE.
"""
import hashlib, json, struct
from pathlib import Path
import keystone
import build_sapp as b

LOAD = 0x7F100000
OUT = Path(__file__).resolve().parent.parent / 'out' / 'sapp' / 'SAPPNOR.BIN'
ADDRS = (0x10020000, 0x10023CC4, 0x10600000)


def li(reg, v):
    return f'movw {reg}, #{v & 0xFFFF}\n    movt {reg}, #{v >> 16}'


def asm(expect):
    checks = ''
    for va in ADDRS:
        checks += f"""
    {li('r4', va)}
    {li('r5', expect[va])}
    bl check
    bl group"""
    return f"""
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne park
    mov r0, #1
    bl group{checks}
done:
    mov r0, #1
    {li('r9', 0x40000)}
    bl pulses
    b done

@ r4 = address, r5 = expected; r0 = 2 right, 3 all ones, 5 zero, 4 other
check:
    ldr r6, [r4]
    mov r0, #2
    cmp r6, r5
    bxeq lr
    mov r0, #3
    cmn r6, #1
    bxeq lr
    mov r0, #5
    cmp r6, #0
    bxeq lr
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
    wn = b.WN_PATH.read_bytes()
    assert b.sha256(wn) == b.WN_SHA
    expect = {va: struct.unpack_from('<I', wn, va - b.FW_ENTRY)[0] for va in ADDRS}
    code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(asm(expect), LOAD)[0])
    assert len(code) <= 495, len(code)
    data = code + b'SAPP' + struct.pack('<I', LOAD) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    OUT.write_bytes(data)
    rep = dict(file=OUT.name, load=hex(LOAD), size=len(data), payload=len(code),
               sha256=hashlib.sha256(data).hexdigest(),
               expect={hex(k): hex(v) for k, v in expect.items()},
               groups='1 run | then per word 0x10020000, 0x10023CC4, 0x10600000: 2 right, 3 ones, 5 zero, 4 other | fast blink = done')
    OUT.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
