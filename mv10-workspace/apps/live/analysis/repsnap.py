import json, sys
d = json.load(open(sys.argv[1]))
want = [int(x, 0) for x in sys.argv[2:]]
for sn, groups in d['snaps'].items():
    print('==', sn)
    for g, words in groups.items():
        if g.startswith('imp') or g in ('encoder',):
            print('  ', g, ' '.join(words))
        hits = []
        for k, w in enumerate(words):
            v = int(w, 16)
            for t in want:
                if t in (v & 0xFFFF, v >> 16, v & 0x3FFF, (v >> 16) & 0x3FFF):
                    hits.append(f'[{k}]={w}')
        if hits and not g.startswith('imp'):
            print('  ', g, 'hits:', ' '.join(hits))
