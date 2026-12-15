#!/usr/bin/env python3
"""ipcu_map.py — карта вызовов IPCU между главным CPU и ARM926 (docs/ARM926-RU.md §8).

Обе стороны устроены одинаково (Arm926IpcuService): сообщение
{seq, service 0..7, cmd, arg[4], sync} уходит в почтовый ящик IPCU; сервер
другой стороны вызывает обработчик service (таблица из 8 указателей) с (cmd, arg),
при sync=1 отвечает {seq, service, cmd, result}.

Скрипт собирает из деревьев:
  - вызовы  main: FUN_1030b402(service, cmd, args, sync)  ARM926: FUN_c1018876(...)
  - регистрации обработчиков  main: FUN_1030b382(service, fn)  ARM926: FUN_c101886e(service, fn)
и пишет build/ipcu-map.json и build/ipcu-map.md.

Запуск: python scripts/local/ipcu_map.py [arm926.bin]
(arm926.bin нужен, чтобы раскрыть DAT_-литералы ARM926 с адресами обработчиков)
"""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIDES = {
    "main": {"tree": ROOT / "firmware" / "auto", "call": "FUN_1030b402", "reg": "FUN_1030b382"},
    # имена из symbols/symbols-arm926.json (до него — FUN_c1018876 / FUN_c101886e)
    "arm926": {"tree": ROOT / "firmware" / "auto-arm926",
               "call": "(?:FUN_c1018876|Arm926IpcuService_Call)",
               "reg": "(?:FUN_c101886e|Arm926IpcuService_RegisterHandler)"},
}
LINK = 0xc1000000
# таблицы команд сервисов ARM926 (docs/ARM926-RU.md §8): сервис 2 — литерал
# обработчика 0xc1018db8 (DAT_c1019124); 4..7 — переходники 0xc1019bc6/bbc/bb2/ba8
# (`ldr r2,[pc,#]; ldr r2,[r2,cmd*4]; bx r2`); сервисы 0, 1, 3 — switch в коде
CMD_TABLES = {2: (0xc123fdb4, 0x73), 4: (0xc123ffbc, 6), 5: (0xc123ff9c, 8),
              6: (0xc123ffd4, 0x14), 7: (0xc123ff88, 1)}
SWITCH_HANDLERS = [0xc1018cd4, 0xc1018c98, 0xc1019ba8, 0xc1019bb2, 0xc1019bbc, 0xc1019bc6]


def command_tables(blob):
    """[(service, cmd, обёртка, [цели BL/B])]; цели — если есть capstone."""
    try:
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    except ImportError:
        md = None
    out = []
    for svc, (tab, n) in CMD_TABLES.items():
        for i in range(n):
            a = struct.unpack_from("<I", blob, tab + 4 * i - LINK)[0] & ~1
            tg = []
            if md:
                for ins in md.disasm(blob[a - LINK:a - LINK + 0x60], a):
                    if ins.mnemonic in ("bl", "b.w", "b"):
                        try:
                            tg.append(int(ins.op_str.lstrip("#"), 16))
                        except ValueError:
                            pass
                    if ins.mnemonic in ("b", "bx") or (ins.mnemonic == "pop" and "pc" in ins.op_str):
                        break
            out.append((svc, i, a, tg[:2]))
    return out


def scan(side, blob):
    s = SIDES[side]
    call_re = re.compile(rf"\b{s['call']}\(\s*([^,]+),\s*([^,]+),[^,]+,\s*([^)]+)\)")
    reg_re = re.compile(rf"\b{s['reg']}\(\s*([^,]+),\s*([^)]+)\)")
    any_re = re.compile(rf"\b(?:{s['call']}|{s['reg']})\(")
    calls, regs = [], []
    for p in s["tree"].rglob("*.c"):
        t = p.read_text(encoding="utf-8", errors="replace")
        if not any_re.search(t):
            continue
        own = int(p.name[:8], 16)
        mod = p.parent.relative_to(s["tree"]).as_posix()
        body = t[t.find("{"):]
        for m in call_re.finditer(body):
            calls.append({"caller": f"0x{own:08x}", "module": mod, "service": m.group(1).strip(),
                          "cmd": m.group(2).strip(), "sync": m.group(3).strip()})
        for m in reg_re.finditer(body):
            fn = m.group(2).strip()
            dm = re.match(r"(?:DAT|PTR_FUN)_([0-9a-f]{8})$", fn)
            if dm and blob and side == "arm926":
                a = int(dm.group(1), 16)
                fn = f"0x{struct.unpack_from('<I', blob, a - LINK)[0] & ~1:08x}"
            regs.append({"registrar": f"0x{own:08x}", "module": mod,
                         "service": m.group(1).strip(), "handler": fn})
    key = lambda r: (r["service"], r.get("cmd", ""), r.get("caller", r.get("registrar")))
    return sorted(calls, key=key), sorted(regs, key=key)


