#!/usr/bin/env python3
"""repair_callgraph.py — карта вызовов «кто кого зовёт» для EG Z50.

Смысль: статический xref не видит косвенные вызовы (указатели функций,
runtime-стабы, диспетчеры сообщений, IRQ). Здесь три источника рёбер с
классом доверия сливаются в build/callgraph.json:

  static  — прямые bl/blx (атлас, sqlite) + callees Ghidra (functions.jsonl)
  tail    — b.w на вход другой функции (хвостовой вызов)
  fp      — адрес функции взят как данные (литеральный пул / adr): владелец
            -> функция-указатель. Это КАНДИДАТ косвенного вызова, не вызов.
  irq     — data-driven: вызывает tk_def_int(0x10036000) -> диспетчер (литерал
            рядом с сайтом) = обработчик прерывания INTID
  runtime — факты из блюпринта/камерных сессий [Q]/[К], не выводимые статикой
            (стабы, собранные в RAM, цепочки завершения кодера и т.п.)

Побочные продукты (из тех же данных):
  - таблица задач: tk_cre_tsk/tk_sta_tsk -> вход задачи (для BOOT-SEQUENCE.md)
  - каталог сообщений: константы 0x41xxxxxx + кто шлёт/ждёт (для MESSAGES.md)

Запуск:  python scripts/repair_callgraph.py            # callgraph.json + docs
         python scripts/repair_callgraph.py --no-docs  # только callgraph.json
"""
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN, STOCK_BIN  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN, STOCK_BIN

ROOT = Path(__file__).resolve().parent.parent
ATLAS = Path(os.environ.get("Z50_ATLAS_DB") or (EMU / "reports" / "eg-atlas" / "57e834fac8f9.sqlite"))
# Экспорт: локальный типизированный (канонично с 2026-11-07).
# Ghidra-экспорт нужен ради callees/callers анализа; атлас остаётся источником
# bl/blx-сайтов. Текущий экспорт анализировал FEWER функций (41394-линейка
# атласа), поэтому callers Ghidra и атлас объединяются.
# [2026-11-09] дерево строится из <Z50_GHIDRA_WORK>/export3* (import_ghidra
# --export-dir) — без него граф брал старый экспорт и устаревал; env Z50_GHIDRA_EXPORT
# задаёт экспорт явно (тот же, что у import_ghidra), иначе — самый свежий z50-ghidra/export*.
import os  # noqa: E402
_Z50G = Path(os.environ.get("Z50_GHIDRA_WORK") or Path.home() / "z50-ghidra")
_GHIDRA_CANDIDATES = (
    ([Path(os.environ["Z50_GHIDRA_EXPORT"])] if os.environ.get("Z50_GHIDRA_EXPORT") else [])
    + sorted((p for p in _Z50G.glob("export*") if (p / "functions.jsonl").exists()),
             key=lambda p: (p / "functions.jsonl").stat().st_mtime, reverse=True)
    + [ROOT / "build" / "ghidra-typed" / "export"]
)
GHIDRA = next((p for p in _GHIDRA_CANDIDATES if (p / "functions.jsonl").exists()),
              _GHIDRA_CANDIDATES[0])
OUT = ROOT / "build" / "callgraph.json"
DOCS = ROOT / "docs"

CODE_REGIONS = [(0x10020000, 0x10560000), (0x119E0000, 0x11C00000), (0x11E00000, 0x11E10000)]

# ---------------------------------------------------------------- runtime факты
# Источники: docs/research/Z50-RECONSTRUCTION-BLUEPRINT-RU.md (§4, §7, §15),
# камерные сессии [К] (hardware-evidence/camera/*). Формат: (src, dst, note).
RUNTIME_EDGES = [
    ("0x102690b8", "0x10268fd2", "tk_def_int(132): dispatcher блока 0x2016 [S]"),
    ("0x102690b8", "0x10268e78", "tk_def_int(133): dispatcher блока 0x2016 [S]"),
    ("0x10268fd2", "0x10268efc", "IRQ132 dispatcher -> ISR (cause 0x201605c0 bit2) [S]"),
    ("0x10268efc", "0x10173180", "ISR -> nk_evf_set(0xc1d36c40) -> tk_set_flg [S]"),
    ("0x100c9254", "0x100e3f36", "resizer dispatcher -> runtime-стаб [S]"),
    ("0x100c9254", "0x100e3f44", "resizer dispatcher -> runtime-стаб [S]"),
    ("0x100c7aea", "0x101159d8", "RAW-регистры: вызов собран в RAM (runtime-built) [S]"),
    ("0x100c7aea", "0x10115ab8", "RAW-блок +0x58..+0x88 runtime-структура [S]"),
]

