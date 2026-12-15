# SPDX-License-Identifier: GPL-3.0-or-later
"""Match functions of two EXPEED 6 EG images (e.g. Z30 -> Z50) using Ghidra exports.

1. Signature: Thumb disassembly of each function body (entry .. entry+size), mnemonics and
   registers kept, branch/literal targets and immediates > 0xfff masked (struct offsets
   and small constants stay). Unique equal signatures = 'exact' matches.
2. Propagation: for matched pairs with equal-length callee lists, callees at the same
   position whose signatures are similar (same length +-10 %) become 'graph' matches; repeated.
Output: JSONL rows {a, b, method, size}. Candidates for porting addresses, verify each by
disassembly before use.
Usage: python3 match.py A.bin A/functions.jsonl B.bin B/functions.jsonl out.jsonl [workers]
"""
import hashlib
import json
import multiprocessing as mp
import re
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

BASE = 0x10020000
G = {}
IMM = re.compile(r'#(-?0x[0-9a-f]+|-?\d+)')


def norm(op):
    def r(m):
        v = int(m.group(1), 0)
        return '#I' if abs(v) > 0xfff else m.group(0)
    return IMM.sub(r, op)


def signature(args):
    name, entry, size = args
    img = G[name]
    if size <= 0 or size > 0x8000:
        return entry, None, 0
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    parts = []
    for i in md.disasm(img[entry - BASE:entry - BASE + size], entry):
        m = i.mnemonic
        op = i.op_str
        if m.startswith(('b', 'cb')) or '[pc' in op or m in ('adr', 'adr.w'):
            op = '#T'
        parts.append(m + ' ' + norm(op))
    if len(parts) < 4:
        return entry, None, len(parts)
    return entry, hashlib.sha1('\n'.join(parts).encode()).hexdigest(), len(parts)


def load(fj):
    F = {}
    for l in open(fj):
        f = json.loads(l); F[f['entry']] = f
    return F


def main():
    abin, afj, bbin, bfj, outp = sys.argv[1:6]
    workers = int(sys.argv[6]) if len(sys.argv) > 6 else None
    G['a'] = open(abin, 'rb').read(); G['b'] = open(bbin, 'rb').read()
    FA, FB = load(afj), load(bfj)
    with mp.Pool(workers) as p:
        SA = {e: (h, n) for e, h, n in p.map(signature, [('a', e, f['size']) for e, f in FA.items()], chunksize=256)}
        SB = {e: (h, n) for e, h, n in p.map(signature, [('b', e, f['size']) for e, f in FB.items()], chunksize=256)}
    def index(S):
        d = {}
        for e, (h, n) in S.items():
            if h: d.setdefault(h, []).append(e)
        return d
    IA, IB = index(SA), index(SB)
    match = {}
    for h, ea in IA.items():
        eb = IB.get(h)
        if eb and len(ea) == 1 and len(eb) == 1:
            match[ea[0]] = (eb[0], 'exact')
    used = {b for b, _ in match.values()}
    changed = True
    while changed:
        changed = False
        for a, (b, _) in list(match.items()):
            ca, cb = FA[a]['callees'], FB.get(b, {}).get('callees', [])
            if len(ca) != len(cb):
                continue
            for x, y in zip(sorted(ca), sorted(cb)):
                if x in match or y in used or x not in SA or y not in SB:
                    continue
                na, nb = SA[x][1], SB[y][1]
                if na and nb and abs(na - nb) <= max(2, na // 10):
                    match[x] = (y, 'graph'); used.add(y); changed = True
    with open(outp, 'w') as o:
        for a, (b, m) in sorted(match.items()):
            o.write(json.dumps(dict(a=hex(a), b=hex(b), method=m, insns=SA.get(a, (0, 0))[1])) + '\n')
    print(json.dumps(dict(a_functions=len(FA), b_functions=len(FB), matched=len(match),
                          exact=sum(1 for v in match.values() if v[1] == 'exact'))))


if __name__ == '__main__':
    main()
