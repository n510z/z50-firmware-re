"""Read-only Z50 DMA evidence; no firmware edits. Run with bundled Python."""
from pathlib import Path
import sys, struct, hashlib, json, csv
R = Path(__file__).resolve().parent
sys.path.insert(0, str(R / 'python-libs'))
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
d = next((R / 'Z_50_0260').glob('eg*.payload')).read_bytes()
B = 0x10020000
assert hashlib.sha256(d).hexdigest() == '62c9d9ecd5db187456af72249aeef80b4f5e79e936c836f000d720a8c539efc2'
def word(a): return struct.unpack_from('<I', d, a-B)[0]
s, dest, size, copy = struct.unpack_from('<4I', d, 0x14000)
def ram(a, n):
    assert dest <= a and a+n <= dest+size
    return d[s-B+a-dest:s-B+a-dest+n]
cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
idx = {r['addr']:r for r in csv.DictReader((R.parent/'firewere/firmware/INDEX.csv').open())}
addresses = [0x100b122a,0x100b131c,0x100b2c28,0x1012d7f8,0x1012e0ce,
             0x1012fd7e,0x1013059a,0x1011a666,0x10127e50,0x10130478,0x1012e3ee]
ranges = [(a,int(idx[f'{a:08x}']['size'])) for a in addresses]
# Exclude the embedded literal pool, which linear disassembly misreads as code.
ranges += [(0x1018d1de,0xa8),(0x1018d2bc,0xbe),(0x1018d37a,4),
           (0x1018c948,0x58),(0x1011a6d4,0xa),(0x1012fe50,0x194)]
lines=[]
for a,n in ranges:
    lines.append(f'\nRANGE {a:08x} +{n:x}; embedded pools elsewhere may appear as instructions')
    lines += [f'{i.address:08x} {i.bytes.hex():10} {i.mnemonic:8} {i.op_str}' for i in cs.disasm(d[a-B:a-B+n],a)]
(R/'stage7-z50-dma.disasm.txt').write_text('\n'.join(lines))
table=word(0x1018d6a4)
mmio=word(0x1018d6a8)
assert table == 0x1062a328 and mmio == 0x20100000
registers=[word(table+4*i) for i in range(16)]
assert registers == [0x20100400+0x40*i for i in range(16)]
assert struct.unpack('<I',ram(0xc18b2adc,4))[0] == 0xc18b2720
assert d[0x1018d20c-B:0x1018d210-B].hex() == '65f30b20'
assert word(0x1018ca1c) == 0x20102300
assert word(0x1018ca20) == 0x20102200
assert word(0x1013024c) + 0xf0 == 0xc18b2ad0
out={'model':'Z50 C2.60','sha256':hashlib.sha256(d).hexdigest(),
     'register_table':[hex(x) for x in registers], 'commit_register':hex(mmio+0x2c),
     'recording_state':'0xc18b2720','handle':'0xc18b2ad0',
     'address_banks':['0x20102200','0x20102300'],
     'mode8_address_channel':'handle[1], loaded at 0x1012fe64',
     'handle_initial_bytes':ram(0xc18b2ad0,16).hex(),
     'state_initial_bytes':ram(0xc18b2720,64).hex(),
     'format_field':'state+0x21 -> control bits 8..11',
     'format_mapping':{'no_second_plane':6,'descriptor_2':2,'other_with_second_plane':0},
     'unresolved':['runtime channel allocation / dispatch for recording handle',
                   'semantic identity of hardware format values',
                   'encoder support for 4:2:2 input and bitstream'],
     'ranges':[(hex(a),hex(n)) for a,n in ranges]}
(R/'stage7-dma-evidence.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
for a,n in [(0x1018c948,0x58),(0x1012fe50,0x194)]:
    for i in cs.disasm(d[a-B:a-B+n],a): print(f'{i.address:08x} {i.mnemonic} {i.op_str}')
