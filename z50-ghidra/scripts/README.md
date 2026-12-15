# Ghidra pipeline scripts for the Nikon Z50

[Русская версия](README.ru.md)

This folder holds every tool used to take the Nikon Z50 firmware (EXPEED 6, C2.60) apart in
Ghidra: the image atlas, seeds and exports of the headless runs, the build of the decompile
tree and the [`INDEX.csv`](../index/INDEX.csv) index, the symbol maps, compiler checks of the tree, the call graph
and targeted dissection of individual functions. The scripts read firmware images from a
local run directory; the images themselves never enter the repository. The full pipeline
description is [docs/pipeline.md](../docs/pipeline.md), the dependencies are in
[docs/dependencies.md](../docs/dependencies.md), and the command-line recipes are in
[docs/ghidra-setup.md](../docs/ghidra-setup.md).

Evidence classes in the script comments and notes (the letters `K`/`Q`/`U`/`S` and labels
such as `[S]`) correspond to the repository tags: `K` = [CAM] (confirmed on the physical
camera), `Q` = [QEMU] (executed by native code in QEMU), `U` = [UNI] (executed in Unicorn),
`S` = [STATIC] (derived from image bytes or decompiled C, not executed).

## Root: the pipeline "image → tree → verification"

| Script | What it does |
|---|---|
| [eg_atlas.py](eg_atlas.py) | whole-image atlas (calls, literals, constants, strings) into SQLite; numpy |
| [eg_query.py](eg_query.py) | atlas queries: `func`, `callers`, `callees`, `xref`, `const`, `str`, `path`, `dis`; capstone for `dis` |
| [build_symbols.py](build_symbols.py) | the unified symbol map [`symbols/symbols.json`](../symbols/symbols.json) from verified + RTTI + emulator atlas + svc |
| [gen_type_seed.py](gen_type_seed.py) | `type_seed.json` for [`Z50TypeSeed.java`](local/Z50TypeSeed.java): names, `tk_*` signatures, structures, ARM entries |
| [import_ghidra.py](import_ghidra.py) | Ghidra export → the `firmware/auto/<module>/` tree, prototypes, `_MODULE.md`, [`INDEX.csv`](../index/INDEX.csv) |
| [reexport_typed.py](reexport_typed.py) | local typed re-export: builds the seeds itself and calls Ghidra twice |
| [apply_callgraph.py](apply_callgraph.py) | grafts `build/callgraph.json` into the tree (`_MODULE.md` sections, [`INDEX.csv`](../index/INDEX.csv) columns) |
| [repair_callgraph.py](repair_callgraph.py) | the call map: edge classes `static`/`tail`/`fp`/`irq`/`runtime` → `build/callgraph.json` |
| [fix_thunk_protos.py](fix_thunk_protos.py) | thunk prototypes from their definitions and call sites |
| [check_tree.py](check_tree.py) | structural check of the tree (header, braces, non-empty) |
| [cc_check.py](cc_check.py) | sample gcc `-fsyntax-only` compilation, strict/relaxed modes |
| [cc_error_audit.py](cc_error_audit.py) | audit of cc-check error classes (sample, seed) |
| [cc_perfile.py](cc_perfile.py) | compile check of every tree file, per-file report |
| [arity_report.py](arity_report.py) | arity map: definition vs all call sites |
| [detect_varargs.py](detect_varargs.py) | printf-like function search → `build/varargs.tsv` |
| [gen_data_protos.py](gen_data_protos.py) | extern data declarations (`data_decls.h`, `build/data_decls.json`) |
| [proto_consensus.py](proto_consensus.py) | prototypes from the majority arity of the calls (`--apply`) |
| [proto_sync_defs.py](proto_sync_defs.py) | synchronisation of prototypes with definitions (`--apply`) |
| [src_check.py](src_check.py) | compile check of the curated `firmware/src` modules |
| [stats.py](stats.py) | statistics over [`INDEX.csv`](../index/INDEX.csv) |
| [merge_atlas_symbols.py](merge_atlas_symbols.py) | merges verified labels of the emulator atlas into [`symbols/verified.json`](../symbols/verified.json) |
| [name_tkernel_svcs.py](name_tkernel_svcs.py) | names of the Z50 kernel svc wrappers by the "−6" rule (`--dry-run`) |
| [tk_svc_map.py](tk_svc_map.py) | svc wrapper map from a binary scan and the T-Kernel 2.0 headers |
| [gap_entries_scan.py](gap_entries_scan.py) | Thumb function starts in the gaps between tree functions; capstone |
| [gap_entries_filter.py](gap_entries_filter.py) | rejection of gap-scan candidates; capstone |
| [paths.py](paths.py) | the single path-resolution point for the emulator workspace (`Z50_EMU_ROOT` → `../emulator`) |
| [ghidra_types.h](ghidra_types.h) | the Ghidra types header, placed into `firmware/include/` to compile the tree |
| [fetch_ghidra.ps1](fetch_ghidra.ps1) | installs Ghidra 12.2 + Temurin JDK 25 into `-dest` (default `toolchain\reverse`) |

