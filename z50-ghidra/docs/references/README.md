# Reference notes: `docs/references/`

[Русская версия](README.ru.md)

Two archival notes moved over from the workspace: the history of the first full Ghidra run
on a rented server (2026-11-01) and the note on typing the decompile tree (2026-11-09,
tier B1) — what blocked compilation of the decompile and how the strict metric grew from
52.2 % to 94.6 % after the ARM926 split-out. Both are kept in their original wording. The
current state of the tooling and the recipes is in the main documents:
[ghidra-setup.md](../ghidra-setup.md), [pipeline.md](../pipeline.md) §5,
[how-it-was-found.md](../how-it-was-found.md).

Evidence classes in the notes: `[STATIC]`/`[S]` — derived from image bytes or the
decompile; `[S + emulator]` — statics confirmed by a QEMU run; `[HYP]` — hypothesis. The
full legend is in the [root README](../../README.md).

## Files

| File | Contents |
|---|---|
| [ghidra-server.ru.md](ghidra-server.md) / [ghidra-server.md](ghidra-server.md) | "Full EG analysis in Ghidra on a rented server" (original 2026-11-01): run control, the status page, phases, the export contents, the result (47 052 functions), machine pitfalls and the SSH-key caveat |
| [typing-b1.ru.md](typing-b1.md) / [typing-b1.md](typing-b1.md) | "TYPING-B1 — typing the decompile tree" (original 2026-11-09): the compile-error audit, the `code` type, the resizer-table type seed, Decompiler Parameter ID, variadic functions, ARM entries, experiment E-04 concluding that the blob is the ARM926 firmware, the final run2/run3b metrics |

## Usage

The notes are historical sources: "how it was found and verified". The working recipes are
in the main documents; the `tools/…` paths in the texts correspond to `scripts/…` of this
repository (a note in the header of each file). Reproducing the typed re-export —
[typing-b1.md](typing-b1.md), §5.2.

## Dependencies

The notes reference the same tools as the main set: Ghidra 12.2, JDK 25, the gcc check
([`cc_check.py`](../../scripts/cc_check.py)), QEMU for experiment E-04 (the model — the sibling repository
[z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.md)). The full table —
[docs/dependencies.md](../dependencies.md), §1.

## Provenance

workspace: [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
workspace: [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), 2026-11-09
