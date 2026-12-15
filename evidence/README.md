# evidence — text evidence tables

[Русская версия](README.ru.md)

Small text tables produced by our scripts while analysing the decrypted firmware
images of the Z50 (and sibling cameras for comparison). Every table row is an address,
a name, a number or a counter extracted from image bytes or recorded while executing
code in the emulator; the firmware images themselves are never committed to the
repository, so the payload names in the table headers refer to workspace files. The
scripts that produced the tables live in
[`tools/evidence-tools/`](../tools/evidence-tools/README.md); the human-readable
discussion of "what follows from them" is in
[`docs/evidence-tables.md`](../docs/evidence-tables.md).

## Contents

| File | Size, bytes | What it contains | How it was obtained | Tag |
|---|---:|---|---|---|
| [`irq-name-table-z50-z6-z30.txt`](irq-name-table-z50-z6-z30.txt) | 6,742 | GIC interrupt name tables from three images: Z50 (`eg1630_026000.bi.payload`, offset 0x532296), Z6 (`eg1620_038000.bi.payload`, 0x521816), Z30 (`z30-eg-stock.bin`, 0x592b16); numbers 0–218, names like `IPCU_0`, `H264`, `GEVG_GP` | locating the name table in the decrypted payload (see the file header) | [STATIC] |
| [`irq-name-table-z8-expeed7.txt`](irq-name-table-z8-expeed7.txt) | 2,950 | The interrupt name table of the Z8 C3.12 (EXPEED 7, eg2070 payload, near offset 0x14e70c0): `W521C`, `PRORES`, `PERSUIT_*`, `XM6_*` — a different SoC generation | same method (file header) | [STATIC] |
| [`cp15-register-reads.txt`](cp15-register-reads.txt) | 680 | Counts of `MRC p15` instructions (ARM and Thumb) in the Z50 and Z6 payloads by register: MPIDR, SCTLR, ACTLR, CPACR, TTBR0, CNTFRQ, CCSIDR, CLIDR, CBAR, PMCR | static scan of code words (file header) | [STATIC] |
| [`z50-cp15-boot-disasm.txt`](z50-cp15-boot-disasm.txt) | 2,681 | Disassembly of the stretches around the CBAR reads (0x10020324/0x10020334), CNTFRQ (0x10020124) and ACTLR (0x1002bcdc) | capstone over ranges ([`tools/evidence-tools/dump_ranges.py`](../tools/evidence-tools/dump_ranges.py)) | [STATIC] |
| [`z50-boot-sequence.txt`](z50-boot-sequence.txt) | 14,791 | The EG startup walkthrough: entry 0x10020000 → 0x1002bc88, SCTLR/ACTLR/VBAR setup, per-core stacks from MPIDR, the WFE wait of non-primary cores, block copies | capstone over ranges (`dump_ranges.py`) | [STATIC] |
| [`arm926-ipcu-command-map.txt`](arm926-ipcu-command-map.txt) | 10,206 | The 115 commands of the ARM926 IPCU dispatcher (0xc1018db8): for each — group/code, 8 message words and the reply (`CAM_*_ACCEPT`) or a no-reply/crash record | executing the handlers in Unicorn (the "no post … UC_ERR_EXCEPTION" entries are the execution log) | [UNI] |
| [`arm926-ipcu-handlers.txt`](arm926-ipcu-handlers.txt) | 8,511 | Disassembly of all 115 handlers of the table at 0xc123fdb4 (file header) | capstone over the handler table | [STATIC] |
| [`z50-arm926-cam-codes.txt`](z50-arm926-cam-codes.txt) | 4,262 | The decoding of the `CAM_*` codes (0x1000–0x510c: BT management, SPP, FTP, BLE/GATT, events) via the naming function 0xc1091508, header: "executed" | executing the naming function in Unicorn | [UNI] |
| [`z50-arm926-bt-adr-xrefs.txt`](z50-arm926-bt-adr-xrefs.txt) | 1,748 | PC-relative references to the ARM926 BT-stack strings (`SPP_Open`, `Pairing OK`, `CAM_LE_SCAN_REPORT` …) with the string addresses and the referencing instructions | static search of ADR references in the blob (file header) | [STATIC] |
| [`z50-arm926-bt-string-xrefs.txt`](z50-arm926-bt-string-xrefs.txt) | 1,206 | The same strings with their literal pools; plus the chip string `BCM4345C0_003.001.025.0187.0364` and the note that `A926_COM_RX/TX` are absent from the blob (they are in the EG image at 0x10552396) | static literal search (file header) | [STATIC] |
| [`z50-eg-arm926-ch2-callers.txt`](z50-eg-arm926-ch2-callers.txt) | 4,255 | The wrapper 0x1030cc1c (IPCU channel 2) and all its call sites in EG code with the command-index constant in r0 (114 commands) | capstone + parsing the constants before each `bl` | [STATIC] |
| [`z50-eg-bt-wrappers-ch6.txt`](z50-eg-bt-wrappers-ch6.txt) | 1,260 | The EG wrappers calling the IPCU send 0x1030b402 on channel 6 (the Bluetooth CAM API): 22 calls with command codes 0x00–0x15 | parsing the calls of 0x1030b402 (file header) | [STATIC] |
| [`z50-eg-bt-wrapper-callers.txt`](z50-eg-bt-wrapper-callers.txt) | 3,796 | For each channel-2 command — the EG wrapper and its caller address (an atlas of 114 commands), plus the second layer around Inquiry/GetRemoteName | parsing the wrapper calls | [STATIC] |
| [`z50-eg-bt-event-handlers.txt`](z50-eg-bt-event-handlers.txt) | 3,525 | Registrations of the BT event handlers in EG (registrar 0x102fa2ca): codes 0x4000–0x510c (`CAM_SPP_CONNECT`, `CAM_PAIRING_COMPLETE` …) and codes 0x900x/0xa00x | parsing the registrar calls (file header) | [STATIC] |
| [`z50-egl-entry-table.txt`](z50-egl-entry-table.txt) | 2,360 | The EGL name→function table (41 entries, image 0x11d0e300–0x11d0e488, .data copy 0xc1800cec), including the `DMP`/`DMPX` extensions | reading the table from the image (file header) | [STATIC] |
| [`z50-openvg-egl-entry-table.txt`](z50-openvg-egl-entry-table.txt) | 4,626 | The OpenVG/VGU name→function table (111 entries, image 0x11d0e720–0x11d0ea98, .data copy 0xc180110c), including `vgImageSubDataYUVsemiplanarDMP` etc. | reading the table from the image (file header) | [STATIC] |
| [`m10v-sdk-vs-z50-common-identifiers.txt`](m10v-sdk-vs-z50-common-identifiers.txt) | 20,349 | Identifiers shared by the Z50 image and the public Socionext m10v SDK: rows of the form "name, counter, SDK file" (295 rows, `Abstract` … `xFFFFFFFF`) | matching the image strings against the SDK `target\cpu_tkernel\` tree; the file carries no header of its own | [STATIC] + [SDK] |

## evidence/camera/ — on-camera session journals

Journals of live sessions on the Z50 camera (the research series of
13–18 November 2026): 16 text logs at the top level, 8 LUTLAB journals in `lutlab/`
and `lutlab2/`, and 14 SAPP session folders with a result note in two languages
(`result.ru.md` / `result.md`). The builds behind these journals are assembled by
[`tools/fwpatch/`](../tools/fwpatch/README.md) and
[`tools/research-scripts/`](../tools/research-scripts/README.md); the live
USB method is described in [`docs/usb-debugging.md`](../docs/usb-debugging.md).

| Group | Files | What it proves | Tag |
|---|---|---|---|
| HWPROBE | `HWPROBE-1/3/4-2026-11-14.TXT` | live CPU register reads over USB: CPSR, MIDR `410FC075`, CTR, TLBTR | [CAM] |
| btscan | `btscan-v2…v7-2026-11-13.txt` | the step-by-step bring-up of the ARM926 Bluetooth stack on the camera: flags, handler registration, the `BluetoothService` call | [CAM] |
| NES | `nes146…nes150-*-2026-11-13/14.txt` | the HID gamepad and the NES-app logs of the S146–S150 builds: frames, sound, block resyncs | [CAM] |
| LUTLAB | [`lutlab/LUTLAB.TXT`](camera/lutlab/LUTLAB.TXT), `lutlab2/LUTLAB*.TXT` | the LUT hook on the live camera: the resident block, the T0/T1 curves, replacements; versions 2.4–2.6 — hangs | [CAM] |
| SAPP-RESUME | the `SAPP-RESUME-R1…R13-2026-11-17/18/` folders (`result.ru.md` / `result.md`; R13 also [`s155-bootlog.txt`](camera/SAPP-RESUME-R13-2026-11-18/s155-bootlog.txt) and [`compare-camera-vs-qemu.txt`](camera/SAPP-RESUME-R13-2026-11-18/compare-camera-vs-qemu.txt)) | a series of 13 SAPP launches on the camera bricked by S155-LOG: where the boot stopped, the bootlog marks; r13 compares the camera against QEMU | [CAM] |
| SAPP-FILELOG | [`SAPP-FILELOG-R3-2026-11-17/result.ru.md`](camera/SAPP-FILELOG-R3-2026-11-17/result.ru.md) / `result.md` | the filelog-r3 card logger: launched with Playback+Menu+OK on battery insert, the "finish" state | [CAM] |

The SAPP rescue series continues in the sibling repository
[z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.md).

## evidence/zf/ — data of the Zf research stages

17 text files — the outputs of the 35 stage scripts from
[`tools/zf-research/`](../tools/zf-research/README.md). The same-named copies
of these scripts that used to sit here next to the data have been removed:
the folder keeps data only.

| Group | Files | What it contains | Tag |
|---|---|---|---|
| new-packaging probe | [`zf-probe.txt`](zf/zf-probe.txt), [`new-scheme-probe.txt`](zf/new-scheme-probe.txt) | the negative result of the Zf new (EXPEED 7) packaging probe: the payload is not decrypted | [STATIC] |
| stage2 | [`stage2-log.txt`](zf/stage2-log.txt), [`stage2-xrefs-log.txt`](zf/stage2-xrefs-log.txt) | journals of the static evidence inventory and the donor xref scans | [STATIC] |
| stage3 | [`z50-register-writer.disasm.txt`](zf/z50-register-writer.disasm.txt), [`z6-register-writer-2754bc.disasm.txt`](zf/z6-register-writer-2754bc.disasm.txt) | disassembly of the Z50 encoder register writer and the Z6 match | [STATIC] |
| stage5 | [`stage5-z50-queue.disasm.txt`](zf/stage5-z50-queue.disasm.txt) | disassembly of the Z50 buffer-queue regions | [STATIC] |
| stage7 | [`stage7-z50-dma.disasm.txt`](zf/stage7-z50-dma.disasm.txt) | disassembly of the DMA regions | [STATIC] |
| stage8 | [`stage8-cp15-candidates.txt`](zf/stage8-cp15-candidates.txt), [`stage8-encoder-reads.disasm.txt`](zf/stage8-encoder-reads.disasm.txt), [`stage8-ex-controller.disasm.txt`](zf/stage8-ex-controller.disasm.txt), [`stage8-startup-driver.disasm.txt`](zf/stage8-startup-driver.disasm.txt) | CP15 read candidates, encoder MMIO reads, the EX controller, the startup driver | [STATIC] |
| stage9 | [`stage9-channel-run.txt`](zf/stage9-channel-run.txt), [`stage9-channel.disasm.txt`](zf/stage9-channel.disasm.txt), [`stage9-format-callers.disasm.txt`](zf/stage9-format-callers.disasm.txt), [`stage9-navigation.c.txt`](zf/stage9-navigation.c.txt), [`stage9-table-dispatch.c.txt`](zf/stage9-table-dispatch.c.txt) | the pipeline channels and their allocation, the format callers, navigation and the table dispatcher | [STATIC] |

The stage reports: [`ZF-DONORS-REPORT`](../docs/references/ZF-DONORS-REPORT.md),
[`ZF-STAGE3-REGISTER-TRACE`](../docs/references/ZF-STAGE3-REGISTER-TRACE.md),
[`ZF-STAGE6-CAPABILITIES-ISP-HDMI`](../docs/references/ZF-STAGE6-CAPABILITIES-ISP-HDMI.md),
[`ZF-STAGE8-CPU-ASICS-DRIVER`](../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.md),
[`ZF-STAGE10-LIVE-USB`](../docs/references/ZF-STAGE10-LIVE-USB.md),
[`ZF-STAGE11-RECORDING-HARDWARE`](../docs/references/ZF-STAGE11-RECORDING-HARDWARE.md)
(each in both languages; the full map is
[`docs/references/README.md`](../docs/references/README.md)).

## Tags

| Tag | Meaning |
|---|---|
| **[CAM]** | confirmed on the physical camera (the [`evidence/camera/`](camera/) journals) |
| **[STATIC]** | derived from image bytes / disassembly, not executed |
| **[UNI]** | the code was executed in Unicorn (tables recording that execution) |
| **[SDK]** | the second side of the comparison — the public Socionext m10v SDK sources |

The general repository legend ([CAM]/[QEMU]/[STATIC]/[HYP] …) is in the
[root README](../README.md).

## Related documents

[docs/evidence-tables.md](../docs/evidence-tables.md) — the reader's guide to the table
families · [docs/tkernel-os.md](../docs/tkernel-os.md) ·
[docs/container-format.md](../docs/container-format.md) ·
[docs/usb-debugging.md](../docs/usb-debugging.md) ·
[tools/evidence-tools/](../tools/evidence-tools/README.md)

## Provenance

- workspace: [`mv10/evidence`](../mv10-workspace/evidence/) — the originals of all 17 files
  (November 2026, copied into the repository with unchanged content);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — the originals of the scripts
  ([`tools/evidence-tools/`](../tools/evidence-tools/));
- the payload files named in the headers (`eg1630_026000.bi.payload`,
  `eg1620_038000.bi.payload`, `z30-eg-stock.bin`, the eg2070 payload of the Z8) are
  workspace files and are not part of the repository.
