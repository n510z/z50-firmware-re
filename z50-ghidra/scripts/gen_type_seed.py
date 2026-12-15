#!/usr/bin/env python3
"""gen_type_seed.py — готовит type_seed.json для Z50TypeSeed.java.

Из symbols/verified.json + symbols/symbols.json:
  - entries: метки (kind: func|data|reg) — функции получают USER_DEFINED имена
    до анализа (все xref'ы сразу читаемые), данные — метки + типы;
  - structures: известные структуры с адресами применения;
  - arm_entries: функции, которые в образе СКОМПИЛИРОВАНЫ В ARM-режиме
    ([S] по первым байтам: memcpy 0x10172fb4 = E92D4010), для TMode=0.

Запуск: python scripts/gen_type_seed.py [out.json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Данные-таблицы из verified.json (kind уточнён вручную; адреса в data-регионах
# 0x10560000..0x119e0000 и строки/объекты RAM автоматически = data)
DATA_REGIONS = [(0x10560000, 0x119e0000), (0x11c00000, 0x11e10000)]
RAM_DATA = lambda a: a >= 0xc0000000

STRUCTURES = [
    {
        "name": "Z50SensorCtx", "addr": "0xc18faf34", "size": 0x20,
        "fields": [
            {"off": 0x14, "type": "ptr", "name": "driver_blob"},
            {"off": 0x18, "type": "ptr", "name": "blob2"},
        ],
    },
    {
        # 0x1136e4dc / 0x1136e564 / 0x1136e828 — НЕ записи фильтра, а таблицы
        # дескрипторов областей {base, count}, 17 штук (области 0..16) [S, байты
        # стока 2026-11-09; docs/P4-TABLE-MAP-RU.md]. До 2026-11-09 сюда клалась
        # структура записи T1 (0x178 Б) — Гидра ругалась «Conflicting data
        # 1136e4dc..1136e653» и типизировала таблицу неверно.
        "name": "Z50StageAreaDesc", "addr": "0x1136e4dc", "size": 0x8, "count": 17,
        "fields": [
            {"off": 0x00, "type": "ptr", "name": "base"},
            {"off": 0x04, "type": "u32", "name": "count"},
        ],
    },
    {"name": "Z50StageAreaDescT2", "alias_of": "Z50StageAreaDesc", "addr": "0x1136e564",
     "size": 0x8, "count": 17,
     "fields": [{"off": 0x00, "type": "ptr", "name": "base"},
                {"off": 0x04, "type": "u32", "name": "count"}]},
    {"name": "Z50StageAreaDescT3", "alias_of": "Z50StageAreaDesc", "addr": "0x1136e828",
     "size": 0x8, "count": 17,
     "fields": [{"off": 0x00, "type": "ptr", "name": "base"},
                {"off": 0x04, "type": "u32", "name": "count"}]},
    {
        # запись горизонтального фильтра T1 (0x178 Б): адреса записей берутся из
        # таблицы Z50StageAreaDesc (base + mode*0x178) — определение без адреса
        "name": "Z50ResizerT1Record", "addr": None, "size": 0x178,
        "fields": [
            {"off": 0x00, "type": "u32", "name": "in_h"},
            {"off": 0x04, "type": "u32", "name": "in_w"},
            {"off": 0x170, "type": "u16", "name": "out_w"},
            {"off": 0x172, "type": "u16", "name": "tail_in_w"},
            {"off": 0x174, "type": "u16", "name": "tail_a"},
            {"off": 0x176, "type": "u8", "name": "tail_s8"},
            {"off": 0x177, "type": "u8", "name": "tail_s"},
        ],
    },
    {
        # запись вертикального фильтра T2 (0x94 Б), адреса — из таблицы T2 областей
        "name": "Z50ResizerT2Record", "addr": None, "size": 0x94,
        "fields": [
            {"off": 0x04, "type": "u32", "name": "phase_tune"},
            {"off": 0x58, "type": "u16", "name": "out_h"},
            {"off": 0x64, "type": "u16", "name": "a"},
            {"off": 0x66, "type": "u16", "name": "num"},
            {"off": 0x68, "type": "u16", "name": "b"},
            {"off": 0x6a, "type": "u16", "name": "den"},
        ],
    },
    {
        "name": "Z50PtpSubcmdEntry", "addr": "0x1138a154", "size": 0x1c, "count": 161,
        "fields": [
            {"off": 0x00, "type": "u16", "name": "code"},
            {"off": 0x04, "type": "u32", "name": "flags"},
            {"off": 0x0c, "type": "u32", "name": "precondition"},
            {"off": 0x10, "type": "u32", "name": "begin"},
            {"off": 0x14, "type": "u32", "name": "data"},
            {"off": 0x18, "type": "u32", "name": "end"},
        ],
    },
    {
        "name": "Z50BufferPoolEntry", "addr": "0x1136a958", "size": 0x68, "count": 16,
        "fields": [
            {"off": 0x04, "type": "u32", "name": "w1_base"},
            {"off": 0x08, "type": "u32", "name": "w2_pool_bytes"},
            {"off": 0x0c, "type": "u32", "name": "w3_slot_bytes"},
            {"off": 0x14, "type": "u32", "name": "w5_count"},
            {"off": 0x1c, "type": "u32", "name": "w7_desc_size"},
        ],
    },
    {
        # запись режимов сенсора 0x50 — layout из РЕАЛЬНОГО снятого блоба [К]:
        # LE16 +56 = ширина, LE16 +24 = высота (11/13 совпадений с [К S22]).
        # Определение БЕЗ адреса применения (таблица живёт в NOR-блобе вне EG),
        # нужно для курированных заголовков и сигнатур.
        "name": "Z50SensorModeRecord", "addr": None, "size": 0x50,
        "fields": [
            {"off": 0x18, "type": "u16", "name": "height"},
            {"off": 0x38, "type": "u16", "name": "width"},
        ],
    },
]

# [2026-11-10, G4] пакеты создания объектов SMP T-Kernel (TEF021-S002) — настоящие раскладки
# вместо пустых заготовок: сверены по местам создания (T_CSEM 0x10172d60, T_CMTX 0x10172e9c,
# T_CFLG 0x10173136, T_CTSK 0x10172c6a / 0x1003aa24, T_CMBF 0x1003a9d4), остальные — по спеке.
# oname[8] не описан полем: Гидра назовёт байты field_0xN, как и tk_defs.h (gap()).
_X, _A = {"off": 0, "type": "ptr", "name": "exinf"}, "u32"
TK_STRUCTURES = [
    {"name": "T_CTSK", "addr": None, "size": 0x38, "fields": [
        _X, {"off": 4, "type": _A, "name": "tskatr"}, {"off": 8, "type": "ptr", "name": "task"},
        {"off": 0xc, "type": "u32", "name": "itskpri"}, {"off": 0x10, "type": "u32", "name": "stksz"},
        {"off": 0x14, "type": "u32", "name": "sstksz"}, {"off": 0x18, "type": "ptr", "name": "stkptr"},
        {"off": 0x1c, "type": "ptr", "name": "uatb"}, {"off": 0x20, "type": "u32", "name": "lsid"},
        {"off": 0x24, "type": "u32", "name": "resid"}, {"off": 0x28, "type": "u32", "name": "domid"},
        {"off": 0x2c, "type": "u32", "name": "assprc"}]},
    {"name": "T_CSEM", "addr": None, "size": 0x1c, "fields": [
        _X, {"off": 4, "type": _A, "name": "sematr"}, {"off": 8, "type": "u32", "name": "isemcnt"},
        {"off": 0xc, "type": "u32", "name": "maxsem"}, {"off": 0x10, "type": "u32", "name": "domid"}]},
    {"name": "T_CFLG", "addr": None, "size": 0x18, "fields": [
        _X, {"off": 4, "type": _A, "name": "flgatr"}, {"off": 8, "type": "u32", "name": "iflgptn"},
        {"off": 0xc, "type": "u32", "name": "domid"}]},
    {"name": "T_CMBX", "addr": None, "size": 0x14, "fields": [
        _X, {"off": 4, "type": _A, "name": "mbxatr"}, {"off": 8, "type": "u32", "name": "domid"}]},
    {"name": "T_CMTX", "addr": None, "size": 0x18, "fields": [
        _X, {"off": 4, "type": _A, "name": "mtxatr"}, {"off": 8, "type": "u32", "name": "ceilpri"},
        {"off": 0xc, "type": "u32", "name": "domid"}]},
    {"name": "T_CMBF", "addr": None, "size": 0x1c, "fields": [
        _X, {"off": 4, "type": _A, "name": "mbfatr"}, {"off": 8, "type": "u32", "name": "bufsz"},
        {"off": 0xc, "type": "u32", "name": "maxmsz"}, {"off": 0x10, "type": "u32", "name": "domid"}]},
    {"name": "T_CMPF", "addr": None, "size": 0x1c, "fields": [
        _X, {"off": 4, "type": _A, "name": "mpfatr"}, {"off": 8, "type": "u32", "name": "mpfcnt"},
        {"off": 0xc, "type": "u32", "name": "blfsz"}, {"off": 0x10, "type": "u32", "name": "domid"}]},
    {"name": "T_CMPL", "addr": None, "size": 0x18, "fields": [
        _X, {"off": 4, "type": _A, "name": "mplatr"}, {"off": 8, "type": "u32", "name": "mplsz"},
        {"off": 0xc, "type": "u32", "name": "domid"}]},
    # T_MSG сюда НЕ добавлять: 4-байтовая структура в сиде (run3k, 2026-11-11) прилипла к
    # сотням несвязанных 4-байтовых значений (92 ошибки cc). Заготовка остаётся 1 байт.
]
STRUCTURES += TK_STRUCTURES

# ARM-компиляция подтверждена байтами [S]
ARM_ENTRIES = [0x10172FB4]


def load_arm_entries() -> set:
    """build/arm_entries.txt — ARM-входы из scripts/local/fix_entries.py
    (ARM push {..,lr} + ARM-условия следующих слов) [S], 2026-11-09."""
    p = ROOT / "build" / "arm_entries.txt"
    if not p.exists():
        return set()
    return {int(l, 16) for l in p.read_text(encoding="utf-8").split() if l.strip()}

# --- Сигнатуры tk_*: официальные прототипы T-Kernel 2.0 (syscall.h, T-License) ---
# Скачивается tools/fetch_tkernel_headers или curl; формат IMPORT <ret> <name>(args);
SIG_SCALARS = {
    "ER": "int", "ER_BOOL": "int", "ER_UINT": "uint", "ID": "int", "OBJID": "int",
    "INT": "int", "UINT": "uint", "PRI": "int", "INTPRI": "int", "TMO": "int",
    "TMO_U": "uint", "RELTIM": "uint", "SYSTIM": "uint", "SZ": "uint",
    "SIZE_T": "uint", "ATR": "uint", "BOOL": "bool", "VP_INT": "uint",
    "FP": "uint", "WNNMODE": "int", "UINT8": "u8", "UINT16": "u16",
    "TEXPTN": "uint", "UINT32": "uint", "ENUM": "uint",
    # [2026-11-10] td_*/tm_*/tk_get_cfn: байтовые строки, слова, void
    "UB": "u8", "B": "u8", "char": "u8", "H": "u16", "UH": "u16", "W": "int", "UW": "uint",
    "void": "void",
}
PROTO_RE = None
# Прототипы слоя ядра: tk_* (syscall.h), td_* (dbgspt.h), tm_* (tmonitor.h), tk_get_cfn (sysmgr.h).
# Имена обёрток Z50 — по правилу −6 (scripts/name_tkernel_svcs.py, symbols/tkernel/z50-svc.json)
PROTO_HEADERS = [ROOT / "symbols" / "tkernel" / "syscall.h",
                 ROOT / "third_party" / "tkernel_2" / "include" / "tk" / "dbgspt.h",
                 ROOT / "third_party" / "tkernel_2" / "include" / "tk" / "sysmgr.h",
                 ROOT / "third_party" / "tkernel_2" / "include" / "tm" / "tmonitor.h"]
# Не из заголовков T-Kernel: клей Nikon над флагами событий (объект {ID id; char name[8]}),
# расширенные SVC CONSIO/SYSTEM [S, дизассемблер 2026-11-10]
_OBJ = {"type": "ptr_u32", "name": "evf"}
_PTN = {"type": "uint", "name": "ptn"}
_OUT = {"type": "ptr_u32", "name": "p_flgptn"}
_TMO = {"type": "int", "name": "tmout"}
NIKON_SIGS = {
    "nk_evf_create": {"ret": "int", "args": [_OBJ, {"type": "uint", "name": "iflgptn"},
                                             {"type": "int", "name": "fifo"}, {"type": "ptr_u8", "name": "name"}]},
    "nk_evf_set": {"ret": "int", "args": [_OBJ, _PTN]},
    "nk_evf_clr": {"ret": "int", "args": [_OBJ, _PTN]},
    **{n: {"ret": "int", "args": [_OBJ, _PTN, _OUT]} for n in (
        "nk_evf_wait_or", "nk_evf_wait_or_clr", "nk_evf_wait_and", "nk_evf_wait_and_clr")},
    **{n: {"ret": "int", "args": [_OBJ, _PTN, _OUT, _TMO]} for n in (
        "nk_evf_twait_or", "nk_evf_twait_or_clr", "nk_evf_twait_and", "nk_evf_twait_and_clr")},
    "console_out": {"ret": "int", "args": [{"type": "int", "name": "port"}, {"type": "ptr_u8", "name": "buf"},
                                           {"type": "uint", "name": "len"}]},
    "_GetKernelCommonArea": {"ret": "int", "args": [{"type": "ptr_void", "name": "area"}]},
    # SEG_SVC(17) 0x010a/0x010b — кэш [S, дизассемблер 2026-11-10]: (addr, len, 1=записать |
    # 2=сбросить, 2) у 0x1052840e/843e/84f8; (3, 2) для всего кэша у lib/cache 0x101db008/044
    # (диапазон > 0x45000, иначе построчно mcr p15,c7,c10,1). Коды режима — как CC_* ControlCache.
    "seg_svc_010a": {"ret": "int", "args": [{"type": "ptr_void", "name": "addr"}, {"type": "int", "name": "len"},
                                            {"type": "uint", "name": "mode"}, {"type": "int", "name": "arg4"}]},
    "seg_svc_010b": {"ret": "int", "args": [{"type": "uint", "name": "mode"}, {"type": "int", "name": "arg2"}]},
}


def parse_tkernel_protos():
    """IMPORT <ret> <name>(<args>); -> {name: {ret, args:[{type,name}]}}"""
    import re
    out = {}
    for path in PROTO_HEADERS:
        if path.exists():
            out.update(_parse_protos(path))
    return out


def _parse_protos(path):
    import re
    out = {}
    text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    for m in re.finditer(r"IMPORT\s+(\w+)\s+(t[kdm]_\w+)\s*\(([^;]*)\)\s*;", text):
        ret, name, args = m.group(1), m.group(2), m.group(3).strip()
        plist = []
        if args not in ("", "void"):
            depth = 0
            parts, cur = [], []
            for ch in args:  # скобки нужны для function-pointer аргументов
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                if ch == "," and depth == 0:
                    parts.append("".join(cur)); cur = []
                else:
                    cur.append(ch)
            parts.append("".join(cur))
            for raw in parts:
                a = " ".join(raw.split())
                a = a.replace("CONST ", "").replace("const ", "").replace("VOLATILE ", "")
                if a.endswith("[]"):          # `ID list[]` — указатель
                    a = a[:-2] + " *" if " " not in a else a.rsplit(" ", 1)[0] + " *" + a.rsplit(" ", 1)[1][:-2]
                stars = a.count("*")
                if " " in a:
                    t, pname = a.rsplit(" ", 1)
                    pname = pname.replace("*", "").strip() or None
                else:
                    t, pname = a, None
                t = t.replace("*", "").strip()
                base = SIG_SCALARS.get(t, "int")
                ty = base if stars == 0 else ("ptr_void" if t == "void" else
                                              ("ptr:" + t if not t.startswith(("u", "int", "bool"))
                                               else "ptr_u32"))
                if stars and t in ("UINT", "ER_UINT", "UINT32"):
                    ty = "ptr_u32"
                elif stars and t in ("INT", "ID", "ER"):
                    ty = "ptr_s32"
                elif stars and t in ("BOOL", "W"):
                    ty = "ptr_s32"
                elif stars and t == "UW":
                    ty = "ptr_u32"
                elif stars and base in ("u8", "u16"):
                    ty = "ptr_" + base          # UB *name, char * — строки
                plist.append({"type": ty, "name": pname})
        out[name] = {"ret": SIG_SCALARS.get(ret, "int"), "args": plist}
    return out


def build_signatures(symbols):
    """Для именованных обёрток ядра из symbols.json (tk_*/td_*/tm_*) — официальные
    прототипы T-Kernel 2.0; клей Nikon и расширенные SVC — NIKON_SIGS.
    seg_svc_010a/010b (сигнатура не установлена) пропускаются."""
    protos = {**parse_tkernel_protos(), **NIKON_SIGS}
    sigs = []
    for addr_s, v in symbols.items():
        name = v.get("name", "")
        if v.get("kind") != "func":
            continue
        proto = protos.get(name)
        if not proto:
            continue
        sigs.append({"addr": addr_s, "name": name,
                     "ret": proto["ret"], "args": proto["args"]})
    return sigs


def main() -> int:
    verified = json.loads((ROOT / "symbols" / "verified.json").read_text(encoding="utf-8"))
    symbols = json.loads((ROOT / "symbols" / "symbols.json").read_text(encoding="utf-8"))["symbols"]

    def is_data(addr: int) -> bool:
        if RAM_DATA(addr):
            return True
        for lo, hi in DATA_REGIONS:
            if lo <= addr < hi:
                return True
        return False

    entries = []
    seen = set()
    # verified.json — приоритет (kind уточнённый: objects/registers — данные)
    for addr_s, entry in verified["functions"].items():
        addr = int(addr_s, 16)
        seen.add(addr)
        kind = "data" if is_data(addr) else "func"
        entries.append({"addr": addr, "name": entry[0], "kind": kind, "src": "verified"})
    for addr_s, entry in verified["objects"].items():
        entries.append({"addr": int(addr_s, 16), "name": entry[0], "kind": "data", "src": "verified-obj"})
    for addr_s, entry in verified["registers"].items():
        try:
            addr = int(addr_s, 16)
        except ValueError:
            continue
        entries.append({"addr": addr, "name": entry[0], "kind": "reg", "src": "verified-reg"})
    # rtti/svc из symbols.json (func-only, не перебивая verified)
    for addr_s, v in symbols.items():
        addr = int(addr_s, 16)
        if addr in seen or v["kind"] != "func":
            continue
        if is_data(addr):
            continue
        seen.add(addr)
        entries.append({"addr": addr, "name": v["name"], "kind": "func", "src": v["origin"]})

    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "type_seed.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sigs = build_signatures(symbols)
    payload = {
        "base": "0x10020000",
        "entries": entries,
        "signatures": sigs,
        "structures": STRUCTURES,
        "arm_entries": [hex(a) for a in sorted(set(ARM_ENTRIES) | load_arm_entries())],
    }
    out_path.write_text(json.dumps(payload), encoding="utf-8")

    # tk_defs.h — форвард-декларации структур из сигнатур (нужны protos.h)
    tk_types = set()
    for sig in sigs:
        if sig["ret"].startswith("ptr:"):
            tk_types.add(sig["ret"][4:])
        for a in sig["args"]:
            if a["type"].startswith("ptr:"):
                tk_types.add(a["type"][4:])
    hdr = ["/*",
           " * tk_defs.h — автогенерация scripts/gen_type_seed.py: типы T-Kernel,",
           " * встречающиеся в сигнатурах tk_* (typized re-export). Форвард-декларации",
           " * для указательного использования. НЕ редактировать.",
           " */",
           "#ifndef RECON_TK_DEFS_H",
           "#define RECON_TK_DEFS_H", ""]
    full = {s["name"] for s in STRUCTURES}       # TK_STRUCTURES — полные, ниже
    hdr += [f"typedef struct {t} {t};" for t in sorted(tk_types & full)]
    # [2026-11-10, этап 3] в базе Гидры остальные типы — пустые заготовки (размер 1 байт), и
    # декомпилят написан под них: `T_MSG aTStack_30 [4];`, `pk_dint + 1`, а также
    # `param_2[4] = (T_MSG)(…)` (0x101f340a). В режиме проверки — скаляр того же размера
    # [2026-11-11]: приведение к struct в C запрещено; вне проверки — форвард-декларации
    opaque = sorted(tk_types - full)
    hdr += ["#ifdef RECON_CC_CHECK"]
    hdr += [f"typedef unsigned char {t};" for t in opaque]
    hdr += ["#else"]
    hdr += [f"typedef struct {t} {t};" for t in opaque]
    hdr += ["#endif"]
    # структуры сида (Z50*) — полные определения с паддингом до смещений: с
    # Parameter ID (2026-11-09) Гидра пишет их в сигнатуры, protos.h их требует
    # ptr — 32-битный адрес камеры (ARM), не host-указатель: syntax-check идёт
    # хостовым x86_64 gcc, где void * = 8 Б и раскладка бы поплыла
    # [2026-11-10, этап 3] в режиме проверки (RECON_CC_CHECK, scripts/cc_check.py) ptr —
    # `char *`: Гидра индексирует такие поля (`sensor_ctx.driver_blob[i]`); размер
    # тогда хостовый, поэтому проверка sizeof — только вне этого режима
    ctype = {"u8": "unsigned char", "u16": "unsigned short", "u32": "unsigned int",
             "ptr": "RECON_PTR"}
    csize = {"u8": 1, "u16": 2, "u32": 4, "ptr": 4}
    hdr += ["", "/* структуры сида типов (STRUCTURES в scripts/gen_type_seed.py) */",
            "#ifdef RECON_CC_CHECK",
            "#define RECON_PTR char *",
            "#else",
            "#define RECON_PTR unsigned int /* ptr: 32-битный адрес камеры */",
            "#endif"]

    def gap(start, end):
        # пропуск: побайтно `field_0xN` (так Гидра зовёт безымянные байты структуры,
        # `&sensor_ctx.field_0x8`), длинный — массивом
        if end - start <= 0x100:
            return [f"    unsigned char field_0x{o:x};" for o in range(start, end)]
        return [f"    unsigned char _pad_{start:x}[0x{end - start:x}];"]
    for s in STRUCTURES:
        body, pos = [], 0
        for fl in sorted(s["fields"], key=lambda x: x["off"]):
            if fl["off"] > pos:
                body += gap(pos, fl["off"])
            body.append(f"    {ctype[fl['type']]} {fl['name']};")
            pos = fl["off"] + csize[fl["type"]]
        if s["size"] > pos:
            body += gap(pos, s["size"])
        hdr += [f"typedef struct {s['name']} {{", *body, f"}} {s['name']};",
                "#ifndef RECON_CC_CHECK",
                f"typedef char _chk_{s['name']}[(sizeof({s['name']}) == 0x{s['size']:x}) ? 1 : -1];",
                "#endif"]
    hdr += ["", "#endif /* RECON_TK_DEFS_H */", ""]
    tkh = ROOT / "firmware" / "include" / "tk_defs.h"
    tkh.write_text("\n".join(hdr), encoding="utf-8")

    n_func = sum(1 for e in entries if e["kind"] == "func")
    n_data = len(entries) - n_func
    print(f"type_seed.json: {len(entries)} entries ({n_func} func, {n_data} data/reg), "
          f"{len(sigs)} сигнатур tk_*, {len(STRUCTURES)} structures, "
          f"{len(tk_types)} tk-типов -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
