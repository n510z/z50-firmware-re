"""SAPPBLNK.BIN - minimal probe: does code from the card run at all, without touching DDR?

Loaded by the boot loader into on-chip memory at 0x7F100000 (outside the loader's own ranges
0x7F000000-0x7F021248 and 0x7F800000-0x7F84B260). Both cores enter; core 0 blinks the card LED
forever (GPIO 0x89 = 0x04282020 bit 9, write mask bit 25). Delay = 20 000 000-turn count loop:
the loader's deinit stops the system counter, so CNTPCT does not advance in a payload.
Core 1 waits in WFE. Touches nothing else.
"""
import hashlib, json, struct
from pathlib import Path
import keystone

LOAD = 0x7F100000
OUT = Path(__file__).resolve().parent.parent / 'out' / 'sapp' / 'SAPPBLNK.BIN'
ASM = """
    mrc p15, 0, r0, c0, c0, 5
    ands r0, r0, #0xf
    bne park
    movw r5, #0x2020
    movt r5, #0x0428
    movw r6, #0x0000
    movt r6, #0x0200
    movw r7, #0x0200
    movt r7, #0x0200
    movw r8, #0x2D00
    movt r8, #0x0131
loop:
    str r6, [r5]
    bl delay
    str r7, [r5]
    bl delay
    b loop
delay:
    mov r2, r8
wait:
    subs r2, r2, #1
    bne wait
    bx lr
park:
    wfe
    b park
"""


def main():
    code = bytes(keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM).asm(ASM, LOAD)[0])
    data = code + b'SAPP' + struct.pack('<I', LOAD) + bytes([3, 0, 0, 0, 0, 0, 0, 0])
    OUT.write_bytes(data)
    rep = dict(file=OUT.name, load=hex(LOAD), size=len(data), sha256=hashlib.sha256(data).hexdigest(),
               shows='LED blinks forever (count-loop delay) if code from the card runs')
    OUT.with_suffix('.json').write_text(json.dumps(rep, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep, indent=2))


if __name__ == '__main__':
    main()
