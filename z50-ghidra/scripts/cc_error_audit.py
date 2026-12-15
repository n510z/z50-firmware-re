#!/usr/bin/env python3
"""cc_error_audit.py — полный аудит классов ошибок cc-check strict.

Компилирует выборку авто-файлов с прототипами (как cc_check strict) и
классифицирует ВСЕ ошибки. На выходе — счётчики классов + список
необъявленных DAT_*/UNK_*/switchD_* (питание для data_decls/прототипов).

Запуск: python scripts/cc_error_audit.py [--n 500] [--seed 42]
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cc_check as cc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()

    gcc = cc.find_gcc()
    import random
    all_files = [str(p) for p in sorted(cc.AUTO.rglob("*.c"))]
    random.Random(args.seed).shuffle(all_files)
    files = all_files[: args.n]
    data_decls = None
    if cc.DATA_DECLS.exists():
        data_decls = json.loads(cc.DATA_DECLS.read_text(encoding="utf-8"))

    classes = collections.Counter()
    undeclared = collections.Counter()
    members = collections.Counter()
    samples = {}

    def classify(res):
        errs = re.findall(r"error: ([^\n|]+)", res)
        for e in errs:
            e = e.strip()
            m = re.search(r"'([A-Za-z_][A-Za-z0-9_]*[^']*)' undeclared", e)
            if m:
                classes["undeclared"] += 1
                undeclared[m.group(1)] += 1
                samples.setdefault("undeclared", res[:400])
                continue
            for key in ("too few arguments", "too many arguments",
                        "invalid use of void", "invalid use of array",
                        "conflicting types", "incompatible type",
                        "request for member", "unknown type name",
                        "expected expression", "storage size",
                        "invalid initializer", "void value",
                        "passing argument", "assignment to"):
                if key in e:
                    classes[key] += 1
                    samples.setdefault(key, res[:600])
                    if key == "request for member":
                        m2 = re.search(r"member '([^']+)'", e)
                        if m2:
                            members[m2.group(1)] += 1
                    break
            else:
                classes[e[:50]] += 1
                samples.setdefault(e[:50], res[:400])

    import concurrent.futures as cf
    ok = bad = 0
    with cf.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        for res in ex.map(cc.check_one,
                          [(gcc, f, data_decls, cc.PROTOS) for f in files]):
            if res:
                bad += 1
                classify(res)
            else:
                ok += 1
    print(f"strict: ok={ok} bad={bad} ({100*ok/max(1,ok+bad):.1f}%)")
    print("\nклассы ошибок (с примером):")
    for k, n in classes.most_common(20):
        print(f"  {n:4d}  {k}")
        if k in samples:
            # одна строка-пример ошибки
            ex = re.search(r"error: [^\n]+", samples[k].replace("|", "\n"))
            if ex:
                print(f"         e.g. {ex.group(0)[:110]}")
    if undeclared:
        print("\nтоп необъявленных имён (для data_decls/прототипов):")
        for k, n in undeclared.most_common(25):
            print(f"  {n:4d}  {k}")
    if members:
        print("\nтоп членов по 'request for member':")
        for k, n in members.most_common(15):
            print(f"  {n:4d}  {k}")
    (ROOT / "build" / f"cc-error-audit{cc.TREE_SFX}.json").write_text(
        json.dumps(dict(ok=ok, bad=bad,
                        classes=dict(classes),
                        undeclared=dict(undeclared.most_common(200)),
                        members=dict(members.most_common(50))),
                   indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
