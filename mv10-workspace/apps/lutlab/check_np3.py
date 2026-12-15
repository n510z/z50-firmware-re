"""Run the firmware's own .NP3 readers on a generated file (Unicorn, stock image, flat mapping).
0x101e85a2 (path, record 0x60) - the menu entry; 0x101e9664 (path, buffer 0x242) - the curve block."""
import struct
import sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import *

sys.path.insert(0, r'Z:/proshivka/mv10/apps/lutlab')
import make_np3

img = open(r'Z:/proshivka/emulator/firmware/extracted/z50-eg-stock.bin', 'rb').read()
B = 0x10020000
RET, STACK, PATH, OUT = 0xC7000000, 0xC7200000, 0xC7300000, 0xC7310000


def run(entry, data):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(0x10000000, 0x02000000)
    mu.mem_write(B, img)
    mu.mem_map(0xC0000000, 0x10000000)
    pos = [0]
    log = []

    def hook(mu, addr, size, ud):
        R = mu.reg_read
        a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]

        def ret(v):
            mu.reg_write(UC_ARM_REG_R0, v)
            mu.reg_write(UC_ARM_REG_PC, R(UC_ARM_REG_LR) | 1)
        if addr == 0x102e3642 or addr == 0x102e36d2 or addr == 0x101db04c or addr == 0x101db010:
            ret(0)
        elif addr == 0x102e3646:
            ret(0x04390080)
        elif addr == 0x102e37c6:                                     # seek (ctx, offset, whence, &position)
            pos[0] = len(data) if a[2] == 2 else a[1]
            mu.mem_write(a[3], struct.pack('<I', pos[0]))
            ret(1)
        elif addr == 0x102e37b8:                                     # read (ctx, buffer, size, &got)
            part = data[pos[0]:pos[0] + a[2]]
            mu.mem_write(a[1], part)
            mu.mem_write(a[3], struct.pack('<I', len(part)))
            pos[0] += len(part)
            ret(0x04390080)
    for at in (0x102e3642, 0x102e36d2, 0x101db04c, 0x101db010, 0x102e3646, 0x102e37c6, 0x102e37b8):
        mu.hook_add(UC_HOOK_CODE, hook, begin=at, end=at + 1)
    mu.hook_add(UC_HOOK_MEM_UNMAPPED, lambda mu, acc, addr, size, value, ud: log.append('UNMAPPED %#x pc %#x' % (addr, mu.reg_read(UC_ARM_REG_PC))) or False)
    mu.mem_write(PATH, b'B:\\NIKON\\CUSTOMPC\\PICCON01.NP3\0')
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_R0, PATH)
    mu.reg_write(UC_ARM_REG_R1, OUT)
    mu.reg_write(UC_ARM_REG_LR, RET | 1)
    try:
        mu.emu_start(entry | 1, RET, count=5_000_000)
    except Exception as e:
        log.append('%s pc %#x' % (e, mu.reg_read(UC_ARM_REG_PC)))
    return mu.reg_read(UC_ARM_REG_R0), bytes(mu.mem_read(OUT, 0x242)), bytes(mu.mem_read(0xc28a93b4, 0x46)), log


names = make_np3.names()
bad = 0
for name, table in names:
    data = make_np3.np3(name, table)
    r, out, record, log = run(0x101e85a2, data)
    r2, block, _, log2 = run(0x101e9664, data)
    values = struct.unpack('<257H', block[0x40:0x242])
    ok = r == 1 and r2 == 1 and not log and not log2 and out[:20].rstrip(b'\0') == name.encode()[:19] \
        and list(values) == make_np3.curve(table)
    bad += not ok
    print('%-10s menu reader %d  name %-20r base %04x  curve reader %d  curve %d..%d..%d  %s' % (
        name, r, out[:20].rstrip(b'\0'), struct.unpack_from('<H', out, 0x50)[0], r2, values[0], values[128], values[256],
        'OK' if ok else 'FAIL %s %s' % (log, log2)))
print('record flags', record[:3].hex(), 'bad', bad)
r, _, _, _ = run(0x101e85a2, make_np3.np3('X', names[0][1])[:-4] + b'\0\0\0\1')
print('a damaged file is refused:', r == 0)
