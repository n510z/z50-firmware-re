#!/usr/bin/env python3
"""proto_sync_defs.py — синхронизация прототипов с ОПРЕДЕЛЕНИЯМИ авто-файлов.

Правильный консенсус (в отличие от голосования вызовами): связка
«прототип ↔ определение» должна быть байт-в-байт совместимой — иначе gcc
даёт conflicting types. Декомпилятор обновил определения, генератор
прототипов отстал. Скрипт:
  1) парсит определение каждой FUN_x из firmware/auto (первое вхождение
     «ret FUN_x(params) {»);
  2) перезаписывает её прототип в firmware/protos/*/protos.h ТОЧНО по
     определению (тип возврата + параметры);
  3) tk_* не трогает (официальный ABI), thunk_* — да.

После этого остаточные too few/many на вызовах — честная мера рассинхрона
гидры (вызов против определения), а не прототипного мусора.

Запуск: python scripts/proto_sync_defs.py [--apply]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTO = ROOT / "firmware" / "auto"
PROTOS = ROOT / "firmware" / "protos"

# определение: ret-type(и) FUN_x(params) \n? {
DEF_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_ \t\*]*?)\b(FUN_[0-9a-f]{8}|thunk_[A-Za-z0-9_]+)"
    r"\s*\(([^;{]*?)\)\s*\{",
    re.M | re.S)


def parse_defs() -> dict:
    """addr(name) -> (return_type, params_text) по определению"""
    defs = {}
    for fp in AUTO.rglob("*_FUN_*.c"):
        src = fp.read_text(encoding="utf-8", errors="replace")
        m = DEF_RE.search(src)
        if not m:
            continue
        ret = " ".join(m.group(1).split())
        name = m.group(2)
        params = " ".join(m.group(3).split())
        if name in defs:
            continue
        defs[name] = (ret, params)
    return defs


def main() -> int:
    apply = "--apply" in sys.argv
    defs = parse_defs()
    print(f"определений распознано: {len(defs)}")

    sig_re = re.compile(
        r"extern\s+(.+?)\b(FUN_[0-9a-f]{8}|thunk_[A-Za-z0-9_]+)\s*\(([^;]*)\);",
        re.S)
    fixed = same = missing = 0
    examples = []
    for pf in sorted(PROTOS.glob("*/protos.h")):
        text = pf.read_text(encoding="utf-8", errors="replace")
        orig = text

        def repl(m):
            nonlocal fixed, same, missing
            ret, name, args = m.group(1), m.group(2), m.group(3)
            if name.startswith("tk_"):
                return m.group(0)
            d = defs.get(name)
            if not d:
                missing += 1
                return m.group(0)
            d_ret, d_params = d
            cur_ret = " ".join(ret.split())
            cur_params = " ".join(args.split())
            # сравниваем нормализованно
            def norm(t):
                return re.sub(r"\s+", "", t)
            if norm(cur_ret) == norm(d_ret) and \
                    norm(cur_params).replace(" ", "") == \
                    norm(d_params).replace(" ", ""):
                same += 1
                return m.group(0)
            fixed += 1
            if len(examples) < 12:
                examples.append((name, cur_ret, cur_params[:60],
                                 d_ret, d_params[:60]))
            return f"extern {d_ret} {name}({d_params}); /* 0x{name[4:12]} [def-sync] */" \
                if not name.startswith("thunk_") else \
                f"extern {d_ret} {name}({d_params}); /* [def-sync] */"

        text = sig_re.sub(repl, text)
        if apply and text != orig:
            pf.write_text(text, encoding="utf-8", newline="\n")

    print(f"прототипов: совпало {same}, определения нет {missing}, "
          f"выровнено {fixed} (apply={apply})")
    for name, cr, cp, dr, dp in examples:
        print(f"  {name}:\n    было  {cr} ({cp}…)\n    стало {dr} ({dp}…)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
