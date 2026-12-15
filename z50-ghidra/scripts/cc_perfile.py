#!/usr/bin/env python3
"""cc_perfile.py — strict cc-check ВСЕГО дерева по файлам (основная метрика, docs/COMPILE-100-PLAN-RU.md).

В отличие от cc_error_audit.py (выборка, только счётчики классов) проверяет каждый
файл и пишет build/cc-perfile{-arm926}.json = {файл: [ошибки]} для некомпилируемых
и build/cc-perfile{-arm926}.summary.json (ok/bad/% и классы первой ошибки).
cc_check возвращает первую ошибку файла — прирост от правки меряется прогоном.

Запуск: python scripts/cc_perfile.py [--jobs 10] [--sample N] [--only build/cc-perfile.json]
        env Z50_TREE=arm926 — дерево ARM926.
  --only <json> — проверить только файлы из прежнего отчёта (быстрая перепроверка
                  после правки; общий % не считается); отчёт — cc-perfile*.only.json.
"""
import argparse
import collections
import concurrent.futures as cf
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cc_check as cc  # noqa: E402


def safe(args):
    try:
        return cc.check_one(args)
    except Exception as e:  # noqa: BLE001 — один файл не должен ронять прогон
        return f"FAIL\t{Path(args[1]).name}\terror: tool-crash {type(e).__name__}: {e}"[:300]


def first_class(errs):
    e = errs[0] if errs else "?"
    return re.sub(r"'[^']*'", "'…'", e)[:70]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--only")
    a = ap.parse_args()
    gcc = cc.find_gcc()
    if a.only:
        files = [str(ROOT / f) for f in json.loads(Path(a.only).read_text(encoding="utf-8"))]
    else:
        files = [str(p) for p in sorted(cc.AUTO.rglob("*.c"))]
        if a.sample:
            random.Random(42).shuffle(files)
            files = files[:a.sample]
    dd = json.loads(cc.DATA_DECLS.read_text(encoding="utf-8")) if cc.DATA_DECLS.exists() else None
    t0, bad = time.time(), {}
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for f, res in zip(files, ex.map(safe, [(gcc, f, dd, cc.PROTOS) for f in files])):
            if res:
                bad[str(Path(f).relative_to(ROOT))] = [e.strip()[:160] for e in re.findall(r"error: ([^\n|]+)", res)] or [res[:160]]
    ok = len(files) - len(bad)
    pct = 100 * ok / max(1, len(files))
    tag = "only" if a.only else (f"sample{a.sample}" if a.sample else "full")
    print(f"{cc.TREE_SFX or 'main'} [{tag}]: ok={ok} bad={len(bad)} ({pct:.2f}%) {time.time() - t0:.0f}s")
    classes = collections.Counter(first_class(e) for e in bad.values())
    for k, n in classes.most_common(12):
        print(f"  {n:5d}  {k}")
    if tag == "only":   # отдельный отчёт перепроверки (полный не трогаем)
        (ROOT / "build" / f"cc-perfile{cc.TREE_SFX}.only.json").write_text(
            json.dumps(bad, ensure_ascii=False, indent=0), encoding="utf-8")
    if tag == "full":   # выборка/--only не затирают полный отчёт
        out = ROOT / "build" / f"cc-perfile{cc.TREE_SFX}.json"
        out.write_text(json.dumps(bad, ensure_ascii=False, indent=0), encoding="utf-8")
        (ROOT / "build" / f"cc-perfile{cc.TREE_SFX}.summary.json").write_text(json.dumps(
            {"mode": tag, "files": len(files), "ok": ok, "bad": len(bad), "pct": round(pct, 2),
             "first_error_classes": dict(classes.most_common())}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
