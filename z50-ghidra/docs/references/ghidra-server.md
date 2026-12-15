# Full EG analysis in Ghidra on a rented server

[Русская версия](ghidra-server.ru.md)

> Archival document. Original: [`Z:\proshivka\emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01.

2026-11-01, vast.ai server: AMD EPYC 7B12, 128 threads (2.25 GHz), ~500 GB RAM, Ubuntu 24.04.
Analysed: stock C2.60 (`firmware/extracted/z50-eg-stock.bin`, sha `57e834fa…`).

## How to follow the run

* In a browser: **`http://<vast-host>:<status-port>/`** (refreshes every 30 s), JSON: `/status.json`.
* From PowerShell in the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 status   # once
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 watch    # every minute until done
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 fetch    # download the result
```

(The `tools/ghidra_server.ps1` of the original document is `scripts/server/ghidra_server.ps1` of this repository.)

Phases (`phase`): `setup` → `analysis` (import, atlas seed, auto-analysis; mostly single-threaded,
the longest part) → `export` (decompilation of all functions in 120 threads, `progress.done/total/eta_min`)
→ `index` (calls, references, strings) → `packed`: done, archive `/opt/z50/z50-ghidra-export.tar.gz`.
`failed` — see `headless.log`/`script.log` (the `status` action prints their tails).

## What you get (`reports/ghidra-full/export` after `fetch`)

* `c/<top16>/<address>_<name>.c` (top 16 bits of the address, then the address and name) — pseudo-code of every function;
* `functions.jsonl` — entry, name, size, signature, callees and callers;
* `refs.jsonl` — data references from every function (tables, globals, MMIO);
* `strings.jsonl` — strings recognised by Ghidra.

This is a reconstruction, not Nikon source code. Indirect calls and registers filled at runtime
are resolved only partially. The atlas (`tools/eg_query.py` — in this repository `scripts/eg_query.py`)
and this export complement each other.

## Layout

`tools/ghidra-server/` (here `scripts/server/`): `run.sh` (JDK 25 Temurin, Ghidra 12.2, analyzeHeadless),
`Z50FullSeed.java` (scatter-RAM blocks, Thumb entries and modules from the atlas: `make_entries.py`,
about 31 thousand entries), `Z50FullExport.java` (parallel decompilation, JSONL), `status_server.py`
(status page, port 1111). Pitfalls of this machine: 8080 is taken by Jupyter, 9119 by the vast
service; Ghidra 12.2 requires JDK 25.

Safety: the private key was pasted into a chat. After the work it had to be deleted in vast.ai and a
new one issued. Local copy: `%USERPROFILE%\.ssh\z50_vast_key`.

## Result of 2026-11-01

Full analysis: about 14 minutes of auto-analysis (after fixing the heap from 2 GB to 128 GB) plus
4.7 minutes of decompilation. 47 052 functions (47 007 decompiled), 393 382 data references,
10 925 strings: `reports/ghidra-full/export`. Quick export without analysis: 31 713 functions in
1.7 minutes: `reports/ghidra-quick/export`. Errors found along the way: 2 GB heap
(`GHIDRA_HEADLESS_MAXMEM` needed), JDK 25, two seed-script bugs.
