# tools/fwpatch — builders of modified modules and SAPP images

[Русская версия](README.ru.md)

29 builders of the research series of November 2026: the S147–S156 builds
(USB writes, remote screen and keys, touch, power journals, IMP memory layout)
and the SAPP rescue series for the camera bricked by the S155-LOG build
(EG1630WN). Every builder appends bytes on top of the owner's own decrypted
stock file and recomputes the CRCs — the technique itself is described in
[`docs/module-pipeline.md`](../../docs/module-pipeline.md); the service USB
channel used by S147/S148 is described in
[`docs/usb-debugging.md`](../../docs/usb-debugging.md); the on-camera run
journals live in [`evidence/camera/`](../../evidence/README.md); the rescue
series continues in the sibling repository
[z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.md).

> **Safety.** These scripts produce images meant to be written to the memory
> card of a live camera. S155-LOG (EG1630WN) bricked the camera at power-on,
> and the whole SAPP rescue series is the consequence of that experiment. Do
> not write any built image to a card before reading the corresponding
> documents and session journals; the photo path of the camera is never
> touched.

## Files

| File | What it is |
|---|---|
| [`build_usbwrite.py`](build_usbwrite.py) | S147-USBW: RAM write (FEE3) and remote call (FEE4) over the Nikon service channel, on top of the exact S148-USBW image |
| [`build_rmt152.py`](build_rmt152.py) | S152-RMT: see the camera screen and press its keys from the PC, on top of the exact S148-USBW |
| [`build_rmt153.py`](build_rmt153.py) | S153-TCH: touch events from the PC through the touch-panel service's own publisher |
| [`build_s149.py`](build_s149.py) | S149-MEM: memory layout for a taller IMP output frame, on top of the exact S148-USBW image |
| [`build_log155.py`](build_log155.py) | S155-LOG: a passive power-on journal in RAM on top of the exact S153-TCH image (EG1630WM.BIN) |
| [`build_log156.py`](build_log156.py) | S156-LOG: the S155 journal without exclusive accesses (S155 on EG1630WN bricked the camera) |
| [`build_sapp.py`](build_sapp.py) | SAPP recovery for a Z50 bricked by EG1630WN (the S155-LOG ldrex hooks) |
| [`build_sapp8.py`](build_sapp8.py) | SAPPFIX v13: a one-sector SAPP for the bricked Z50 (EG1630WN in NOR) |
| [`build_sapp_boot.py`](build_sapp_boot.py) | SAPPBOOT.BIN — full EG recovery: loads the S144 firmware via an MMU redirect |
| [`build_sapp_filelog.py`](build_sapp_filelog.py) | Card logger + optional RAM recovery, using the dumped DSC BootLoader API |
| [`build_sapp_full.py`](build_sapp_full.py) | SAPPFULL.BIN — EG + SC_Top pre-init + a GIC heartbeat |
| [`build_sapp_lcd.py`](build_sapp_lcd.py) | SAPPLCD.BIN — a minimal MMU+LCD test payload |
| [`build_sapp_recovery.py`](build_sapp_recovery.py) | A RAM recovery candidate; restores all WN hooks; never writes NOR |
| [`build_sappblnk.py`](build_sappblnk.py) | SAPPBLNK.BIN — a minimal probe: does code from the card run at all, without touching DDR |
| [`build_sappnor.py`](build_sappnor.py) | SAPPNOR.BIN — does the camera's NOR read back at 0x10000000 after the boot loader's card path |
| [`build_sapppll.py`](build_sapppll.py) | SAPPPLL.BIN — does the first PLL of 0x10023CC4 lock after the boot loader's card path |
| [`build_sapppll2.py`](build_sapppll2.py) | SAPPPLL2.BIN — which way does PLL 0x20024000 lock |
| [`build_sappstep.py`](build_sappstep.py) | SAPPSTEP.BIN — a step probe (one sector, copied by the loader's CPU path like SAPPBLNK) |
| [`fat32img.py`](fat32img.py) | Minimal FAT32 card images for emulator tests of the boot loader's card path |
| [`loader_e2e_probe.py`](loader_e2e_probe.py) | The full card-path check: the camera's own DSC BootLoader (HWBOOT dump) runs in QEMU from reset |
| [`sapp_e2e_probe.py`](sapp_e2e_probe.py) | The end-to-end SAPP check: broken WN in NOR, CPUs start in the SAPP payload at its load address |
| [`sapp_pio_log.py`](sapp_pio_log.py) | An experimental single-sector SDHCI logger; deliberately no filesystem writer |
| [`read_sapp_filelog.py`](read_sapp_filelog.py) | Decodes the single-sector SAPP PIO journal; Python standard library only |
| [`test_sapp_filelog.py`](test_sapp_filelog.py) | Executes actual payload instructions with mocked ROM I/O and SDHCI registers (Unicorn) |
| [`test_sapp_recovery.py`](test_sapp_recovery.py) | Executes the actual payload on a Cortex-A7, compares RAM, checks each core's MMU (Unicorn) |
| [`log155.c`](log155.c) | The C source of the S155-LOG journal: every hook trampoline saves r0–r3, r12, lr and calls the logger |
| [`log156.c`](log156.c) | The C source of the S156-LOG journal — the same journal without exclusive accesses |
| [`rmt152.c`](rmt152.c) | The C source of S152-RMT: remote screen and keys; three handlers reached from the operation-table dispatchers |
| [`rmt153.c`](rmt153.c) | The C source of S153-TCH: a touch event through the touch-panel service's publisher, on top of S152-RMT rev. 2 (EG1630WL) |

## How to run

Python 3; dependencies from the imports column of `FILES.tsv`: `keystone`
(keystone-engine — most builders), `capstone`, `unicorn` (the payload tests).
Workspace-only dependencies (not included): the `build_nka`, `build_z50`,
`build_diag_s20`, `video_profiles_lab`, `session_z50` modules.

```bash
python -m pip install keystone-engine capstone unicorn
python tools/fwpatch/build_rmt152.py --help
```

**Workstation paths:** 10 of the 29 scripts carry hard-coded paths of the
research workstation — edit the paths at the top of a script before running
it. **Firmware images:** 13 of the 29 scripts read firmware image or module
files — they are not, and never will be, part of the repository: the builders
are applied to the camera owner's own decrypted stock file.

## Status

Historical research scripts: kept as the record of how each result was
obtained; not maintained. Some builds were confirmed on the camera (the
`SAPP-RESUME-R1…R13`, `SAPP-FILELOG-R3`, `HWPROBE` journals in
[`evidence/camera/`](../../evidence/README.md)), the `test_sapp_*.py` tests
executed the actual payload in Unicorn, the boot loader card path ran in QEMU;
what exactly is proven and what is not — see the documents listed above.

## Licenses (facts)

10 files (6 `.py` and 4 `.c`) carry the `GPL-3.0-or-later` SPDX header — kept
unchanged; the other scripts carry no headers, none were added or removed. The
repository license is GNU GPL v3.0 or later (the [LICENSE](../../LICENSE) file in the repository root); the files without a header are covered by it.

## Provenance

- workspace: the S147–S156 and SAPP build series of the research workspace
  (the originals of the builders); the exact source folder is not recorded in
  `FILES.tsv`;
- file dates: 2026-11-15…2026-11-18 (from `FILES.tsv`).
