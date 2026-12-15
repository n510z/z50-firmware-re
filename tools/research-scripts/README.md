# tools/research-scripts — one-off research scripts

[Русская версия](README.ru.md)

24 scripts of the research series of 17–20 November 2026: the rescue SAPPSTP
series (step-by-step DDR/PLL/MMU init), one-off disassemblers and scanners
over the decrypted EG modules (`egdis`, `lin`, `xref`, `ptrscan`, `flow`,
`boot_scan`), EX1630 EX-MCU emulation on Unicorn ([`exemu/`](exemu/), [`exemu2/`](exemu2/)), NVRAM
PDAF parsing and the DSC BootLoader study of 20 November
([`research-fwupd-2026-11-20/`](research-fwupd-2026-11-20/): ADR scan, reset gate disassembly, container
structure check and the K8/header-digest hypothesis), and the GitHub search
inventory build. The SAPPSTP results are in the
[`evidence/camera/`](../../evidence/README.md) journals and in the sibling
repository [z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.md); the container check — in
[`docs/container-format.md`](../../docs/container-format.md); the EX MCU — in
[`docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.md`](../../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.md);
the inventory — in
[nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.md).

## Files

| File | What it is |
|---|---|
| [`boot_scan.py`](boot_scan.py) | A boot-code scan (capstone) |
| [`build_fix3.py`](build_fix3.py) | The SAPPSTP series: PLL init 0x04281000 |
| [`build_inventory_2026-11-20.py`](build_inventory_2026-11-20.py) | Builds INVENTORY-2026-11-20.md from GitHub search JSON (pages 1–3, 50 per page) |
| [`build_step2.py`](build_step2.py) | SAPPSTP2.BIN — incremental diagnostics: DDR init + copy test + MMU test |
| [`build_step4.py`](build_step4.py) | SAPPSTP4.BIN — the SAPPSTEP prefix + copy + PATCH + MMU + jump |
| [`build_stp6.py`](build_stp6.py) | SAPPSTP6.BIN — the complete recovery SAPP |
| [`build_v1_lcd.py`](build_v1_lcd.py) | Three recovery variants with LCD |
| [`egdis.py`](egdis.py) | Disassembles EG1630WE regions (VA = file + 0x10020000) |
| [`flow.py`](flow.py) | Tries 4 bytes for ARM; 2 then 4 for Thumb, following the flow |
| [`lin.py`](lin.py) | Linear disassembly (capstone; no first comment) |
| [`parse_pdaf_032.py`](parse_pdaf_032.py) | Offline parse of NVRAM items 0x32 (PDAF positions) and 0x23 (parameters) |
| [`ptrscan.py`](ptrscan.py) | A pointer/literal-pool scan (no first comment) |
| [`xref.py`](xref.py) | Cross-references: `addr mode bytes` → mnemonic and operands |
| [`afcmp/cmp.py`](afcmp/cmp.py) | AF data comparison (no first comment) |
| [`exemu/decode_tables.py`](exemu/decode_tables.py) | Decodes runtime pin tables from ram-dump.bin (EX1630 02.10.00 emulated boot) |
| [`exemu/poweron_test.py`](exemu/poweron_test.py) | Drives EX1630 to RTOS idle, then synthetically invokes the power-on (0x0802E0DC) and power-off (0x0802E1D0) handlers, capturing GPIO writes |
| [`exemu/probe_uc.py`](exemu/probe_uc.py) | A minimal Unicorn probe: `ldr/str/wfi/bkpt` |
| [`exemu/run_ex1630.py`](exemu/run_ex1630.py) | Emulates the EX-MCU firmware ex1630_021000.bi (STM32F407-class Cortex-M4F) on Unicorn |
| [`exemu2/ex_feed.py`](exemu2/ex_feed.py) | Feeds SoC frames into the emulated EX MCU (USART2 RX) and watches |
| [`research-fwupd-2026-11-20/adr_scan.py`](research-fwupd-2026-11-20/adr_scan.py) | Scans the DSC BootLoader (ARM) for PC-relative string references (ADR = add/sub rd, pc, #imm) |
| [`research-fwupd-2026-11-20/gate_disasm.py`](research-fwupd-2026-11-20/gate_disasm.py) | The reset entry path 0x12650..; doc19 cites 0x126B4 checking port7 bit9 @0x0428201C |
| [`research-fwupd-2026-11-20/gate_disasm2.py`](research-fwupd-2026-11-20/gate_disasm2.py) | Continues the gate disassembly (no first comment) |
| [`research-fwupd-2026-11-20/strings_scan.py`](research-fwupd-2026-11-20/strings_scan.py) | A DSC BootLoader string scan (no first comment) |
| [`research-fwupd-2026-11-20/z50_container_check.py`](research-fwupd-2026-11-20/z50_container_check.py) | Verifies the Z50 container structure and module CRCs; tests the K8/header-digest hypothesis |

## How to run

Python 3; dependencies from the imports column of `FILES.tsv`: `capstone`,
`keystone` (keystone-engine), `unicorn`; [`exemu2/ex_feed.py`](exemu2/ex_feed.py) imports
`run_ex1630` from the neighbouring [`exemu/`](exemu/) folder.

```bash
python -m pip install capstone keystone-engine unicorn
python tools/research-scripts/egdis.py --help
```

**Workstation paths:** 17 of the 24 scripts carry hard-coded paths of the
research workstation — edit the paths at the top of a script before running
it. **Firmware images:** 5 of the 24 scripts read image or module files — the
images themselves are not part of the repository: the scripts are applied to
the camera owner's own decrypted stock file.

## Status

Historical research scripts: kept as the record of how each result was
obtained; not maintained. The SAPPSTP series was tried on the camera after
the S155-LOG brick (the r1–r13 journals); EX1630 was executed in Unicorn only
[UNI]; the container check and the K8 hypothesis are statics [STATIC].

## Licenses (facts)

`build_inventory_2026-11-20.py` carries the `GPL-3.0-or-later` SPDX header —
kept unchanged; the other scripts carry no headers, none were added or
removed. The repository license is GNU GPL v3.0 or later (the [LICENSE](../../LICENSE) file in the repository root); the files without a header are covered by it.

## Provenance

- workspace: the SAPPSTP/EXEMU/fwupd series of the research workspace (the
  originals of the scripts); the exact source folder is not recorded in
  `FILES.tsv`;
- file dates: 2026-11-17…2026-11-20 (from `FILES.tsv`).
