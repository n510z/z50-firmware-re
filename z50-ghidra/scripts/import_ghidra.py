#!/usr/bin/env python3
"""import_ghidra.py — превращает экспорт Гидры в систематизированное дерево прошивки.

Читает:  build/ghidra-typed/export (или каталог из env Z50_GHIDRA_EXPORT)  (functions.jsonl + c/NNNN/*.c)  — ИСТОЧНИК НЕ КОПИРУЕТСЯ
Пишет:   firmware/<module>/<addr8>_<name>.c   — трансформированный код (переименования + шапки)
         firmware/protos/<module>.h           — прототипы модуля (для syntax-check)
         firmware/protos/all_protos.h         — сводный заголовок
         firmware/INDEX.csv                   — полный индекс адрес->файл->символ
         firmware/<module>/_MODULE.md         — оглавление модуля

Опции:
  --limit N     обработать только N функций (для быстрых прогонов)
  --module X    только модули с подстрокой X
  --fresh       удалить firmware/auto перед генерацией
Запуск:  python scripts/build_symbols.py && python scripts/import_ghidra.py
"""
import argparse
import collections
import csv
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_env_export = os.environ.get("Z50_GHIDRA_EXPORT")
GHIDRA_EXPORT = next((q for q in (ROOT / "build" / "ghidra-typed" / "export",
    Path(_env_export) if _env_export else ROOT / "build" / "ghidra-typed" / "export") if (q / "functions.jsonl").exists()),
    ROOT / "build" / "ghidra-typed" / "export")
OUT = ROOT / "firmware" / "auto"
PROTOS = ROOT / "firmware" / "protos"
INDEX = ROOT / "firmware" / "INDEX.csv"

# Прошивка второго процессора ARM926 (E-04, docs/ARM926-RU.md): образ EG
# 0x119ec030..0x11c32ef0 копируется главным CPU (задача 0x102f9874) в 0xc1000000.
# В дереве главного CPU эти адреса — не его код: при импорте главного экспорта
# пропускаются; блоб разбирается отдельной программой Гидры (--target arm926).
ARM926_IMAGE = (0x119ec030, 0x11c32ef0)
ARM926_LINK = 0xc1000000
TARGET = "main"

FUN_RE = re.compile(r"\bFUN_([0-9a-fA-F]{8})\b")
DATA_RE = re.compile(r"\b(_?)(PTR_)?(DAT|UNK)_([0-9a-fA-F]{8})\b")
SWITCH_RE = re.compile(r"\bswitchD_([0-9a-fA-F]{8})")
# строка определения функции в декомпиляте (гарантированно совпадает с телом)
# определение функции; Гидра переносит длинные: `void Name\n   (params)`,
# `undefined4\nName(params…\n   )` — раньше такие не находились, и прототип шёл из
# «сырой» сигнатуры (`undefined __stdcall …`): 399 в главном дереве, 157 в ARM926,
# часть конфликтовала с определением [2026-11-10]
DEF_RE = re.compile(r"^[A-Za-z_][\w \t]*\**(?:[ \t]+|[ \t]*\n)([A-Za-z_][\w]*)[ \t]*\n?[ \t]*\([^;{)]*\)[ \t]*$",
                    re.M)


def load_json(p: Path):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


_C_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if", "inline",
    "int", "long", "register", "restrict", "return", "short", "signed",
    "sizeof", "static", "struct", "switch", "typedef", "union", "unsigned",
    "void", "volatile", "while", "bool", "true", "false", "NULL",
}


