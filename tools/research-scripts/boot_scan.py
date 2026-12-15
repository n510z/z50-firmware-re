from pathlib import Path
import capstone

d = Path('evidence/camera/HWBOOT-4-2026-11-14.BIN').read_bytes()
BASE = 0x10000000
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
targets = {
    0x1000a424: 'DSC-FW not exist', 0x1000a470: 'Card not exist',
    0x1000a484: 'SAPP', 0x1000a48c: 'File Search failed',
    0x1000a4a4: 'File not exist', 0x1000a4b8: 'File Size invalid',
    0x1000a4e0: 'File Open failed', 0x1000a4f4: 'File Info Read failed',
    0x1000a6e4: 'Program Load to 0x', 0x1000a714: 'File Info invalid',
    0x10009e50: 'A:\\', 0x10009e58: '.BIN', 0x10009e60: 'backslash',
}
found = {}
for i in md.disasm(d[:0xa424], BASE):
    if i.mnemonic == 'add' and i.op_str.startswith('pc'):
        try:
            imm = int(i.op_str.split('#')[1], 0)
        except Exception:
            continue
        t = i.address + 8 + imm
        if t in targets:
            found.setdefault(targets[t], []).append(hex(i.address))
for k, v in found.items():
    print(k, '->', v)
