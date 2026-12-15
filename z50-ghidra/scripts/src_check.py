#!/usr/bin/env python3
"""src_check.py — компиляционная проверка курированных модулей firmware/src.

Курированный код должен собираться ЧИСТО (это наша ответственность), в отличие
от auto-дерева. Проверка хостовым gcc -fsyntax-only с include/ghidra_types.h.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "firmware" / "src"
INC = ROOT / "firmware" / "include"


def gcc_env(gcc: str) -> dict:
    """gcc.exe ищет cc1.exe рядом с собой — добавляем его каталог в PATH."""
    env = dict(os.environ)
    env["PATH"] = str(Path(gcc).resolve().parent) + os.pathsep + env.get("PATH", "")
    return env


def main() -> int:
    msys_gcc = MSYS_BIN / "gcc.exe"
    gcc = (shutil.which("gcc") or (str(msys_gcc) if msys_gcc.exists() else None)
           or os.environ.get("Z50_GCC"))
    if not gcc:
        print("gcc не найден")
        return 2
    env = gcc_env(gcc)
    files = sorted(SRC.rglob("*.c"))
    bad = 0
    for f in files:
        r = subprocess.run([gcc, "-fsyntax-only", "-Wall", "-Wno-unused-parameter",
                            "-Wno-unused-function", f"-I{INC}", str(f)],
                           capture_output=True, text=True, env=env)
        status = "OK " if r.returncode == 0 else "FAIL"
        if r.returncode != 0:
            bad += 1
        print(f"{status} {f.relative_to(ROOT)}")
        if r.stderr.strip():
            for line in r.stderr.strip().splitlines()[:6]:
                print("      ", line)
    print(f"\ncurated: {len(files)} files, failures: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