def sanitize(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not name or name[0].isdigit():
        name = "s_" + name
    if name.lower() in _C_KEYWORDS:
        name = "_" + name
    return name


THUNK_RE = re.compile(r"\bthunk_FUN_([0-9a-fA-F]{8})\b")
SWITCH_NS_RE = re.compile(r"\b(switchD_[0-9a-fA-F]{8})::(caseD_\w+|_?default\b)")
# `::caseD_0()` — глобальная квалификация Гидры (имя совпало с меткой switch)
GLOBAL_NS_RE = re.compile(r"(?<![\w:])::(?=(?:caseD_\w+|_?default)\b)")


class Reconstructor:
    def __init__(self):
        self.symbols = load_json(ROOT / "symbols" / "symbols.json")["symbols"]
        if TARGET == "arm926":
            # карта главного CPU к ARM926 не относится; своя — symbols-arm926.json
            p926 = ROOT / "symbols" / "symbols-arm926.json"
            self.symbols = load_json(p926)["symbols"] if p926.exists() else {}
        self.modules = load_json(ROOT / "symbols" / "modules.json")
        self.func_syms = {}   # int addr -> (name, evidence, origin, note)
        self.data_syms = {}   # int addr -> (name, note)
        for a, v in self.symbols.items():
            addr = int(a, 16)
            if v["kind"] == "func":
                self.func_syms[addr] = (v["name"], v["evidence"], v["origin"], v["note"])
            else:
                self.data_syms[addr] = (v["name"], v["note"])
        micro = sorted((int(r["lo"], 16), int(r["hi"], 16), r["module"])
                       for r in self.modules["micro_ranges"] if int(r["lo"], 16) < int(r["hi"], 16))
        self._micro = micro
        self._prefixes = self.modules["prefixes"]
        # модули ARM926 по строкам драйверов/стеков (symbols/modules-arm926.json)
        self._arm926 = []
        self.arm926_code_end = 0xc110c000
        m926 = ROOT / "symbols" / "modules-arm926.json"
        if TARGET == "arm926" and m926.exists():
            j = load_json(m926)
            self._arm926 = sorted((int(r["lo"], 16), int(r["hi"], 16), r["module"]) for r in j["ranges"])
            self.arm926_code_end = int(j["code_end"], 16)
        self._keyword_renames = self._build_keyword_renames()
        self._thunk_canon = self._build_thunk_canonicals()

    def _build_thunk_canonicals(self):
        """thunk_FUN_<target> встречается на многих адресах (по одному на место
        вызова) — даём каноническое имя по минимальному собственному адресу,
        чтобы имена стали уникальными и согласованно переименовывались."""
        canon = {}
        fn_path = GHIDRA_EXPORT / "functions.jsonl"
        if not fn_path.exists():
            return canon
        with open(fn_path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                m = re.match(r"thunk_FUN_([0-9a-fA-F]{8})$", r.get("name", ""))
                if not m:
                    continue
                target = int(m.group(1), 16)
                own = int(r["entry"])
                if target not in canon or own < canon[target]:
                    canon[target] = own
        return canon

    def _build_keyword_renames(self):
        """RTTI-имена, совпадающие с ключевыми словами C, встречаются в
        декомпиляте как голые идентификаторы (вызовы). Локальные переменные
        ключевыми словами быть не могут — замена безопасна."""
        renames = {}
        fn_path = GHIDRA_EXPORT / "functions.jsonl"
        if not fn_path.exists():
            return renames
        with open(fn_path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                n = r.get("name", "")
                if not n or n.startswith("FUN_"):
                    continue
                # метка модуля из Z50FullSeed (`kernel_svc_10036334`, `cam_missing_102e5736`)
                # стала именем функции, а Z50TypeSeed переименовывал только FUN_/thunk_ —
                # места вызова видели метку вместо имени из symbols [2026-11-10]
                own = int(r["entry"])
                v = self.func_syms.get(own)
                if v and n != v[0] and n.endswith(f"_{own:08x}") and n.isidentifier():
                    renames[n] = v[0]
                    continue
                # невалидные в C имена (ключевые слова C, начало с цифры и т.п.)
                if n.isidentifier() and n.lower() not in _C_KEYWORDS:
                    continue
                v = self.func_syms.get(int(r["entry"]))
                # без символа (дерево ARM926: `default`) — безопасное имя _default
                final = v[0] if v else sanitize(n)
                renames[n] = final
        return renames

    def module_for(self, addr: int) -> str:
        if TARGET == "arm926":
            for lo, hi, mod in self._arm926:
                if lo <= addr < hi:
                    return f"arm926/{mod}"
            return f"arm926/0x{addr >> 16:04x}"
        for lo, hi, mod in self._micro:
            if lo <= addr < hi:
                return mod
        pfx = f"0x{addr >> 16:04x}"
        p = self._prefixes.get(pfx)
        return p["module"] if p else f"{self.modules['gen_prefixes_dir']}/{pfx}"

    def func_name(self, addr: int):
        v = self.func_syms.get(addr)
        return v[0] if v else None

    def thunk_name(self, own: int, target_hex: str) -> str:
        """thunk_<адрес>_<цель>: цель — имя из symbols, иначе FUN_<адрес цели>
        (адрес танка в имени — уникальность при многих танках на одну цель)."""
        v = self.func_syms.get(int(target_hex, 16))
        tail = v[0] if v and not v[0].startswith("thunk_") else f"FUN_{target_hex}"
        if v and re.match(r"thunk_[0-9a-f]{8}_", v[0]):
            tail = v[0][15:]      # танк на переходник: хвост — конечная цель [2026-11-10]
        elif not v:
            ex = getattr(self, "export_names", {}).get(int(target_hex, 16), "")
            if ex and not ex.startswith(("FUN_", "thunk_")):
                tail = ex         # метка модуля цели (`NetworkApplicationService_c_104d302a`)
        return f"thunk_{own:08x}_{tail}"

    def rewrite_text(self, text: str, own_addr: int, own_name: str = "") -> str:
        """Переименование FUN_/DAT_/PTR_/UNK_/thunk_ по карте символов.
        own_name — имя функции этого файла: её собственное thunk-определение
        получает уникальное имя по своему адресу; ссылки на чужие thunk'и —
        на канонический (минимальный адрес)."""
        fs, ds = self.func_syms, self.data_syms

        def repl_fun(m):
            a = int(m.group(1), 16)
            v = fs.get(a)
            return v[0] if v else m.group(0)

        def repl_data(m):
            a = int(m.group(4), 16)
            v = ds.get(a)
            if not v:
                return m.group(0)
            return f"{m.group(1)}{m.group(2) or ''}{v[0]}"

        def repl_thunk(m):
            target = int(m.group(1), 16)
            if own_name == f"thunk_FUN_{m.group(1)}":
                return self.thunk_name(own_addr, m.group(1))
            canon = self._thunk_canon.get(target, own_addr)
            return self.thunk_name(canon, m.group(1))

        text = THUNK_RE.sub(repl_thunk, text)
        # функции на метках switch: `switchD_X::caseD_Y` (пространство имён
        # Гидры) — в C это не идентификатор; плоское имя уникально. [2026-11-11]
        # и для main: обработчики из таблиц (main-gap-entries) попадают на метки switch
        text = SWITCH_NS_RE.sub(r"\1_\2", text)
        text = GLOBAL_NS_RE.sub("", text)
        text = FUN_RE.sub(repl_fun, text)
        text = DATA_RE.sub(repl_data, text)
        if self._keyword_renames:
            if not hasattr(self, "_kw_re"):
                self._kw_re = re.compile(r"\b(" + "|".join(
                    re.escape(o) for o in sorted(self._keyword_renames, key=len, reverse=True)) + r")\b")
            text = self._kw_re.sub(lambda m: self._keyword_renames[m.group(1)], text)
        return text


def header_for(meta, module, final_name, rel_src):
    ev = meta["evidence"]
    ev_tag = f" [{ev}]" if ev else ""
    note = meta["note"]
    # `*/` в заметке (`SPP_*/IAP_*`) закрыл бы комментарий шапки
    note_line = f"\n * Note:     {note.replace('*/', '* /')}" if note else ""
    ok = "" if meta["ok"] else "\n * WARNING:  Ghidra reported bad instruction data for this function."
    origin_line = (
        " * Reconstruction project — Nikon Z50 C2.60, ARM926 co-processor firmware: EG image\n"
        " * 0x119ec030..0x11c32ef0 copied by the main CPU to 0xc1000000 (task 0x102f9874)\n"
        if TARGET == "arm926" else
        " * Reconstruction project — Nikon Z50 C2.60 (decoded EG, base 0x10020000, sha256 57e834fa...)\n")
    return (
        "/*\n"
        + origin_line +
        " * Auto-imported from Ghidra decompilation; NOT Nikon source.\n"
        " * Address:   0x%08x (size 0x%x)\n"
        " * Module:    %s\n"
        " * Name:      %s%s (%s)%s%s\n"
        " * Signature: %s\n"
        " * Callees:   %d   Callers: %d\n"
        " * Source:    %s\n"
        " */\n\n"
        % (meta["addr"], meta["size"], module, final_name, ev_tag, meta["origin"],
           note_line, ok, meta["signature"], meta["ncallees"], meta["ncallers"], rel_src)
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--module", default="")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--export-dir", default="",
                    help="альтернативный экспорт Гидры (напр. build/ghidra-typed/export)")
    ap.add_argument("--target", choices=("main", "arm926"), default="main",
                    help="arm926 — экспорт отдельной программы ARM926 (база 0xc1000000) "
                         "-> firmware/auto-arm926, protos-arm926, INDEX-arm926.csv")
    args = ap.parse_args()

    global GHIDRA_EXPORT, OUT, PROTOS, INDEX, TARGET
    if args.export_dir:
        GHIDRA_EXPORT = Path(args.export_dir)
    TARGET = args.target
    if TARGET == "arm926":
        OUT = ROOT / "firmware" / "auto-arm926"
        PROTOS = ROOT / "firmware" / "protos-arm926"
        INDEX = ROOT / "firmware" / "INDEX-arm926.csv"

    if not GHIDRA_EXPORT.exists():
        print(f"ERROR: export not found: {GHIDRA_EXPORT}", file=sys.stderr)
        return 2

    if args.fresh and OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    PROTOS.mkdir(parents=True, exist_ok=True)

    rc = Reconstructor()

    # ---- индекс функций
    funcs = []
    with open(GHIDRA_EXPORT / "functions.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            funcs.append({
                "addr": int(r["entry"]),
                "orig": r["name"],
                "size": int(r.get("size", 0)),
                "ok": bool(r.get("ok", True)),
                "signature": r.get("signature", ""),
                "callees": r.get("callees", []),
                "callers": r.get("callers", []),
                "ncallees": len(r.get("callees", [])),
                "ncallers": len(r.get("callers", [])),
            })
    print(f"functions in export: {len(funcs)}")
    if TARGET == "main":
        n0 = len(funcs)
        funcs = [m for m in funcs if not ARM926_IMAGE[0] <= m["addr"] < ARM926_IMAGE[1]]
        print(f"ARM926 blob 0x{ARM926_IMAGE[0]:x}..0x{ARM926_IMAGE[1]:x} excluded: {n0 - len(funcs)} "
              f"(tree: firmware/auto-arm926, --target arm926)")
        # «Функции», которые Гидра создала в ДАННЫХ главного CPU, следуя ложным BL
        # кода ARM926 (0x1196xxxx..0x119ebfff: таблицы, libpng…; halt_baddata).
        # Вне кодовой области оставляем только достижимое вызовами из неё.
        code = (0x10020000, 0x10560000)
        # + scatter-RAM (>= 0xc0000000): копии кода главного CPU, могут звать по указателю
        keep = {m["addr"] for m in funcs if code[0] <= m["addr"] < code[1] or m["addr"] >= 0xc0000000}
        rest = [m for m in funcs if m["addr"] not in keep]
        grew = True
        while grew:
            grew = False
            for m in rest:
                if m["addr"] not in keep and any(c in keep for c in m["callers"]):
                    keep.add(m["addr"])
                    grew = True
        n1 = len(funcs)
        funcs = [m for m in funcs if m["addr"] in keep]
        print(f"outside main code without callers from it (ARM926 artefacts) excluded: {n1 - len(funcs)}")
    else:
        # За концом кода ARM926 — груз для других ядер (патч BT, два образа WLAN
        # BCM43455 с базой 0x198000, NVRAM; symbols/modules-arm926.json "payload"):
        # Гидра разобрала его по чужой базе, функции ложные. Оставляем только
        # достижимое вызовами из кода ARM926 (на 2026-11-09 — ничего).
        keep = {m["addr"] for m in funcs if m["addr"] < rc.arm926_code_end}
        rest = [m for m in funcs if m["addr"] not in keep]
        grew = True
        while grew:
            grew = False
            for m in rest:
                if m["addr"] not in keep and any(c in keep for c in m["callers"]):
                    keep.add(m["addr"])
                    grew = True
        n1 = len(funcs)
        funcs = [m for m in funcs if m["addr"] in keep]
        print(f"payload past ARM926 code end 0x{rc.arm926_code_end:x} excluded: {n1 - len(funcs)}")

    # evidence/origin/name из карты символов
    rc.export_names = {m["addr"]: m["orig"] for m in funcs}
    for m in funcs:
        v = rc.func_syms.get(m["addr"])
        if v:
            m["name"], m["evidence"], m["origin"], m["note"] = v[0], v[1], v[2], v[3]
        else:
            m["name"], m["evidence"], m["origin"], m["note"] = m["orig"], "", "auto", ""
        # thunk-имена: определение всегда уникально по собственному адресу,
        # хвост — имя цели из symbols (как и в ссылках, rewrite_text)
        mt = re.match(r"thunk_FUN_([0-9a-fA-F]{8})$", m["orig"])
        # Гидра с сидом имён зовёт танк ИМЕНЕМ ЦЕЛИ (export3c: 0x102fa5ec =
        # «Arm926Cam_GetDDBPtr»), танк узнаём по rtti-символу thunk_FUN_<цель>
        if not mt and v and v[2] == "rtti":
            mt = re.match(r"thunk_FUN_([0-9a-fA-F]{8})$", v[0])
        if mt:
            m["name"] = rc.thunk_name(m["addr"], mt.group(1))
        # танк, названный Гидрой по метке ЦЕЛИ `<модуль>_<адрес цели>` (метки Z50FullSeed:
        # 0x10172d3e = «kernel_svc_10036090», 0x1006bfd2 = «NetworkApplicationService_c_104d302a»):
        # раньше определение совпадало по имени с целью (два определения одного имени)
        mo = re.search(r"_([0-9a-f]{8})$", m["orig"])
        if not mt and not v and mo and int(mo.group(1), 16) != m["addr"] \
                and int(mo.group(1), 16) in rc.export_names:
            m["self_name"] = rc._keyword_renames.get(m["orig"], m["orig"])
            m["name"] = rc.thunk_name(m["addr"], mo.group(1))

    if args.module:
        funcs = [m for m in funcs if args.module in rc.module_for(m["addr"])]
    if args.limit:
        funcs = funcs[: args.limit]

    t0 = time.time()
    index_rows = []
    module_funcs = {}     # module -> list of meta
    missing = 0

    for i, m in enumerate(funcs):
        module = rc.module_for(m["addr"])
        a8 = f"{m['addr']:08x}"
        src_rel = f"c/{a8[:4]}/{a8}_{m['orig']}.c"
        src = GHIDRA_EXPORT / src_rel
        if not src.exists():
            # запасной вариант: имя файла может отличаться регистром
            cand = list((GHIDRA_EXPORT / f"c/{a8[:4]}")).glob(f"{a8}_*.c") if (GHIDRA_EXPORT / f"c/{a8[:4]}").exists() else []
            if not cand:
                missing += 1
                index_rows.append([a8, module, "", m["name"], m["origin"], m["evidence"],
                                   m["size"], m["ncallers"], m["ncallees"], "MISSING", m["signature"]])
                continue
            src = cand[0]
            src_rel = f"c/{a8[:4]}/{src.name}"

        try:
            text = src.read_text(encoding="utf-8", errors="replace")
        except OSError:
            missing += 1
            continue

        text = rc.rewrite_text(text, m["addr"], m["orig"])
        dm = DEF_RE.search(text)
        if dm and m.get("self_name") and dm.group(1) == m["self_name"]:
            # своё определение — уникальное имя танка; вызовы цели в теле не трогаем
            text = text[:dm.start(1)] + m["name"] + text[dm.end(1):]
            dm = DEF_RE.search(text)
        # Возврат НЕИЗВЕСТЕН (в БД Гидры `undefined`), а тело напечатано как void:
        # места вызова при этом читают r0 → «invalid use of void». Объявляем
        # undefined4 = «r0 есть, тип не установлен» и в определении, и в прототипе.
        if dm and re.match(r"undefined\s", m["signature"]) and re.match(r"void\s", dm.group(0)):
            text = text[:dm.start()] + "undefined4" + text[dm.start() + 4:]
            dm = DEF_RE.search(text)
        m["def_sig"] = re.sub(r"\s+", " ", dm.group(0)).strip().replace(" (", "(", 1) if dm else None
        if dm and re.match(r"(caseD_|_?default$)", m["name"]) and dm.group(1).startswith("switchD_"):
            m["name"] = dm.group(1)   # плоское имя из SWITCH_NS_RE
        final = m["name"]
        outdir = OUT / module
        outdir.mkdir(parents=True, exist_ok=True)
        outfile = outdir / f"{a8}_{final}.c"
        head = header_for(m, module, final, f"{GHIDRA_EXPORT.parent.name}/{GHIDRA_EXPORT.name}/{src_rel}")
        outfile.write_text(head + text, encoding="utf-8", newline="\n")

        module_funcs.setdefault(module, []).append({**m, "file": outfile.name})
        index_rows.append([a8, module, str(outfile.relative_to(ROOT)), final, m["origin"],
                           m["evidence"], m["size"], m["ncallers"], m["ncallees"],
                           "OK" if m["ok"] else "BADDATA", m["signature"]])
        if args.limit and (i + 1) >= args.limit:
            break

    # ---- _MODULE.md и прототипы
    # Переопределения сигнатур libc: декомпилятор анализирует ARM-обёртки
    # с 4 аргументами (мусорный r3); контракты известны [К]:
    #   memcpy 0x10172fb4 (dst, src, n), bzero 0x10173018 (dst, n),
    #   malloc 0x10172348 (size)->ptr, free 0x1017235a (ptr).
    # Правка применяется и к прототипу, и к def_sig-строке файла.
    # [2026-11-10] С Decompiler Parameter ID Гидра сама даёт эти сигнатуры
    # (`void *memcpy(void *, void *, size_t)` …), а старая подмена конфликтовала с
    # определением и ломала `p = memcpy(…)` — подмена снята.
    KNOWN_SIGS = {}
    # имена, которые Гидра дала функциям в РАЗНЫХ местах (caseD_4, switchD_… —
    # функции на метках switch): прототип неоднозначен, общий заголовок их не
    # объявляет (иначе «conflicting types» ломает all_protos.h целиком) [2026-11-09]
    name_count = collections.Counter(m["name"] for ms in module_funcs.values() for m in ms)
    ambiguous = {n for n, c in name_count.items() if c > 1 and not n.startswith(("FUN_", "thunk_"))}
    for module, metas in module_funcs.items():
        metas.sort(key=lambda x: x["addr"])
        moddir = OUT / module
        with open(moddir / "_MODULE.md", "w", encoding="utf-8", newline="\n") as f:
            f.write(f"# Модуль `{module}`\n\n"
                    f"Автогенерация `scripts/import_ghidra.py`. Всего функций: {len(metas)}.\n\n"
                    "| Адрес | Имя | Доказ. | Происх. | Размер | Callers | Сигнатура |\n"
                    "|---|---|---|---|---|---|---|\n")
            for m in metas:
                f.write(f"| 0x{m['addr']:08x} | `{m['name']}` | {m['evidence']} | {m['origin']} "
                        f"| 0x{m['size']:x} | {m['ncallers']} | `{m['signature']}` |\n")

        protodir = PROTOS / module.replace("/", "_")
        protodir.mkdir(parents=True, exist_ok=True)
        guard = "RECON_PROTOS_" + re.sub(r"[^A-Za-z0-9]", "_", module).upper()
        with open(protodir / "protos.h", "w", encoding="utf-8", newline="\n") as f:
            f.write(f"/* Автогенерация: прототипы модуля {module}. НЕ редактировать вручную. */\n"
                    f"#ifndef {guard}\n#define {guard}\n\n")
            seen_names = set()
            for m in metas:
                decl = m.get("def_sig") or rc.rewrite_text(m["signature"], m["addr"], m["orig"])
                if m["addr"] in KNOWN_SIGS:
                    decl = KNOWN_SIGS[m["addr"]]
                if decl.rstrip().endswith((";", "{")) or "=" in decl:
                    continue
                nm = DEF_RE.match(decl)
                if nm and nm.group(1) in ambiguous:
                    continue
                if nm and nm.group(1) in seen_names:
                    continue  # дубликат RTTI-имени — декларацию не повторяем
                if nm:
                    seen_names.add(nm.group(1))
                if nm and not m.get("def_sig"):
                    # определения нет (DECOMPILE FAILED): сигнатура БД — `(void)`, а места
                    # вызова передают аргументы — unprototyped, как переходники [2026-11-10]
                    ret = re.sub(r"\b__\w+\b", "", decl[:nm.start(1)]).strip()
                    ret = "undefined4" if ret in ("", "undefined") else ret
                    f.write(f"extern {ret} {nm.group(1)}(); /* 0x{m['addr']:08x} без определения */\n")
                    continue
                if nm and nm.group(1).startswith("thunk_"):
                    # танки: сигнатура декомпилятора фиктивна (число аргументов
                    # у мест вызова расходится) — unprototyped-декларация gnu89
                    # тип возврата — из определения танка (не всегда void: места
                    # вызова читают результат) [2026-11-09]
                    ret = decl[:nm.start(1)].strip() or "undefined4"
                    f.write(f"extern {ret} {nm.group(1)}(); /* 0x{m['addr']:08x} thunk */\n")
                    continue
                f.write(f"extern {decl}; /* 0x{m['addr']:08x} */\n")
            f.write("\n#endif\n")

    # ---- устаревшие модули прошлых импортов: all_protos.h включает ВСЕ папки, и
    # старые прототипы (функция переехала/переименована) конфликтовали с новыми
    # [2026-11-10: 53 папки в protos, 35 в protos-arm926]. Автогенерацию — в build/
    # (не удаляем), ручные заголовки не трогаем.
    live = {m.replace("/", "_") for m in module_funcs}
    stale_dir = ROOT / "build" / f"stale-{PROTOS.name}"
    for p in (sorted(PROTOS.iterdir()) if PROTOS.exists() and not args.limit else []):
        h = p / "protos.h"
        if p.is_dir() and p.name not in live and h.exists() and \
                h.read_text(encoding="utf-8", errors="replace").startswith("/* Автогенерация: прототипы модуля"):
            stale_dir.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(stale_dir / p.name, ignore_errors=True)
            shutil.move(str(p), str(stale_dir / p.name))
            print(f"  устаревший модуль прототипов -> {stale_dir.name}/{p.name}")

    # ---- сводный all_protos.h
    mod_dirs = sorted(p for p in PROTOS.iterdir() if p.is_dir()) if PROTOS.exists() else []
    with open(PROTOS / "all_protos.h", "w", encoding="utf-8", newline="\n") as f:
        f.write("/* Автогенерация: сводный заголовок прототипов. НЕ редактировать. */\n"
                "#ifndef RECON_PROTOS_ALL\n#define RECON_PROTOS_ALL\n\n"
                "/* типы Гидры должны идти ПЕРВЫМИ */\n"
                '#include "../include/ghidra_types.h"\n'
                "/* форвард-декларации T-Kernel структур из сигнатур tk_* */\n"
                '#include "../include/tk_defs.h"\n\n')
        for p in mod_dirs:
            f.write(f'#include "{p.name}/protos.h"\n')
        f.write("\n#endif\n")

    # ---- INDEX.csv
    with open(INDEX, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["addr", "module", "file", "name", "origin", "evidence",
                    "size", "callers", "callees", "status", "signature"])
        w.writerows(index_rows)

    # ---- переходники с `...`/продвигаемыми параметрами: `()` несовместимо с их
    # определением — прототип по определению (scripts/fix_thunk_protos.py, этап 2)
    import os
    import subprocess
    env = dict(os.environ)
    env.pop("Z50_TREE", None)
    if TARGET == "arm926":
        env["Z50_TREE"] = "arm926"
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "fix_thunk_protos.py")], env=env, check=False)

    dt = time.time() - t0
    print(f"written: {len(index_rows)} entries (missing src: {missing}) in {dt:.1f}s")
    print(f"modules: {len(module_funcs)}")

    # ---- callgraph-интеграция (секции в _MODULE.md + колонки INDEX.csv);
    #      build/callgraph.json — граф главного CPU, к ARM926 не применяется
    if TARGET == "arm926":
        return 0
    if (ROOT / "build" / "callgraph.json").exists():
        import subprocess
        r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "apply_callgraph.py")])
        if r.returncode != 0:
            print("warn: apply_callgraph.py завершился с ошибкой", r.returncode)
    else:
        print("note: build/callgraph.json нет — прогони scripts/repair_callgraph.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
