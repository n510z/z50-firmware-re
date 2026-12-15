# Dependencies: tools, call maps, key functions

[Русская версия](dependencies.ru.md)

This page answers three questions. What has to be installed for the repository scripts to
work. How to find out, for a function address, who calls it, whom it calls and who
references an address or a constant. Which firmware functions are used by the other
repositories of the collection and where that knowledge comes from. Everything is given
to the extent it is recorded in the scripts, journals and documents; what was not recorded
is marked as such.

## 1. Tool dependencies

### 1.1 What has to be installed

| Component | Version used in the work | Where to get it | SHA-256 | Required for |
|---|---|---|---|---|
| Ghidra | 12.2 PUBLIC, build 2026-10-16 (`application.version=12.2`, `application.java.min=25`, revision `8ca9077040cc…`) | `https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip` (resolved by [`ghidra_url.py`](../scripts/server/ghidra_url.py)) | not recorded | all Java scripts; installed by [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`fetch.ps1`](../scripts/local/fetch.ps1), [`run.sh`](../scripts/server/run.sh) |
| JDK | Eclipse Temurin 25: `25.0.5.1+2-LTS` (Windows x64, 2026-11-17), `25.0.5+8` (second machine), Linux x64 (server, build not recorded) | `https://api.adoptium.net/v3/binary/latest/25/ga/<os>/<arch>/jdk/hotspot/normal/eclipse` | not recorded | Ghidra 12.2 (`application.java.min=25`) |
| Python | 3.12 on the machine of the local run; Ghidra 12.2 declares support for 3.9–3.15 | `https://www.python.org/` | — | all Python scripts (standard library only, apart from what is listed below) |
| numpy | version not recorded | `https://numpy.org/` | — | [`eg_atlas.py`](../scripts/eg_atlas.py) |
| capstone | version not recorded | `https://www.capstone-engine.org/` | — | [`server/match.py`](../scripts/server/match.py), [`eg_query.py`](../scripts/eg_query.py) (command `dis`), [`gap_entries_scan.py`](../scripts/gap_entries_scan.py), [`gap_entries_filter.py`](../scripts/gap_entries_filter.py), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) |
| unicorn | version not recorded | `https://www.unicorn-engine.org/` | — | [`server/diffexec.py`](../scripts/server/diffexec.py); on the server installed as `pip install unicorn capstone` |
| gcc (MSYS2 mingw64, host x86_64) | version not recorded | `https://www.msys2.org/` | — | [`cc_check.py`](../scripts/cc_check.py), [`cc_error_audit.py`](../scripts/cc_error_audit.py), [`cc_perfile.py`](../scripts/cc_perfile.py), [`src_check.py`](../scripts/src_check.py) |
| PowerShell 5+ and OpenSSH (`ssh`, `scp`) | — | standard Windows components | — | [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`fetch.ps1`](../scripts/local/fetch.ps1), [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) |
| `tar`, `wget`, `unzip`, `sha256sum` | — | Ubuntu 24.04 | — | [`server/run.sh`](../scripts/server/run.sh), [`server/all.sh`](../scripts/server/all.sh) |

GNU ARM Embedded (`arm-none-eabi-`) and QEMU were used in the work (building the curated
modules, running builds), but no script of this repository requires them.

### 1.2 Environment variables

