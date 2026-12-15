"""Check A:\\HWBOOT.BIN (HWPROBE 3, stage 15) against the EG image and HWPROBE.TXT.

HWBOOT.BIN = 0x10000000..0x1003ffff as the camera executes it. The EG image starts at 0x10020000 (file offset 0),
so the second half must equal the file except where the firmware changes its own RAM copy (0x10030000 holds the
stock translation table). The first half, 0x10000000..0x1001ffff, is not in the update file at all.
Usage: python -I check_hwboot.py <HWBOOT.BIN> <z50-eg-stock.bin> [HWPROBE.TXT]
"""
import struct, sys, zlib

VA = 0x10000000
EG_VA = 0x10020000


def ranges(a, b, base):
    out, start = [], None
    for i in range(len(a)):
        if a[i] != b[i] and start is None:
            start = i
        elif a[i] == b[i] and start is not None:
            out.append((base + start, base + i)); start = None
    if start is not None:
        out.append((base + start, base + len(a)))
    return out


def main():
    boot = open(sys.argv[1], 'rb').read()
    eg = open(sys.argv[2], 'rb').read()
    assert len(boot) == 0x40000, f'HWBOOT.BIN is {len(boot)} bytes, want 262144'
    for k in range(4):
        print('BOOTCRC %08X %08X' % (VA + k * 0x10000, zlib.crc32(boot[k * 0x10000:(k + 1) * 0x10000])))
    if len(sys.argv) > 3:                                  # the CRC lines the camera wrote must match the file
        text = open(sys.argv[3], encoding='ascii', errors='replace').read().splitlines()
        cam = {l.split()[1]: l.split()[2] for l in text if l.startswith('BOOTCRC ')}
        for k in range(4):
            a = '%08X' % (VA + k * 0x10000)
            mine = '%08X' % zlib.crc32(boot[k * 0x10000:(k + 1) * 0x10000])
            print('  camera log', a, cam.get(a), 'OK' if cam.get(a) == mine else 'DIFFERENT')
    half = boot[0x20000:]
    diff = ranges(half, eg[:0x20000], EG_VA)
    print('0x10020000..0x1003ffff vs EG file: %d differing ranges, %d bytes'
          % (len(diff), sum(e - s for s, e in diff)))
    for s, e in diff[:40]:
        print('  %08X..%08X (%d bytes)' % (s, e, e - s))
    first = boot[:0x20000]
    used = len(first) - first.count(0)
    print('0x10000000..0x1001ffff: %d non-zero bytes, %d bytes 0xff' % (used, first.count(0xff)))
    w = struct.unpack_from('<8I', first, 0)
    print('  first 8 words:', ' '.join('%08X' % x for x in w))
    strings, cur = [], b''
    for c in first:
        if 32 <= c < 127:
            cur += bytes([c])
        else:
            if len(cur) >= 6:
                strings.append(cur.decode())
            cur = b''
    print('  %d ASCII strings of 6+ chars; first 30:' % len(strings))
    for s in strings[:30]:
        print('   ', s[:100])


main()
