#!/usr/bin/env python3
"""reexport_typed.py — локальный переэкспорт Гидры С ТИПАМИ и ИМЕНАМИ.

Пайплайн (по образце scripts/server/run.sh):
  1. gen_type_seed.py  -> build/type_seed.json
  2. analyzeHeadless: import z50-eg-stock.bin (base 0x10020000, ARM:LE:32:v7)
     -> preScript Z50TypeSeed.java (метки+структуры+ARM-режим ДО анализа)
     -> анализ
     -> postScript Z50FullExport.java (декомпиляция, 8 потоков локально)
  3. export -> build/ghidra-typed/export/ -> import_ghidra.py --export-dir --fresh
  4. cc_check --n 400 -> сравнение с базой 29%

Требует: Ghidra 12.2 + JDK 25 (toolchain(): env Z50_REVERSE, иначе toolchain/reverse
внутри репозитория — так складывает scripts/fetch_ghidra.ps1). С 2026-11-09: анализатор Decompiler Parameter ID
включён (preScript Z50ParamIdOn.java), куча 13G, проект/кеш Гидры в
<Z50_GHIDRA_WORK> (по умолчанию %USERPROFILE%/z50-ghidra/typed; env Z50_GHIDRA_WORK) — на локальном диске, вне сетевых папок и вне AppData.
Полный прогон на 8 потоках/19.7 ГБ RAM — см. docs/references/typing-b1.ru.md.
Запуск: python scripts/reexport_typed.py [--threads 8] [--skip-import]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
try:
    from paths import EMU, MSYS_BIN, ATLAS_DB  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU, MSYS_BIN, ATLAS_DB

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
STOCK = (EMU / "firmware" / "extracted" / "z50-eg-stock.bin")


def toolchain() -> tuple[Path, Path]:
    """(ghidra, jdk). Раскладки: <base>/{ghidra,jdk} (как складывает
    scripts/fetch_ghidra.ps1) или <base>/{ghidra_*_PUBLIC,jdk-*} (распакованные
    архивы). env Z50_REVERSE, иначе toolchain/reverse внутри репозитория."""
    bases = [os.environ.get("Z50_REVERSE"), ROOT / "toolchain" / "reverse"]
    for b in filter(None, bases):
        base = Path(b)
        g = base / "ghidra" if (base / "ghidra").exists() else next(base.glob("ghidra_*_PUBLIC"), None)
        j = base / "jdk" if (base / "jdk").exists() else next(base.glob("jdk-*"), None)
        if g and j and g.exists() and j.exists():
            return g, j
    return Path("ghidra-not-found"), Path("jdk-not-found")


def script_dir() -> Path:
    """Скрипты Гидры локального типизированного прогона: scripts/local."""
    return ROOT / "scripts" / "local"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--skip-import", action="store_true",
                    help="только переэкспорт, не пересобирать firmware/auto")
    args = ap.parse_args()

    GHIDRA, JDK = toolchain()
    # Проект Гидры — на ЛОКАЛЬНОМ диске вне AppData: (1) сетевая папка (в рабочей среде —
    # подключённый диск VMware), (2) из упакованного приложения (MSIX) запись в AppData виртуализируется и
    # OSGi Felix падает «The data file must be inside the data dir» [2026-11-09].
    WORK = Path(os.environ.get("Z50_GHIDRA_WORK") or Path.home() / "z50-ghidra" / "typed")
    SEED_SCRIPT = script_dir() / "Z50TypeSeed.java"
    EXPORT_SCRIPT = script_dir() / "Z50FullExport.java"

    if not GHIDRA.exists() or not JDK.exists():
        print("Ghidra/JDK не установлены: powershell -File scripts/fetch_ghidra.ps1", file=sys.stderr)
        return 2

    # 1) сид-файл
    seed_json = ROOT / "build" / "type_seed.json"
    subprocess.run([sys.executable, str(HERE / "gen_type_seed.py"), str(seed_json)], check=True)

    WORK.mkdir(parents=True, exist_ok=True)
    proj = WORK / "projects"
    proj.mkdir(exist_ok=True)
    headless = GHIDRA / "support" / "analyzeHeadless.bat"
    env = dict(os.environ)
    env["JAVA_HOME"] = str(JDK)
    env["PATH"] = str(JDK / "bin") + os.pathsep + env.get("PATH", "")
    # куча: по умолчанию 2G — именно это делало старые прогоны многочасовыми
    env.setdefault("GHIDRA_HEADLESS_MAXMEM", "13G")
    for sub in ("cache", "settings", "tmp"):
        (WORK / sub).mkdir(parents=True, exist_ok=True)
    env["TEMP"] = env["TMP"] = str(WORK / "tmp")
    env["GHIDRA_HEADLESS_JAVA_OPTIONS"] = (
        f"-XX:ParallelGCThreads=6 -Dapplication.cachedir={WORK / 'cache'} "
        f"-Dapplication.settingsdir={WORK / 'settings'} -Djava.io.tmpdir={WORK / 'tmp'}")

    def gh(*extra, timeout=7200):
        cmd = [str(headless), str(proj), "z50typed", *extra]
        print(">>", " ".join(cmd[-6:]), flush=True)
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
        log_text = (r.stdout or "") + (r.stderr or "")
        (WORK / "headless-tail.log").write_text(log_text, encoding="utf-8", errors="replace")
        # Ghidra возвращает 0 даже при ошибке скрипта — контролируем лог;
        # НО бывает и обратное: exit 1 при успешном экспорте (декорационные
        # warnings). Считаем успехом, если маркер завершения в логе.
        ok_marker = ("export done:" in log_text) or ("Import succeeded" in log_text)
        if (r.returncode != 0 or "SCRIPT ERROR" in log_text) and not ok_marker:
            tail = log_text.splitlines()[-25:]
            print("\n".join(tail), file=sys.stderr)
            sys.exit(1)
        if r.returncode != 0:
            print(f"note: headless exit={r.returncode}, но маркер завершения есть — продолжаем")
        return r

    t0 = time.time()
    # 2) import + ДВА сида + анализ:
    #    Z50FullSeed — scatter-RAM блоки + 31 327 Thumb-входов атласа + функции;
    #    Z50TypeSeed — имена, сигнатуры tk_*, структуры, ARM-режим memcpy.
    proj_gpr = proj / "z50typed.gpr"
    import_done = WORK / "import-done.txt"
    seed_needed = True
    if not (WORK / "export" / "functions.jsonl").exists():
        if proj_gpr.exists() and import_done.exists():
            print("анализ уже в проекте (import-done) — сид+экспорт через -process")
            seed_needed = True          # Z50TypeSeed не применён (не было экспорта)
        elif proj_gpr.exists():
            print("проект без полного сида — пересоздаём")
            shutil.rmtree(proj, ignore_errors=True)
            proj.mkdir(exist_ok=True)
        entries_tsv = WORK / "entries.tsv"
        if not entries_tsv.exists():
            me = script_dir() / "make_entries.py"
            subprocess.run([sys.executable, str(me),
                            os.environ.get("Z50_ATLAS_DB") or str(ATLAS_DB),
                            str(entries_tsv)], check=True)
        # ARM-входы (ядро T-Kernel, библиотека 0x11ab–0x11bf) — отдельным списком,
        # чтобы Z50FullSeed разобрал их в ARM-режиме ДО Thumb-входов [2026-11-09]
        arm_txt = ROOT / "build" / "arm_entries.txt"
        subprocess.run([sys.executable, str(script_dir() / "fix_entries.py"), str(STOCK),
                        str(entries_tsv), str(WORK / "entries.fixed.tsv"), str(arm_txt)],
                       check=True)
        subprocess.run([sys.executable, str(HERE / "gen_type_seed.py"), str(seed_json)],
                       check=True)              # подхватывает build/arm_entries.txt
        if proj_gpr.exists() and import_done.exists():
            pass  # импорт пропускаем — сид пойдёт в -process ниже
        else:
            gh("-import", str(STOCK), "-processor", "ARM:LE:32:v7", "-cspec", "default",
               "-loader", "BinaryLoader", "-loader-baseAddr", "0x10020000",
               "-preScript", "Z50FullSeed.java", str(WORK), str(WORK / "entries.fixed.tsv"), str(arm_txt),
               "-preScript", str(SEED_SCRIPT), str(seed_json),
               # согласование числа параметров функций по всем местам вызова
               # (≈3/4 ошибок cc-check до 2026-11-09 — рассинхрон аргументов)
               "-preScript", "Z50ParamIdOn.java",
               "-scriptPath", str(SEED_SCRIPT.parent), "-scriptPath", str(SEED_SCRIPT.parent))
            import_done.write_text(time.strftime("%Y-%m-%d %H:%M:%S") + "\n", encoding="utf-8")
            seed_needed = False         # Z50TypeSeed уже применён при импорте
            print(f"analysis done in {time.time()-t0:.0f}s", flush=True)

    # 3) экспорт (два аргумента: work dir + threads — как в run.sh);
    #    если сид ещё не применён (resume после падения компиляции скрипта) —
    #    применяем ЗДЕСЬ, перед декомпиляцией, одним вызовом.
    outdir = WORK / "export"
    outdir.mkdir(exist_ok=True)
    # variadic-функции (printf-типа) — до экспорта; список из scripts/detect_varargs.py
    # по ПРЕДЫДУЩЕМУ дереву (build/varargs.tsv), адреса от экспорта не зависят
    varargs = ROOT / "build" / "varargs.tsv"
    va = ["-postScript", "Z50VarArgs.java", str(varargs)] if varargs.exists() else []
    if seed_needed:
        gh("-process", "z50-eg-stock.bin", "-noanalysis",
           "-preScript", str(SEED_SCRIPT), str(seed_json), *va,
           "-postScript", str(EXPORT_SCRIPT), str(outdir), str(args.threads),
           "-scriptPath", str(SEED_SCRIPT.parent))
    else:
        gh("-process", "z50-eg-stock.bin", "-noanalysis", *va,
           "-postScript", str(EXPORT_SCRIPT), str(outdir), str(args.threads),
           "-scriptPath", str(EXPORT_SCRIPT.parent))
    print(f"export done in {time.time()-t0:.0f}s -> {outdir}")
    print(json.dumps({"export_dir": str(outdir), "seconds": round(time.time()-t0)}, indent=2))

    # 4) пересборка дерева из типизированного экспорта
    if not args.skip_import:
        subprocess.run([sys.executable, str(HERE / "import_ghidra.py"),
                        "--fresh", "--export-dir", str(outdir)], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
