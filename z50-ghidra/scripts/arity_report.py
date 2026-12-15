#!/usr/bin/env python3
"""arity_report.py — карта арности функций: определение против мест вызова.

Зачем (B1, 2026-11-09): ~3/4 ошибок cc-check — «too few/many arguments».
Скрипт по всему firmware/auto/**/*.c собирает:
  * арность ОПРЕДЕЛЕНИЯ каждой FUN_x (тело файла, не шапка);
  * гистограмму арностей во ВСЕХ местах вызова FUN_x(...);
  * признак «первый аргумент — строковый литерал» (логгер printf-типа);
и классифицирует функции:
  consistent   — все вызовы = определению;
  def_differs  — вызовы согласны между собой, определение другое
                 (лечится сигнатурой в БД Гидры: Decompiler Parameter ID);
  spread       — вызовы расходятся между собой
                 (varargs-кандидат, если есть строковые литералы; иначе мусор r1–r3);
Выход: build/arity-report.json + сводка в stdout.
Запуск: python scripts/arity_report.py [--top 30]
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proto_consensus import split_args, strip_comments_keep_len  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
from cc_check import TREE_SFX  # noqa: E402  env Z50_TREE=arm926 — дерево ARM926
AUTO = ROOT / "firmware" / f"auto{TREE_SFX}"

CALL_RE = re.compile(r"\b(?:thunk_)?FUN_([0-9a-f]{8})\s*\(")
# определение: строка-сигнатура в начале строки, за ней пустая строка и '{'
DEF_RE = re.compile(r"^[A-Za-z_][\w \t\*]*?\b(?:thunk_)?FUN_([0-9a-f]{8})\s*\(", re.M)


def def_arity(src: str, m: re.Match) -> int:
    j = src.find("(", m.end() - 1)
    inner_end = src.find(")", j)
    inner = src[j + 1:inner_end].strip()
    if inner in ("", "void"):
        return 0
    if inner.endswith("..."):
        return -(inner.count(","))      # variadic: -(именованных) - 0 означало бы (...)
    return inner.count(",") + 1


def site_ok(d: int, k: int) -> bool:
    """вызов с k аргументами законен для определения арности d (<0 — variadic)"""
    return k >= -d if d < 0 else k == d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    defs = {}
    calls = defaultdict(Counter)
    strfirst = Counter()
    files = sorted(AUTO.rglob("*.c"))
    for fp in files:
        raw = fp.read_text(encoding="utf-8", errors="replace")
        src = strip_comments_keep_len(raw)
        def_spans = []
        for m in DEF_RE.finditer(src):
            # определение — только если после ')' идёт тело, а не ';'
            close = src.find(")", m.end() - 1)
            tail = src[close + 1:close + 40].lstrip()
            if tail.startswith("{") or tail.startswith("\n{"):
                defs[m.group(1)] = def_arity(src, m)
                def_spans.append((m.start(), m.end()))
        for m in CALL_RE.finditer(src):
            if any(a <= m.start() < b for a, b in def_spans):
                continue
            j = src.find("(", m.end() - 1)
            calls[m.group(1)][split_args(src, j)] += 1
            if src[j + 1:j + 40].lstrip().startswith('"'):
                strfirst[m.group(1)] += 1

    rep = {"consistent": [], "def_differs": [], "spread": [], "no_def": []}
    bad_sites = Counter()
    for addr, hist in calls.items():
        n_sites = sum(hist.values())
        d = defs.get(addr)
        if d is None:
            rep["no_def"].append(addr)
            continue
        wrong = sum(c for k, c in hist.items() if not site_ok(d, k))
        rec = {"addr": addr, "def": d, "calls": dict(hist), "sites": n_sites,
               "wrong_sites": wrong, "str_first": strfirst.get(addr, 0)}
        if wrong == 0:
            rep["consistent"].append(rec)
        elif len(hist) == 1:
            rep["def_differs"].append(rec)
            bad_sites["def_differs"] += wrong
        else:
            rep["spread"].append(rec)
            bad_sites["spread_varargs" if rec["str_first"] else "spread"] += wrong

    total_sites = sum(sum(h.values()) for h in calls.values())
    print(f"файлов {len(files)}, определений {len(defs)}, вызываемых {len(calls)}, "
          f"мест вызова {total_sites}")
    for k in ("consistent", "def_differs", "spread"):
        print(f"  {k:12s} функций {len(rep[k]):6d}")
    print(f"  без определения в дереве: {len(rep['no_def'])}")
    print("места вызова, расходящиеся с определением:", dict(bad_sites),
          f"= {sum(bad_sites.values())} ({100*sum(bad_sites.values())/max(1,total_sites):.1f}%)")
    va = sorted((r for r in rep["spread"] if r["str_first"]),
                key=lambda r: -r["sites"])
    print(f"\nvarargs-кандидаты (первый арг — строка, арность плавает): {len(va)}")
    for r in va[:args.top]:
        print(f"  FUN_{r['addr']} def={r['def']} sites={r['sites']} calls={r['calls']}")
    worst = sorted(rep["def_differs"] + rep["spread"], key=lambda r: -r["wrong_sites"])
    print(f"\nтоп по числу неверных мест вызова:")
    for r in worst[:args.top]:
        print(f"  FUN_{r['addr']} def={r['def']} wrong={r['wrong_sites']}/{r['sites']} "
              f"calls={r['calls']}{' STR' if r['str_first'] else ''}")
    out = ROOT / "build" / f"arity-report{TREE_SFX}.json"
    out.write_text(json.dumps({k: (v if k == "no_def" else sorted(v, key=lambda r: -r['wrong_sites']))
                               for k, v in rep.items()}, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
