#!/usr/bin/env python3
"""apply_callgraph.py — вживить build/callgraph.json в существующее дерево.

БЫСТРАЯ интеграция БЕЗ пере-импорта Гидры:
  1. В каждом _MODULE.md — секция «## Вызовы (callgraph)»: кто кого зовёт
     с классом доверия (static/tail/fp/irq/runtime). Секция между маркерами,
     повторный запуск обновляет её на месте.
  2. firmware/INDEX.csv — колонки callers_resolved / callees_resolved
     (добавляются в конец, старые потребители по имени не ломаются).

Полные данные всегда в build/callgraph.json (191k рёбер).
Запуск: python scripts/apply_callgraph.py
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CG = ROOT / "build" / "callgraph.json"
AUTO = ROOT / "firmware" / "auto"
INDEX = ROOT / "firmware" / "INDEX.csv"

MARK_BEGIN = "<!-- callgraph:begin -->"
MARK_END = "<!-- callgraph:end -->"
TOP = 14  # строк на функцию в _MODULE.md

CLASS_RU = {
    "static": "прямой вызов",
    "tail": "хвостовой b.w",
    "fp": "адрес как данные (канд. косвенного вызова)",
    "irq": "обработчик прерывания",
    "runtime": "факт рантайма [S]/[Q]",
}


def fmt_edge(cg_nodes, ref, cls):
    name = cg_nodes.get(ref, {}).get("name", f"FUN_{int(ref, 16):08x}")
    expl = CLASS_RU.get(cls, cls)
    return f"`{name}` `{ref}` ({expl})" if cls != "static" else f"`{name}` `{ref}`"


def main() -> int:
    cg = json.loads(CG.read_text(encoding="utf-8"))
    nodes = cg["nodes"]
    meta = cg["meta"]

    # группировка по модулям
    by_module = defaultdict(list)
    for a, n in nodes.items():
        if n["module"] and (n["callers"] or n["callees"]):
            by_module[n["module"]].append((a, n))

    patched = 0
    for module, funcs in sorted(by_module.items()):
        md = AUTO / Path(module.replace("/", "_"))
        # модуль на диске: каталог с тем же относительным путём
        mdir = AUTO.joinpath(*module.split("/"))
        mfile = mdir / "_MODULE.md"
        if not mfile.exists():
            continue
        lines = [MARK_BEGIN,
                 f"## Вызовы (callgraph, {meta['generated'][:10]})", "",
                 "Классы: static = прямой bl/blx; tail = b.w на вход другой функции;",
                 "fp = адрес функции взят как данные (литерал/adr — КАНДИДАТ косвенного",
                 "вызова); irq = обработчик прерывания; runtime = факт блюпринта/сессии.",
                 f"Полные данные: build/callgraph.json ({meta['dedup_edges']} рёбер).", ""]
        # самые связные функции модуля первыми
        funcs.sort(key=lambda kv: -(kv[1]["in_degree"] + kv[1]["out_degree"]))
        for a, n in funcs:
            rows = []
            if n["callers"]:
                cl = sorted(n["callers"], key=lambda e: (0 if "static" in e[1] else 1, e[0]))
                rows.append("  - зовут: " + "; ".join(
                    fmt_edge(nodes, r, c) for r, c in cl[:TOP])
                    + (f" … всего {len(cl)}" if len(cl) > TOP else ""))
            if n["callees"]:
                cl = sorted(n["callees"], key=lambda e: (0 if "static" in e[1] else 1, e[0]))
                rows.append("  - зовёт: " + "; ".join(
                    fmt_edge(nodes, r, c) for r, c in cl[:TOP])
                    + (f" … всего {len(cl)}" if len(cl) > TOP else ""))
            if rows:
                lines.append(f"- **{n['name']}** `{a}`")
                lines.extend(rows)
        lines.append("")
        text = mfile.read_text(encoding="utf-8")
        i = text.find(MARK_BEGIN)
        if i >= 0:
            j = text.find(MARK_END, i)
            text = text[:i] + "\n".join(lines) + "\n" + text[j + len(MARK_END):].lstrip("\n")
        else:
            text = text.rstrip("\n") + "\n\n" + "\n".join(lines) + MARK_END + "\n"
        mfile.write_text(text, encoding="utf-8")
        patched += 1

    # INDEX.csv +2 колонки
    if INDEX.exists():
        with open(INDEX, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        header = rows[0]
        if "callers_resolved" not in header:
            header += ["callers_resolved", "callees_resolved"]
            for r in rows[1:]:
                n = nodes.get("0x" + r[0].lower())
                r += [str(n["in_degree"]) if n else "0",
                      str(n["out_degree"]) if n else "0"]
        with open(INDEX, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)

    print(f"OK: _MODULE.md обновлено: {patched}; INDEX.csv: +callers/callees_resolved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
