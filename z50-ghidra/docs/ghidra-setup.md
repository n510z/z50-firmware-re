# Ghidra headless: what was installed and how the images were run

[Русская версия](ghidra-setup.ru.md)

This page collects everything needed to repeat the dissection of the Nikon Z50
(EXPEED 6, C2.60) firmware without the Ghidra GUI: which Ghidra and JDK versions were
installed, with which scripts, with which options `analyzeHeadless` was started for each
of the three images (EX MCU, main EG module, ARM926 co-processor), how long it took and
which mistakes have already been paid for. The scripts live in [scripts/](../scripts/README.md);
how the export becomes a tree and an index is described in [pipeline.md](pipeline.md);
the server run in [server-run.md](server-run.md).

## 1. What was installed

### 1.1 Components and versions

| Component | Version, build | Where it was taken from | Where it was installed |
|---|---|---|---|
| Ghidra | **12.2 PUBLIC**, build 2026-10-16 (`ghidra_12.2_PUBLIC_20261016.zip`), revision `8ca9077040cc…`, `application.java.min=25` | `https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip` | `<home>\ghidra\` (Windows); `/opt/z50/ghidra` (server) |
| JDK | **Eclipse Temurin 25.0.5.1+2-LTS** (`JAVA_VERSION=25.0.5.1`, dated 2026-11-17), Windows x64 | `https://api.adoptium.net/v3/binary/latest/25/ga/windows/x64/jdk/hotspot/normal/eclipse` | `<home>\jdk\` |
| JDK on the second machine | Temurin `jdk-25.0.5+8` | the same Adoptium API | `<toolchain>\jdk-25.0.5+8\` |
| JDK on the server | Temurin 25, Linux x64 (the exact build was not recorded) | `https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jdk/hotspot/normal/eclipse` | `/opt/z50/jdk` |
| Python | 3.12 on the machine of the local run; Ghidra 12.2 itself declares support for 3.9–3.15 (`application.python.supported`) | — | system |
| Python modules | `numpy`, `capstone`, `unicorn` (versions not recorded) | `pip install unicorn capstone` | — |
| gcc (MSYS2 mingw64) | version not recorded | — | for the [compiler check of the tree](pipeline.md) |
| OpenSSH (`ssh`, `scp`) | — | — | controlling the server run |

`<home>` is the working folder of the EX MCU run (by default `%USERPROFILE%\z50-ghidra`),
`<toolchain>` is the toolchain folder (`toolchain\reverse` inside the repository or the
`Z50_REVERSE` variable).

**Sizes and SHA-256 of the downloaded archives were not recorded**: the `fetch.log`
journal contains only the addresses, and the script deletes the archives after unpacking.
Before repeating the installation, verify the checksums on the release pages (Ghidra
publishes SHA-256 in the release notes; Adoptium serves a checksum file next to the
archive).

### 1.2 Installation scripts

| Script | What it does |
|---|---|
| [scripts/fetch_ghidra.ps1](../scripts/fetch_ghidra.ps1) | Windows: downloads Temurin JDK 25 (zip) and Ghidra 12.2 PUBLIC through the GitHub API, unpacks them into `<dest>\jdk` and `<dest>\ghidra`; the target folder is the `-dest` parameter (by default `toolchain\reverse` inside the repository). Does not download again when the folders exist |
| [scripts/local/fetch.ps1](../scripts/local/fetch.ps1) | The variant that installed the machine of the EX MCU run (2026-11-30): the same plus TLS 1.2, silent progress and printing the asset address; default folder `%USERPROFILE%\z50-ghidra` |
| [scripts/server/run.sh](../scripts/server/run.sh) | Linux server: the same JDK (tar.gz) and Ghidra (the address is resolved by [`ghidra_url.py`](../scripts/server/ghidra_url.py)) into `/opt/z50` |

Ghidra itself and the JDK are not part of the repository — only the installation recipe.

### 1.3 Layout of the run folder

| Where | What |
|---|---|
| `<home>\ghidra\`, `<home>\jdk\` | installation |
| `<home>\proj\exm.gpr` + `<home>\proj\exm.rep\` | Ghidra project (`analyzeHeadless <project folder> <project name>`); the project folder **must exist before the run** |
| `<home>\out\functions.jsonl`, `<home>\out\c\<first 4 hex digits of the address>\` | export of the local variant of `Z50FullExport.java` |
| `%USERPROFILE%\AppData\Roaming\ghidra\ghidra_12.2_PUBLIC\` | Ghidra settings and `application.log` |
| `%USERPROFILE%\AppData\Local\ghidra\packed-db-cache` | packed database cache |

## 2. Recipe A — EX MCU (Cortex-M4), locally, 2026-11-30

Image: the EX MCU module of the C2.60 firmware (512 KiB, Cortex-M4; SP=`0x20000C08`,
reset=`0x080002B5`, i.e. the entry `0x080002B4` in Thumb). The module is known as
`ex1630_021000.bi`; the run used a file `ex1630.bi` of 524,290 bytes (512 KiB plus 2
bytes).

The complete command line ([scripts/local/run.bat](../scripts/local/run.bat); the scripts
are described in [scripts/local/README.md](../scripts/local/README.md)):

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

| Option | Meaning |
|---|---|
| `<home>\proj exm` | project folder and project name |
| `-loader BinaryLoader` | raw binary file without headers |
| `-loader-baseAddr 0x08000000` | flash memory base of the Cortex-M4 |
| `-processor ARM:LE:32:Cortex` | language ID, **capital C**; the journal says `Using Language/Compiler: ARM:LE:32:Cortex:default`. Also available were v4, v4t, v5, v5t, v6, v7, v8, v8-m, v8T |
| `-analysisTimeoutPerFile 1800` | auto-analysis limit of 30 minutes per file |
| `-scriptPath <home>` | folder with the scripts (in the repository it is [`scripts/local/`](../scripts/local/)) |
| `-preScript SeedPre.java` | before analysis: disassembles and declares a function at every Thumb prologue `push {…,lr}` (halfword `0xB5xx`, or `0x2DE9` with bit 8 set in the next halfword) and the vector table handlers 0…7 (`vector_N`) |
| `-postScript Z50FullExport.java <home>\out 6` | after analysis: parallel decompilation with 6 threads, writes `functions.jsonl` and `c/` |

What came out (from `headless.log` and from the export `index/functions-exm.jsonl`, whose
format is described in [INDEX-FORMAT.md](../index/INDEX-FORMAT.md)):

| Measure | Value |
|---|---|
| `SeedPre` seed | 874 functions created |
| Auto-analysis | **21 s** in total (ARM Constant Reference Analyzer 5.2 s, Decompiler Switch Analysis 8.0 s, Stack 4.0 s); headless start-up 5.9 s |
| Export | **1,664 functions**, 6 threads, `GHIDRA_EXIT 0` |
| Decompiled | 1,662; failures — `FUN_08041b10` (180 bytes) and `FUN_08041a9c` (830 bytes) |
| Names | 1,601 `FUN_…`, 57 `thunk_…` (thunks to functions in RAM `0x2003xxxx`), 6 `vector_N` |
| Entry range | `0x080001c4`…`0x08043064` |
| `c/` folders | `0800` — 118, `0802` — 816, `0803` — 677, `0804` — 53 files |

The journal has dozens of warnings `pcode error … Unable to resolve constructor` and
`Could not follow disassembly flow into non-existing memory at 2003cb54` — these are
references to code and data in RAM (`0x2003xxxx`) that are not present in the flash image.

## 3. Recipe B — main EG module (ARMv7, base `0x10020000`)

The whole module — 47,052 functions — was run in two ways.

### 3.1 Server run (2026-11-01)

```text
analyzeHeadless /opt/z50/projects <project>
  -import <EG.bin> -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0x10020000
  -scriptPath /opt/z50/scripts [-noanalysis]
  -preScript Z50FullSeed.java <work> <entries.tsv>
  -postScript Z50FullExport.java <work> <threads>
  -analysisTimeoutPerFile 86400 -max-cpu <nproc> -log headless.log -scriptlog script.log
