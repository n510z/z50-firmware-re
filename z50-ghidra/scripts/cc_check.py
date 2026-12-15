#!/usr/bin/env python3
"""cc_check.py — компиляционная проверка (gcc -fsyntax-only) выборки файлов.

ДВА режима честной метрики:
  strict  — прототипы модулей как есть (def_sig): проверяет и число аргументов,
            но это ловит НЕСОГЛАСОВАННОСТЬ декомпилятора между местами вызова
            и определениями (артефакт, а не дефект файла).
  relaxed — те же прототипы с () вместо списка аргументов (тип возврата
            сохранён): артефакт рассинхрона аргументов убран; проверяются
            синтаксис, типы данных (data_decls) и использование возвратов.
Оба числа печатаются; расхождение = доля файлов с рассинхроном аргументов.

Запуск: python scripts/cc_check.py [--n 500] [--jobs 8] [--mode both|strict|relaxed]
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN

ROOT = Path(__file__).resolve().parent.parent
# env Z50_TREE: "" — дерево главного CPU, "arm926" — прошивка второго процессора
# (firmware/auto-arm926, docs/ARM926-RU.md); пути получают суффикс -arm926
TREE_SFX = f"-{os.environ['Z50_TREE']}" if os.environ.get("Z50_TREE") else ""
AUTO = ROOT / "firmware" / f"auto{TREE_SFX}"
INC = ROOT / "firmware" / "include"
PROTOS = ROOT / "firmware" / f"protos{TREE_SFX}" / "all_protos.h"
DATA_DECLS = ROOT / "build" / f"data_decls{TREE_SFX}.json"

GCC_CANDIDATES = ([os.environ["Z50_GCC"]] if os.environ.get("Z50_GCC") else []) + ["gcc", str(MSYS_BIN / "gcc.exe"), "cc"]

# одни правила с генератором объявлений (раньше копия расходилась) [2026-11-09]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_data_protos import IDENT_RE as DATA_IDENT_RE, cast_names  # noqa: E402

_NAMED_RE = {}   # id(data_decls) -> regex имён без шаблона DAT_/PTR_/… (symbols, этап 1е)


def named_re(data_decls: dict):
    k = id(data_decls)
    if k not in _NAMED_RE:
        names = [n for n in data_decls if not DATA_IDENT_RE.fullmatch(n)]
        _NAMED_RE[k] = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True))
                                  + r")\b") if names else None
    return _NAMED_RE[k]

# --- артефакты Ghidra-экспорта, лечатся текстовой правкой КОПИИ (дерево цело) ---
# Полный список правил с примерами — docs/COMPILE-100-PLAN-RU.md, «Этап 3».
# 1) sub-поля регистровых пар: local_24._0_2_ -> *(undefined2*)((char*)&local_24+0);
#    и у элемента массива: local_4c[0]._2_2_ [этап 3]
SUBFIELD_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\[[^\[\]]*\])?)\._(\d+)_(\d+)_\b")
# 2) метки кода: определение в файле (суффикс _N у Гидры бывает не всегда [этап 3])
LABEL_DEF_RE = re.compile(r"^\s*(LAB_[0-9a-fA-F]+(?:_\d+)?):", re.M)
LABEL_TOKEN_RE = re.compile(r"\bLAB_[0-9a-fA-F]+(?:_\d+)?\b")
# 3) `code` как БАЙТ (Гидра типизирует так байты из области кода): переменные
#    `code cVarN;` / `code unaff_rN;` и касты `(code)0x1` — в undefined1.
#    Сам `code` (ghidra_types.h) — тип функции; `code *` не трогаем.
CODE_BYTE_VAR_RE = re.compile(r"^(\s*)code(\s+(?:cVar\d+|unaff_\w+)\s*;)", re.M)
CODE_BYTE_CAST_RE = re.compile(r"\(code\)(?=\s*(?:0x[0-9a-fA-F]+|\d))")

# --- этап 3 (2026-11-10): артефакты, которых нет в C ---
# 4) `_local_58` — слово по адресу локальной `local_58` (Гидра: «4 байта с этого места»,
#    когда сама переменная меньше): -> (*(undefined4 *)&local_58)
STACK_ALIAS_RE = re.compile(r"\b_((?:[a-z]{0,3})(?:local|Stack)_?[0-9a-fA-F]+)\b")
# 5) абсолютные адреса как переменные: uRam0152000c, bRamc286ac49, pcRamc102f704, ram0x…
RAM_RE = re.compile(r"\b((?:[a-z]{0,4})Ram([0-9a-fA-F]{8})|ram0x[0-9a-fA-F]{8})\b")
RAM_TYPES = {"u": "undefined4", "i": "int", "b": "byte", "c": "char", "s": "short",
             "us": "ushort", "ui": "uint", "pu": "undefined4 *", "pi": "int *",
             "pc": "char *", "pb": "byte *", "pp": "void **", "ps": "short *", "f": "float"}
# 6) регистры и стек вне переменных: register0x00000054 (SP), stack0xffffffb0
REGSTACK_RE = re.compile(r"\b(?:register|stack)0x[0-9a-fA-F]{8}\b")
# 7) векторы исключений (метки Гидры на 0x0..0x1c) и прочие метки-не-данные
VECTOR_RE = re.compile(r"\b(?:_|H_)?(?:Reset|UndefinedInstruction|SupervisorCall|PrefetchAbort|DataAbort"
                       r"|NotUsed|IRQ|FIQ)(?:_\d+)?\b|\bSUB_[0-9a-fA-F]{8}\b|\b_thunk_FUN_[0-9a-fA-F]{8}\b")
#    метки с размером: BYTE_c10c82ca, WORD_…, DWORD_…
#    (PNG_10634214 — Гидра узнала в данных картинку)
SIZED_LABEL_RE = re.compile(r"\b(BYTE|WORD|DWORD|QWORD|PNG)_[0-9a-fA-F]{8}\b")
SIZED_TYPES = {"BYTE": "undefined1", "WORD": "undefined2", "DWORD": "undefined4", "QWORD": "undefined8",
               "PNG": "undefined1"}
# 4б) `_param_9` — слово по адресу параметра (как `_local_N`)
PARAM_ALIAS_RE = re.compile(r"\b_(param_\d+)\b")
# 13) адрес функции как ЧИСЛО в битовой операции: `x & FUN_c10538e8` — Гидра приняла
#     константу за адрес функции -> (uint)FUN_…
FUN_IN_BITOP_RE = re.compile(r"(?<=[\w)\]])(\s*[&|^]\s*)(FUN_[0-9a-fA-F]{8})\b(?!\s*\()")
# 8) C++-квалификация Гидры: switchD_c101a5d8::switchdataD_c101a5da -> switchdataD_c101a5da
QUAL_RE = re.compile(r"\b\w+::(\w+)\b")
# 9) строковые метки с `<`/`>` в имени: s_<NULL>_c1096ff8, s____>FTP_init_err_c102b1a8
BADSTR_RE = re.compile(r"(?<![\w])([su]_[\w<>]*?[<>][\w<>]*?_[0-9a-fA-F]{8})(?![\w])")
# 10) приведение к массиву: local_20 = (undefined1  [4])0x56;
ARRCAST_RE = re.compile(r"^(\s*)([A-Za-z_]\w*)\s*=\s*\((?:undefined1?|byte|u?char)\s*\[(\d+)\]\)(.+);[ \t]*$", re.M)
# 11) switch по указателю/иному: switch(puVar8) -> switch((int)(puVar8))
#     (условие бывает перенесено на вторую строку)
SWITCH_RE = re.compile(r"^([ \t]*)switch\(([^{;]*)\)(\s*\{)[ \t]*$", re.M)
#     и метки case с указателем: case (int *)0x5: -> case 0x5:
CASE_PTR_RE = re.compile(r"^(\s*case\s*)\([^()]*\*\s*\)\s*(-?(?:0x[0-9a-fA-F]+|\d+))(\s*:)", re.M)
# 12) повторённые метки (Гидра дублирует блок вместе с меткой): `_default:` дважды
LABEL_LINE_RE = re.compile(r"^(\s*)([A-Za-z_]\w*):(?!:)", re.M)
# 14) FUN_x вне дерева (адрес в области данных, Гидра создала там «функцию», импорт её
#     не взял) и `имя_1` — второй ярлык Гидры на функции дерева (адрес с битом Thumb)
FUN_TOKEN_RE = re.compile(r"\bFUN_[0-9a-fA-F]{8}\b")
NAME_1_RE = re.compile(r"&([A-Za-z_]\w*)_1\b")
# 15) присваивание массивов (Гидра копирует 4 байта регистра «массивом»):
#     auVar1 = local_15c;  и  *(undefined1 (*) [4])(p + 400) = local_50;
ARRAY_LOCAL_RE = re.compile(r"^[ \t]*(?:undefined[1248]?|byte|u?char)[ \t]+(\w+)[ \t]*\[\d+\];", re.M)
ARRPTR_ASSIGN_RE = re.compile(r"^([ \t]*)\*\((\w+) \(\*\) \[(\d+)\]\)(\([^;=]*\)|\w+) = ([A-Za-z_]\w*);", re.M)
# 16) указатель в объявлении данных (data_decls: где-то в дереве имя разыменовано),
#     а в ЭТОМ файле это число: `x * _DAT_c20f3ee4`, `(int)p - DAT_c190150c`
PTR_DECL_RE = re.compile(r"^extern (?:undefined[1248]?|code) \*(\w+);$")

_TREE_NAMES = None


def tree_names() -> set:
    """Имена функций дерева (INDEX{-arm926}.csv) — у них есть прототипы."""
    global _TREE_NAMES
    if _TREE_NAMES is None:
        import csv
        idx = ROOT / "firmware" / f"INDEX{TREE_SFX}.csv"
        with open(idx, encoding="utf-8") as fh:
            _TREE_NAMES = {r["name"] for r in csv.DictReader(fh)}
    return _TREE_NAMES


_ORPHAN_SYMS = None


def orphan_symbol_names() -> set:
    """Имена функций карты символов, которых НЕТ в дереве: Гидра не создала там функцию
    (обработчики, на которые ссылаются только данные; часть ключей карты — с битом Thumb).
    Остался ярлык, и ссылку на адрес+1 декомпилятор пишет как `&имя_1`. Создать сами
    функции — этап 4."""
    global _ORPHAN_SYMS
    if _ORPHAN_SYMS is None:
        p = ROOT / "symbols" / f"symbols{TREE_SFX}.json"
        syms = json.loads(p.read_text(encoding="utf-8")).get("symbols", {}) if p.exists() else {}
        _ORPHAN_SYMS = {v["name"] for v in syms.values() if v.get("kind") == "func"} - tree_names()
    return _ORPHAN_SYMS


def _used_as_pointer(name: str, text: str) -> bool:
    """`*X` (Гидра пишет унарную * слитно, умножение — с пробелами), `X[`, `X->`, `X(`."""
    e = re.escape(name)
    return re.search(r"\*" + e + r"\b|\b" + e + r"\s*(?:\[|->|\()|\*\(&" + e + r"\)", text) is not None


def _decl_by_use(name: str, text: str, default: str) -> str:
    """Объявление метки по тому, как её используют: (*X)(…) — указатель на функцию,
    X(…) — функция, *X / X[i] — указатель на слово, иначе default."""
    e = re.escape(name)
    if re.search(r"\(\s*\*\s*" + e + r"\s*\)\s*\(", text):
        return f"extern code *{name};"
    if re.search(r"(?<![\w*&])" + e + r"\s*\(", text):
        return f"extern code {name};"
    if "*" not in default and re.search(r"\*" + e + r"\b|\b" + e + r"\s*\[", text):
        return f"extern {default} *{name};"
    return f"extern {default} {name};"


def _declared(name: str, text: str) -> bool:
    """Есть ли в тексте объявление переменной name (локальной или глобальной)."""
    return re.search(r"^[ \t]*(?!(?:return|goto|case|else|do|sizeof)\b)[A-Za-z_][\w \t\*]*?[\s\*]"
                     + re.escape(name)
                     + r"[ \t]*(?:\[[^\]]*\])*[ \t]*[;=,]", text, re.M) is not None


def prepare_text(text: str) -> str:
    """Починить известные артефакты Ghidra в КОПИИ текста (для gcc)."""
    text = CODE_BYTE_VAR_RE.sub(r"\1undefined1\2", text)
    text = CODE_BYTE_CAST_RE.sub("(undefined1)", text)
    text = SUBFIELD_RE.sub(
        lambda m: f"(*(undefined{m.group(3)} *)((char *)&{m.group(1)} + {m.group(2)}))",
        text)
    defined = set(LABEL_DEF_RE.findall(text))
    refs = set(LABEL_TOKEN_RE.findall(text))
    undefined = refs - defined
    if undefined:
        # метка без определения (декомпилятор выкинул цель): дамми-объект
        decls = "\n".join(f"static char auto_{u};" for u in sorted(undefined))
        text = decls + "\n" + text
        for u in sorted(undefined):
            text = re.sub(r"\b" + u + r"\b", "auto_" + u, text)
    # определённые метки, взятые как значение (адрес кода, напр. вход задачи)
    if refs & defined:
        text = re.sub(r"&(\bLAB_[0-9a-fA-F]+(?:_\d+)?\b)", r"(void *)&&\1", text)
    return prepare_stage3(text)


def prepare_stage3(text: str) -> str:
    """Этап 3 плана 100 %: артефакты Гидры, которых нет в C (только копия для gcc)."""
    head = []
    # 4) _local_N / _uStack_N / _uStack00000000 при объявленной local_N
    for name in sorted(set(STACK_ALIAS_RE.findall(text))):
        if _declared(name, text) and not _declared("_" + name, text):
            text = re.sub(r"\b_" + re.escape(name) + r"\b", f"(*(undefined4 *)&{name})", text)
    # 4б) _param_N
    for name in sorted(set(PARAM_ALIAS_RE.findall(text))):
        if re.search(r"\b" + name + r"\b", text) and not _declared("_" + name, text):
            text = re.sub(r"\b_" + name + r"\b", f"(*(undefined4 *)&{name})", text)
    # 8) X::Y -> Y (до объявлений: Y может быть новой меткой). Объявляем только данные
    #    switchdataD_: switchD_…/caseD_… бывают функциями из прототипов (иначе конфликт)
    if "::" in text:
        text = QUAL_RE.sub(r"\1", text)
        for y in sorted(set(re.findall(r"\bswitchdataD_[0-9a-fA-F]+\b", text))):
            if not _declared(y, text):
                head.append(f"extern undefined1 {y};")
    # 13) (uint)FUN_x в битовой операции
    text = FUN_IN_BITOP_RE.sub(r"\1(uint)\2", text)
    for name, kind in sorted({(m.group(0), m.group(1)) for m in SIZED_LABEL_RE.finditer(text)}):
        if not _declared(name, text):
            head.append(f"extern {SIZED_TYPES[kind]} {name};")
    # 9) строки с <> в имени -> имя C
    for bad in sorted(set(BADSTR_RE.findall(text))):
        good = re.sub(r"[<>]", "_", bad)
        text = text.replace(bad, good)
        head.append(f"extern {'unsigned short' if good.startswith('u_') else 'char'} {good}[];")
    # 5) uRamXXXXXXXX -> extern по префиксу (тип — венгерская приставка Гидры)
    for m in sorted(set(RAM_RE.findall(text))):
        name = m[0]
        if _declared(name, text):
            continue
        pre = name[:name.index("Ram")] if "Ram" in name else ""
        head.append(_decl_by_use(name, text, RAM_TYPES.get(pre, "undefined4")))
    # 6) register0x…/stack0x… — слово
    for name in sorted(set(REGSTACK_RE.findall(text))):
        if not _declared(name, text):
            head.append(f"static undefined4 {name};")
    # 7) векторы, SUB_x, _thunk_FUN_x
    for name in sorted(set(VECTOR_RE.findall(text))):
        if not _declared(name, text) and not re.search(r"^\s*" + name + r":", text, re.M):
            head.append(_decl_by_use(name, text, "undefined4"))
    # 14) FUN_x вне дерева: вызов — функция, иначе байты по этому адресу
    known = tree_names()
    for name in sorted(set(FUN_TOKEN_RE.findall(text)) - known):
        if _declared(name, text):
            continue
        called = re.search(r"(?<![\w*&])" + name + r"\s*\(", text)
        head.append(f"extern code {name};" if called else f"extern undefined1 {name}[];")
    #     &имя_1 при функции «имя» в дереве или в карте символов
    for base in sorted(set(NAME_1_RE.findall(text))):
        if ((base in known or base in orphan_symbol_names()) and base + "_1" not in known
                and not _declared(base + "_1", text)):
            head.append(f"extern code {base}_1;")
    # 15) присваивание массивов -> копирование байтов
    arrays = set(ARRAY_LOCAL_RE.findall(text))
    if arrays:
        text = re.sub(r"^([ \t]*)(" + "|".join(sorted(map(re.escape, arrays), key=len, reverse=True))
                      + r") = ([A-Za-z_]\w*);",
                      r"\1__builtin_memcpy(\2,&\3,sizeof(\2));", text, flags=re.M)
    text = ARRPTR_ASSIGN_RE.sub(r"\1__builtin_memcpy((void *)\4,&\5,\3 * sizeof(\2));", text)
    # 10) (undefined1 [N])x -> запись N байт по адресу массива
    sizes = {1: "undefined1", 2: "undefined2", 4: "undefined4", 8: "undefined8"}
    text = ARRCAST_RE.sub(
        lambda m: (f"{m.group(1)}*({sizes[int(m.group(3))]} *)&{m.group(2)} = ({m.group(4)});"
                   if int(m.group(3)) in sizes else m.group(0)), text)
    # 11) switch((int)(…))
    text = SWITCH_RE.sub(r"\1switch((int)(\2))\3", text)
    text = CASE_PTR_RE.sub(r"\1\2\3", text)
    # 12) повторные определения метки -> <метка>_dupN (goto идут на первую)
    seen = {}

    def relabel(m):
        lab = m.group(2)
        if lab == "default":
            return m.group(0)
        seen[lab] = seen.get(lab, 0) + 1
        return m.group(0) if seen[lab] == 1 else f"{m.group(1)}{lab}_dup{seen[lab]}:"
    text = LABEL_LINE_RE.sub(relabel, text)
    if head:
        text = "\n".join(head) + "\n" + text
    return text


def find_gcc() -> str:
    import shutil
    for c in GCC_CANDIDATES:
        if Path(c).exists():
            return c
        p = shutil.which(c)
        if p:
            return p
    return ""


def make_unproto_dir() -> Path:
    """Копия firmware/protos с () вместо списков аргументов (relaxed-режим)."""
    import re as _re
    import shutil
    dst = ROOT / "build" / "proto_unproto"
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(PROTOS.parent, dst)
    n = 0
    for p in dst.glob("*/protos.h"):
        t = p.read_text(encoding="utf-8")
        t2 = _re.sub(
            r"extern\s+((?:const\s+)?[A-Za-z_][A-Za-z0-9_ \*]*?)\s+"
            r"([A-Za-z_][A-Za-z0-9_]*)\s*\([^;)]*(?:\([^)]*\))?[^;]*\)\s*;",
            lambda m: f"extern {m.group(1)} {m.group(2)}();", t)
        if t2 != t:
            p.write_text(t2, encoding="utf-8")
            n += 1
    return dst


# режим проверки в заголовках (ghidra_types.h): 3-байтные типы — скаляры [этап 3];
# те же -D и для .gch, иначе gcc не возьмёт предкомпилированный заголовок
CHECK_DEFS = ["-DRECON_CC_CHECK"]

_PCH_LOCK = threading.Lock()
_PCH_READY = {}


def ensure_pch(gcc: str, protos_path: Path, env: dict):
    """Предкомпилированный all_protos.h в build/pch/<папка>/ (ускорение ~2,7×).
    gcc берёт .gch, даже если заголовок изменился, — поэтому пересборка, если любой
    .h прототипов/include новее .gch. Возвращает каталог для -I (или None)."""
    protos_path = Path(protos_path)
    key = str(protos_path)
    with _PCH_LOCK:
        if key in _PCH_READY:
            return _PCH_READY[key]
        d = ROOT / "build" / "pch" / protos_path.parent.name
        gch = d / (protos_path.name + ".gch")
        newest = max(p.stat().st_mtime for p in list(protos_path.parent.rglob("*.h")) + list(INC.rglob("*.h")))
        if not gch.exists() or gch.stat().st_mtime < newest:
            d.mkdir(parents=True, exist_ok=True)
            r = subprocess.run([gcc, *CHECK_DEFS, "-std=gnu89", "-w", "-x", "c-header", f"-I{INC}", str(protos_path),
                                "-o", str(gch)], capture_output=True, text=True, env=env)
            if r.returncode != 0:
                gch.unlink(missing_ok=True)
                d = None
        _PCH_READY[key] = d
        return d


def check_one(args) -> str:
    gcc, f, data_decls, protos_path = args
    import os
    env = dict(os.environ)
    env["PATH"] = str(Path(gcc).resolve().parent) + os.pathsep + env.get("PATH", "")
    pch_dir = ensure_pch(gcc, protos_path, env)
    with open(f, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    text = prepare_text(text)
    # per-file декларации данных: только идентификаторы, встреченные в файле
    decls = ""
    if data_decls:
        names = set(DATA_IDENT_RE.findall(text))
        nre = named_re(data_decls)
        if nre:
            names |= set(nre.findall(text))
        casts = cast_names(text)
        lines = []
        for n in sorted(names):
            d = data_decls.get(n)
            if not d:
                continue
            if isinstance(d, list):
                # v2: [main, cast|None, object] — тип только при настоящем приведении [1а]
                if n in casts and d[1]:
                    lines.append(d[1])
                else:
                    lines.append(d[2] or d[0])
            elif isinstance(d, dict):
                lines.append(d.get("object") or d.get("main"))
            else:
                lines.append(d)  # v1 (строка)
            # 16) указатель по всему дереву, число в этом файле [этап 3]
            pm = PTR_DECL_RE.match(lines[-1])
            if pm and pm.group(1) == n and not n.startswith("PTR_") and not _used_as_pointer(n, text):
                lines[-1] = f"extern undefined4 {n};"
        if lines:
            decls = "\n".join(lines) + "\n"
    # UTF-8 явно: в системной cp1251 символ вроде '×' в комментарии ронял весь прогон
    with tempfile.NamedTemporaryFile("w", suffix=".c", delete=False, encoding="utf-8") as tf:
        # по имени через -I: сначала build/pch (только .gch), затем сам каталог прототипов
        tf.write(f'#include "{Path(protos_path).name}"\n')
        if decls:
            tf.write(decls)
        # подготовленный текст — ПРЯМО в stub (раньше был #include исходника,
        # и фиксы prepare_text не применялись никогда [Q 2026-11-08])
        tf.write(text)
        stub = tf.name
    try:
        r = subprocess.run(
            [gcc, *CHECK_DEFS, "-fsyntax-only", "-w", "-std=gnu89", "-fmax-errors=4",
             *([f"-I{pch_dir}"] if pch_dir else []), f"-I{Path(protos_path).parent}",
             f"-I{INC}", stub],
            capture_output=True, text=True, timeout=20, env=env)
        if r.returncode == 0:
            return ""
        lines = [l for l in r.stderr.strip().splitlines() if l.strip()]
        first = lines[0][:120] if lines else "?"
        err = next((l for l in lines[1:] if "error" in l), "")
        return f"FAIL\t{Path(f).name}\t{first} | {err[:120]}"
    except subprocess.TimeoutExpired:
        return f"TIMEOUT\t{Path(f).name}"
    finally:
        Path(stub).unlink(missing_ok=True)


def run_pass(files, gcc, data_decls, protos_path, jobs, label):
    ok = bad = 0
    samples = []
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        for i, res in enumerate(ex.map(
                check_one, [(gcc, f, data_decls, protos_path) for f in files])):
            if res:
                bad += 1
                if len(samples) < 15:
                    samples.append(res)
            else:
                ok += 1
            if (i + 1) % 200 == 0:
                print(f"  [{label}] {i+1}/{len(files)} ok={ok} bad={bad}")
    pct = 100 * ok / max(1, ok + bad)
    print(f"[{label}] result: ok={ok} ({pct:.1f}%) bad={bad}")
    return ok, bad, samples


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--mode", choices=["both", "strict", "relaxed"], default="both")
    args = ap.parse_args()

    gcc = find_gcc()
    if not gcc:
        print("gcc не найден; проверка недоступна (можно поставить arm-none-eabi или mingw gcc)")
        return 2

    data_decls = None
    if DATA_DECLS.exists():
        data_decls = json.loads(DATA_DECLS.read_text(encoding="utf-8"))
        print(f"data-декларации: {len(data_decls)} (per-file инъекция)")
    else:
        print("data-деклараций нет (scripts/gen_data_protos.py) — проверка без них")

    files = [str(p) for p in sorted(AUTO.rglob("*.c"))]
    random.Random(args.seed).shuffle(files)
    files = files[: args.n]
    print(f"cc-check: {len(files)} files, gcc={gcc}, mode={args.mode}")

    relaxed_path = PROTOS
    if args.mode in ("both", "relaxed"):
        relaxed_path = make_unproto_dir() / "all_protos.h"

    strict_stats = relaxed_stats = None
    strict_samples = relaxed_samples = []
    if args.mode in ("both", "strict"):
        strict_stats = run_pass(files, gcc, data_decls, PROTOS, args.jobs, "strict")
        strict_samples = strict_stats[2]
    if args.mode in ("both", "relaxed"):
        relaxed_stats = run_pass(files, gcc, data_decls, relaxed_path, args.jobs, "relaxed")
        relaxed_samples = relaxed_stats[2]

    if args.mode == "both" and strict_stats and relaxed_stats:
        s, r = strict_stats[0], relaxed_stats[0]
        print(f"итог: strict {s}/{len(files)} ({100*s/len(files):.1f}%), "
              f"relaxed {r}/{len(files)} ({100*r/len(files):.1f}%); "
              f"рассинхрон аргументов = {100*(r-s)/len(files):.1f}% файлов")
    samples = strict_samples if args.mode == "strict" else relaxed_samples
    for s_ in samples:
        print(" ", s_)
    return 0


if __name__ == "__main__":
    sys.exit(main())
