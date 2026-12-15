# Server run: the `scripts/server/` scripts

[Русская версия](README.ru.md)

Tools of the full headless run of the main EG module (47 052 functions) on a rented Linux
server (vast.ai, Ubuntu 24.04, 128 threads) and of the three parallel studies on the same
project: the data flow into MMIO registers, function matching against the firmware of donor
cameras, and the differential Unicorn sweep. The run history and results —
[docs/server-run.md](../../docs/server-run.md); command lines —
[docs/ghidra-setup.md](../../docs/ghidra-setup.md), §3.1.

The Java scripts of this folder are the server variants of the same-named scripts from
[../local/](../local/README.md): Ghidra looks a script up by class name, so the variants
differ by folder and arguments.

## Files

| File | What it does |
|---|---|
| [run.sh](run.sh) | the full run on a Linux server (as root): installs Temurin JDK 25 and Ghidra 12.2 (the URL resolved by [`ghidra_url.py`](ghidra_url.py)), hashes the input, runs `analyzeHeadless` with seeding and export, packs the result into an archive. `bash run.sh <EG.bin> [threads] [full|quick]` (`quick` = `-noanalysis`); heap — `GHIDRA_HEADLESS_MAXMEM` (default 128G) |
| [all.sh](all.sh) | three parallel jobs on the already-analysed project: A — [`Z50MmioFlow.java`](Z50MmioFlow.java) (MMIO stores, `work_flow`); B — full EG runs of the Z30/Z6/Z7 donors and [`match.py`](match.py) against Z50; C — the differential sweep [`diffexec.py`](diffexec.py) (table `0x1136b184`, width 3840 vs 3328). Heap 96G, installs `unicorn`/`capstone` |
| [Z50FullSeed.java](Z50FullSeed.java) | the server-variant preScript: scatter-RAM blocks, atlas Thumb entries (~31k), module labels; arguments `<work> <entries.tsv>`, writes `phase.txt` |
| [Z50FullExport.java](Z50FullExport.java) | the server-variant postScript: parallel decompilation → `functions.jsonl`, `refs.jsonl`, `strings.jsonl`, `c/`; progress in `status.json`/`phase.txt`; arguments `<work> <threads>` |
| [Z50MmioFlow.java](Z50MmioFlow.java) | postScript: every memory store (STORE) with address and value-source resolution → `mmio_flow.jsonl` (MMIO ranges `0x04xxxxxx`, `0x2xxxxxxx` and values from the observed tables) |
| [make_entries.py](make_entries.py) | the `entries.tsv` seed list (address, prologue, caller count, module) from the [`eg_atlas.py`](../eg_atlas.py) database |
| [ghidra_url.py](ghidra_url.py) | prints the download URL of the Ghidra 12.2 PUBLIC release via the GitHub API (fallback — newest 12.x) |
| [status_server.py](status_server.py) | the read-only run progress page `http://<server>:1111/` and `/status.json`: phase, minutes in phase, current analyser, decompile rate and ETA, CPU/memory use |
| [ghidra_server.ps1](ghidra_server.ps1) | run control from a Windows client: `upload` (entries + scripts + image → `/opt/z50/in`), `start`, `status`, `watch`, `fetch` (download and unpack the archive to `reports/ghidra-full`); SSH key, `-ServerHost`, `-Port`, `-Firmware`, `-Atlas` |
| [match.py](match.py) | matching functions of two EXPEED 6 images from their exports: the signature is a Thumb disassembly (Capstone) with branch/literal targets and large immediates masked; `exact` on equality, then propagation over `callees` (`graph`); output — JSONL `{a, b, method, size}` |
| [diffexec.py](diffexec.py) | the differential Unicorn sweep: each candidate function is run twice (stock and the image with 3840 → 3328 replaced at `0x1136b1b4`/`0x1136b1c0`); diverging memory writes are reported; variables `DIFF_SEEDS`, `DIFF_SKIP_FUNCS`, `DIFF_OUT` |

## Usage

On the server — [`run.sh`](run.sh) and [`all.sh`](all.sh) (layout `/opt/z50/{ghidra,jdk,in,work,projects,scripts}`);
from a Windows client — [`ghidra_server.ps1`](ghidra_server.ps1) (details and the result tables —
[docs/server-run.md](../../docs/server-run.md)):

```powershell
powershell -File scripts/server/ghidra_server.ps1 upload -Firmware <EG.bin> -Atlas <atlas.sqlite>
powershell -File scripts/server/ghidra_server.ps1 start
powershell -File scripts/server/ghidra_server.ps1 watch
powershell -File scripts/server/ghidra_server.ps1 fetch
```

## Dependencies

Linux: `tar`, `wget`, `unzip`, `sha256sum`, Python 3 (Ubuntu 24.04); the Java scripts —
Ghidra 12.2 + Temurin JDK 25 (installed by [`run.sh`](run.sh)). [`match.py`](match.py) — capstone, [`diffexec.py`](diffexec.py) —
unicorn ([`all.sh`](all.sh) installs them itself). Inputs: the decoded stock EG image and (for donors)
the Z30/Z6/Z7 images — not part of the repository; the atlas database ([`eg_atlas.py`](../eg_atlas.py)). The
full table — [docs/dependencies.md](../../docs/dependencies.md), §1.3. The server variant of
[`run.sh`](run.sh) for donors (`run4.sh`) did not survive in the archives; `WORKDIR`/`ENTRIES`/`TAG`
+ [`run.sh`](run.sh) now take over its role.

## Safety

Server access is via an SSH key. The 2026-11-01 run: the private key was pasted into a chat —
after the work it was deleted in the provider's account and a new one issued. The public
server address is not included in the documents.

## Provenance

workspace: git\src\tools\ghidra-server\ (run.sh, all.sh, status_server.py, ghidra_url.py, make_entries.py, match.py, diffexec.py, Z50FullSeed.java, Z50FullExport.java, Z50MmioFlow.java), 2026-11-05
workspace: [`emulator\tools\ghidra_server.ps1`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/ghidra_server.ps1), 2026-11-01
