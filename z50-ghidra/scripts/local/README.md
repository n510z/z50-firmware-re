# Local run: the `scripts/local/` scripts

[Русская версия](README.ru.md)

Java seed and export scripts for local headless Ghidra runs (EX MCU, the main EG module with
types, the ARM926 coprocessor) and the Python helpers that prepare their inputs. Ghidra gets
this folder as `-scriptPath scripts/local`. The command lines of all three recipes are in
[docs/ghidra-setup.md](../../docs/ghidra-setup.md) (§2–§4); the role of the scripts in the
pipeline — [docs/pipeline.md](../../docs/pipeline.md), §1.

Evidence classes in the comments: `K` = [CAM], `Q` = [QEMU], `U` = [UNI],
`S`/`[S]` = [STATIC] (see the legend in [../README.md](../README.md)).

## Files

| File | What it does |
|---|---|
| [SeedPre.java](SeedPre.java) | preScript for a raw Cortex-M image (EX MCU): before analysis, disassembles and declares as functions every Thumb prologue `push {…,lr}` and the vector-table handlers (`vector_N`) |
| [Z50FullSeed.java](Z50FullSeed.java) | preScript for the whole EG: scatter-RAM blocks (the `0x14000/0x14010/0x14020` image strings), Thumb entries from the atlas (`entries.tsv`), module labels from source-file strings; the local variant takes a 3rd argument `arm_entries.txt` and disassembles ARM entries in ARM mode first |
| [Z50TypeSeed.java](Z50TypeSeed.java) | pre/postScript: names (`USER_DEFINED`), `tk_*` signatures, structures and ARM mode from `type_seed.json` ([`gen_type_seed.py`](../gen_type_seed.py)) |
| [Z50ParamIdOn.java](Z50ParamIdOn.java) | preScript: enables the Decompiler Parameter ID analyser (agrees the argument count across call sites; without it ~3/4 of the tree compile errors) |
| [Z50VarArgs.java](Z50VarArgs.java) | preScript of the export: marks printf-like functions variadic from `build/varargs.tsv` ([`detect_varargs.py`](../detect_varargs.py)) |
| [Z50FullExport.java](Z50FullExport.java) | postScript: parallel decompilation of all functions → `functions.jsonl` + `c/<aaaa>/`; the local variant, arguments `<outdir> <threads>` |
| [Z50Arm926Seed.java](Z50Arm926Seed.java) | preScript of the separate "ARM926 firmware" program (base `0xc1000000`): ARM entries first, then Thumb |
| [prep_arm926.py](prep_arm926.py) | prepares the ARM926 run inputs: `arm926.bin` (the `0x119ec030…0x11c32ef0` blob of the stock image), `arm.txt`, `thumb.txt`, `varargs.tsv` |
| [fix_entries.py](fix_entries.py) | cleans the atlas seed entries: finds entries compiled in ARM (`E92D` prologues) → `build/arm_entries.txt`; rejects entries sitting 2 bytes before the function |
| [cam_missing_entries.py](cam_missing_entries.py) | main-CPU entries calling `Arm926Cam_*` that Ghidra did not create → [`symbols/main-extra-entries.txt`](../../symbols/main-extra-entries.txt); capstone |
| [ipcu_map.py](ipcu_map.py) | the IPCU call map between the main CPU and the ARM926 (`FUN_1030b402`/`FUN_c1018876` and the handler tables); capstone |
| [fetch.ps1](fetch.ps1) | installs Ghidra 12.2 PUBLIC + Temurin JDK 25 into `-dest` (default `%USERPROFILE%\z50-ghidra`); the variant used to set up the EX MCU run machine |
| [run.bat](run.bat) | headless run of the EX MCU image: [`SeedPre.java`](SeedPre.java) → auto-analysis → [`Z50FullExport.java`](Z50FullExport.java); the install directory is the `Z50_GHIDRA_HOME` variable (default `%USERPROFILE%\z50-ghidra`), the image is the 1st argument (default `ex1630.bi`), threads the 2nd |
| [run_arm926_ghidra.cmd](run_arm926_ghidra.cmd) | headless ARM926 run (language `ARM:LE:32:v7` — `v5t` hangs on the BCM43455 Thumb-2 payload); variables `Z50_GHIDRA_DIR`, `Z50_JDK_DIR`, `Z50_ARM926_WORK` |

## Usage

EX MCU — a single command line ([ghidra-setup.md](../../docs/ghidra-setup.md), §2):

```bat
run.bat [image] [threads]
```

Main CPU (typed re-export): the [../reexport_typed.py](../reexport_typed.py) script itself
builds the seeds ([`fix_entries.py`](fix_entries.py), [`gen_type_seed.py`](../gen_type_seed.py)) and calls Ghidra with
[`Z50FullSeed.java`](Z50FullSeed.java), [`Z50TypeSeed.java`](Z50TypeSeed.java), [`Z50ParamIdOn.java`](Z50ParamIdOn.java), then with [`Z50VarArgs.java`](Z50VarArgs.java) and
[`Z50FullExport.java`](Z50FullExport.java). A manual repetition — §3.2 of the same page.

ARM926 — §4 of the same page and [run_arm926_ghidra.cmd](run_arm926_ghidra.cmd).

## Dependencies

Ghidra 12.2 and JDK 25 (install — [fetch.ps1](fetch.ps1) or
[../fetch_ghidra.ps1](../fetch_ghidra.ps1)). The Python scripts use the standard library
except capstone ([ipcu_map.py](ipcu_map.py),
[cam_missing_entries.py](cam_missing_entries.py) read the image directly; the module
directory can be passed via `Z50_PYTHON_LIBS`). Inputs: the decoded stock image (not
included), `entries.tsv` from the atlas ([`eg_atlas.py`](../eg_atlas.py) + `make_entries.py` from
[../server/](../server/README.md)), `symbols/*-extra-entries.txt`. The full table —
[docs/dependencies.md](../../docs/dependencies.md), §1.3.

## Provenance

workspace: firewere\tools\arm926\ (prep_arm926.py, run_arm926_ghidra.cmd), 2026-11-09
workspace: local copies of Z50FullExport.java, Z50TypeSeed.java restored from the export format (originals lost with a failed E: drive), 2026-11-07
workspace: EX MCU run machine (%USERPROFILE%\z50-ghidra: fetch.ps1, run.bat, SeedPre.java), 2026-11-30
