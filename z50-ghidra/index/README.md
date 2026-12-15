# Decompile indexes: `index/`

[Русская версия](README.ru.md)

Published copies of the indexes that [`scripts/import_ghidra.py`](../scripts/import_ghidra.py) builds from the Ghidra
export: the index of the full decompile of the main EG C2.60 module, the function index of the ARM926 co-processor and the EX MCU export.
**Look addresses up here, not by grepping the 47-thousand-file tree** (which is not part of
the repository and regenerates in minutes by [`import_ghidra.py`](../scripts/import_ghidra.py)). How to look an address up
— [INDEX-FORMAT.md](INDEX-FORMAT.md); using it in "who calls whom" queries —
[docs/dependencies.md](../docs/dependencies.md), §2.

## Files

| File | Contents |
|---|---|
| [INDEX.csv](INDEX.csv) | the index of the full EG C2.60 decompile: 51 615 functions (51 616 lines with the header, ~9.4 MB), 13 columns — `addr,module,file,name,origin,evidence,size,callers,callees,status,signature,callers_resolved,callees_resolved`; addresses hex without `0x`, without the Thumb bit; 73 modules |
| [INDEX-arm926.csv](INDEX-arm926.csv) | the function index of the ARM926 co-processor: 6 359 functions (6 360 lines with the header, ~1.3 MB), the same 11 columns without `callers_resolved`/`callees_resolved`; module `arm926/…`, tree `firmware\auto-arm926\` |
| [functions-exm.jsonl](functions-exm.jsonl) | the EX MCU export (Cortex-M4, run of 2026-11-30): 1 664 records `{"entry","name","size","ok","callees","callers","signature"}`, decimal addresses |
| [INDEX-FORMAT.ru.md](INDEX-FORMAT.md) / [INDEX-FORMAT.md](INDEX-FORMAT.md) | description of the [`INDEX.csv`](INDEX.csv) columns and a sample row |

## Legend

The `evidence` column (and the `origin` field of the symbol maps) uses the evidence class
letters: `K` = [CAM] (confirmed on the camera), `Q` = [QEMU] (executed in QEMU),
`U` = [UNI] (executed in Unicorn), `S` = [STATIC] (static, not executed); empty — an
unchecked name (`FUN_…`). The full tag legend is in the [root README](../README.md).

## How to regenerate

The indexes are derived data; regenerate them after a Ghidra export:

```bash
python scripts/eg_atlas.py --firmware <EG.bin>      # atlas → seed
python scripts/build_symbols.py                     # symbol maps
python scripts/reexport_typed.py --threads 8        # Ghidra + import_ghidra.py --fresh
```

The detailed order — [docs/pipeline.md](../docs/pipeline.md), §9. The decompile tree itself
(`firmware/auto/`, 47 thousand files) never enters the repository.

## Provenance

workspace: firewere\firmware\INDEX.csv (local only) (the published copy of the tree index); the EX MCU export (%USERPROFILE%\z50-ghidra\out, run of 2026-11-30)
