#!/usr/bin/env python3
"""build_symbols.py — собирает единую карту символов для reconstruction-дерева.

Источники (приоритет сверху вниз, выше = сильнее):
  1. symbols/verified.json   — рукотворные метки из блюпринта S0-S111 (K/Q/U/S)
  2. RTTI-имена из Ghidra-экспорта functions.jsonl (классы UEFI/сервисов)
  3. docs/research/open-gate-symbols.json (эмулятор) — смыслы KeptData и др.
Выход: symbols/symbols.json — { "0x10035fdc": {name, module, evidence, origin, note} }

Запуск:  python scripts/build_symbols.py
"""
import json
import os
import re
import sys
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN

ROOT = Path(__file__).resolve().parent.parent
_env_export = os.environ.get("Z50_GHIDRA_EXPORT")
GHIDRA_EXPORT = next((q for q in (ROOT / "build" / "ghidra-typed" / "export",
    Path(_env_export) if _env_export else ROOT / "build" / "ghidra-typed" / "export") if (q / "functions.jsonl").exists()),
    ROOT / "build" / "ghidra-typed" / "export")
EMULATOR = EMU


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


def load_json(p: Path):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    verified = load_json(ROOT / "symbols" / "verified.json")
    modules = load_json(ROOT / "symbols" / "modules.json")

    # ---- module resolver: micro_ranges -> prefixes -> gen
    micro = []
    for r in modules["micro_ranges"]:
        if int(r["lo"], 16) >= int(r["hi"], 16):
            continue  # placeholder
        micro.append((int(r["lo"], 16), int(r["hi"], 16), r["module"]))
    micro.sort()

    def module_for(addr: int) -> str:
        for lo, hi, mod in micro:
            if lo <= addr < hi:
                return mod
        pfx = f"0x{addr >> 16:04x}"
        p = modules["prefixes"].get(pfx)
        if p:
            return p["module"]
        return f"{modules['gen_prefixes_dir']}/{pfx}"

    symbols = {}

    def put(addr: int, name: str, evidence: str, origin: str, note: str = "", kind: str = "func"):
        name = sanitize(name)
        old = symbols.get(f"0x{addr:08x}")
        if old and old["origin"] == "verified" and origin != "verified":
            return  # verified не перебивается
        symbols[f"0x{addr:08x}"] = {
            "name": name, "kind": kind, "module": module_for(addr),
            "evidence": evidence, "origin": origin, "note": note,
        }

    # ---- 1) verified.json
    for addr_s, entry in verified["functions"].items():
        addr = int(addr_s, 16)
        name, ev, note = (entry + ["", ""])[:3]
        put(addr, name, ev or "S", "verified", note)
    for addr_s, entry in verified["objects"].items():
        put(int(addr_s, 16), entry[0], "S", "verified", entry[1], kind="data")
    for addr_s, entry in verified["registers"].items():
        try:
            addr = int(addr_s, 16)
        except ValueError:
            continue  # диапазонные метки вида 0x2404xxxx не адресуются точечно
        put(addr, entry[0], entry[1].split()[-1].strip("[]") if "[" in entry[1] else "S",
            "verified", entry[1], kind="reg")

    # ---- 2) RTTI / декомпиляторные имена из экспорта
    n_rtti = 0
    fn_path = GHIDRA_EXPORT / "functions.jsonl"
    if fn_path.exists():
        with open(fn_path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                n = r.get("name", "")
                if not n or n.startswith("FUN_"):
                    continue
                put(int(r["entry"]), n, "S", "rtti",
                    f"sig: {r.get('signature','')}; callers={len(r.get('callers',[]))}")

    # ---- 3) open-gate-symbols.json — смыслы (имена остаются адресными)
    og_path = EMULATOR / "docs" / "research" / "open-gate-symbols.json"
    if og_path.exists():
        og = load_json(og_path)
        for addr_s, ent in og.get("symbols", {}).items():
            key = f"0x{int(addr_s,16):08x}"
            if key in symbols:
                symbols[key]["note"] = (symbols[key]["note"] + " | " if symbols[key]["note"] else "") + ent.get("meaning", "")

    # ---- 4) tkernel-svc-wrappers.json — безымянным svc-обёрткам дать адресные имена по кодам
    svc_path = EMULATOR / "docs" / "reports" / "tkernel-svc-wrappers.json"
    if svc_path.exists():
        for ent in load_json(svc_path):
            w = int(ent["wrapper"], 16)
            key = f"0x{w:08x}"
            if key in symbols:
                continue
            code = ent["code"]
            put(w, f"tk_svc_{code.replace('0x','')}", "S", "svc-wrapper",
                f"T-Kernel svc code {code}, callers={ent.get('callers')}")

    out = ROOT / "symbols" / "symbols.json"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"schema": 1, "count": len(symbols), "symbols": symbols},
                  f, ensure_ascii=False, indent=1)
    origins = {}
    for v in symbols.values():
        origins[v["origin"]] = origins.get(v["origin"], 0) + 1
    print(f"symbols.json: {len(symbols)} entries; by origin: {origins}")
    mods = {}
    for v in symbols.values():
        mods[v["module"]] = mods.get(v["module"], 0) + 1
    top = sorted(mods.items(), key=lambda x: -x[1])[:15]
    print("top modules:", ", ".join(f"{k}:{n}" for k, n in top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
