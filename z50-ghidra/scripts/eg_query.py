# SPDX-License-Identifier: GPL-3.0-or-later
"""Query an EG atlas built by scripts/eg_atlas.py.

  func ADDR                function card: entry, callers, callees, tables, MMIO, strings, constants
  callers ADDR [-d N]      call tree upward (who reaches ADDR)
  callees ADDR [-d N]      call tree downward
  xref VALUE [--span N]    code that loads/computes VALUE (literal, adr, movw+movt), +-span bytes
  const N                  movw / movw+movt / literal equal to N (e.g. 3840, 0xf00)
  str TEXT                 strings containing TEXT and the functions that reference them
  path A B [-d N]          shortest call path A -> B
  dis ADDR [-n BYTES]      Thumb disassembly with literal values
ADDR/VALUE accept hex. Results are static candidates (see eg_atlas.py); verify before patching.
"""
import argparse
import sqlite3
import struct
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x10020000
DEFAULT_FW = ROOT/'firmware/extracted/z50-eg-stock.bin'


def h(x):
    return f'{x:#010x}'


class Atlas:
    def __init__(self, db, firmware):
        self.db = sqlite3.connect(db)
        self.image = firmware.read_bytes() if firmware and firmware.exists() else None
        self.entries = [r[0] for r in self.db.execute('select addr from functions order by addr')]
        self.strings = dict(self.db.execute('select addr, text from strings'))

    def q(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def owner(self, x):
        r = self.q('select max(addr) from functions where addr <= ?', x)
        return r[0][0] or 0

    def module(self, f):
        """Own source file (assert __FILE__ string) or nearest labelled neighbours (hint only)."""
        try:
            own = [m for (m,) in self.q('select file from modules where func=?', f)]
            if own:
                return '/'.join(own)
            lo = self.q('select func, file from modules where func < ? order by func desc limit 1', f)
            hi = self.q('select func, file from modules where func > ? order by func limit 1', f)
            return f'near {lo[0][1] if lo else "?"}({h(lo[0][0]) if lo else "-"}) .. {hi[0][1] if hi else "?"}({h(hi[0][0]) if hi else "-"})'
        except sqlite3.OperationalError:
            return ''

    def name(self, f):
        """Best-effort label: first string literal the function references."""
        for (v,) in self.q('select value from literals where func=? union select value from adr where func=?', f, f):
            s = self.strings.get(v)
            if s and len(s) >= 6:
                return s[:48]
        return ''

    def callers(self, f):
        return sorted({(r[0], r[1]) for r in self.q('select func, site from calls where target=?', f)})

    def callees(self, f):
        return sorted({r[0] for r in self.q('select target from calls where func=?', f)})

    def card(self, x):
        f = self.owner(x)
        info = self.q('select prologue, callers from functions where addr=?', f)
        print(f'function {h(f)} {info[0] if info else ""} {self.name(f)!r}')
        print(f'  module: {self.module(f)}')
        cs = self.callers(f)
        print(f'  callers ({len(cs)}):', ', '.join(f'{h(c)}@{h(s)}' for c, s in cs[:30]))
        ce = self.callees(f)
        print(f'  callees ({len(ce)}):', ', '.join(h(c) for c in ce[:40]))
        lits = self.q('select site, value from literals where func=? order by site', f)
        adrs = self.q('select site, value from adr where func=? order by site', f)
        imms = self.q("select site, kind, value from imm where func=? order by site", f)
        def cls(v):
            if v in self.strings: return 'str ' + repr(self.strings[v][:40])
            if 0x20000000 <= v < 0x30000000 or 0x04000000 <= v < 0x05000000: return 'MMIO'
            if 0x10560000 <= v < 0x119e0000 or 0x11c00000 <= v < 0x11e00000: return 'DATA'
            if 0xc0000000 <= v < 0xe0000000: return 'RAM'
            if BASE <= v < 0x10560000 or 0x119e0000 <= v < 0x11c00000: return 'CODE'
            return ''
        print('  literals:')
        for s, v in lits + adrs:
            print(f'    {h(s)} -> {h(v)} {cls(v)}')
        print('  movw/movt:', ', '.join(f'{h(s)}:{k}={v:#x}' for s, k, v in imms[:60]))

    def tree(self, x, depth, up):
        f = self.owner(x) if not up else x
        seen = set()
        def rec(n, d, pre):
            label = self.name(n)
            print(f'{pre}{h(n)} {label!r}' if label else f'{pre}{h(n)}')
            if d == 0 or n in seen:
                return
            seen.add(n)
            nxt = sorted({c for c, _ in self.callers(n)}) if up else self.callees(n)
            for m in nxt[:25]:
                rec(m, d - 1, pre + '  ')
            if len(nxt) > 25:
                print(pre + f'  ... {len(nxt)-25} more')
        rec(f if not up else self.owner(x) if x not in self.entries else x, depth, '')

    def xref(self, v, span):
        rows = self.q('select site, value, func, "lit" from literals where value between ? and ? '
                      'union all select site, value, func, "adr" from adr where value between ? and ? '
                      "union all select site, value, func, kind from imm where kind='movw+movt' and value between ? and ?",
                      v - span, v + span, v - span, v + span, v - span, v + span)
        for s, val, f, k in sorted(rows):
            print(f'{h(s)} {k:9} {h(val)} (+{val-v:#x}) in {h(f)} {self.name(f)!r}')
        print(len(rows), 'references')

    def const(self, v):
        rows = self.q('select site, kind, func from imm where value=? '
                      'union all select site, "lit", func from literals where value=?', v, v)
        for s, k, f in sorted(rows):
            print(f'{h(s)} {k:9} in {h(f)} {self.name(f)!r}')
        print(len(rows), 'sites')

    def find_str(self, text):
        for a, s in self.q('select addr, text from strings where text like ?', f'%{text}%')[:60]:
            users = {r[0] for r in self.q('select func from literals where value=? union select func from adr where value=?', a, a)}
            print(f'{h(a)} {s[:70]!r} used by {", ".join(h(u) for u in sorted(users)) or "-"}')

    def path(self, a, b, depth):
        a, b = self.owner(a), self.owner(b)
        prev = {a: None}; dq = deque([(a, 0)])
        while dq:
            n, d = dq.popleft()
            if n == b:
                out = []
                while n is not None: out.append(h(n)); n = prev[n]
                print(' -> '.join(reversed(out))); return
            if d < depth:
                for m in self.callees(n):
                    if m not in prev: prev[m] = n; dq.append((m, d + 1))
        print('no path within depth', depth)

    def dis(self, x, n):
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
        c = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        for i in c.disasm(self.image[x-BASE:x-BASE+n], x):
            s = f'{i.address:08x} {i.mnemonic:8} {i.op_str}'
            if i.mnemonic.startswith('ldr') and '[pc' in i.op_str and '#' in i.op_str:
                try:
                    la = ((i.address + 4) & ~3) + int(i.op_str.split('#')[-1].rstrip(']'), 0)
                    v = struct.unpack_from('<I', self.image, la - BASE)[0]
                    s += f'   ; ={v:#x}' + (f' {self.strings[v][:40]!r}' if v in self.strings else '')
                except Exception:
                    pass
            if i.mnemonic in ('bl', 'blx', 'b.w') and '#' in i.op_str:
                t = int(i.op_str.split('#')[-1], 0); nm = self.name(t)
                if nm: s += f'   ; {nm!r}'
            print(s)


def register_card(address, svd=None, writers=None):
    """Query measured register metadata without requiring a prebuilt atlas DB."""
    import json
    from xml.etree import ElementTree as ET
    svd = svd or ROOT/'reports/z50.svd'
    writers = writers or ROOT/'reports/z50-reg-writers.json'
    metadata = json.loads(Path(writers).read_text(encoding='utf-8'))
    for peripheral in ET.parse(svd).findall('./peripherals/peripheral'):
        base = int(peripheral.findtext('baseAddress'),0)
        extent = int(peripheral.findtext('./addressBlock/size'),0)
        if not base <= address < base+extent:
            continue
        exact = next((r for r in peripheral.findall('./registers/register')
                      if base+int(r.findtext('addressOffset'),0)==address),None)
        name = peripheral.findtext('name')
        return dict(address=hex(address),peripheral=name,
                    register=exact.findtext('name') if exact is not None else None,
                    description=exact.findtext('description') if exact is not None else 'Register semantics unknown',
                    attribution_scope='peripheral-level candidates; not proof of this register writer',
                    functions=metadata.get('peripherals',{}).get(name,{}),
                    dumps=[source for lo,hi,source in metadata.get('diag_ranges',[])
                           if int(lo,0)<=address<int(hi,0)])
    return dict(address=hex(address),peripheral=None,register=None,description='Unknown address')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--db', type=Path, default=ROOT/'reports/eg-atlas/57e834fac8f9.sqlite')
    p.add_argument('--firmware', type=Path, default=DEFAULT_FW)
    p.add_argument('cmd'); p.add_argument('args', nargs='*')
    p.add_argument('-d', '--depth', type=int, default=2); p.add_argument('--span', type=lambda s: int(s, 0), default=0)
    p.add_argument('-n', type=lambda s: int(s, 0), default=0x60)
    a = p.parse_args()
    if a.cmd == 'reg':
        import json
        if len(a.args) != 1:
            p.error('reg requires one address')
        print(json.dumps(register_card(int(a.args[0],0)),indent=2,ensure_ascii=False))
        return
    at = Atlas(a.db, a.firmware)
    num = lambda s: int(s, 0)
    if a.cmd == 'func': at.card(num(a.args[0]))
    elif a.cmd == 'callers': at.tree(num(a.args[0]), a.depth, True)
    elif a.cmd == 'callees': at.tree(num(a.args[0]), a.depth, False)
    elif a.cmd == 'xref': at.xref(num(a.args[0]), a.span)
    elif a.cmd == 'const': at.const(num(a.args[0]))
    elif a.cmd == 'str': at.find_str(a.args[0])
    elif a.cmd == 'path': at.path(num(a.args[0]), num(a.args[1]), a.depth)
    elif a.cmd == 'dis': at.dis(num(a.args[0]), a.n)
    else: p.error('unknown command')


if __name__ == '__main__':
    main()
