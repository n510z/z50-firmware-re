import re
lines = open(r'Z:/proshivka/mv10/tmp/flow_out.txt').read().splitlines()
# format: %06x %-4s %-12s %s  -> addr mode bytes "mnem ops"
pat = re.compile(r'^([0-9a-f]{6}) (arm |thumb) ([0-9a-f]+) (.*)$')
strs = [0x9e50,0x9e58,0x9e60,0xa3fc,0xa424,0xa438,0xa453,0xa470,0xa484,0xa48c,
        0xa4a4,0xa4b8,0xa4d4,0xa4e0,0xa4f4,0xa6e4,0xa6f8,0xa708,0xa714,0xa732]
hits=[]
for ln in lines:
    m = pat.match(ln)
    if not m: continue
    addr, mode, bs, rest = m.group(1), m.group(2).strip(), m.group(3), m.group(4)
    a = int(addr,16)
    mm = re.match(r'^(add|sub|r)\w*\s+(\w+),\s*pc,\s*#(0x[0-9a-f]+|\d+).*$', rest)
    if mm and 'add' in mm.group(1) or (mm and mm.group(1)=='sub'):
        opc = mm.group(1)
        try: imm = int(mm.group(3),0)
        except: continue
        pcbase = (a & ~3) + 8 if mode=='arm' else ((a+4)&~3)
        v = pcbase + imm if opc=='add' else pcbase - imm
        for s in strs:
            if abs(v - s) <= 64:
                hits.append((a, mode, rest, hex(v), hex(s)))
    # also literal loads ldr rX,[pc,#imm] -> check pool word value
    mm2 = re.match(r'^ldr\s+(\w+),\s*\[pc,\s*#(-?0x[0-9a-f]+|-?\d+)\]$', rest)
    if mm2:
        imm = int(mm2.group(2),0)
        pcbase = (a & ~3) + 8 if mode=='arm' else ((a+4)&~3)
        pool = pcbase + imm
        if 0 <= pool <= 0x3fffc:
            import struct
            w = struct.unpack_from('<I', open(r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN','rb').read(), pool)[0]
            for s in strs:
                if abs(w - s) <= 64:
                    hits.append((a, mode, rest+' ; pool@%x=%x'%(pool,w), hex(w), hex(s)))
for h in hits:
    print('%06x %-5s %-34s val=%s near-str=%s' % h)
print(len(hits),'hits')
