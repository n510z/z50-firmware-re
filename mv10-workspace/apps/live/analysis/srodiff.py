import json, sys
a, b = [json.load(open(p)) for p in sys.argv[1:3]]
wa, wb = [[int(x, 16) for x in d['words']] for d in (a, b)]
B = a['base']
print(a['label'], a['tg_rows'], '|', b['label'], b['tg_rows'])
for i, (x, y) in enumerate(zip(wa, wb)):
    if x != y:
        print(f'  {B + 4*i:08x}: {x:08x} {y:08x}   lo {x & 0xffff:5d} {y & 0xffff:5d}  hi {x >> 16:5d} {y >> 16:5d}')