## Subfolders

| Folder | Contents | Description |
|---|---|---|
| [local/](local/README.md) | Java seed/export scripts and Python helpers of the local (typed) run, including EX MCU and ARM926 | [local/README.md](local/README.md) |
| [server/](server/README.md) | the Linux server run (run.sh, all.sh, status page, match, diffexec) | [server/README.md](server/README.md) |
| [targeted/](targeted/README.md) | targeted dissection of individual functions ([`Z50Export.java`](targeted/Z50Export.java), [`Z50Inspect.java`](targeted/Z50Inspect.java)) and the [`targets/`](targeted/targets/) lists | [targeted/README.md](targeted/README.md) |

### server/extra — alternative server launch scripts

Three scripts alongside the main server run ([server/](server/README.md)):
[all.sh](server/extra/all.sh) — the "everything at once" variant: three parallel jobs over the
analysed project (A — [`Z50MmioFlow.java`](server/Z50MmioFlow.java) over the full project: MMIO stores and value sources;
B — full Ghidra runs of the sibling EGs z30/z6/z7 with [`match.py`](server/match.py) matched against Z50;
C — the differential Unicorn sweep [`diffexec.py`](server/diffexec.py), table `0x1136b184`, width 3840 vs 3328);
[fix_entries.py](server/extra/fix_entries.py) — cleaning the atlas seed entries before the
headless analysis: reclassification of ARM entries mislabelled as Thumb and of entries that
landed 2 bytes before the function (the reason — the audit of the 2026-11-09 run: ~1 000
`halt_baddata` functions and ~7 000 "into garbage" call sites);
[make_entries.py](server/extra/make_entries.py) — writes the seed list (address, prologue,
callers, module) from the [`eg_atlas.py`](eg_atlas.py) SQLite database.

## Usage

Typical order (details and timings — [docs/pipeline.md](../docs/pipeline.md), §9):

```bash
python scripts/eg_atlas.py --firmware <EG.bin>     # atlas
python scripts/build_symbols.py                    # symbols.json
python scripts/reexport_typed.py --threads 8       # seeds, Ghidra, tree + INDEX.csv
python scripts/repair_callgraph.py --no-docs       # build/callgraph.json
python scripts/apply_callgraph.py                  # graph into the tree
python scripts/check_tree.py                       # structural check
```

The exact `analyzeHeadless` command lines (EX MCU, EG, ARM926) are in
[docs/ghidra-setup.md](../docs/ghidra-setup.md).

## Dependencies

All Python scripts use the standard library except: numpy ([eg_atlas.py](eg_atlas.py)),
capstone ([eg_query.py](eg_query.py) for `dis`, [gap_entries_scan.py](gap_entries_scan.py),
[gap_entries_filter.py](gap_entries_filter.py)), and MSYS2 gcc for the cc-scripts. The Java
scripts run inside Ghidra 12.2 (JDK 25). The full "script → dependency → inputs" table is
[docs/dependencies.md](../docs/dependencies.md), §1. The decoded firmware image (and any
other container content) is not part of the repository; the ARM926 scripts need the extracted
blob ([`prep_arm926.py`](local/prep_arm926.py) cuts it out of the stock image). The emulator workspace is needed only
by [paths.py](paths.py), [merge_atlas_symbols.py](merge_atlas_symbols.py) and
[tk_svc_map.py](tk_svc_map.py) (a workspace-only dependency, not included in the repository).

## Provenance

workspace: firewere\tools\*.py (scripts/ root), [`firewere\tools\ghidra-server\`](local/) (server/), [`git\src\tools\ghidra\`](targeted/) (targeted/), [`firewere\tools\arm926\`](local/) and restored copies (local/), 2026-11-05…2026-11-12
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1, 2026-11-05
