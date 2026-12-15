"""paths.py — единая точка путей между этим репозиторием и рабочей средой эмулятора.

Все инструменты импортируют EMU отсюда вместо хардкода. Порядок поиска EMU:
env Z50_EMU_ROOT → соседний ../emulator. Берётся первый каталог, где реально
лежит стоковый EG.

gcc (MSYS2 mingw64): env Z50_MSYS_BIN → EMU/.toolchain/msys64 (junction бывает
пустым) → env Z50_MSYS_SYSTEM (каталог bin системной установки MSYS2).

Использование: from paths import EMU
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _first_existing(candidates, probe):
    """Первый кандидат, в котором есть probe; иначе первый непустой кандидат."""
    real = [Path(c) for c in candidates if c]
    for c in real:
        if (c / probe).exists():
            return c
    return real[0]


EMU = _first_existing(
    [os.environ.get("Z50_EMU_ROOT"), ROOT.parent / "emulator"],
    "firmware/extracted/z50-eg-stock.bin")

# часто используемые под-пути
QEMU_BIN = EMU / "emulator" / ".build" / "build" / "qemu-system-arm.exe"
RSP_DIR = EMU / "upstream" / "z30-qemu" / "tools"
STOCK_BIN = EMU / "firmware" / "extracted" / "z50-eg-stock.bin"
PATCH_ENGINE = EMU / "upstream" / "wonder-lantern-z30" / "src"
ATLAS_DB = EMU / "reports" / "eg-atlas" / "57e834fac8f9.sqlite"
MSYS_BIN = _first_existing(
    [os.environ.get("Z50_MSYS_BIN"), EMU / ".toolchain" / "msys64" / "mingw64" / "bin",
     os.environ.get("Z50_MSYS_SYSTEM")],
    "gcc.exe")


def qemu_env(sha256: str, length: int, extra: dict | None = None) -> dict:
    """env для запуска кастомного QEMU (PATH + контракт образа)."""
    env = dict(os.environ)
    env["PATH"] = str(MSYS_BIN) + os.pathsep + env.get("PATH", "")
    env["Z50_MMIO_QUIET"] = "1"
    env["Z50_RESEARCH_SHA256"] = sha256
    env["Z50_RESEARCH_LENGTH"] = str(length)
    if extra:
        env.update(extra)
    return env


if __name__ == "__main__":
    for k in ("ROOT", "EMU", "STOCK_BIN", "QEMU_BIN", "ATLAS_DB", "MSYS_BIN"):
        p = globals()[k]
        print(f"{k:10} {'OK ' if p.exists() else 'NO '} {p}")
