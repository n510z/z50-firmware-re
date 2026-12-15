#!/usr/bin/env python3
"""proto_consensus.py — консенсус прототипов по факт. вызовам.

Декомпиляторская сигнатура функции часто ошибочна в арности (мусор r3,
невосстановленные аргументы) — вызовы в дереве «голосуют». Скрипт:
  1) собирает по firmware/auto/**/*.c фактические арности вызовов
     FUN_x(...)/thunk_FUN_x(...) (скобочный парсер, вложенность/строки);
  2) сравнивает с арностью в firmware/protos/*/protos.h;
  3) для расходящихся функций ПЕРЕЗАПИСЫВАЕТ прототип мажоритарной
     арностью (все аргументы undefined4; 0 аргументов -> (void)).
tk_*-прототипы (официальный ABI) не трогаются.

Запуск: python scripts/proto_consensus.py [--apply] [--min-calls 2]
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTO = ROOT / "firmware" / "auto"
PROTOS = ROOT / "firmware" / "protos"

CALL_RE = re.compile(r"\b(?:thunk_)?FUN_([0-9a-f]{8})\s*\(")
DEF_RE = re.compile(
    r"^\s*(?:undefined|uint|int|char|short|long|void|float|double|bool"
    r"|undefined\d?\*?|uint\*?|int\*?|\w+\s*\*)\s*\*?"
    r"(?:thunk_)?FUN_[0-9a-f]{8}\s*\(", re.M)


def split_args(src: str, open_idx: int) -> int:
    """число аргументов верхнего уровня вызова, начинающегося на open_idx '('

    open_idx — позиция '(' вызова: мы уже ВНУТРИ неё, поэтому depth=1 и
    запятые верхнего уровня — это depth==1."""
    depth = 1
    args = 1
    i = open_idx + 1
    n = len(src)
    in_str = in_chr = False
    while i < n:
        c = src[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        elif in_chr:
            if c == "\\":
                i += 2
                continue
            if c == "'":
                in_chr = False
        elif c == '"':
            in_str = True
        elif c == "'":
            in_chr = True
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                break  # конец вызова
        elif c == "," and depth == 1:
            args += 1
        i += 1
    # () и (void) — 0 аргументов (до 2026-11-09 пустые скобки считались за 1)
    inner = src[open_idx + 1:i].strip()
    return 0 if inner in ("", "void") else args


def strip_comments_keep_len(src: str) -> str:
    """убирает /*...*/ и //... , заменяя их пробелами (индексы сохраняются)"""
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if src[k] != "\n":
                    out[k] = " "
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif c == '"':
            i += 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
            i += 1
        else:
            i += 1
    return "".join(out)


def main() -> int:
    apply = "--apply" in sys.argv
    min_calls = 2
    if "--min-calls" in sys.argv:
        min_calls = int(sys.argv[sys.argv.index("--min-calls") + 1])

    # 1) сбор фактов
    files = sorted(AUTO.rglob("*_FUN_*.c"))
    votes = defaultdict(Counter)
    files_scanned = 0
    for fp in files:
        src = fp.read_text(encoding="utf-8", errors="replace")
        files_scanned += 1
        # вырезать комментарии/определения, СОХРАНЯЯ индексы
        body = DEF_RE.sub(lambda m: " " * len(m.group(0)),
                          strip_comments_keep_len(src))
        for m in CALL_RE.finditer(body):
            addr = m.group(1)
            j = src.find("(", m.end() - 1)
            votes[addr][split_args(src, j)] += 1

    # 2) парс прототипов
    proto_files = sorted(PROTOS.glob("*/protos.h"))
    sig_re = re.compile(
        r"extern\s+(.+?)\b((?:thunk_)?FUN_[0-9a-f]{8})\s*\(([^;]*)\);",
        re.S)
    patched = kept = 0
    report = []
    for pf in proto_files:
        text = pf.read_text(encoding="utf-8", errors="replace")
        orig = text
        def repl(m):
            nonlocal patched, kept
            ret, name, args = m.group(1), m.group(2), m.group(3)
            if name.startswith(("tk_", "thunk_tk_")):
                kept += 1
                return m.group(0)
            addr = name.removeprefix("thunk_FUN_").removeprefix("FUN_")
            v = votes.get(addr)
            if not v or sum(v.values()) < min_calls:
                kept += 1
                return m.group(0)
            arity, votes_n = v.most_common(1)[0]
            cur = args.strip()
            cur_arity = 0 if cur in ("", "void") else cur.count(",") + 1
            if cur_arity == arity:
                kept += 1
                return m.group(0)
            new_args = "void" if arity == 0 else \
                ",".join(f"undefined4 p{i+1}" for i in range(arity))
            # вернуть тип как был
            report.append((name, cur_arity, arity, votes_n))
            patched += 1
            return f"extern {ret}{name}({new_args}); /* 0x{addr} [consensus] */"
        text = sig_re.sub(repl, text)
        if apply and text != orig:
            pf.write_text(text, encoding="utf-8", newline="\n")

    print(f"файлов просканировано: {files_scanned}; функций с голосами: "
          f"{len(votes)}")
    print(f"прототипов: совпало/нет данных {kept}, консенсус-патчей {patched} "
          f"(apply={apply})")
    mism = [(n, c, a) for n, c, a, _ in report if c != 0 and a != 0]
    print(f"расхождений арности (0 vs N отдельно): {len(mism)}")
    for name, c, a, vn in report[:15]:
        print(f"  {name}: сигнатура {c} -> консенсус {a} (голосов {vn})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
