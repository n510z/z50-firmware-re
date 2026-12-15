import json, sys
d = json.load(open(sys.argv[1]))['during']
a, b = [int(x, 16) for x in d['imp0_full']], [int(x, 16) for x in d['imp1_full']]
print('steps ok; nonzero words (offset: IMP0 / IMP1), * = differ')
run = []
for i, (x, y) in enumerate(zip(a, b)):
    if x or y:
        print(f'  +{i*4:03x}: {x:08x} {y:08x}{" *" if x != y else ""}')
want = {3840: 'W3840', 2560: 'H2560', 1920: 'W/2', 1280: 'H/2', 640: '640', 3976: '3976', 2652: '2652', 3980: '3980', 2656: '2656', 3984: 'stride'}
print('hits:')
for i, x in enumerate(a):
    for v, n in want.items():
        if v in (x & 0xFFFF, x >> 16, x & 0x1FFF, (x >> 16) & 0x1FFF):
            print(f'  +{i*4:03x} {x:08x} {n}')
