"""Verify Z50 container structure, module CRCs, and test the K8/header-digest hypothesis."""
import struct, hashlib

DEC = r'Z:/proshivka/emulator/firmware/extracted/Z_50_0260.decrypted'
EG  = r'Z:/proshivka/emulator/firmware/extracted/eg1630_026000.bi'
EGS = r'Z:/proshivka/emulator/firmware/extracted/z50-eg-stock.bin'
BOOT = r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN'

def crc16(data, crc=0):
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc

dec = open(DEC, 'rb').read()
print('container size', hex(len(dec)))
print('header[0:0x14] =', dec[:0x14].hex())
print('header[0x14:0x20] =', dec[0x14:0x20].hex())
body = dec[0x20:]
print('body label 32B:', body[:0x20])
count, dsize = struct.unpack_from('>II', body, 0x20)
print('module count', count, 'dir size', hex(dsize))
mods = []
for i in range(count):
    p = 0x30 + 32 * i
    name = body[p:p+16].split(b'\0',1)[0].decode()
    off, length = struct.unpack_from('>II', body, p+16)
    mods.append((name, off, length))
    blob = body[off:off+length]
    print(f'  {name:20s} off={off:#010x} len={length:#010x} crc_ok={crc16(blob)==0}')
print('package crc ok:', crc16(body) == 0)
print('tail 16B:', body[-16:].hex())

# EG module header
eg = open(EG, 'rb').read()
print()
print('eg1630 size', hex(len(eg)))
print('eg1630 [0:0x40] reset branch + Ver:', eg[:4].hex(), eg[0x20:0x30])
print('eg1630 module crc ok:', crc16(eg) == 0)
print('eg1630 last 16:', eg[-16:].hex())
# find trailing zero hole >= 4096
tail = eg[:-2]
z = len(tail)
while z > 0 and tail[z-1] == 0:
    z -= 1
print('trailing zero hole after', hex(z), '=', hex(len(tail)-z), 'bytes')

# stock vs wonder-lantern patch
pat = open(r'Z:/proshivka/mv10/sources/wonder-lantern-z50-firmware/eg1630_026000_patch.bin','rb').read()
print()
print('patch.bin size', hex(len(pat)), 'crc_ok', crc16(pat)==0)
print('patch.bin [0x20:0x30]:', pat[0x20:0x30])
diffs = [i for i in range(min(len(eg), len(pat))) if eg[i] != pat[i]]
print('num diff bytes', len(diffs), 'first', hex(diffs[0]) if diffs else '-', 'last', hex(diffs[-1]) if diffs else '-')
if len(eg) != len(pat):
    print('size delta', len(pat)-len(eg))

# T/U tables from stock eg
egs = open(EGS, 'rb').read()
T = egs[0x1ce10e4:0x1ce10e4+256]
U = egs[0x1ce11e4:0x1ce11e4+256]
print()
print('stock eg size', hex(len(egs)))
print('T[0x4C]=', hex(T[0x4C]), 'U[55]=', hex(U[55]), 'U[56]=', hex(U[56]), 'U[57]=', hex(U[57]), 'U[58]=', hex(U[58]))

# K8 hypothesis: seed from boot dump @0x88
boot = open(BOOT, 'rb').read()
seed = boot[0x88:0x90]
print('boot seed @0x10000088:', seed.hex())

# keystream formula from digest.md: k[i] = (b + a*((i+1)*0x260 + i*(i+1)/2)) & 0xFF
def keystream(a, b):
    out = bytearray(8)
    cur = b
    step = (a * 0x260) & 0xFF
    for i in range(8):
        out[i] = cur & 0xFF
        cur = (cur + step) & 0xFF
        step = (step + a) & 0xFF
    return bytes(out)

# check against Z5 known: a=0xa3,b=0x47 -> 672a90994594861b
print('ks selftest (a3,47):', keystream(0xa3,0x47).hex(), '(expect 672a90994594861b)')

hdr_expected = dec[:0x14]
target_body = body[0x20:]  # body minus 32 spaces
h0 = hashlib.sha1()
h0.update(target_body[:-8])  # we will append candidate K8 (8 bytes)
# NOTE: target_body ends with pkg CRC16 + 14 zeros = last 16 bytes; K8 appended after full body per digest
# digest: SHA1(body[0x20:] || K8) where body[0x20:] INCLUDES tail; so hash body[0x20:] then 8 bytes
h0 = hashlib.sha1()
h0.update(target_body)
found = []
for a in range(256):
    for b in range(256):
        k8 = bytes(x ^ y for x, y in zip(seed, keystream(a, b)))
        h = h0.copy()
        h.update(k8)
        if h.digest() == hdr_expected:
            found.append((hex(a), hex(b), k8.hex()))
print('K8 header-digest matches found:', found if found else 'NONE')