def main() -> int:
    blob = Path(sys.argv[1]).read_bytes() if len(sys.argv) > 1 else b""
    out = {}
    md = ["# Карта IPCU (автогенерация scripts/local/ipcu_map.py)", ""]
    for side in SIDES:
        calls, regs = scan(side, blob)
        out[side] = {"calls": calls, "handlers": regs}
        other = "ARM926" if side == "main" else "главный CPU"
        md += [f"## {side}: обработчики сервисов (вызываются с {other})", "",
               "| service | обработчик | регистрирует | модуль |", "|---|---|---|---|"]
        md += [f"| {r['service']} | `{r['handler']}` | {r['registrar']} | {r['module']} |" for r in regs]
        md += ["", f"## {side}: вызовы в {other}", "",
               "| service | cmd | sync | откуда | модуль |", "|---|---|---|---|---|"]
        md += [f"| {c['service']} | {c['cmd']} | {c['sync']} | {c['caller']} | {c['module']} |" for c in calls]
        md.append("")
        print(f"{side}: calls {len(calls)}, handlers {len(regs)}")
    if blob:
        import csv
        names = {int(r["addr"], 16): (r["name"], r["module"].replace("arm926/", ""))
                 for r in csv.DictReader(open(ROOT / "firmware" / "INDEX-arm926.csv", encoding="utf-8"))}
        nm = lambda a: "`%s` %s" % names[a] if a in names else f"0x{a:08x} (нет в дереве)"
        rows = command_tables(blob)
        out["arm926_commands"] = [{"service": s, "cmd": c, "wrapper": f"0x{w:08x}",
                                   "targets": [f"0x{t:08x}" for t in tg]} for s, c, w, tg in rows]
        md += ["## arm926: таблицы команд сервисов 2, 4–7", "",
               "| service | cmd | обёртка | вызывает |", "|---|---|---|---|"]
        md += [f"| {s} | 0x{c:02x} | {nm(w)} | {', '.join(nm(t) for t in tg)} |" for s, c, w, tg in rows]
        md.append("")
        # на обработчики ведут только таблицы — без явных входов Гидра их не создаёт
        # (прогон v7 пропустил 97). Пишем ВСЕ, а не только отсутствующие, чтобы
        # следующий прогон (scripts/local/prep_arm926.py) их не потерял
        extra = sorted({w for _, _, w, _ in rows} | set(SWITCH_HANDLERS))
        missing = [a for a in extra if a not in names]
        (ROOT / "symbols" / "arm926-extra-entries.txt").write_text(
            "# Thumb-входы ARM926, на которые ведут только таблицы IPCU (ipcu_map.py)\n"
            + "".join(f"{a:08x}\n" for a in extra), encoding="utf-8")
        print(f"command tables: {len(rows)} commands; entries {len(extra)}, missing in tree: {len(missing)} "
              f"-> symbols/arm926-extra-entries.txt")
        # имена обёрток по позиции в таблице: Ipcu<svc>_Cmd<cmd>[_<имя цели>]
        # (origin ipcu-table, пересчитываются каждый запуск; ручные не трогаются)
        sp = ROOT / "symbols" / "symbols-arm926.json"
        j = json.loads(sp.read_text(encoding="utf-8"))
        j["symbols"] = {k: v for k, v in j["symbols"].items() if v.get("origin") != "ipcu-table"}
        fixed = {0xc1018cd4: "Ipcu_Svc1_ConsoleHandler", 0xc1018c98: "Ipcu_Svc3_Handler",
                 0xc1019bc6: "Ipcu_Svc4_Dispatch", 0xc1019bbc: "Ipcu_Svc5_Dispatch",
                 0xc1019bb2: "Ipcu_Svc6_Dispatch", 0xc1019ba8: "Ipcu_Svc7_Dispatch"}
        named = {}
        for s, c, w, tg in rows:
            # имя реализации CAM_* (name_cam_api.py, в репозиторий не входит) важнее первого BL
            t = next((x for x in tg if j["symbols"].get(f"0x{x:08x}", {}).get("origin") == "cam-api"),
                     tg[0] if tg else None)
            tn = j["symbols"].get(f"0x{t:08x}", {}).get("name") if t else None
            named[w] = f"Ipcu{s}_Cmd{c:02x}" + (f"_{tn}" if tn else "")
        named.update(fixed)
        n = 0
        for a, nmx in named.items():
            k = f"0x{a:08x}"
            if k in j["symbols"]:
                continue
            j["symbols"][k] = {"name": nmx, "kind": "func", "evidence": "S", "origin": "ipcu-table",
                               "note": "обёртка команды IPCU по таблице сервиса (docs/ARM926-RU.md §8.1)"}
            n += 1
        sp.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"ipcu-table names: {n} -> symbols/symbols-arm926.json (нужен повторный import_ghidra --target arm926)")
    (ROOT / "build" / "ipcu-map.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "build" / "ipcu-map.md").write_text("\n".join(md), encoding="utf-8")
    print("-> build/ipcu-map.json, build/ipcu-map.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
