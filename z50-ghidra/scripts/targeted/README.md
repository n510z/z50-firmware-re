# Targeted dissection: the `scripts/targeted/` scripts

[Русская версия](README.ru.md)

Scripts for the case when not all 47 thousand functions are needed but a few specific ones:
export of annotated C, disassembly and call maps (including indirect calls) for a target
list. They run in a project with an already-analysed EG image (the run —
[docs/ghidra-setup.md](../../docs/ghidra-setup.md), §3.1; the role in the pipeline —
[docs/pipeline.md](../../docs/pipeline.md), §8). The `scripts/local` folder holds variants
of the same scenarios for the typed re-export.

## Files

| File | What it does |
|---|---|
| [Z50Export.java](Z50Export.java) | `Z50Export.java <outdir> <marker>`: 20 named video-recording entries (from `quality_property_callback` `0x1014cdb6` to `memcpy_arm` `0x10172fb4`), the `Z50RecorderConfig` and `Z50StartState` structures, scatter-RAM and BSS blocks; per entry — `<addr8>_<name>.c` and `.txt` (Callers, Callees, Instructions), a summary `INDEX.md` |
| [Z50Inspect.java](Z50Inspect.java) | `Z50Inspect.java <outdir> <marker> <targets.txt>`: for every target in the list — a `.c`, a `.txt` with the disassembly and a `calls.tsv` (`function callsite kind target_or_expression`, where kind is `CALL`, `CALLIND`, `BRANCHIND`); the direct and indirect call map of the chosen function |
| [targets/](targets) | 35 target lists `*-targets.txt` with research labels: sensor geometry, capture/LV chains, recording and storage, power, the open-gate build steps (S15/S16, step22–26), post-ISP, SIF, buffers, etc. |

## Target list format

One target per line: `0xADDRESS label`, bit 0 of the address is the Thumb flag (in some
files it is written explicitly, `0xADDRESS|1`); blank lines and `#` comments are ignored.
The comments at the top of a file are its source and justification (example:
[tg-targets.txt](targets/tg-targets.txt) — users of the capture timing block
`0x20060000–0x20064000` and the Z7 C3.80 analogues).

## Usage

```text
analyzeHeadless <project-dir> <project> -process z50-eg-stock.bin -noanalysis
  -scriptPath scripts/targeted
  -postScript Z50Inspect.java <outdir> <marker> targets/sensor-mode-targets.txt
```

## Dependencies

Ghidra 12.2 + JDK 25; a project with the analysed EG image (the image itself is not part of
the repository). No Python needed. The full table —
[docs/dependencies.md](../../docs/dependencies.md), §1.3.

## Provenance

workspace: git\src\tools\ghidra\ (Z50Export.java, Z50Inspect.java, *-targets.txt), 2026-11-05