# Известные диспетчеры сообщений: функция <- (id сообщения, роль)
MSG_DISPATCHERS = {
    "0x101165e0": "диспетчер бэкенда статуса (0x41082800, status[8]) [Q]",
    "0x100793a1": "диспетчер завершения (кодер/миньки) [Q]",
    "0x100799be": "отправка 0x419000c на переход 4->5 [S]",
}

# ------------------------------------------------------------------ утилиты

def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def in_code(v):
    return any(lo <= v < hi for lo, hi in CODE_REGIONS)


INT_HELPER_RE = re.compile(
    r"\b(?:FUN_101aeea6|int_register_helper)\s*\(\s*(0x[0-9a-fA-F]+)\s*,\s*"
    r"&?\(?(0x[0-9a-fA-F]+|LAB_[0-9a-fA-F]+(?:_\d+)?|DAT_[0-9a-fA-F]+|FUN_[0-9a-fA-F]+)")
CRE_HELPER_RE = re.compile(
    r"\b(?:FUN_10172c6a|FUN_101b0eca|task_create_helper|task_create_named_helper)"
    r"\s*\(\s*([^,()]+?)\s*,\s*&?\(?"
    r"(0x[0-9a-fA-F]+|LAB_[0-9a-fA-F]+(?:_\d+)?|FUN_[0-9a-fA-F]+|DAT_[0-9a-fA-F]+)"
    r"\s*,")


def _resolve_code_sym(sym):
    """LAB_xxx_N / DAT_xxx / FUN_xxx / 0x… -> (addr, Thumb-бит нормализован)."""
    if sym.startswith("0x"):
        return int(sym, 16) & ~1
    if sym.startswith("LAB_") or sym.startswith("DAT_"):
        hexpart = sym[4:].split("_")[0]
        try:
            return int(hexpart, 16) & ~1
        except ValueError:
            return None
    if sym.startswith("FUN_"):
        try:
            return int(sym[4:], 16)
        except ValueError:
            return None
    return None


