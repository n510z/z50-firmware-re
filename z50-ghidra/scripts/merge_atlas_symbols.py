#!/usr/bin/env python3
"""merge_atlas_symbols.py — вливает верифицированные метки из архива эмулятора
в symbols/verified.json (наши рукотворные метки имеют приоритет).

Источники:
  1. emulator/docs/firmware-atlas/atlas.json — 160 экспортов / 158 функций
     с исследовательскими аннотациями (атлас прошивки S-сессий).
  2. emulator/docs/reports/tkernel-abi-s27.json — подписанные обёртки T-Kernel
     (name по svc-коду; только valid=true).

Приоритет: существующие записи verified.json НЕ перебиваются (origin приоритет:
verified > atlas > rtti). Записывается origin=atlas/svc-abi, evidence=Q если
runtime_verified, иначе S.

Запуск: python scripts/merge_atlas_symbols.py
"""
import json
import sys
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN

ROOT = Path(__file__).resolve().parent.parent
EMULATOR = EMU
STOCK_SHA = "57e834fac8f921c18c99abe0b1469edbaca71cb1957794bb9f138bd223d30fc1"


def main() -> int:
    vp = ROOT / "symbols" / "verified.json"
    verified = json.loads(vp.read_text(encoding="utf-8"))
    funcs = verified["functions"]
    before = len(funcs)

    added = skipped_existing = wrong_sha = 0

    # --- 1) atlas.json
    atlas = json.loads((EMULATOR / "docs" / "firmware-atlas" / "atlas.json").read_text(encoding="utf-8"))
    for entry in atlas["functions"]:
        if entry.get("firmware_sha256") != STOCK_SHA:
            wrong_sha += 1
            continue
        name = entry.get("annotation_name")
        addr_s = entry.get("address")
        if not name or not addr_s:
            continue
        addr = int(addr_s, 16)
        key = f"0x{addr:08x}"
        if key in funcs:
            skipped_existing += 1
            continue
        ev = "Q" if entry.get("runtime_verified") else "S"
        note = f"atlas.json export={entry.get('export')}"
        if entry.get("warnings"):
            note += "; baddata-предупреждения декомпилятора"
        funcs[key] = [name, ev, note]
        added += 1

    # --- 2) tkernel-abi-s27.json (только valid-обёртки)
    abi_path = EMULATOR / "docs" / "reports" / "tkernel-abi-s27.json"
    if abi_path.exists():
        abi = json.loads(abi_path.read_text(encoding="utf-8"))
        for w in abi.get("wrappers", []):
            if not w.get("valid"):
                continue
            addr = int(w["address"], 16)
            key = f"0x{addr:08x}"
            if key in funcs:
                skipped_existing += 1
                continue
            funcs[key] = [w["name"], "S",
                          f"tkernel-abi-s27: svc {w.get('expected_code')} (literal {w.get('literal_address')})"]
            added += 1

    verified["schema_note"] = verified.get("schema_note", "schema 1; origin-приоритет: verified > atlas/svc-abi > rtti")
    vp.write_text(json.dumps(verified, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"verified.json functions: {before} -> {len(funcs)} (added {added}, "
          f"skipped existing {skipped_existing}, wrong-sha atlas {wrong_sha})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
