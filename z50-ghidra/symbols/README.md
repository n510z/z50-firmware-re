# Symbol and module maps (EG C2.60)

[Русская версия](README.ru.md)

Maps of names, modules and seed lists for the decompile of the Nikon Z50 firmware (EG1630,
C2.60): [`scripts/import_ghidra.py`](../scripts/import_ghidra.py) uses them to rename the `FUN_`/`DAT_` names of the tree
and assign modules, and [`scripts/gen_type_seed.py`](../scripts/gen_type_seed.py) prepares the name/type seed for Ghidra.
The maps are merged by [`scripts/build_symbols.py`](../scripts/build_symbols.py). The module breakdown of the tree and the
maps are described in [docs/pipeline.md](../docs/pipeline.md), §2 and §4; the contents of the
records — [docs/dependencies.md](../docs/dependencies.md), §3.3.

## Evidence class legend

In the JSON maps the class is a single letter in the `evidence`/`class` field of each record:

| Letter | Repository tag | Meaning |
|---|---|---|
| `K` | [CAM] | confirmed on the physical camera (log, file, photo) |
| `Q` | [QEMU] | executed by native firmware code in QEMU |
| `U` | [UNI] | executed in Unicorn / on the host stand |
| `S` | [STATIC] | derived from image bytes / disassembly / decompiled C — not executed |
| `H` | [HYP] | hypothesis, unverified |

The notes (`note`/`desc`) were inherited from the workspace files and partially contain
corrupted Cyrillic encoding — this does not affect machine readability of the fields
(`name`, `module`, `origin`, addresses).

## Files

| File | Contents |
|---|---|
| [verified.json](verified.json) | the hand-made map of verified addresses (schema 1): 416 functions, 22 RAM objects, 36 registers, 15 messages, 3 PTP operations; each record is `[name, class, note]`, the class legend is in the file itself (`evidence_legend`) |
| [symbols.json](symbols.json) | the merged map, 3 147 records (3090 functions, 22 objects, 35 registers): origins `verified` 473, `rtti` 2367, `manual` 48, `cam-api` 115, `cam-main` 144; this is what [`build_symbols.py`](../scripts/build_symbols.py) → [`import_ghidra.py`](../scripts/import_ghidra.py) read |
| [modules.json](modules.json) | the main-CPU module map: 51 micro-ranges from verified sessions, 96 prefixes of the top 16 address bits, 2 data regions; determines `<module>` in the tree and [`INDEX.csv`](../index/INDEX.csv) |
| [symbols-arm926.json](symbols-arm926.json) | the same schema for the ARM926 coprocessor (link address `0xc1000000`): 528 records (`cam-api` 219, `ipcu-table` 154, `manual` 78, `source-match` 65, `callgraph` 12) |
| [modules-arm926.json](modules-arm926.json) | 76 module ranges of the ARM926 (by source-file strings, log-stack tags and characteristic messages) + the list of payloads at the end of the code (the Bluetooth/WLAN firmware of the Broadcom/Murata chip is not stored in the tree, only addresses) |
| [main-extra-entries.txt](main-extra-entries.txt) | main-CPU Thumb entries missed by Ghidra ([`cam_missing_entries.py`](../scripts/local/cam_missing_entries.py)): callers of `Arm926Cam_*` — added to `entries.tsv` before a run |
| [main-extra-arm-entries.txt](main-extra-arm-entries.txt) | ARM entries of the kernel outside the tree (kernel console, fatal-error paths) |
| [main-prev-entries.txt](main-prev-entries.txt) | function entries of the previous trees (run3d/run3h) that Ghidra loses after the gap entries are added; seeded explicitly |
| [arm926-extra-entries.txt](arm926-extra-entries.txt) | ARM926 Thumb entries pointed to only by the IPCU tables ([`ipcu_map.py`](../scripts/local/ipcu_map.py)) |
| [tkernel/](tkernel) | T-Kernel 2.0 headers ([`tkernel.h`](tkernel/tkernel.h), [`syscall.h`](tkernel/syscall.h), [`tkfncd.h`](tkernel/tkfncd.h), [`tdfncd.h`](tkernel/tdfncd.h), T-License, kept as is) + [z50-svc.json](tkernel/z50-svc.json) — 132 records of the Z50 kernel svc wrapper map (the numbering is shifted relative to official T-Kernel 2.0, the "−6" rule; the OS cross-check is [tkernel-os](../../docs/tkernel-os.md) in z50-firmware-re) |

## Usage

```bash
python scripts/build_symbols.py      # verified + RTTI + atlas -> symbols/symbols.json
python scripts/import_ghidra.py      # rename the tree by symbols.json
python scripts/gen_type_seed.py      # the name/type seed for Z50TypeSeed.java
```

Source priority: `verified` is never overridden; then `rtti`, `manual`, `cam-api`,
`cam-main`, `svc-wrapper`. The `*-extra-entries.txt` lists are appended to `entries.tsv`
(format `addr<TAB>prologue<TAB>callers<TAB>label` or a bare address) before the next Ghidra
run ([scripts/local](../scripts/local/README.md)).

## Dependencies

The JSON maps are self-contained (Python standard library). Rebuilding them needs a Ghidra
export and, for some sources, the emulator workspace (`atlas.json`, `tkernel-abi-s27.json` —
a workspace-only dependency, not included) — [docs/dependencies.md](../docs/dependencies.md),
§1.3.

## Provenance

workspace: firewere\symbols\verified.json (local only), symbols.json, modules.json, modules-arm926.json, symbols-arm926.json, tkernel\*, 2026-11-12
workspace: firewere\build\varargs.tsv (local only), arm_entries.txt (entry lists), 2026-11-07…2026-11-12