| Variable | Read by | Meaning |
|---|---|---|
| `Z50_REVERSE` | [`reexport_typed.py`](../scripts/reexport_typed.py) | toolchain folder with `ghidra*` and `jdk*` (otherwise `toolchain/reverse` inside the repository) |
| `Z50_GHIDRA_WORK` | [`reexport_typed.py`](../scripts/reexport_typed.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py) | local Ghidra working folder (project, cache, export); by default `%USERPROFILE%\z50-ghidra` |
| `Z50_GHIDRA_EXPORT` | [`import_ghidra.py`](../scripts/import_ghidra.py), [`build_symbols.py`](../scripts/build_symbols.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py) | export folder `functions.jsonl` + `c/` (otherwise `build/ghidra-typed/export`) |
| `Z50_ATLAS_DB` | [`reexport_typed.py`](../scripts/reexport_typed.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py), [`ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | SQLite atlas database |
| `Z50_EMU_ROOT` | [`paths.py`](../scripts/paths.py) | root of the emulator workspace (stock image, atlas, `python-libs`, toolchain); otherwise the sibling folder `../emulator` |
| `Z50_MSYS_BIN`, `Z50_MSYS_SYSTEM` | [`paths.py`](../scripts/paths.py) | `bin` folder with `gcc.exe` |
| `Z50_GCC` | [`cc_check.py`](../scripts/cc_check.py), [`src_check.py`](../scripts/src_check.py) | path to `gcc.exe` as the first candidate |
| `Z50_PYTHON_LIBS` | `gap_entries_*.py` | folder with the `capstone` module, when it is not installed |
| `Z50_TREE` | [`cc_check.py`](../scripts/cc_check.py), [`fix_thunk_protos.py`](../scripts/fix_thunk_protos.py), [`gen_data_protos.py`](../scripts/gen_data_protos.py), [`arity_report.py`](../scripts/arity_report.py) | `arm926` — work with the ARM926 tree |
| `Z50_PYTHON` | [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | Python interpreter for `make_entries.py` (otherwise `python` from `PATH`) |
| `DIFF_SEEDS`, `DIFF_SKIP_FUNCS`, `DIFF_OUT` | [`server/diffexec.py`](../scripts/server/diffexec.py) | number of seeds (48 by default), skipping the first N candidates to resume, result file name |
| `WORKDIR`, `ENTRIES`, `TAG`, `GHIDRA_HEADLESS_MAXMEM` | [`server/run.sh`](../scripts/server/run.sh) | work folder, entry list, name prefix, JVM heap (128G by default) |

### 1.3 Which script needs what

| Script | Besides the standard library | Inputs from the workspace |
|---|---|---|
| [`eg_atlas.py`](../scripts/eg_atlas.py) | numpy | decrypted EG image |
| [`eg_query.py`](../scripts/eg_query.py) | capstone (`dis` only) | atlas database; the image — for `dis`; `reports/z50.svd`, `reports/z50-reg-writers.json` — for `reg` (not included) |
| [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`local/fetch.ps1`](../scripts/local/fetch.ps1) | PowerShell, internet | — |
| [`reexport_typed.py`](../scripts/reexport_typed.py) | Ghidra, JDK | stock image; atlas database |
| [`import_ghidra.py`](../scripts/import_ghidra.py) | — | export; `symbols/*.json`; `firmware/include/{ghidra_types.h,tk_defs.h}`; `build/callgraph.json` when present |
| [`build_symbols.py`](../scripts/build_symbols.py) | — | [`symbols/verified.json`](../symbols/verified.json), [`symbols/modules.json`](../symbols/modules.json); export (RTTI names); when present `docs/firmware-atlas/atlas.json`, `docs/reports/tkernel-svc-wrappers.json` of the emulator workspace |
| [`gen_type_seed.py`](../scripts/gen_type_seed.py) | — | [`verified.json`](../symbols/verified.json), [`symbols.json`](../symbols/symbols.json), [`symbols/tkernel/syscall.h`](../symbols/tkernel/syscall.h); T-Kernel 2.0 headers `dbgspt.h`, `sysmgr.h`, `tmonitor.h` (**workspace-only dependency, not included**); `build/arm_entries.txt` |
| [`gen_data_protos.py`](../scripts/gen_data_protos.py) | — | tree, [`INDEX.csv`](../index/INDEX.csv), `symbols*.json`, `all_protos.h`, `firmware/include` |
| [`cc_check.py`](../scripts/cc_check.py), [`cc_error_audit.py`](../scripts/cc_error_audit.py), [`cc_perfile.py`](../scripts/cc_perfile.py), [`src_check.py`](../scripts/src_check.py) | gcc | tree, `protos/all_protos.h`, `build/data_decls*.json`, `firmware/include` |
| [`repair_callgraph.py`](../scripts/repair_callgraph.py) | — | atlas, export, [`symbols.json`](../symbols/symbols.json), [`symbols/tkernel/z50-svc.json`](../symbols/tkernel/z50-svc.json), [`INDEX.csv`](../index/INDEX.csv), tree |
| [`apply_callgraph.py`](../scripts/apply_callgraph.py), [`fix_thunk_protos.py`](../scripts/fix_thunk_protos.py), [`check_tree.py`](../scripts/check_tree.py), [`stats.py`](../scripts/stats.py), [`proto_consensus.py`](../scripts/proto_consensus.py), [`proto_sync_defs.py`](../scripts/proto_sync_defs.py), [`arity_report.py`](../scripts/arity_report.py), [`detect_varargs.py`](../scripts/detect_varargs.py) | — | tree, prototypes, [`INDEX.csv`](../index/INDEX.csv) |
| [`merge_atlas_symbols.py`](../scripts/merge_atlas_symbols.py), [`name_tkernel_svcs.py`](../scripts/name_tkernel_svcs.py) | — | [`verified.json`](../symbols/verified.json), [`symbols.json`](../symbols/symbols.json); stock image; atlas and `tkernel-abi-s27.json` of the emulator workspace; `third_party` with sources |
| [`tk_svc_map.py`](../scripts/tk_svc_map.py) | — | image, T-Kernel headers, kernel sources |
| [`gap_entries_scan.py`](../scripts/gap_entries_scan.py), [`gap_entries_filter.py`](../scripts/gap_entries_filter.py) | capstone | image, [`INDEX.csv`](../index/INDEX.csv) |
| [`local/prep_arm926.py`](../scripts/local/prep_arm926.py), [`local/fix_entries.py`](../scripts/local/fix_entries.py), `local/Z50*.java` | Ghidra, JDK | stock image, `entries.tsv`, `symbols/*-extra-entries.txt` |
| [`local/cam_missing_entries.py`](../scripts/local/cam_missing_entries.py), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) | capstone ([`ipcu_map.py`](../scripts/local/ipcu_map.py)) | image, tree, `INDEX*.csv`, `arm926.bin` |
| [`server/run.sh`](../scripts/server/run.sh), `all.sh`, [`ghidra_url.py`](../scripts/server/ghidra_url.py), `make_entries.py`, [`status_server.py`](../scripts/server/status_server.py) | Linux utilities, Python 3 | image, atlas database |
| [`server/match.py`](../scripts/server/match.py) | capstone | two images, two `functions.jsonl` exports |
| [`server/diffexec.py`](../scripts/server/diffexec.py) | unicorn | stock image, `functions.jsonl` |
| [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | PowerShell, OpenSSH | key access to the server |
| [`targeted/Z50Export.java`](../scripts/targeted/Z50Export.java), [`targeted/Z50Inspect.java`](../scripts/targeted/Z50Inspect.java) | Ghidra | image; target list `targets/*-targets.txt` |

### 1.4 Data without which the scripts do not work

| Data | Origin | In the repository |
|---|---|---|
| Decrypted EG C2.60 image (`z50-eg-stock.bin`, sha256 `57e834fa…`), EX MCU module, donor images | official Nikon packages + decryption ([container-format](../../docs/container-format.md), [xor-and-keys](../../docs/xor-and-keys.md)) | no (and never will be) |
| SQLite atlas | [`eg_atlas.py`](../scripts/eg_atlas.py) | no (built in seconds) |
| Ghidra export (`functions.jsonl`, `c/`, `refs.jsonl`, `strings.jsonl`) | Java scripts | no; for the EX MCU there is [`index/functions-exm.jsonl`](../index/functions-exm.jsonl) |
| Symbol and module maps | — | yes, [`symbols/`](../symbols/) |
| Tree index | [`import_ghidra.py`](../scripts/import_ghidra.py) | yes, [`index/INDEX.csv`](../index/INDEX.csv) |
| Target lists | — | yes, [`scripts/targeted/targets/`](../scripts/targeted/targets/) |
| T-Kernel 2.0 headers (T-License) | T-Kernel 2.0 package (TRON Forum) | partly: `symbols/tkernel/{tkernel.h,syscall.h,tkfncd.h,tdfncd.h}` |

## 2. Code dependency maps: callers, callees, xrefs

All addresses below are addresses of the stock EG C2.60 (base `0x10020000`) unless stated
otherwise.

### 2.1 Six sources and when to use which

| Question | Source | How |
|---|---|---|
| Does a function exist at the address, its module, size, signature, how many callers and callees it has | [`index/INDEX.csv`](../index/INDEX.csv) | find the row by `addr` (hex without `0x`, without the Thumb bit) — [INDEX-FORMAT](../index/INDEX-FORMAT.md) |
| The list of callers and callees (addresses) | `functions.jsonl` of the export; for the EX MCU — [`index/functions-exm.jsonl`](../index/functions-exm.jsonl) | field `callers` / `callees` (decimal entry addresses) — example below |
| Who calls whom: tree up and down | atlas | `eg_query.py callers 0xADDR -d N`, `eg_query.py callees 0xADDR -d N` (N is 2 by default) |
| Function card: entry, prologue, callers, callees, literals, constants | atlas | `eg_query.py func 0xADDR` |
| Who references an address or value (literal `ldr rX,[pc,#…]`, `adr`, `movw+movt`) | atlas | `eg_query.py xref 0xVALUE --span N`; `eg_query.py const N` — exactly equal to the constant |
| Who uses a string | atlas; `strings.jsonl` + `refs.jsonl` of the export | `eg_query.py str TEXT`; in `refs.jsonl` — records whose `to` field is the decimal string address |
| Shortest call path from A to B | atlas | `eg_query.py path 0xA 0xB -d N` |
| Disassembly with substituted literals | atlas (Capstone) | `eg_query.py dis 0xADDR -n 0x60` |
| Direct and **indirect** calls of one function | [`targeted/Z50Inspect.java`](../scripts/targeted/Z50Inspect.java) | `calls.tsv`: `CALL`, `CALLIND`, `BRANCHIND` with the target expression |
| Candidates for indirect calls (function address taken as data), tail calls, interrupt handlers | `build/callgraph.json` | edge classes `fp`, `tail`, `irq` — [pipeline.md](pipeline.md), section 6 |
| Which memory stores depend on a table field | [`server/diffexec.py`](../scripts/server/diffexec.py) | differential run in Unicorn — [server-run.md](server-run.md), section 4 |

The atlas is built like this: `python scripts/eg_atlas.py --firmware <EG.bin>` →
`reports/eg-atlas/<first 12 characters of the image sha256>.sqlite` (`57e834fac8f9.sqlite`
for the stock image) and a `.json` of the same name with metadata. Tables: `calls(site,
target, kind, func)` — `bl`/`blx`/`b.w`; `functions(addr, prologue, callers)`;
`literals(site, lit_addr, value, func)`; `adr(site, value, func)`; `imm(site, kind, value,
func)` — `movw`, `movt`, `movw+movt`; `strings(addr, text)` — ASCII ≥ 6 characters; `meta`.
Every site is attributed to the nearest preceding entry (`func`). The code region is
determined by the density of `bx lr` (at least 6 per 64 KiB block). It is an index of
candidates, not a proof: data inside code produces false hits, indirect calls are visible
only as literals.

The same query directly in SQL:

```sql
select site, func from calls where target = 0x100e271e;    -- who calls
select target, site from calls where func = 0x100e19f2;    -- whom the function calls
select site, func from literals where value = 0x1136b184;  -- who loads the table address
```

The caller list from the export in one line (addresses in the file are decimal):

```bash
python -c "import json,sys;[print(hex(r['entry']),[hex(c) for c in r['callers']],[hex(c) for c in r['callees']]) for r in map(json.loads,open(sys.argv[1],encoding='utf-8')) if r['entry']==int(sys.argv[2],16)]" index/functions-exm.jsonl 0x080002b4
```

It gives `0x80002b4 [] ['0x80002f8', '0x80037fc', '0x8000e3c', '0x80004e8']` — the reset
handler of the EX MCU (`vector_1`) is called by nobody and calls four functions.

The graph neighbourhood that `diffexec.py` takes as candidates is a ready-made example of
a traversal: 3 levels up the `callers` from 19 geometry accessors `0x101e60e4…0x101e6306`,
then 2 levels down the `callees`, code `0x10020000…0x10560000` only.

### 2.2 Rules for reading addresses

- Bit 0 is the Thumb flag. In `INDEX.csv`, `functions.jsonl` and the atlas the entry
  addresses are even; in handler tables and target lists `address|1` is written.
- In `functions.jsonl`, `refs.jsonl`, `strings.jsonl` the addresses are decimal; in
  `INDEX.csv`, `mmio_flow.jsonl` and the symbol maps — hex.
- When there is no row at the even address — Ghidra did not create a function there; look
  at the nearest following addresses. Example: the handler `0x1041ce21` — the index has
  `1041ce22` and `1041ce24`, there is no row `1041ce20`.
- The module label in `INDEX.csv` is determined by ranges and by the address prefix — it is
  a heuristic of the module map, not the name of a Nikon source file.

## 3. Key functions and who uses them

### 3.1 Functions referenced by the repositories of the collection

The "callers / callees" columns are counts from `INDEX.csv` (from the export / resolved by
the call graph).

| Address | Name | Module in INDEX | Role | Callers | Used in |
|---|---|---|---|---|---|
| `0x100e19f2` | `imp_config` [STATIC] | services/imp | `imp_config(handle, P, init, p4)`, P — 53 pointers; sets up an IMP job; size 1348; callers 4 / callees 74 | — | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.md), [lut-from-zero](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-from-zero.md) (the 10-byte entry patch) |
| `0x100e271e` | — | services/imp | loads the tone curves `0x100e271e(handle, S)`: 6 tables × 103 words → `0x20383900…0x203842b8`; size 100; callers 1 / callees 1 | `imp_config`, site `0x100e1ca4` [STATIC]; by the LUTLAB hook counters — 1053 calls per session, only 20 with tables (lut-hooks, section 4) | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.md), [lutlab-app](https://github.com/n510z/z50-open-gate/blob/main/docs/lutlab-app.md), [log-and-screen](https://github.com/n510z/z50-open-gate/blob/main/docs/log-and-screen.md), [README](https://github.com/n510z/z50-open-gate/blob/main/README.md) |
| `0x100e279a` | — | services/imp | colour block G `0x100e279a(handle, G)`: 3×3 matrix + 9 fields → `0x20380b00…0x20380b10` (unit 512); size 140; callers 1 / callees 11 | `imp_config`, site `0x100e1c9c` [STATIC]; the native function was executed in Unicorn to check the format [UNI] | the same z50-open-gate documents, [LUTLAB](https://github.com/n510z/z50-open-gate/blob/main/apps/lutlab/README.md) |
| `0x1038449a` | — | services/playback | `MENU_EVENT 0x1038449a(code)` — menu event entry; size 140; callers 4 / callees 8 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md), [qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.md) |
| `0x1041c710` | — | services/ptp | renders the current page (`0x1041e094`, objects through `PAGE_GETTER 0x1041468a`); size 970; callers 14 / callees 37 | key path: `0x1038449a` → `FUN_10384326` (mapping) → `0x1041a43c` → `0x1041cada` → `0x1041c710` [STATIC] | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md), [roadmap](https://github.com/n510z/z50-apps-menu/blob/main/docs/roadmap.md) |
| `0x1041ce21` | — | services/ptp (rows `1041ce22`, `1041ce24`) | common handler of the "open a subpage" item: record `[0x270, 0x1041ce21, 0, page_id]` | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md), [tools](https://github.com/n510z/z50-apps-menu/blob/main/docs/tools.md) (`tools/roots.py`) |
| `0x1041cb70` | — | services/ptp | `SELECT_CURRENT` — the "current value" marker; size 86; callers 278 / callees 5 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md) |
| `0x1041a9ec` | — | services/ptp | `id → row number`; takes row 0 for an unknown id; size 44; callers 256 / callees 0 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md) |
| `0x10413658` | — | services/ptp | `SET_TEXT 0x10413658(text, slot, style)` — ASCII, up to 50 bytes; with a null buffer pointer the write is silently skipped [UNI]; size 92; callers 318 / callees 3 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md), [wo-a1-early-label](https://github.com/n510z/z50-apps-menu/blob/main/docs/wo-a1-early-label.md) |
| `0x10208d02` | — | services/capture | `OPEN_MENU`; size 10; callers 0 / callees 1; not reached in QEMU [QEMU] (see the chain in 3.2) | — | [z50-apps-menu: qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.md) |

### 3.2 Chains used by the same repositories

| Chain | Links | Source |
|---|---|---|
| IMP configuration for the selected Picture Control | `imp_config 0x100e19f2(handle, P, init, p4)` → loaders: `0x100e279a` (block G, `P[0x15]`, site `0x100e1c9c`), `0x100e271e` (6 curves, `P[0x17]`, site `0x100e1ca4`), `0x10112b68` (257-point curve, `P[0x22]`), `0x10112bac` (5 gains × 129, `P[0x23…0x27]`), `0x10112bfe` (6 curves × 65, `P[0x19]`), `0x10112928` (tables 162/130, `P[0x10]`/`P[0x11]`), `FUN_101111c2` (6 step bytes) [STATIC] | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.md) section 2 |
| Loader of one curve | `0x10112a10(handle, set, channel, src)` — copy of 103 words, table base + `[handle+4]<<18`; after the hook the matrix is written by the stock loader `0x10112960` | same, sections 1 and 7 |
| Order of the video stages | linear 15-bit input → curves (`0x100e271e` → `0x20383900…`) → CSC matrix (`0x100e279a` → `0x20380b00…`) | same, section 3 |
| MENU key path | `0x101ac8ac` key worker → `0x101acb08` subscriber call → `0x10090eb6` routing the input to the application → `0x10090f0a` delivery to the application → `OPEN_MENU 0x10208d02` → `MENU_EVENT 0x1038449a`; the first four points are reached in QEMU [QEMU], the last two are not [QEMU] | [z50-apps-menu: qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.md) section 2 |
| Path from a menu event to the row handler | `0x1038449a` → `FUN_10384326` → `0x1041a43c` → `0x1041cada` → `0x1041c710` → `PAGE_GETTER 0x1041468a` → handler from the row event table; how the row number reaches the handler is not established [HYP] | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.md) section 4 |

### 3.3 What `symbols/verified.json` contains

A hand-made map of verified addresses (schema 1; the source is the reconstruction draft,
the emulator atlas and the `bzero` correction, recovered 2026-11-07). Every entry is
`[name, evidence class, note]`; the legend is in the file itself: `K` — confirmed on the
physical camera, `Q` — executed natively in QEMU, `U` — executed in Unicorn, `S` — static.

| Section | Entries | Composition |
|---|---|---|
| `functions` | 416 | `S` — 391, `Q` — 13, `U` — 9, `K` — 3 |
| `objects` | 22 | RAM objects (e.g. `0xc1d36c40` — `evflag_0x2016`, `0xc1d53788` — `evflag_disvd00`, HDMI hotplug/EDID) |
| `registers` | 36 | e.g. `0x2c000000` — `GIC` [QEMU], `0x2c0a0800` — `SENSOR_CH8_DATA` [STATIC] |
| `messages` | 15 | e.g. `0x42180802` — IMP job setup, `0x42180803` — IMP job: done |
| `ptp_ops` | 3 | `0x94FD` debug no-data, `0x94FE` debug write, `0x94FF` debug read |

Functions with classes above static:

| Class | Addresses |
|---|---|
| [CAM] | `0x101681f4` `screen_rects_calc`, `0x101683c5` `screen_rects_caller1`, `0x101683f1` `screen_rects_caller2` |
| [QEMU] | `0x10268fd2` `int132_dispatcher_0x2016`, `0x10268efc` `int132_isr_0x2016`, `0x10115578` `resizer_t1_write`, `0x10115704` `resizer_t2_write`, `0x102c23c4` `mux_avc1_write1`, `0x102c2506` `mux_avc1_write2`, `0x102c2700` `mux_box_colr`, `0x102c2708` `mux_box_gama`, `0x102c237c` `mux_box_setter`, `0x10251520` `disp_0x2016_transfer_engine`, `0x102693b4` `disp_0x2016_submit`, `0x10268eaa` `disp_0x2016_post`, `0x1036bf29` `hdmi_consumer_1036` |
| [UNI] | `0x10036444` `tk_sta_tsk`, `0x10172348` `malloc`, `0x1017235a` `free`, `0x10172fb4` `memcpy`, `0x10173018` `bzero`, `0x101db010` `cache_clean`, `0x101db04c` `cache_invalidate`, `0x101db080` `cache_clean_invalidate`, `0x10110c30` `imp_reset` |

The merged map `symbols/symbols.json` — 3,147 entries (3090 functions, 22 objects, 35
registers) with origin: `verified` 473, `rtti` 2367, `manual` 48, `cam-api` 115,
`cam-main` 144; classes: `S` 3040, `H` 82, `Q` 13, `U` 9, `K` 3. For ARM926 —
`symbols-arm926.json`, 528 entries (`cam-api` 219, `manual` 78, `source-match` 65,
`callgraph` 12, `ipcu-table` 154).

### 3.4 Other addresses the scripts rely on

| Address | What | Where it is known from |
|---|---|---|
| `0x10172fb4`, `0x10173018`, `0x10172348`, `0x1017235a` | `memcpy`, `bzero`, `malloc`, `free` [UNI]; in [`INDEX.csv`](../index/INDEX.csv) `memcpy` has 1263 callers, `bzero` 3202 | [`verified.json`](../symbols/verified.json); the contracts are written down in [`import_ghidra.py`](../scripts/import_ghidra.py) |
| `0x10036000` | `tk_def_int` — its calls with an adjacent literal produce the `irq` edges of the call graph | [`repair_callgraph.py`](../scripts/repair_callgraph.py) |
| `0x10036090`, `0x10036334` | wrappers of `tk_dly_tsk`, `tk_set_flg` (the "−6" rule); the svc map — [`symbols/tkernel/z50-svc.json`](../symbols/tkernel/z50-svc.json), 132 records | [`name_tkernel_svcs.py`](../scripts/name_tkernel_svcs.py), [`tk_svc_map.py`](../scripts/tk_svc_map.py) |
| `0x102f9874` | the ARM926 firmware loader task: `copy(0xc1000000, 0x119ec030, *(u32*)0x11c32ef0)`, copying the vectors to `0x04008000`, flag `AM926EF` `0xc1d49418` [STATIC] | [`import_ghidra.py`](../scripts/import_ghidra.py), note [typing-b1](references/typing-b1.md) 4e |
| `0x1030b402`, `0x1030b382` | `Arm926Ipcu_Call(service, cmd, args, sync)`, `Arm926Ipcu_RegisterHandler(service, fn)` — calls between the main CPU and ARM926 [HYP] | [`symbols.json`](../symbols/symbols.json) (`manual`), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) |
| `0x101e60e4`…`0x101e6306` | 19 geometry accessors — the roots of the [`diffexec.py`](../scripts/server/diffexec.py) candidates | [`server/diffexec.py`](../scripts/server/diffexec.py) |
| `0x1136b184`, `0x1136b1b4`, `0x1136b1c0` | video size table; the 4K width words (3840) replaced by 3328 | [`server/diffexec.py`](../scripts/server/diffexec.py), [`server/Z50MmioFlow.java`](../scripts/server/Z50MmioFlow.java) |
| `0x1136e4dc`, `0x1136e564`, `0x1136e828` | resizer tables T1/T2/T3 — 17 area descriptors `{base, count}` each | [`gen_type_seed.py`](../scripts/gen_type_seed.py), [`modules.json`](../symbols/modules.json) |
| `0x11a04a80`, `0x10172e70`, `0x11a7d414`, `0x11aac558`, `0x101aaf4a` | printf-like logging functions (variadic); the full description is in the note [typing-b1](references/typing-b1.md) 4b [STATIC] | [`detect_varargs.py`](../scripts/detect_varargs.py), `build/varargs.tsv` (28 records) |
| `0x102924fa`, `0x102e3642` | `file_write`, `file_path_open` [STATIC] | [`verified.json`](../symbols/verified.json) |

The 20 video recording entries dissected by `targeted/Z50Export.java`:
`0x1014cdb6` quality_property_callback, `0x1014ce4e` quality_disabled_callback,
`0x10255532` recorder_config, `0x1026cb6e` record_start_gate, `0x1026ee52`
files_per_recording, `0x1026ee8e` recordable_time_ms, `0x10275b0c` movie_capacity_rate_a,
`0x10275bdc` movie_capacity_rate_b, `0x10275cb4` mode_capacity_rate, `0x10276b42`
encoder_buffer_layout, `0x10276bec` encoder_parameters, `0x10276caa` encoder_setup,
`0x10277d18` mux_setup, `0x10292d32` encoder_service_submit, `0x103542dc` mode_row_index,
`0x103543c4` mode_row_copy, `0x100c487c` property_get, `0x10291e92` service_request_dispatch,
`0x10292a12` service_worker, `0x10172fb4` memcpy_arm. Data labels: `0x11382fb4`
movie_duration_ms_table, `0x11383104` movie_file_count_table, `0x106459cc`
movie_mode_rows (30 rows × 28 bytes), `0xc1f76ec0` record_start_state,
`0xc24df40c` movie_quality_property_151c, `0xc288fe10` movie_config_source.

The target lists in [scripts/targeted/targets](../scripts/targeted/README.md) — 35 files
`*-targets.txt` with research labels (KeptData, sensor geometry, recording, storage,
power etc.); format `0xADDR|1 label`.

## 4. Dependencies inside the firmware container

What the symbol maps and the documents of the neighbouring repository record about the
composition and links of the firmware parts:

| Part | Where | Link |
|---|---|---|
| EG1630 — main module | base `0x10020000`; code `0x10020000…0x10560000` and `0x119e0000…0x11c00000`; tables `0x10560000…0x119e0000`; strings `0x11c00000…0x11e10000` | everything else is taken from it |
| scatter-RAM | rows `0x14000/0x14010/0x14020` of the image (source, destination, size, tag `0x1002006c`) — copied into `scatter_*` blocks in Ghidra | main CPU code in RAM (from `0xc0000000`) |
| EX MCU (Cortex-M4) | separate module of the container, 512 KiB, flash base `0x08000000` | the thunks `thunk_EXT_FUN_2003…` reference functions at RAM addresses `0x2003xxxx`; the functions themselves are not in the flash image; how the EX MCU talks to the main CPU was not researched in this repository |
| ARM926 firmware | EG blob `0x119ec030…0x11c32ef0` (`0x246ec0`), link `0xc1000000…0xc1246ec0`; code up to `0xc110c000` | copied by task `0x102f9874`; exchange through IPCU: message `{seq, service 0..7, cmd, arg[4], sync}`, on the ARM926 side — `FUN_c1018876` (call) and `FUN_c101886e` (handler registration) [STATIC] |
| CAM API of IPCU service 2 | 115 commands; on the main CPU — `Arm926Cam_*` (`0x1030bf…0x1030cc`) and `Arm926CamReq_*` (`0x102fa344…0x102fb018`) | names in [`symbols.json`](../symbols/symbols.json) (`cam-api`, `cam-main`) and [`symbols-arm926.json`](../symbols/symbols-arm926.json) |
| Payload for the Wi-Fi/BT chip | behind the end of the ARM926 code: `bt_patch_bcm4345c0.hcd` (`0xc110cf94…0xc111cdf9`), `wlan_43455c0_sta.bin` and `wlan_43455c0_apsta.bin` (load base `0x00198000`, version 7.45.244), board NVRAM (`0xc1226e16…0xc122777b`) — Murata 1MW = Broadcom BCM43455c0 | ARM926 loads them into the chip; these are third-party firmwares, they are not part of the tree and are not copied into the repository |
| ARM926 modules | 76 ranges in [`symbols/modules-arm926.json`](../symbols/modules-arm926.json) — by source-file strings and log tags (`drv/*`, `bt/*`, `net/*`, `app/*`, `test/*`: iperf 2.0.2 and Wi-Fi Test Suite DUT, `lib/libc`) | borders between neighbouring modules without anchors are approximate (4 KiB window) |

The container format and the CRC16 grid are described in
[container-format](../../docs/container-format.md) and
[module-pipeline](../../docs/module-pipeline.md); the camera OS and the
syscall numbering — in [tkernel-os](../../docs/tkernel-os.md). The chain
of builds S78…S101 (25 steps, each builder takes the previous image) is re-run by the
script `chain_rebuild.py` from `z50-firmware-re/tools/container/`; that script does not
describe the dependencies between the container modules.

## 5. What the dependency maps do not contain

- Indirect calls are not resolved statically: function pointers in tables and runtime
  stubs are visible only as candidates (`fp`) or as session facts (`runtime`).
- Part of the ARM926 code at addresses `0xc0e1485c…0xc0ffc464` (1,030 addresses, 4,460 `BL`
  calls from `0x11b00000…0x11b7ffff`) is absent from EG; where it comes from (ROM, another
  partition) is not established [HYP].
- The exact marking of the main ASIC and the CPU core model: the firmware never reads MIDR.
- The versions of the pip packages and the checksums of the Ghidra/JDK archives were not
  recorded (see 1.1).

## Related documents

[ghidra-setup.md](ghidra-setup.md) · [pipeline.md](pipeline.md) ·
[server-run.md](server-run.md) · [how-it-was-found.md](how-it-was-found.md) ·
[INDEX-FORMAT.md](../index/INDEX-FORMAT.md) · [symbols/README.md](../symbols/README.md)

## Provenance

workspace: [`git\src\tools\ghidra-server\diffexec.py`](../scripts/server/diffexec.py), match.py, Z50MmioFlow.java, Z50FullSeed.java; [`git\src\tools\ghidra\Z50Export.java`](../scripts/targeted/Z50Export.java), Z50Inspect.java, *-targets.txt, 2026-11-05
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1, 2026-11-05
workspace: [`firewere\tools\`](../scripts/) (`*.py`) (script headers), firewere\build\varargs.tsv, arm_entries.txt, callgraph.json (size), 2026-11-07…2026-11-12
workspace: firewere\symbols\verified.json (local only), symbols.json, modules.json, modules-arm926.json, symbols-arm926.json, tkernel\z50-svc.json, 2026-11-12
workspace: [`firewere\docs\AI-NAVIGATION-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, TYPING-B1-RU.md, 2026-11-09
repository: z50-open-gate (README, docs/lut-hooks, lut-from-zero, lutlab-app, log-and-screen, apps/lutlab/README), z50-apps-menu (docs/menu-data-model, qemu-menus, tools, wo-a1-early-label, roadmap), z50-firmware-re (tools/container/chain_rebuild.py), 2026-12-05
