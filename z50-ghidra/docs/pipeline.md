# Pipeline: from the image to the decompile tree and INDEX.csv

[Русская версия](pipeline.ru.md)

The road from the decrypted image to what this repository contains has five stages. Each
stage is described below: which scripts perform it, what is fed in, what comes out, in
which format and how long it takes.

```text
decrypted image (EG / EX MCU / ARM926 blob)
  | 1. eg_atlas.py ------------> SQLite atlas (candidate entries, calls, literals, strings)
  |    make_entries.py --------> entries.tsv (seed)
  v 2. analyzeHeadless: Z50*Seed -> auto-analysis -> Z50FullExport
     functions.jsonl + c/<aaaa>/<aaaaaaaa>_<name>.c   (+ refs.jsonl, strings.jsonl on the server)
  v 3. import_ghidra.py -------> firmware/auto/<module>/*.c, protos/, _MODULE.md, INDEX.csv
  |    fix_thunk_protos.py, apply_callgraph.py
  v 4. build_symbols.py -------> symbols/symbols.json (names and evidence classes)
  v 5. check_tree.py, cc_check.py, arity_report.py --> tree verification
```

## 1. Ghidra export (Java scripts)

All Java scripts extend `GhidraScript` and receive their arguments through
`getScriptArgs()`. How they are started is described in [ghidra-setup.md](ghidra-setup.md).

### 1.1 Scripts

