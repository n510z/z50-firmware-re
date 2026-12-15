# z50-ghidra — taking the Nikon Z50 firmware apart in Ghidra: scripts, indexes, symbol maps

[Русская версия](README.ru.md)

> **[Support the project](https://donatr.ee/zondst/)** · Development took nearly two months. Your support helps me continue researching the Nikon Z50, test new features on the camera and release updates.

This repository holds everything the Nikon Z50 firmware (EXPEED 6, C2.60) was taken apart
with in Ghidra: how the image was broken down into 47 052 functions by headless runs, how
the functions were found (the image atlas, strings, xref expansion, diffs against the
firmware of donor cameras, the differential Unicorn sweep), how the [`index/INDEX.csv`](index/INDEX.csv) index
and the [`symbols/`](symbols/) maps were built, and what every script depends on. The firmware images,
the Ghidra projects and the decompile tree (47 thousand files) are not part of the
repository — what is here is the reproducible scripts, indexes and maps; see "Quick start"
below for regenerating the index.

> Safety: this repository is for analysis only. Nothing in it writes anything to the
> camera. Firmware patching and on-hardware experiments live in other repositories of the
> collection (see [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.md)) and require an understanding
> of the risks: a failed flash can leave the camera unrecoverable.

## Status and legend

In the [early full run](docs/server-run.md), Ghidra found 47,052 EG functions and decompiled 47,007. The [published index](index/INDEX.csv) contains 51,615 distinct addresses across 73 modules. The [ARM926 index](index/INDEX-arm926.csv) has 6,359 data rows. Of 1,664 [EX MCU records](index/functions-exm.jsonl), 1,662 have `ok=true`.

The [function map](symbols/verified.json) labels 391 entries S, 13 Q, 9 U and 3 K [CAM]. These tags classify names in the map. The [early strict test](docs/references/typing-b1.md) covered 37,539 functions and reported 94.6%. A [separate per-file check](https://github.com/n510z/z50-firmware-reconstruction/blob/main/evidence/cc-perfile.summary.json) passed for 51,615 EG files [STATIC]. Linking and running the entire tree on the camera remain unverified.

| Tag | Meaning |
|---|---|
| [CAM] | confirmed on the physical camera (log lines, files, photos) |
| [QEMU] | executed by real firmware code in QEMU |
| [UNI] | executed in Unicorn / host stand with stub services |
| [STATIC] | derived from image bytes / disassembly / decompiled C — not executed |
| [HYP] | hypothesis, unverified |
| `[NEW]` | a new result of the research series |
| [BASE] | the technique is already used in the project (local tag of the archived report 37-re-toolbox) |
| [PORT] | a technique from third-party projects that transfers to the Z50 almost directly (same report) |

Inside the symbol JSON maps and the script comments the classes are the letters
`K`/`Q`/`U`/`S` (= [CAM]/[QEMU]/[UNI]/[STATIC]) — see
[symbols/README.md](symbols/README.md).

## Repository map

| Section | Contents |
|---|---|
| [docs/dependencies.md](docs/dependencies.md) | all the dependencies: tools with versions and download URLs, the "script → dependency → inputs" table, the call maps (callers/callees/xref), the key-function table with links to the consumer repositories, the firmware-container dependencies |
| [docs/ghidra-setup.md](docs/ghidra-setup.md) | what is installed (Ghidra 12.2, Temurin JDK 25) and the exact `analyzeHeadless` command lines for the three images (EX MCU, EG, ARM926), typical mistakes |
| [docs/pipeline.md](docs/pipeline.md) | the path "image → atlas → Ghidra export → tree + INDEX.csv → verification": scripts, formats, timings |
| [docs/server-run.md](docs/server-run.md) | the full EG run on a rented server and the three parallel studies (MMIO flow, the Z30/Z6/Z7 donors, the Unicorn diff sweep) |
| [docs/how-it-was-found.md](docs/how-it-was-found.md) | the end-to-end methodology: where the images came from, how functions were located, the verification pyramid, the lessons |
| [docs/references/](docs/references/README.md) | two archival notes: the 2026-11-01 server run and the tree typing (52.2 % → 94.6 % strict, the ARM926 split-out) |
| [docs/archive/](docs/archive/README.md) | archive of the original research reports: verbatim Russian originals and full English translations (addresses, experiment logs, probes) |
| [index/](index/README.md) | [`INDEX.csv`](index/INDEX.csv) — the decompile index of the EG (51 615 functions, 13 columns), [`functions-exm.jsonl`](index/functions-exm.jsonl) — the EX MCU export (1 664 functions), the format description |
| [scripts/](scripts/README.md) | all pipeline scripts: the atlas ([`eg_atlas.py`](scripts/eg_atlas.py)), seeds/exports ([`local/`](scripts/local/), [`server/`](scripts/server/)), tree building and checking ([`import_ghidra.py`](scripts/import_ghidra.py), `cc_*.py`), the call graph ([`repair_callgraph.py`](scripts/repair_callgraph.py)), targeted dissection ([`targeted/`](scripts/targeted/)) |
| [symbols/](symbols/README.md) | symbol and module maps: [`verified.json`](symbols/verified.json) (416 functions with evidence classes), [`symbols.json`](symbols/symbols.json) (3 147 names), module maps of the main CPU and the ARM926, the T-Kernel 2.0 headers and the svc wrapper map |

## Quick start

Full recipes with explanations — [docs/ghidra-setup.md](docs/ghidra-setup.md). You need
Ghidra 12.2 PUBLIC and JDK 25 ([scripts/fetch_ghidra.ps1](scripts/fetch_ghidra.ps1)), plus
the decoded firmware image (how to decode —
[z50-firmware-re: container-format](../docs/container-format.md)).

Recipe A — EX MCU (Cortex-M4), local, Windows ([scripts/local/run.bat](scripts/local/run.bat)):

```bat
analyzeHeadless.bat <home>\proj exm ^
  -import <home>\ex1630.bi ^
  -loader BinaryLoader -loader-baseAddr 0x08000000 ^
  -processor ARM:LE:32:Cortex ^
  -analysisTimeoutPerFile 1800 ^
  -scriptPath <home> ^
  -preScript SeedPre.java ^
  -postScript Z50FullExport.java <home>\out 6
```

Recipe B — the main EG module (ARMv7, base `0x10020000`), Linux server ([scripts/server/run.sh](scripts/server/run.sh)):

```bash
bash run.sh <EG.bin> [threads] [full|quick]
# full = import + seed + auto-analysis + parallel decompilation (47,052 functions, ~14 min + 4.7 min on 128 threads)
# quick = -noanalysis (31,713 functions in 1.7 min)
```

After the export, `python scripts/import_ghidra.py --fresh` builds the tree and the index
(the typed local path does everything at once: `python scripts/reexport_typed.py --threads
8`). Regenerating the index from an existing export: `import_ghidra.py --fresh --export-dir
<export dir>` — the result is `firmware/INDEX.csv`, the published copy is
[index/INDEX.csv](index/README.md).

## What is not in the repository

- firmware images (`*.bin`, `*.bi`, `*.payload`) and any parts of the container — covered
  by `.gitignore`, never committed;
- Ghidra projects (`*.gpr`, `*.rep`) and local installs (`jdk/`, `toolchain/`);
- the decompile tree `firmware/auto/` (47 thousand files) — regenerated by [`import_ghidra.py`](scripts/import_ghidra.py)
  in minutes from the export;
- the exports (`functions.jsonl`, `c/`), the call graph (`build/callgraph.json`) and the
  atlas (`reports/eg-atlas/*.sqlite`) — built by the scripts; the EX MCU export is
  published as [index/functions-exm.jsonl](index/functions-exm.jsonl).

## Related repositories

- [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.md) — running own code on the camera (gate opening, LUT apps)
- [z50-linux](https://github.com/n510z/z50-linux/blob/main/README.md) — the Linux image and build environment
- [z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.md) — the native camera model in QEMU
- [z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.md) — research of the camera's SAPP applications
- [z50-firmware-re](../README.md) — container format, keys, T-Kernel, USB debugging
- [z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.md) — the camera menu model and item substitution
- [z50-h264-codec](https://github.com/n510z/z50-h264-codec/blob/main/README.md) — the H.264 encoder: parameters and limits
- [z50-cpu-perf](https://github.com/n510z/z50-cpu-perf/blob/main/README.md) — CPU measurements on a live camera
- [nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.md) — a survey of public Nikon camera research
- [z50-firmware-reconstruction](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.md) — a readable C reconstruction of the EG module by verified contracts, the symbol map with evidence classes, the EG-RECON image with self-tests

Consumers of the functions from [docs/dependencies.md](docs/dependencies.md), `3:
[z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.md) (IMP configuration, tone curves, the CSC matrix),
[z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.md) (menu events and rendering).

## Credits

Ghidra — National Security Agency ([github.com/NationalSecurityAgency/ghidra](https://github.com/NationalSecurityAgency/ghidra));
the Eclipse Temurin JDK — Adoptium; Capstone and Unicorn — the disassembly and emulation
engines; T-Kernel 2.0 headers — TRON Forum (T-License 2.x, kept as is); numpy; MSYS2. The
target lists in [`scripts/targeted/targets/`](scripts/targeted/targets/) note analogues from the open WonderLantern
z7-qemu project.

## License and rights

This repository is published under a free license, **GNU GPL v3.0 or later**
(`GPL-3.0-or-later`); the license text is the [LICENSE](LICENSE) file in the
repository root. The license covers the own materials: the Ghidra scripts, the
indexes, the symbol and module maps, the documentation. Files without their own
SPDX header are covered by the repository license.

- Four scripts carry the `SPDX-License-Identifier: GPL-3.0-or-later` header:
  [`scripts/eg_atlas.py`](scripts/eg_atlas.py), [`scripts/eg_query.py`](scripts/eg_query.py), [`scripts/server/diffexec.py`](scripts/server/diffexec.py) and [`scripts/server/match.py`](scripts/server/match.py);
  the headers are kept and match the repository license.

Files that carry another license keep it and are not relicensed:

| Files | License | Origin |
| --- | --- | --- |
| [symbols/tkernel/](symbols/tkernel/) · [guide](symbols/README.md) — the T-Kernel 2.0 headers | T-License 2.x (the wording of the file headers) | © Ken Sakamura, TRON Forum ([tron.org](https://www.tron.org/)); third-party files kept with their original headers |

Everything else is the result of this firmware research; the Ghidra-C is a
reconstruction, not Nikon source code. Nikon trademarks belong to Nikon.

Anyone reusing the materials must name this repository and the original
repositories and projects listed in the Credits section.

## Provenance

workspace: [`firewere\tools\`](scripts/) (pipeline scripts), firewere\symbols\ (symbol maps), [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), [AI-NAVIGATION-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, 2026-11-05…2026-11-12
workspace: [`git\src\tools\ghidra-server\`](scripts/server/), [`git\src\tools\ghidra\`](scripts/targeted/) (server and targeted scripts), 2026-11-01…2026-11-05
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1; [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), Z50-RECONSTRUCTION-BLUEPRINT-RU.md, 2026-11-01…2026-11-05