```

`bash run.sh <EG.bin> [threads] [full|quick]` assembles it: `full` — with auto-analysis,
`quick` — with `-noanalysis` (import, seed and export only). The heap is set by the
`GHIDRA_HEADLESS_MAXMEM` variable (128G on the server), threads default to `nproc − 8`.
Details and results are in [server-run.md](server-run.md).

### 3.2 Local typed re-export (2026-11-07…11-11)

The script [scripts/reexport_typed.py](../scripts/reexport_typed.py) does the same on a
working machine, but with types, names and signature agreement. It builds the seeds itself
and calls Ghidra twice:

```text
analyzeHeadless.bat <work>\projects z50typed
  -import <z50-eg-stock.bin> -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0x10020000
  -preScript Z50FullSeed.java <work> <work>\entries.fixed.tsv <build>\arm_entries.txt
  -preScript Z50TypeSeed.java <build>\type_seed.json
  -preScript Z50ParamIdOn.java
  -scriptPath scripts/local

analyzeHeadless.bat <work>\projects z50typed -process z50-eg-stock.bin -noanalysis
  [-postScript Z50VarArgs.java <build>\varargs.tsv]
  -postScript Z50FullExport.java <work>\export <threads>
  -scriptPath scripts/local
```

| Step | What it does |
|---|---|
| [`eg_atlas.py`](../scripts/eg_atlas.py) → `make_entries.py` | list of Thumb entries of the atlas (`entries.tsv`: address, prologue, number of callers, module label) |
| `fix_entries.py` | finds entries compiled as ARM (`push {…,lr}` = `E92Dxxxx`) → `build/arm_entries.txt` |
| [`gen_type_seed.py`](../scripts/gen_type_seed.py) | `type_seed.json`: names, `tk_*` signatures, structures, ARM entries; also `firmware/include/tk_defs.h` |
| `Z50FullSeed.java` (the variant from [`scripts/local/`](../scripts/local/), with a third argument) | scatter-RAM blocks; disassembles ARM entries in ARM mode **before** the Thumb entries; skips atlas Thumb entries that lie inside ARM code |
| [`Z50TypeSeed.java`](../scripts/local/Z50TypeSeed.java) | names and types before analysis |
| [`Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java) | switches on the Decompiler Parameter ID analyzer |
| [`Z50VarArgs.java`](../scripts/local/Z50VarArgs.java) | marks printf-like functions as variadic |
| `Z50FullExport.java` (local variant) | parallel decompilation |