def scan_irq_registrations():
    """Текст-скан firmware/auto: int_register_helper(INTID, dispatcher).

    Возвращает (таблица, рёбра). Рёбра: (регистратор, диспетчер, INTID).
    Диспетчер с установленным битов Thumb-бита (…3) нормализуется на чётный.
    """
    table, edges_seen = [], set()
    auto = ROOT / "firmware" / "auto"
    for path in auto.rglob("*.c"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "101aeea6" not in text and "int_register_helper" not in text:
            continue
        m_reg = re.search(r"\* Address:\s+(0x[0-9a-fA-F]+)", text)
        if not m_reg:
            continue
        src = int(m_reg.group(1), 16)
        for m in INT_HELPER_RE.finditer(text):
            intid = int(m.group(1), 16)
            disp = _resolve_code_sym(m.group(2))
            if disp is None or not in_code(disp):
                continue
            table.append({"intid": intid, "registrar": hex(src),
                          "registrar_name": path.stem.split("_", 1)[1]
                          if "_" in path.stem else path.stem,
                          "dispatcher": hex(disp),
                          "site_line": text[:m.start()].count("\n") + 1})
            edges_seen.add((src, disp, intid))
    return table, sorted(edges_seen)


def scan_task_creates():
    """Текст-скан: task_create_helper(объект, &LAB_вход, приоритет).

    Вход задачи в EG обычно локальная метка тела (LAB_xxx) в той же функции.
    LAB_10053766_1 -> 0x10053766.
    """
    tasks, seen = [], set()
    auto = ROOT / "firmware" / "auto"
    for path in auto.rglob("*.c"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "10172c6a" not in text and "101b0eca" not in text \
                and "task_create_helper" not in text and "task_create_named_helper" not in text:
            continue
        m_reg = re.search(r"\* Address:\s+(0x[0-9a-fA-F]+)", text)
        if not m_reg:
            continue
        src = int(m_reg.group(1), 16)
        caller_name = path.stem.split("_", 1)[1] if "_" in path.stem else path.stem
        for m in CRE_HELPER_RE.finditer(text):
            entry = _resolve_code_sym(m.group(2))
            if entry is not None and in_code(entry):
                t = {"op": "cre", "caller": hex(src), "caller_name": caller_name,
                     "task_entry": hex(entry), "task_name": f"LAB_{entry:08x}",
                     "site_line": text[:m.start()].count("\n") + 1}
            else:
                t = {"op": "cre", "caller": hex(src), "caller_name": caller_name,
                     "task_entry": None, "task_name": m.group(2),
                     "site_line": text[:m.start()].count("\n") + 1}
            k = (t["caller"], t["task_entry"], t["task_name"])
            if k not in seen:
                seen.add(k)
                tasks.append(t)
    return tasks


def main():
    t0 = time.time()
    docs = "--no-docs" not in sys.argv

    # 1. Вселенная функций: Ghidra (47052) + атлас (41394)
    print("загрузка функций…")
    universe = {}          # addr -> {"name":…, "src":…, "size":…}
    ghidra_callees = {}    # addr -> [targets]
    with open(GHIDRA / "functions.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            a = r["entry"]
            universe[a] = {"name": r["name"], "src": "ghidra", "size": r.get("size", 0)}
            if r.get("callees"):
                ghidra_callees[a] = [c for c in r["callees"] if in_code(c)]
    n_ghidra = len(universe)
    con = sqlite3.connect(ATLAS)
    atlas_funcs = {a for (a,) in con.execute("select addr from functions")}
    for a in atlas_funcs:
        universe.setdefault(a, {"name": f"FUN_{a:08x}", "src": "atlas", "size": 0})
    print(f"  функций: ghidra={n_ghidra}, atlas={len(atlas_funcs)}, union={len(universe)}")

    # 2. Имена и модули
    names = {}
    syms = load_json(ROOT / "symbols" / "symbols.json")["symbols"]
    for a, x in syms.items():
        names[int(a, 16)] = x["name"]
    modules = {}
    idx = ROOT / "firmware" / "INDEX.csv"
    if idx.exists():
        with open(idx, encoding="utf-8") as f:
            next(f)
            for line in f:
                parts = line.rstrip("\n").split(",")
                if len(parts) >= 4:
                    try:
                        modules[int(parts[0], 16)] = parts[1]
                    except ValueError:
                        pass

    def name_of(a):
        if a in names:
            return names[a]
        u = universe.get(a)
        return u["name"] if u else f"FUN_{a:08x}"

    # 3. Рёбра
    edges = defaultdict(set)   # (src, dst) -> set(class)
    fp_sites = defaultdict(list)  # (src,dst) -> [sites]  (только fp)
    n_static = n_tail = n_fp = 0

    print("ребра static (атлас bl/blx/b.w)…")
    for site, target, kind, func in con.execute("select site,target,kind,func from calls"):
        if target not in universe:
            continue
        if kind in ("bl", "blx"):
            edges[(func, target)].add("static")
            n_static += 1
        elif kind == "b.w" and target != func:
            edges[(func, target)].add("tail")
            n_tail += 1

    # [2026-11-10] у танков Гидры callees пустые, атлас b.w в переходник не видит: цепочка
    # thunk_10172d3e (289 вызовов) -> b.w 0x10036090 (`bx pc; nop`) -> tk_dly_tsk рвалась,
    # у обёрток выходило 0-2 вызывающих. Вход короткой функции декодируем по образу.
    print("ребра tail (переходники: b.w / bx pc на входе)…")
    eg = STOCK_BIN.read_bytes()
    n_thunk = 0
    for a, u in universe.items():
        if not (0 < u.get("size", 0) <= 8) or not (0x10020000 <= a < 0x10020000 + len(eg) - 4):
            continue
        o = a - 0x10020000
        h1 = int.from_bytes(eg[o:o + 2], "little")
        h2 = int.from_bytes(eg[o + 2:o + 4], "little")
        dst = None
        if h1 == 0x4778:                                   # bx pc; nop -> ARM a+4
            dst = a + 4
        elif (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) == 0x9000:   # b.w (T4)
            s = (h1 >> 10) & 1
            i1 = 1 - (((h2 >> 13) & 1) ^ s)
            i2 = 1 - (((h2 >> 11) & 1) ^ s)
            off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
            dst = (a + 4 + off - ((1 << 25) if s else 0)) & 0xFFFFFFFF
        if dst is not None and dst in universe and dst != a:
            edges[(a, dst)].add("tail")
            n_tail += 1
            n_thunk += 1
    print(f"  переходников: {n_thunk}")

    print("ребра static (Ghidra callees)…")
    for src, dsts in ghidra_callees.items():
        for d in dsts:
            if d in universe:
                edges[(src, d)].add("static")

    print("ребра fp (литеральные пулы/adr -> адреса функций)…")
    for site, _la, value, func in con.execute("select site,lit_addr,value,func from literals"):
        cand = value - 1 if (value & 1) else value
        if cand in universe and func in universe:
            edges[(func, cand)].add("fp")
            fp_sites[(func, cand)].append(site)
            n_fp += 1
    for site, value, func in con.execute("select site,value,func from adr"):
        cand = value - 1 if (value & 1) else value
        if cand in universe and func in universe and cand != func:
            edges[(func, cand)].add("fp")
            fp_sites[(func, cand)].append(site)
            n_fp += 1

    print("ребра irq (текст-скан: int_register_helper(INTID, dispatcher))…")
    # 0x101aeea6 = клей tk_def_int(INTID, dispatcher|1) — аргументы видны в
    # декомпиляте; у прямого tk_def_int (0x10036000; до 2026-11-10 ошибочно
    # 0x10036278 = tk_ref_mpl) — табличный клей.
    irq_table, irq_edges = scan_irq_registrations()
    for src, disp, intid in irq_edges:
        if src in universe and disp in universe:
            edges[(src, disp)].add("irq")
    print(f"  регистраций: {len(irq_table)}")

    print("таблица задач (текст-скан task_create_helper)…")
    tasks = scan_task_creates()
    for t in tasks:
        if t["task_entry"]:
            t["task_name"] = name_of(int(t["task_entry"], 16))
    for r in irq_table:
        r["registrar_name"] = name_of(int(r["registrar"], 16))
        r["dispatcher_name"] = name_of(int(r["dispatcher"], 16))
    print(f"  созданий задач с резолвом входа: {len(tasks)}")

    # 5. Сообщения: константы 0x41xxxxxx (imm movw + literals)
    print("каталог сообщений (0x41xxxxxx)…")
    msg_sites = defaultdict(list)   # id -> [(func, site, how)]
    for site, _k, value, func in con.execute(
            "select site,kind,value,func from imm where kind='movw' and "
            "value between 0x41000000 and 0x43ffffff"):
        msg_sites[value].append((func, site, "movw"))
    for site, _la, value, func in con.execute(
            "select site,lit_addr,value,func from literals where "
            "value between 0x41000000 and 0x43ffffff"):
        msg_sites[value].append((func, site, "literal"))
    # обёртки отправки/ожидания для корреляции — по карте svc Z50 (правило −6,
    # scripts/name_tkernel_svcs.py). [2026-11-10] Раньше адреса были зашиты по старым
    # именам: 0x10035fb8 (= tk_cre_sem), 0x10036230 (= tk_ref_mbx), 0x10052260/84
    # (= tk_rcv_mbf/tk_ref_mbf) — корреляция MESSAGES.md шла не по тем вызовам.
    svc_map = load_json(ROOT / "symbols" / "tkernel" / "z50-svc.json")
    send_names = {"tk_set_flg", "tk_sig_sem", "tk_wup_tsk", "tk_snd_mbx", "tk_snd_mbf", "nk_evf_set"}
    wait_names = {"tk_wai_flg", "tk_wai_sem", "tk_slp_tsk", "tk_rcv_mbx", "tk_rcv_mbf"}

    def svc_base(n):            # thunk_<адрес>_<обёртка> — Thumb-переходник
        return n.split("_", 2)[2] if n.startswith("thunk_") else n
    SENDERS = {int(r["addr"], 16) for r in svc_map if svc_base(r["name"]) in send_names}
    WAITERS = {int(r["addr"], 16) for r in svc_map
               if svc_base(r["name"]) in wait_names or "_wait_" in r["name"]}
    senders_of = defaultdict(set)
    waiters_of = defaultdict(set)
    for site, target, _k, func in con.execute("select site,target,kind,func from calls"):
        if target in SENDERS:
            senders_of[func].add(site)
        elif target in WAITERS:
            waiters_of[func].add(site)

    messages = {}
    KNOWN = {
        0x42180802: "IMP job", 0x42180803: "IMP job", 0x42180806: "IMP job",
        0x42180808: "IMP job", 0x4218080b: "IMP job",
        0x43100008: "buffer-size query", 0x43100009: "buffer-size query",
        0x4190006: "кадр capture FSM", 0x4190008: "кадр/завершение [Q]",
        0x419000c: "переход FSM 4->5 [S]", 0x4180041: "диспетчер capture",
        0x41a0041: "диспетчер capture", 0x41082800: "бэкенд статуса [Q]",
    }
    for mid, sites in sorted(msg_sites.items()):
        owners = {f for f, _s, _h in sites}
        send = sorted(o for o in owners if senders_of.get(o))
        wait = sorted(o for o in owners if waiters_of.get(o))
        messages[hex(mid)] = {
            "note": KNOWN.get(mid),
            "n_sites": len(sites),
            "refs": sorted(name_of(o) for o in owners)[:12],
            "senders": sorted(name_of(o) for o in send)[:8],
            "waiters": sorted(name_of(o) for o in wait)[:8],
        }
    print(f"  уникальных id сообщений: {len(messages)}")

    print("ребра runtime (блюпринт [S]/[Q])…")
    n_rt = 0
    for s, d, note in RUNTIME_EDGES:
        si, di = int(s, 16), int(d, 16)
        if si in universe and di in universe:
            edges[(si, di)].add("runtime")
            n_rt += 1

    con.close()

    # 6. Сборка узлов
    print("сборка nodes…")
    out_edges = defaultdict(list)
    in_edges = defaultdict(list)
    for (s, d), cls in edges.items():
        cl = "+".join(sorted(cls))
        out_edges[s].append([hex(d), cl])
        in_edges[d].append([hex(s), cl])
    nodes = {}
    for a, u in universe.items():
        nodes[hex(a)] = {
            "name": name_of(a),
            "module": modules.get(a),
            "in_degree": len(in_edges.get(a, ())),
            "out_degree": len(out_edges.get(a, ())),
            "callers": in_edges.get(a, []),
            "callees": out_edges.get(a, []),
        }

    n_func_edges = sum(1 for (s, d) in edges if s in universe and d in universe)
    covered = sum(1 for a in universe if in_edges.get(a) or out_edges.get(a))
    meta = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "universe": len(universe),
        "edge_classes": {"static_calls": n_static, "tail_b": n_tail, "fp": n_fp,
                         "runtime": n_rt},
        "dedup_edges": len(edges),
        "functions_with_edges": covered,
        "coverage_pct": round(100.0 * covered / len(universe), 1),
        "irq_registrations": len(irq_table),
        "task_creates_resolved": sum(1 for t in tasks if t["task_entry"]),
        "message_ids": len(messages),
    }
    result = {"meta": meta, "nodes": nodes, "irq": irq_table,
              "tasks": tasks, "messages": messages}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"OK build/callgraph.json: {meta['dedup_edges']} рёбер, "
          f"coverage {meta['coverage_pct']}% ({covered}/{len(universe)}), "
          f"{time.time()-t0:.0f} c")

    # 7. Документы
    if docs:
        write_messages_doc(messages, name_of, modules)
        write_boot_doc(irq_table, tasks, messages, name_of, modules)
    return 0


# ------------------------------------------------------------------ документы

def write_messages_doc(messages, name_of, modules):
    lines = ["# MESSAGES — каталог сообщений/событий EG Z50",
             "",
             "Источники: константы 0x41xxxxxx в коде (movw/литералы, [S]) +",
             "корреляция с обёртками отправки/ожидания (tk_set_flg/sig_sem/wup_tsk/snd_mbx/",
             "snd_mbf, nk_evf_set vs tk_wai_flg/wai_sem/slp_tsk/rcv_mbx/rcv_mbf, nk_evf_*wait*;",
             "адреса — symbols/tkernel/z50-svc.json, правило −6) + факты блюпринта [Q]/[К]. «senders/waiters» —",
             "функции, у которых есть И ссылка на id, И вызов обёртки (кандидаты).",
             "",
             "| id | смысл | сайтов | ссылается | шлёт (канд.) | ждёт (канд.) |",
             "|---|---|---|---|---|---|"]
    for mid, m in sorted(messages.items()):
        note = m.get("note") or ""
        refs = ", ".join(m["refs"][:5]) + ("…" if len(m["refs"]) > 5 else "")
        send = ", ".join(m["senders"][:4]) or "—"
        wait = ", ".join(m["waiters"][:4]) or "—"
        lines.append(f"| {mid} | {note} | {m['n_sites']} | {refs} | {send} | {wait} |")
    lines += ["",
              "## Диспетчеры сообщений",
              ""]
    for a, note in sorted(MSG_DISPATCHERS.items()):
        lines.append(f"- `{a}` — {note}")
    lines += ["",
              "## Объекты-события (T-Kernel) [S]",
              "- `0xc1d36c40` — флаг блока 0x2016 (IRQ 132/133)",
              "- `0xc1d53788` — флаг DisSvD00 (HDMI hotplug/EDID)",
              "- `0xc255903c` — bit 0x20 <- msg 0x4190006",
              "- IMPMIPU0/1 handles: `0xc1d8811c` / `0xc1d88288`",
              ""]
    (DOCS / "MESSAGES.md").write_text("\n".join(lines), encoding="utf-8")
    print("OK docs/MESSAGES.md")


def write_boot_doc(irq_table, tasks, messages, name_of, modules):
    lines = ["# BOOT-SEQUENCE — старт EG Z50: задачи и прерывания",
             "",
             "Собрано data-driven из образа: сайты tk_cre_tsk/tk_sta_tsk с ближайшим",
             "литералом-входом [S]; регистрации tk_def_int [S]; рантайм-факты [S]/[Q].",
             "",
             "## Порядок входа",
             "",
             "0. Аппаратный вход 0x10020000 (ARM): вектор -> ядро T-Kernel -> старт",
             "   main-задачи EG. Ядро ВНЕ EG (отдельный образ) — здесь только пользователи.",
             "1. Регистратор сервисов `0x102f8904` (селектор групп `0x102f8a18`);",
             "   группа 2 = таблица PTP-операций `0x11387fe0` [S/Q v10].",
             "2. Модульные init'ы создают задачи/флаги/прерывания (таблицы ниже).",
             "",
             "## Создание/старт задач (tk_cre_tsk / tk_sta_tsk)",
             "",
             "| кто | вход задачи | сайт (строка) |",
             "|---|---|---|"]
    for t in sorted(tasks, key=lambda x: (int(x["caller"], 16), x["task_entry"] or "")):
        entry = f"{t['task_name']} (`{t['task_entry']}`)" if t["task_entry"] \
            else f"`{t['task_name']}` (не резолвится)"
        lines.append(f"| {t['caller_name']} (`{t['caller']}`) | {entry} |"
                     f" :{t['site_line']} |")
    lines += ["", "## Прерывания (tk_def_int)", "",
              "| INTID (канд.) | регистратор | диспетчер |", "|---|---|---|"]
    for r in sorted(irq_table, key=lambda x: (x["intid"] if x["intid"] else 999)):
        iid = hex(r["intid"]) if r["intid"] is not None else "?"
        lines.append(f"| {iid} | {r['registrar_name']} (`{r['registrar']}`) |"
                     f" {r['dispatcher_name']} (`{r['dispatcher']}`) |")
    lines += ["",
              "### Известные INTID из блюпринта [Q]",
              "87 (SDES mode-ack), 92 (SDES seq), 99 (RAW-пачки), 106 (завершение",
              "кодера), 132/133 (блок 0x2016: dispatcher 0x10268fd2/0x10268e78,",
              "ISR 0x10268efc -> nk_evf_set(0xc1d36c40) -> tk_set_flg).",
              "",
              "## Группы сервисов (регистратор 0x102f8904)",
              "Полная таблица групп требует трассировки селектора 0x102f8a18;",
              "группа 2 = PTP-операции `0x11387fe0` [S/Q v10].",
              ""]
    (DOCS / "BOOT-SEQUENCE.md").write_text("\n".join(lines), encoding="utf-8")
    print("OK docs/BOOT-SEQUENCE.md")


if __name__ == "__main__":
    sys.exit(main())
