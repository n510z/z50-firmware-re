#!/usr/bin/env python3
# Decode runtime pin tables from ram-dump.bin (EX1630 02.10.00 emulated boot).
import struct, os
OUT = os.path.dirname(os.path.abspath(__file__))
ram = open(os.path.join(OUT, 'ram-dump.bin'), 'rb').read()

def wR(a): return struct.unpack_from('<I', ram, a-0x20000000)[0]
def hR(a): return struct.unpack_from('<H', ram, a-0x20000000)[0]

PORTS = {0x40020000:('A',0x2000f4b6),0x40020400:('B',0x2000f4c0),0x40020800:('C',0x2000f4ca),
         0x40020C00:('D',0x2000f4d4),0x40021000:('E',0x2000f4de),0x40021400:('F',0x2000f4e8),
         0x40021800:('G',0x2000f4f2),0x40021C00:('H',0x2000f4fc),0x40005400:('I2C1-exp',0x2000f506)}

def entry(a):
    idx, cfg, port, mask = wR(a), wR(a+4), wR(a+8), wR(a+12)
    if port in PORTS and cfg == PORTS[port][1] and mask and (mask & (mask-1)) == 0:
        return idx, PORTS[port][0], mask.bit_length()-1
    return None

# ---- 1. static descriptor table 0x2000DD20 (A0..H1, 16B each) ----
with open(os.path.join(OUT, 'pin-descriptors.csv'), 'w') as f:
    f.write('entry_addr,idx,port,pin,mask,cfg_ptr,port_base\n')
    for i in range(114):
        a = 0x2000DD20 + 16*i
        idx, cfg, base, mask, pad = struct.unpack_from('<IIIII', ram, a-0x20000000)
        p = PORTS.get(base, ('?', 0))[0]
        f.write('%08x,%d,%s,%d,%04x,%08x,%08x\n' % (a, idx, p, mask.bit_length()-1, mask, cfg, base))

# ---- 2. runtime pin registry pool 0x2000DDC0..0x2000E440 ----
pool = {}
a = 0x2000DDC0
while a <= 0x2000E440:
    e = entry(a)
    if e:
        idx, pname, pin = e
        pool[a] = (idx, pname, pin)
    a += 0x10

# ---- 3. power tables at 0x20014xxx ----
lines = []
lines.append('== 0x20014D48 pointer table (8 entries) — F-bank power pins ==')
for i in range(8):
    p = wR(0x20014D48+4*i)
    e = pool.get(p)
    lines.append('  [%d] %08x -> %s' % (i, p, ('%s%d (idx %02x)' % (e[1], e[2], e[0])) if e else '?'))
lines.append('')
lines.append('== 0x20014D68 stage array (16B entries) — power-ON staged pins ==')
i = 0
while True:
    a = 0x20014D68 + 16*i
    e = entry(a)
    if not e:
        lines.append('  [%d] END' % i); break
    lines.append('  [%2d] %s%d (idx %02x)' % (i, e[1], e[2], e[0]))
    i += 1
lines.append('')
lines.append('== 0x20014CF0..0x20014D44 runtime pin-claim list (order of registration) ==')
for i in range(0, (0x20014D48-0x20014CF0)//4):
    p = wR(0x20014CF0+4*i)
    e = pool.get(p)
    lines.append('  %08x -> %s' % (p, ('%s%d (idx %02x)' % (e[1], e[2], e[0])) if e else ('null' if p==0 else hex(p))))
open(os.path.join(OUT, 'power-tables.txt'), 'w').write('\n'.join(lines))
print('\n'.join(lines))