Environment: `JAVA_HOME`, `PATH`, `GHIDRA_HEADLESS_MAXMEM=13G`, `TEMP`/`TMP` and
`GHIDRA_HEADLESS_JAVA_OPTIONS` (`-Dapplication.cachedir`, `-Dapplication.settingsdir`,
`-Djava.io.tmpdir`) — everything in `<work>` (`Z50_GHIDRA_WORK`, by default
`%USERPROFILE%\z50-ghidra\typed`), i.e. on a local disk.

Measurements (8 threads, 19.7 GB RAM): analysis ~50–65 minutes, export ~40–60 minutes.
First typed run (2026-11-07, without Parameter ID): analysis 616 s, seed of 31,327 entries
→ 31,160 functions, export of 47,065 functions, import into the tree 427.9 s (125 modules).
Run2: analysis 3014 s, of which Decompiler Parameter ID 2034 s. Run3b: analysis 3990 s,
export of 47,791 functions. The full history is in the archival note
[typing-b1.md](references/typing-b1.md).

## 4. Recipe C — ARM926 co-processor (base `0xc1000000`), 2026-11-09

The blob `0x119ec030…0x11c32ef0` of the EG image (length is the word at `0x11c32ef0`,
`0x246ec0`) is the firmware of the second processor, ARM926EJ-S, linked for `0xc1000000`;
the main CPU only copies it, in task `0x102f9874` [STATIC]. Therefore the blob is analysed
as a separate Ghidra program at its own addresses.