| Script | When | Arguments | Result |
|---|---|---|---|
| [`SeedPre.java`](../scripts/local/SeedPre.java) ([scripts/local](../scripts/local/README.md)) | before analysis, EX MCU | — | functions at Thumb prologues and vector handlers |
| `Z50FullSeed.java` ([scripts/server](../scripts/server/README.md)) | before analysis, EG | `<work> <entries.tsv>` | scatter-RAM blocks (image rows `0x14000/0x14010/0x14020`: source, destination, size, tag `0x1002006c`), Thumb mode and module labels for ~31k entries, disassembly, function creation; writes `phase.txt` |
| `Z50FullSeed.java` ([scripts/local](../scripts/local/README.md)) | before analysis, EG (typed run) | `<work> <entries.tsv> <arm_entries.txt>` | the same, but ARM entries are disassembled in ARM mode first; Thumb entries inside ARM code are skipped |
| [`Z50Arm926Seed.java`](../scripts/local/Z50Arm926Seed.java) | before analysis, ARM926 | `<work> <thumb.txt> <arm.txt>` | ARM entries, then Thumb entries |
| [`Z50TypeSeed.java`](../scripts/local/Z50TypeSeed.java) | before/after analysis | `<type_seed.json>` | names (`USER_DEFINED`), `tk_*` signatures, structures, ARM mode |
| [`Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java) | before analysis | — | switches on Decompiler Parameter ID |
| [`Z50VarArgs.java`](../scripts/local/Z50VarArgs.java) | before export | `<varargs.tsv>` | `named × undefined4 + …` for printf-like functions |
| `Z50FullExport.java` | after analysis | `<outdir> <threads>` — server variant; `<work> <threads>` — local | parallel decompilation, `functions.jsonl`, `c/` |
| [`Z50MmioFlow.java`](../scripts/server/Z50MmioFlow.java) | after analysis, server | `<work> <threads>` | `mmio_flow.jsonl` |

### 1.2 Two variants of `Z50FullExport.java`

Both are in the repository and carry the same name (Ghidra looks the script up by its
class name); they differ by folder and content.

| | [`scripts/server/Z50FullExport.java`](../scripts/server/Z50FullExport.java) | [`scripts/local/Z50FullExport.java`](../scripts/local/Z50FullExport.java) |
|---|---|---|
| First argument | work folder, output in `<work>/export/` | output folder directly |
| Signature | `getPrototypeString()` — e.g. `undefined __stdcall FUN_x(int param_1, …)` | `getSignature(false).toString()` |
| C file header | `/* Reconstructed by Ghidra from Z50 EG; not Nikon source. */` | none |
| Decompile limit | 120 s per function | 60 s, `setMaxInstructions(200000)` |
| Indexes | `functions.jsonl`, `refs.jsonl`, `strings.jsonl` | `functions.jsonl` only |
| Progress | `status.json`, `phase.txt` every 500 functions | journal print every 5000 functions |
| Record order | by entry address | by completion (unsorted) |

### 1.3 Format of `functions.jsonl`

One JSON record per line, all addresses are **decimal** numbers (convert to base 16 and add
`0x` to get the habitual hex form).

| Field | Type | Meaning |
|---|---|---|
| `entry` | integer | function entry address (without the Thumb bit) |
| `name` | string | `FUN_<addr8>`, `thunk_FUN_<addr8>` or a name from the seed/RTTI |
| `size` | integer | size of the function body in bytes |
| `ok` | bool | decompilation completed |
| `callees` | array of integers | entries of the called functions |
| `callers` | array of integers | entries of the calling functions |
| `signature` | string | signature from the Ghidra database |

A real record from [index/functions-exm.jsonl](../index/README.md) (EX MCU):
`entry` 134218506 = `0x0800030a`, one caller 134221464 = `0x08000e98`:

```json
{"entry":134218506,"name":"thunk_EXT_FUN_2003d0c4","size":10,"ok":true,"callees":[],"callers":[134221464],"signature":"undefined thunk_EXT_FUN_2003d0c4(void)"}
```

The C file of each function: `c/<first 4 hex digits of the address>/<8 digits of the address>_<name>.c`,
every character of the name outside `[A-Za-z0-9_]` is replaced by `_`.

### 1.4 Other export files (server variant)

| File | Record | How many (full run of 2026-11-01) |
|---|---|---|
| `refs.jsonl` | `{"func":<entry>,"from":<address>,"to":<address>,"type":"<reference type>"}` — only data references from the body of each function | 393,382 lines |
| `strings.jsonl` | `{"addr":<address>,"text":"…"}` — strings recognised by Ghidra | 10,925 lines |
| `status.json` | `{"phase":"decompile","done":N,"total":N,"failed":N,"per_sec":x,"eta_min":x}`, at the end `{"phase":"complete",…,"minutes":x}` | — |
| `phase.txt` | three lines: phase, explanation, time in ms | phases `seed → analysis → export → index → complete` |
| `mmio_flow.jsonl` | `{"func":"1002012c","at":"1002013c","addr":"c:4266000","addr_const":"4266000","value":"INT_AND(g:4266000,c:fffffffc)","value_const":null,"size":4}` | 40,409 records from 1,049 functions |

`mmio_flow.jsonl` collects every memory STORE, or write to a fixed global variable, whose
address is a constant from MMIO-like ranges (`0x04000000–0x04ffffff`,
`0x20000000–0x2fffffff`), or whose value derives from one of the watched tables
(`0x1136b184`, `0x113691e0`, `0x1136e4dc`, `0x106459cc`). Value descriptions: `c:<hex>` —
constant, `g:<addr>` — global read, `p<N>` — parameter, `phi`, `call:<address>`, `?`.
Bases assembled at run time stay `unknown`.

## 2. `import_ghidra.py`: the tree by modules

[scripts/import_ghidra.py](../scripts/import_ghidra.py) reads the export (the source is
not copied) and writes, relative to the repository root:

| Output | Content |
|---|---|
| `firmware/auto/<module>/<addr8>_<name>.c` | one function per file: renames from the symbol map + a header with the evidence class |
| `firmware/protos/<module>/protos.h`, `all_protos.h` | prototypes for the syntax check |
| `firmware/auto/<module>/_MODULE.md` | module table of contents: address, name, evidence, origin, size, callers, signature |
| `firmware/INDEX.csv` | the index; the published copy is [index/INDEX.csv](../index/INDEX-FORMAT.md) |

File header (example; the values are taken from the `INDEX.csv` row of `file_write`):

```c
/*
 * Reconstruction project — Nikon Z50 C2.60 (decoded EG, base 0x10020000, sha256 57e834fa...)
 * Auto-imported from Ghidra decompilation; NOT Nikon source.
 * Address:   0x102924fa (size 0x2e)
 * Module:    lib/fileapi
 * Name:      file_write [S] (verified)
 * Signature: undefined __stdcall file_write(...)
 * Callees:   2   Callers: 25
 * Source:    <export>/c/1029/102924fa_FUN_102924fa.c
 */
```

Options: `--limit N` (first N functions), `--module X` (only modules containing X),
`--fresh` (delete the tree before generating), `--export-dir DIR`, `--target arm926`
(tree `firmware/auto-arm926`, `protos-arm926`, `INDEX-arm926.csv`; maps —
`symbols-arm926.json`, `modules-arm926.json`).

What it does with functions:

- for the main CPU it skips the ARM926 blob range `0x119ec030…0x11c32ef0`; outside the
  code area (`0x10020000…0x10560000` and scatter-RAM from `0xc0000000`) it keeps only the
  functions reachable by calls from the code (the rest are Ghidra artefacts in data);
- renames `FUN_`, `DAT_`, `PTR_`, `UNK_`, `thunk_FUN_` using `symbols/symbols.json`;
  replaces C keyword names (from RTTI) with safe ones; flattens `switchD_X::caseD_Y`;
- thunks get the unique name `thunk_<own address>_<target>`;
- the prototype is taken from the function definition in the text, not from the raw
  signature; an unknown return (`undefined`) is declared `undefined4`;
- at the end it calls `fix_thunk_protos.py` (thunk prototypes from definitions) and, when
  `build/callgraph.json` exists, `apply_callgraph.py`.

The module is determined by address: first **micro-ranges** (`symbols/modules.json`, 51
entries — exact zones from verified sessions), then the **prefix** of the top 16 bits (96
entries), otherwise `modules/gen/0xXXXX`. Time: 47,065 entries in 427.9 s (125 modules).

## 3. INDEX.csv: how to look an address up

The format is described in [index/INDEX-FORMAT.md](../index/INDEX-FORMAT.md). In short:
51,615 rows, 13 columns, all addresses are hex without `0x`, without the Thumb bit.

1. Remove the Thumb bit: `0x1041ce21` → `1041ce20`.
2. Find the row starting with that address: `grep '^1041ce20,' INDEX.csv` or
   `Select-String INDEX.csv -Pattern '^1041ce20,'`.
3. When there is no row — Ghidra did not create a function there; look at the nearest
   following addresses (for `0x1041ce20` these are `1041ce22` and `1041ce24`).
4. The lists of callers/callees are not stored in the index — only the counts (`callers`,
   `callees` from the export and `callers_resolved`, `callees_resolved` from the call
   graph). The addresses themselves come from `functions.jsonl` of the export, from
   `build/callgraph.json` or from the atlas (`eg_query.py callers`, see
   [dependencies.md](dependencies.md)).

**Addresses are looked up in INDEX.csv, never by a recursive grep over the tree of 47
thousand files.** Grepping such a tree on a network drive is slow and pointless: module,
size, signature and call-graph degrees are already in the index.

## 4. The symbol map

| Step | Script | What it does |
|---|---|---|
| 1 | — | [`symbols/verified.json`](../symbols/verified.json): hand-made labels with an evidence class (416 functions, 22 RAM objects, 36 registers, 15 messages, 3 PTP operations) |
| 2 | [scripts/build_symbols.py](../scripts/build_symbols.py) | verified → RTTI names from the export → meanings from the emulator atlas → svc wrappers; result [`symbols/symbols.json`](../symbols/symbols.json) (3,147 entries) |
| 3 | [scripts/merge_atlas_symbols.py](../scripts/merge_atlas_symbols.py) | merges verified atlas labels and the T-Kernel ABI into [`verified.json`](../symbols/verified.json) (existing entries are not overwritten) |
| 4 | [scripts/name_tkernel_svcs.py](../scripts/name_tkernel_svcs.py) | names of the kernel `svc` wrappers by the "−6" rule (`--dry-run` to preview) |
| 5 | [scripts/tk_svc_map.py](../scripts/tk_svc_map.py) | `<eg.bin> <T-Kernel headers> <kernel sources> <out.md>`: wrapper map from a binary scan and the official headers |

Priority: `verified` is never overridden; then `rtti`, `manual`, `cam-api`, `cam-main`,
`svc-wrapper`. Run `python scripts/build_symbols.py`, then `import_ghidra.py` — without
this the tree gets no renames.

## 5. Tree verification

| Script | What it checks |
|---|---|
| [scripts/check_tree.py](../scripts/check_tree.py) | structure: `Reconstruction project` header, brace balance, non-empty file (`--jobs N`) |
| [scripts/cc_check.py](../scripts/cc_check.py) | compiles a sample of N files with gcc `-fsyntax-only` (gnu89) with `all_protos.h` and data declarations; modes `strict` / `relaxed` |
| [scripts/cc_error_audit.py](../scripts/cc_error_audit.py) | the same with error classification (`--n 500 --seed 42`) |
| [scripts/cc_perfile.py](../scripts/cc_perfile.py) | per-file result |
| [scripts/arity_report.py](../scripts/arity_report.py) | argument count of the definition against all call sites |
| [scripts/detect_varargs.py](../scripts/detect_varargs.py) | printf-like functions → `build/varargs.tsv` (28 found) |
| [scripts/gen_data_protos.py](../scripts/gen_data_protos.py) | extern declarations of data (`data_decls.h`, `build/data_decls.json`) |
| [scripts/proto_consensus.py](../scripts/proto_consensus.py), [scripts/proto_sync_defs.py](../scripts/proto_sync_defs.py) | reconciling prototypes with definitions (`--apply`) |
| [scripts/src_check.py](../scripts/src_check.py) | compilation of the curated modules in `firmware/src` |
| [scripts/stats.py](../scripts/stats.py) | statistics of [`INDEX.csv`](../index/INDEX.csv) |

The strict metric = the file compiles together with all prototypes and declarations. It
is a measure of the syntactic integrity of the decompile, not of link readiness. History:
52.2 % (2026-11-07) → 55.2 % (the `code` type) → 92.6 % (Parameter ID and generator fixes)
→ 94.6 % after the ARM926 extraction; arity mismatches — 0 of 186,466 call sites. The
Ghidra type header used by the check is [scripts/ghidra_types.h](../scripts/ghidra_types.h)
(it goes into `firmware/include/`).

## 6. The call graph

[scripts/repair_callgraph.py](../scripts/repair_callgraph.py) (`--no-docs` — without
documents) merges three edge sources into `build/callgraph.json` (191,725 edges, ~20 MB —
not part of the repository) with a trust class:

| Class | Source |
|---|---|
| `static` | direct `bl`/`blx` (atlas + `callees` of the Ghidra export) |
| `tail` | `b.w` to the entry of another function (tail call) |
| `fp` | function address taken as data (literal, `adr`) — a **candidate** for an indirect call, not a call |
| `irq` | `tk_def_int` (`0x10036000`) with a handler literal next to the call site |
| `runtime` | session and camera facts not derivable statically |

By-products: the task table (`tk_cre_tsk`/`tk_sta_tsk` → task entry) and the message
catalogue (constants `0x41xxxxxx` with senders and waiters).
[scripts/apply_callgraph.py](../scripts/apply_callgraph.py) grafts the graph into the tree
without a re-import: the "Calls (callgraph)" section in every `_MODULE.md` and the
`callers_resolved` / `callees_resolved` columns in `INDEX.csv`.

## 7. Finding missed entries

| Script | Arguments | What it does |
|---|---|---|
| [scripts/gap_entries_scan.py](../scripts/gap_entries_scan.py) | `<eg.bin> <INDEX.csv> <out.tsv>` | looks for Thumb function starts in the gaps between tree functions (`0x10020000…0x10560000`): an instruction right after a terminator (`bx lr`, `pop {..pc}`, `b`, `ldr pc`, literal pool) that is a `push {..lr}` prologue or is referenced (pointer `addr|1` or a Thumb `BL`) |
| [scripts/gap_entries_filter.py](../scripts/gap_entries_filter.py) | `<eg.bin> <gap.tsv> <out.tsv>` | drops candidates that look like ASCII text and those where the linear decode does not reach a terminator within `0x400` bytes |
| [scripts/local/cam_missing_entries.py](../scripts/local/README.md) | — | main CPU entries that call `Arm926Cam_*`, by the nearest prologue → [`symbols/main-extra-entries.txt`](../symbols/main-extra-entries.txt) |

The found entries are added to `entries.tsv` before the next Ghidra run.

## 8. Targeted dissection: `Z50Export.java` and `Z50Inspect.java`

When not all 47 thousand functions are needed but a few specific ones, the scripts from
[scripts/targeted](../scripts/targeted/README.md) are used.

- `Z50Export.java <outdir> <marker>`: 20 named entries of the video recording path (from
  `quality_property_callback` `0x1014cdb6` to `memcpy_arm` `0x10172fb4`), the structures
  `Z50RecorderConfig` and `Z50StartState`, scatter-RAM and BSS blocks; per entry —
  `<addr8>_<name>.c` and `.txt` (Callers, Callees, Instructions), plus a summary `INDEX.md`.
- `Z50Inspect.java <outdir> <marker> <targets.txt>`: the target list `0xADDR|1 label`
  (bit 0 — Thumb); per target — `.c`, `.txt` with the disassembly and `calls.tsv`
  (`function callsite kind target_or_expression`, kind being `CALL`, `CALLIND`,
  `BRANCHIND`) — a direct call map of the chosen function, indirect calls included.

## 9. Order of runs

Local typed path (steps 2–3 are done by `reexport_typed.py` itself: it builds `entries.tsv`,
runs `fix_entries.py` and `gen_type_seed.py`, calls Ghidra twice, then
`import_ghidra.py --fresh`):

```bash
python scripts/eg_atlas.py --firmware <EG.bin>          # 1. atlas (numpy)
python scripts/build_symbols.py                         # 4. symbols.json: names and types go into type_seed.json
python scripts/reexport_typed.py --threads 8            # 2-3. seeds, Ghidra, tree + INDEX.csv
python scripts/repair_callgraph.py --no-docs            # 6. build/callgraph.json
python scripts/apply_callgraph.py                       #    callers_resolved / callees_resolved columns
python scripts/check_tree.py                            # 5. structure
python scripts/gen_data_protos.py && python scripts/cc_error_audit.py --n 500
```

Server path: `bash scripts/server/run.sh <EG.bin> [threads] [full|quick]`, then
`python scripts/import_ghidra.py --fresh --export-dir <work>/export`.

## Related documents

[ghidra-setup.md](ghidra-setup.md) · [server-run.md](server-run.md) ·
[dependencies.md](dependencies.md) · [how-it-was-found.md](how-it-was-found.md) ·
[typing-b1.md](references/typing-b1.md)

## Provenance

workspace: [`firewere\tools\import_ghidra.py`](../scripts/import_ghidra.py), build_symbols.py, check_tree.py, apply_callgraph.py, repair_callgraph.py, gen_data_protos.py, gap_entries_scan.py, gap_entries_filter.py, Makefile, 2026-11-07…2026-11-12
workspace: firewere\build\import-typed-final.log (local only), ghidra-typed\entries.tsv, cccheck_typed.log, 2026-11-07
workspace: [`git\src\tools\ghidra-server\Z50FullExport.java`](../scripts/server/Z50FullExport.java), Z50MmioFlow.java; emulator\docs\server-research\mmio_flow.jsonl, 2026-11-05
workspace: [`git\src\tools\ghidra\Z50Export.java`](../scripts/targeted/Z50Export.java), Z50Inspect.java, *-targets.txt; [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, 2026-11-05
workspace: [`firewere\docs\AI-NAVIGATION-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, TYPING-B1-RU.md, 2026-11-09
