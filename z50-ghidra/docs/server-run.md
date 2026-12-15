# The full EG run on a rented server and three parallel investigations

[Русская версия](server-run.ru.md)

The main EG module (47,052 functions) was first dissected in full not on the working
machine but on a rented server: it has enough threads for parallel decompilation and
enough memory to keep the garbage collector from thrashing. On the same server and the
same project three more investigations were then run: the data flow into MMIO registers,
matching functions against donor-camera firmwares and a differential Unicorn sweep. All
scripts are in [scripts/server](../scripts/server/README.md); the Ghidra command lines are
in [ghidra-setup.md](ghidra-setup.md).

## 1. Machine and image

| What | Value |
|---|---|
| Provider | vast.ai (hourly rental) |
| CPU, memory | AMD EPYC 7B12, 128 threads (2.25 GHz), ~500 GB RAM |
| OS | Ubuntu 24.04 |
| Image | stock decrypted EG C2.60 (`z50-eg-stock.bin`), sha256 starts with `57e834fa…` |
| Server layout | `/opt/z50/{ghidra,jdk,in,work,work_quick,work_flow,work_diff,work_z30,work_z6,work_z7,work_match,projects,scripts}` |
| Result | archive `/opt/z50/z50-ghidra-<mode>.tar.gz` (the archival note and [`ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) call it `z50-ghidra-export.tar.gz`) and, for `all.sh`, `z50-research-pack.tar.gz` |

## 2. How the run was controlled

From the client (PowerShell) — the script [scripts/server/ghidra_server.ps1](../scripts/server/ghidra_server.ps1)
(`-Action upload|start|status|watch|fetch`, `-ServerHost`, `-Port 22`, `-Key`,
`-Firmware`, `-Atlas`):

| Action | What it does |
|---|---|
| `upload` | builds `entries.tsv` from the atlas (`make_entries.py`), uploads by `scp` into `/opt/z50/in/`: [`run.sh`](../scripts/server/run.sh), [`status_server.py`](../scripts/server/status_server.py), [`ghidra_url.py`](../scripts/server/ghidra_url.py), `make_entries.py`, `Z50FullSeed.java`, `Z50FullExport.java`, the entry list and the image; prints the sha256 of the image |
| `start` | raises the status page on port **1111** (if not raised) and starts [`run.sh`](../scripts/server/run.sh) through `nohup` |
| `status` | phase, `status.json`, uptime, journal tails, presence of the archive |
| `watch` | the same every 60 s until the phase `packed` or `failed` |
| `fetch` | downloads the archive and unpacks it into `reports/ghidra-full` |

[scripts/server/status_server.py](../scripts/server/status_server.py) is a read-only page
`http://<vast-host>:<status-port>/` (refreshes every 20 s) and `/status.json`: per job the
phase, minutes in phase, current analyzer, decompilation rate and ETA, number of warnings,
recent errors, result name; per machine the CPU load, core quota, load average, memory.
Ports 8080 (Jupyter) and 9119 (the hoster's service) are taken on this machine.

## 3. `run.sh`: what was started

```bash
bash run.sh <EG.bin> [threads] [full|quick]
```

1. Installs Temurin JDK 25 (Linux x64, Adoptium API) and Ghidra 12.2 (the address is
   resolved by `ghidra_url.py`: release `Ghidra_12.2_build`, asset `*PUBLIC_*.zip` without `src`).
2. Computes the sha256 of the input (`input.sha256`), copies the Java scripts into `/opt/z50/scripts`.
3. Sets the heap `GHIDRA_HEADLESS_MAXMEM` (128G by default in the script).
4. Starts `analyzeHeadless` (the full line is in [ghidra-setup.md](ghidra-setup.md), section 3.1).
5. On success packs `export/`, `status.json`, `input.sha256`, `headless.log` into an archive.

| Mode | Threads | Auto-analysis | Result | Time |
|---|---|---|---|---|
| `full` | 120 (`nproc − 8`) | yes (`-analysisTimeoutPerFile 86400`, `-max-cpu <nproc>`) | **47,052 functions**, 47,007 decompiled, 393,382 data references, 10,925 strings | **~14 minutes analysis + 4.7 minutes decompilation** |
| `quick` | 120 | no (`-noanalysis`) | 31,713 functions, fewer references | **1.7 minutes** |

The times are given after the heap fix (before it, the default of 2 GB led to a run of many
hours). Along with the fix the following were found: the JDK 25 requirement and two errors
of the seed script (which exactly was not recorded).

Phases in `phase.txt`: `setup → analysis (import, seed, auto-analysis — mostly one thread,
the longest part) → export (decompilation of all functions) → index (calls, references,
strings) → packed`; on failure — `failed` (see `headless.log`, `script.log`).

## 4. `all.sh`: three parallel investigations

It was started on the already analysed project `z50full_*`; installs `unicorn` and
`capstone` (`pip install --break-system-packages`), heap 96G.

### A. Data flow into MMIO — `Z50MmioFlow.java`

```text
analyzeHeadless /opt/z50/projects <project> -process z50-eg-stock.bin -noanalysis -readOnly
  -scriptPath /opt/z50/scripts -postScript Z50MmioFlow.java /opt/z50/work_flow 40
```

For every STORE in every function the high P-code resolves the address (a constant, or a
base loaded from an initialised global plus offsets) and the source of the value (a
constant, a constant load, a parameter `p<N>` with an offset chain, depth ≤ 8). Only stores
into MMIO-like ranges, or with a value from the watched tables, are written. The result is
`mmio_flow.jsonl` (5,273,238 bytes, format in [pipeline.md](pipeline.md), section 1.4):

| Measure | Value |
|---|---|
| Records | 40,409 from 1,049 functions |
| Store size | 4 bytes — 38,191; 1 byte — 2,204; 2 bytes — 14 |
| Constant value | in 556 records |
| By address region | `0x22Axxxxx` — 21,959; `0x220xxxxx` — 13,057; `0x225xxxxx` — 1,601; `0x224…` — 846; `0x22B…` — 690; `0x223…` — 530; `0x22C…` — 446; `0x229…` — 236; `0x22E…` — 208; `0x04xxxxxx` — 600; `0x228…` — 113; `0x221…` — 111; `0x226…` — 12 |

This is static analysis: a base assembled at run time is marked `unknown`.

### B. Donors Z30 / Z6 / Z7 — full runs and `match.py`

```text
WORKDIR=/opt/z50/work_<M> ENTRIES=/opt/z50/in/entries-<M>.txt TAG=<M> GHIDRA_HEADLESS_MAXMEM=64G
  bash run4.sh /opt/z50/in/<M>-eg-stock.bin 16 full
python3 match.py z50-eg-stock.bin work/export/functions.jsonl <M>-eg-stock.bin work_<M>/export/functions.jsonl
  work_match/z50-<M>.jsonl 16
```

`run4.sh` is the server variant of `run.sh` for the donors; it was not preserved in the
archives. `match.py` signs every function by disassembling it as Thumb (Capstone):
mnemonics and registers are kept, branch and literal targets and immediates > `0xfff` are
masked; unique equal signatures are an `exact` match, then matches propagate along callee
lists of equal length (`graph`).

| Donor | Functions of the donor | Matched with Z50 | Of them `exact` |
|---|---|---|---|
| Z30 | 49,163 | 23,674 | 16,490 |
| Z6 | 46,450 | 27,453 | 19,224 |
| Z7 | 46,306 | 27,470 | 19,370 |

Result row: `{"a": "0x…", "b": "0x…", "method": "exact|graph", "insns": N}`.
Matches are candidates for porting addresses; each one is verified by disassembly.

### C. Differential sweep — `diffexec.py`

```text
DIFF_SEEDS=400 python3 diffexec.py z50-eg-stock.bin work/export/functions.jsonl work_diff 60
```

The question: which memory stores depend on the 4K frame width in table `0x1136b184`?
The candidates are the call-graph neighbourhood of 19 geometry accessors
(`0x101e60e4`…`0x101e6306`): 3 levels up the callers, then 2 levels down the callees, code
region `0x10020000…0x10560000` only. Every function is run in Unicorn twice — stock and
the image with 3840 → 3328 replaced at `0x1136b1b4` and `0x1136b1c0` — on synthetic
structures filled from the seed; all stores are recorded. A difference reproduced twice
goes into the result; a hung process is killed by the supervisor after 20 s (Unicorn's own
timeout does not fire in some native loops — on the server all workers once got stuck).

Result `diffexec-all.jsonl` (26 lines, 19.9 KB):

| Measure | Value |
|---|---|
| Functions with differences | 2: `0x10127b68` (14 seeds), `0x101271c4` (12 seeds) |
| Differences in MMIO | **0** |
| Where the differences are written | only the area of the synthetic structures `0xd800xxxx…0xd802xxxx` |
| Values | 3840 → 3328 (68 of 82 entries), derived ones (2160×3840 = 8294400 → 2160×3328 = 7188480 etc.) |
| Number of stores stock vs patched | equal (32…36) |
| Number of candidate functions | not recorded |

A difference proves a data dependence only inside this synthetic context — it is a pointer
for verification by disassembly and on the camera, not a proof of hardware behaviour.

The final package: `work_flow/export`, `work_diff/diffexec.jsonl`, `work_diff/status.json`,
`work_match`, the donors' `functions.jsonl` → `z50-research-pack.tar.gz`.

## 5. Security

Access to the server was by an SSH key (`%USERPROFILE%\.ssh\z50_vast_key` in the note of
that time). The private key had been pasted into a chat: after the work it had to be
deleted in the provider's dashboard and a new one issued. The public address of the server
is not included in the documents.

## Related documents

[ghidra-setup.md](ghidra-setup.md) · [pipeline.md](pipeline.md) ·
[dependencies.md](dependencies.md) · [ghidra-server.md](references/ghidra-server.md) (archival note)

## Provenance

workspace: [`git\src\tools\ghidra-server\run.sh`](../scripts/server/run.sh), all.sh, status_server.py, ghidra_url.py, make_entries.py, match.py, diffexec.py, Z50FullSeed.java, Z50FullExport.java, Z50MmioFlow.java, 2026-11-05
workspace: [`emulator\tools\ghidra_server.ps1`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/ghidra_server.ps1); [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
workspace: [`emulator\docs\server-research\diffexec-all.jsonl`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/server-research/diffexec-all.jsonl), mmio_flow.jsonl, match\z50-z30.summary.json, match\z50-z6.summary.json, match\z50-z7.summary.json, 2026-11-05