```text
prep_arm926.py <stock.bin> <entries.tsv> <work>      -> arm926.bin, arm.txt, thumb.txt, varargs.tsv

analyzeHeadless.bat <work>\project-v8 z50arm926v8
  -import <work>\arm926.bin -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0xc1000000
  -scriptPath scripts/local
  -preScript Z50Arm926Seed.java <work> <work>\thumb.txt <work>\arm.txt
  -preScript Z50ParamIdOn.java
  -postScript Z50VarArgs.java <work>\varargs.tsv
  -postScript Z50FullExport.java <work>\export-v8 8
  -log <work>\headless-v8.log -scriptlog <work>\script-v8.log
```

The complete command line is [scripts/local/run_arm926_ghidra.cmd](../scripts/local/run_arm926_ghidra.cmd)
(`GHIDRA_HEADLESS_MAXMEM=12G`, 8 threads, JDK `25.0.5+8`). The entries are recalculated
into ARM926 addresses by the formula `link = addr − 0x119ec030 + 0xc1000000`; ARM entries
(vectors and `E92D` prologues) are disassembled first. The tree is built by
`import_ghidra.py --target arm926 --export-dir <work>\export-v8`. The run time was not
recorded.

## 5. Mistakes already paid for

1. `cortex` in lower case in `-processor` is rejected; only `ARM:LE:32:Cortex`.
2. The project folder must exist before the run — `analyzeHeadless` does not create it.
3. The default analysis heap of 2 GB → garbage-collection livelock on 47k functions.
   `analyzeHeadless` ignores `MAXMEM`; only `GHIDRA_HEADLESS_MAXMEM` helps.
4. Ghidra 12.2 requires JDK 25 (`application.java.min=25`).
5. On the rented machine ports 8080 (Jupyter) and 9119 (the hoster's service) are taken —
   the status page was raised on 1111.
6. The Ghidra project, cache and temporary files must live on a local disk, outside
   network folders and outside `AppData`: from a packaged application (MSIX) writes to
   `AppData` are virtualised, and OSGi Felix fails with "The data file must be inside the
   data dir".
7. Ghidra returns 0 even when a script fails, and sometimes 1 on a successful export —
   success is determined by markers in the journal (`export done:`, `Import succeeded`).
8. The T mode (Thumb/ARM) cannot be changed after disassembly: the `ContextChangeException`
   is swallowed and the entry keeps its previous mode. Therefore ARM entries are seeded
   before Thumb entries.
9. Without the Decompiler Parameter ID analyzer the number of arguments of a function
   differed between its definition and its call sites — about three quarters of the
   compile errors of the tree.
10. For ARM926 the language `ARM:LE:32:v5t` hangs on the Thumb-2 payload (BCM43455); v7 is used.
11. The linear disassembler renders literal pools as instructions — exclude such regions
    when reconciling with the decompile (example: +0x2E…+0x37 in Z50 `0x102AAC10`).
12. Image scans — run in both halfword orders (see [how-it-was-found.md](how-it-was-found.md), section 5.3).

## Related documents

[pipeline.md](pipeline.md) · [server-run.md](server-run.md) ·
[dependencies.md](dependencies.md) · [how-it-was-found.md](how-it-was-found.md) ·
[typing-b1.md](references/typing-b1.md) · [ghidra-server.md](references/ghidra-server.md)

## Provenance

workspace: C:\tmp\z50-ghidra\ (local only) (fetch.ps1, fetch.log, run.bat, headless.log, jdk\release, ghidra\Ghidra\application.properties), 2026-11-30
workspace: [`firewere\tools\reexport_typed.py`](../scripts/reexport_typed.py), [`firewere\tools\ghidra-server\Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java), [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), 2026-11-07…2026-11-11
workspace: [`firewere\tools\arm926\run_arm926_ghidra.cmd`](../scripts/local/run_arm926_ghidra.cmd), [`firewere\tools\arm926\prep_arm926.py`](../scripts/local/prep_arm926.py), 2026-11-09
workspace: [`git\src\tools\ghidra-server\run.sh`](../scripts/server/run.sh), [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
