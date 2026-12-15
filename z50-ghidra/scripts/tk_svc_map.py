"""Z50 svc wrapper map: binary scan + official T-Kernel 2.0 headers -> markdown rows."""
import re
import struct
import sys
from pathlib import Path

BASE = 0x10020000
data = open(sys.argv[1], "rb").read()
TK = Path(sys.argv[2])
KERN = Path(sys.argv[3])
OUT = Path(sys.argv[4])
inc = TK / "include"


def defines(path, prefix):
    return {m.group(1): int(m.group(2), 16) for m in re.finditer(
        r"#define\s+(%s\w+)\s+(0x[0-9a-fA-F]+)" % prefix, path.read_text(encoding="utf-8", errors="replace"))}


def protos(path):
    txt = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    return {m.group(2): " ".join(m.group(1).split())
            for m in re.finditer(r"IMPORT\s+([^;{]+?\b(\w+)\s*\([^;]*?\))\s*;", txt, flags=re.S)}


tfn = {c >> 16 & 0xFF: (n, c) for n, c in defines(inc / "sys/svc/tkfncd.h", "TFN_").items()}
tdfn = {c: n for n, c in defines(inc / "sys/svc/tdfncd.h", "TDFN_").items()}
P = {}
for h in ["tk/syscall.h", "tk/dbgspt.h", "tm/tmonitor.h", "sys/segment.h", "sys/consio.h", "tk/sysmgr.h"]:
    P.update(protos(inc / h))

tree = {}
for f in KERN.rglob("*.c"):
    a = re.match(r"([0-9a-f]{8})_(.+)\.c", f.name)
    if a:
        tree[int(a.group(1), 16)] = a.group(2)

TM = {0: "tm_monitor", 1: "tm_getchar", 2: "tm_putchar", 3: "tm_getline", 4: "tm_putstring", 5: "tm_command",
      6: "tm_readdisk", 7: "tm_writedisk", 8: "tm_infodisk", 9: "tm_exit", 255: "tm_extsvc"}
EXT = {0x010a0411: ("FlushMemCache?", "SEG_SVC(17) fn 0x010a; офиц. argc 3, здесь 4"),
       0x010b0211: ("SetCacheMode?", "SEG_SVC(17) fn 0x010b; офиц. argc 3, здесь 2"),
       0x00210301: ("console_out", "CONSIO_SVC(1) fn 0x21 argc 3 — совпадает с офиц. CONSIO_CONSOLE_OUT_FN"),
       0x10000109: ("_GetKernelCommonArea", "SYSTEM_SVC(9) fn 0x1000 argc 1 — совпадает с офиц.")}

rows = {4: [], 6: [], 7: [], 9: []}
for off in range(0, len(data) - 4, 4):
    w = struct.unpack_from("<I", data, off)[0]
    if (w & 0xFFFFFF00) != 0xEF000000 or (w & 0xFF) not in rows:
        continue
    n = w & 0xFF
    code = None
    start = off
    for back in range(1, 6):
        o = off - 4 * back
        i = struct.unpack_from("<I", data, o)[0]
        if code is None and (i & 0xFFFFF000) == 0xE59FC000:
            code = struct.unpack_from("<I", data, o + 8 + (i & 0xFFF))[0]
        if code is None and (i & 0xFFFFF000) == 0xE3A0C000:
            rot, imm = (i >> 8) & 0xF, i & 0xFF
            code = ((imm >> (2 * rot)) | (imm << (32 - 2 * rot))) & 0xFFFFFFFF
        if (i & 0xFFFF0000) == 0xE92D0000:
            start = o
    rows[n].append((BASE + start, BASE + off, code))

L = []
w = L.append
w("### Таблица 1. `svc #6` — T-Kernel/OS и расширенные SVC\n")
w("| обёртка | код в `ip` | fn·argc | имя в дереве (до 2026-11-10) | **истинная функция** | офиц. прототип T-Kernel 2.0 | статус |")
w("|---|---|---|---|---|---|---|")
for start, site, code in sorted(rows[6]):
    old = tree.get(start, "—")
    if code is None:
        continue
    if code & 0x80000000:
        fn, argc = code >> 16 & 0xFF, code >> 8 & 0xFF
        if fn <= 0x0D:
            off_fn, st = fn, "совпадает с офиц. нумерацией"
        elif fn >= 0x1B:
            off_fn, st = fn + 6, "правило −6"
        else:
            off_fn, st = None, "зона 0x0e–0x1a: неоднозначно"
        if off_fn is not None and off_fn in tfn:
            name, ocode = tfn[off_fn]
            api = "tk_" + name[4:].lower()
            oargc = ocode >> 8 & 0xFF
            if oargc != argc:
                st += f"; ⚠ argc офиц. {oargc}"
            if start == 0x10036108:
                # [S 2026-11-10] 10 вызовов: (adr "TMax*Id", sp, 3) -> td_lst_* -> max - n
                api, st = "tk_get_cfn", "исключение из правила −6 [S]: все 10 вызовов = (\"TMax*Id\", &val, 3)"
            proto = P.get(api, "")
        else:
            # [S 2026-11-10] буфер 0x30..0x34 Б у всех 4 вызовов = T_RTSK (гипотеза A)
            api, st = "tk_ref_tsk", "зона 0x0e–0x1a: T_RTSK-буфер у 4 вызовов — гипотеза A [S]"
            proto = P.get("tk_ref_tsk", "")
        flag = "" if old == api else " ✏"
        w(f"| `0x{start:08x}` | `0x{code:08x}` | 0x{fn:02x}·{argc} | {old} | **{api}**{flag} | `{proto}` | {st} |")
    else:
        nm, note = EXT.get(code, ("?", "расширенный SVC"))
        w(f"| `0x{start:08x}` | `0x{code:08x}` | ext | {old} | **{nm}** | `{P.get(nm, '')}` | {note} |")

w("\n### Таблица 2. `svc #9` — T-Kernel/DS (отладочная поддержка), нумерация официальная\n")
w("| обёртка | код | имя в дереве | **функция** | прототип |")
w("|---|---|---|---|---|")
for start, site, code in sorted(rows[9]):
    name = tdfn.get(code)
    api = "td_" + name[5:].lower() if name else "?"
    w(f"| `0x{start:08x}` | `0x{code:08x}` | {tree.get(start, '—')} | **{api}** | `{P.get(api, '')}` |")

w("\n### Таблица 3. `svc #4` — T-Monitor\n")
w("| место `svc` | номер функции (`ip`) | **функция** | прототип |")
w("|---|---|---|---|")
for start, site, code in sorted(rows[4], key=lambda r: r[1]):
    api = TM.get(code, "?")
    w(f"| `0x{site:08x}` | {code} | **{api}** | `{P.get(api, '')}` |")

w("\n### Таблица 4. `svc #7` — `tk_ret_int` (выход из обработчика прерывания TA_ASM)\n")
w("| место `svc` |")
w("|---|")
for start, site, code in sorted(rows[7], key=lambda r: r[1]):
    w(f"| `0x{site:08x}` |")

OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
print({k: len(v) for k, v in rows.items()})
