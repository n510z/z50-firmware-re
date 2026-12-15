import re
data = open(r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN', 'rb').read()

print('=== short strings 2-5 chars in 0xa3f0-0xa7a0 ===')
for m in re.finditer(rb'[\x20-\x7e]{2,5}', data[0xa3f0:0xa7a0]):
    print(hex(0xa3f0 + m.start() + 0x10000000), repr(m.group().decode()))

print()
print('=== literals scan ===')
pats = [b'A:\\', b'A:', b'FIRM', b'NIKON', b'NIKD', b'UPDATE', b'UPD', b'.FI', b'LDR', b'DOWN',
        b'SAPP', b'LAPP', b'BOOT', b'WINT', b'EMUL', b'TEST', b'DEBUG', b'SDIAG', b'DIAG',
        b'VER.', b'Ver.', b'EG1', b'MCU', b'S155', b'NOR', b'FLASH', b'flash', b'CMD', b'BOOTLOG']
for pat in pats:
    idxs = [hex(m.start() + 0x10000000) for m in re.finditer(re.escape(pat), data)]
    if idxs:
        print(repr(pat), len(idxs), idxs[:12])

try:
    import capstone
    print('capstone OK', capstone.__version__)
except ImportError as e:
    print('capstone MISSING:', e)
