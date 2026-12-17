# Nikon Z50 firmware reverse engineering: container, XOR keys, module pipeline, USB debugging, T-Kernel

[Русская версия](README.ru.md)

<!-- quick-start -->
**RU**  Этот проект документирует устройство пакета обновления Nikon Z50 и разбор его модулей. Начните с проверки того, как программа отличает корректные контейнеры от повреждённых.

**EN**  Explore the Nikon Z50 update package and its modules. Start by testing how the parser distinguishes valid containers from damaged ones.

## Проверка на ПК · Check on your PC

| Русский | English |
|---|---|
| Python 3.12 и NumPy. Тестовые контейнеры создаются на ПК. Файл Nikon и подключение USB не нужны. | Use Python 3.12 and NumPy. Tests use synthetic containers on your PC. No Nikon download or USB connection required. |
| `CONTAINER-PASS` означает, что пройдены 18 тестов. Для разбора реальной прошивки нужен свой пакет Nikon. | `CONTAINER-PASS` confirms 18 tests. To analyse a real firmware package, supply your own Nikon file. |

**Code → Download ZIP** · Распакуйте проект и откройте PowerShell в папке с [reproduce.py](reproduce.py). / Extract the project and open PowerShell in the folder containing [reproduce.py](reproduce.py).

```powershell
py -3.12 -m pip install numpy
py -3.12 -B reproduce.py
```

**RU** · [Контейнер](docs/container-format.ru.md) · [Модули](docs/module-pipeline.ru.md) · [Ghidra](z50-ghidra/README.ru.md)

**EN** · [Container](docs/container-format.md) · [Modules](docs/module-pipeline.md) · [Ghidra](z50-ghidra/README.md)

[Опыты по теме / Related tests (reports in Russian)](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/README.md) · [Все 12 серий / All 12 series](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/README.md)

<!-- /quick-start -->

[Ghidra and function indexes](z50-ghidra/README.md)

> **[Support the project](https://donatr.ee/zondst/)** · Development took nearly two months. Your support helps me continue researching the Nikon Z50, test new features on the camera and release updates.

A handbook on the firmware of the Nikon Z50 camera (EXPEED 6, C2.60): how the firmware
container and its XOR scheme work, how a module is patched and rebuilt, how the camera is
debugged over a USB cable without reflashes, and which OS runs inside the main module.
The documents come with small tools ([`tools/usb/`](tools/usb/), [`tools/container/`](tools/container/),
[`tools/evidence-tools/`](tools/evidence-tools/)), evidence tables extracted from the image bytes ([`evidence/`](evidence/)),
the primary research notes ([`docs/references/`](docs/references/)) and photos of live USB sessions.

**Honest framing.** Nothing here is Nikon source code. Reconstructed C is decompiler
output; function names are research annotations. Container "decryption" is an XOR scheme
whose integrity checks are CRC16, not signatures — CRC confirms structure, not install
security. Every claim carries its evidence class (legend below).

> **Safety.** Memory writes and function calls over USB are allowed **in video mode
> only** (property `D1A6==1`, debug gate `0x158e`/`0x2100`), the photo path is never
> touched. Never touch NVRAM, the 0x2016/0x2017/0x202c blocks, and no bitrate sweeps
> ≥180 Mbps on the camera. Recommended checks include byte-exact `--selftest` repacking, Unicorn, QEMU and a photo-safety probe. Check each build’s report for actual coverage.

## Status

- Confirmed on the camera: acceptance of a bare module on module-CRC16 alone; the
  "appended bytes + hook" technique; the service PTP channel and the FEE0–FEE7 debug
  subcommands (RAM/MMIO reads in video mode, in playback with the gate open); the NKA1
  loader and an app running on the camera; SMP T-Kernel and the "−6" syscall numbering
  rule.
- Never tested on the camera: the new Zf/Z5II/Z50II/Z6III/ZR packaging (payload not
  decrypted), porting the HEVC codec or a 10-bit mode from Z8/Z9 to the Z50, MMIO writes
  outside the whitelists, the T-Kernel console task output (where it goes on the Z50 is
  unverified).

## Status legend

| Tag | Meaning |
|---|---|
| **[CAM]** | confirmed on the physical camera |
| **[QEMU]** | executed by native firmware code in QEMU |
| **[UNI]** | executed by the code block in Unicorn |
| **[STATIC]** | static: image bytes / decompiled C, not executed |
| **[STATIC/QEMU]** | derived from image bytes, execution checked in QEMU |
| **[HYP]** | hypothesis, unverified; never present it as working |
| **[SDK]** | the second side of a comparison — public SDK sources (Socionext m10v) |
| **[EMU]** | model only: Unicorn / QEMU / test stand |

## Repository map

| Path | What it is |
|---|---|
| [docs/container-format.md](docs/container-format.md) | EXPEED 6 firmware container: header, module directory, CRC16 trailer; new (EXPEED 7) packaging status |
| [docs/xor-and-keys.md](docs/xor-and-keys.md) | XOR masks T1/T2/T3, key recovery from space padding, module-CRC16-only acceptance, donor firmware workflow |
| [docs/module-pipeline.md](docs/module-pipeline.md) | Patch → rebuild → verify pipeline for EG modules; appended-bytes + hook technique; chain rebuild |
| [docs/usb-debugging.md](docs/usb-debugging.md) | PTP vendor channel 0x94FD/FE/FF, service subcommand table, FEE0–FEE7 debug firmware, live RAM/MMIO reads |
| [docs/tkernel-os.md](docs/tkernel-os.md) | The OS inside the EG module: SMP T-Kernel, the "−6" syscall numbering rule, service registry, boot sequence |
| [docs/evidence-tables.md](docs/evidence-tables.md) | A reader's guide to the evidence tables: the table families, excerpts, what follows from them |
| [docs/references/](docs/references/README.md) | Primary curated write-ups the documents above are built from (Russian originals + English translations) |
| [docs/archive/](docs/archive/README.md) | archive of the original research reports: verbatim Russian originals and full English translations (addresses, experiment logs, probes) |
| [evidence/](evidence/README.md) | 17 text evidence tables: IRQ, CP15/EG startup, the IPCU and Bluetooth stack of the ARM926 core, EGL/OpenVG, shared identifiers with the m10v SDK |
| [evidence/camera/](evidence/camera/) · [guide](evidence/README.md) | 40 live on-camera session journals: HWPROBE, btscan v2–v7, NES S146–S150, LUTLAB, SAPP-RESUME r1–r13, SAPP-FILELOG |
| [evidence/zf/](evidence/zf/) · [guide](evidence/README.md) | 17 text data files of the Zf research stages (outputs of the [`tools/zf-research/`](tools/zf-research/) scripts) |
| [tools/usb/](tools/usb/) · [guide](tools/README.md) | Host-side PTP/WPD transport and debugger ([`z50_ptp.py`](tools/usb/z50_ptp.py), [`z50_debug.py`](tools/usb/z50_debug.py), [`z50_probe.py`](tools/usb/z50_probe.py), [`z50_record_test.py`](tools/usb/z50_record_test.py), [`z50_firmware_identity.py`](tools/usb/z50_firmware_identity.py)) |
| [tools/container/](tools/container/) · [guide](tools/README.md) | Container/donor analysis scripts ([`analyze_donors.py`](tools/container/analyze_donors.py), [`chain_rebuild.py`](tools/container/chain_rebuild.py), ...) |
| [tools/evidence-tools/](tools/evidence-tools/README.md) | The scripts behind the [`evidence/`](evidence/) tables (range disassembly, BL/BLX scan, SYSCONF, IRQ-vs-DTS comparison, PDF extraction) |
| [tools/fwpatch/](tools/fwpatch/README.md) | 29 builders of modified modules and SAPP images of the S147–S156 series on top of the owner's own decrypted stock file; no firmware images included |
| [tools/zf-research/](tools/zf-research/README.md) | 35 stage scripts of the Zf firmware research (stage2…stage11); the reports are [docs/references/ZF-*](docs/references/README.md) |
| [tools/nikon-fw-key-tool/](tools/nikon-fw-key-tool/README.md) | Verbatim copies of five files of the third-party project (GPL-3.0): key extraction, decryption, repacking and digest solving ([docs/xor-and-keys.md](docs/xor-and-keys.md), [docs/container-format.md](docs/container-format.md)) |
| [tools/research-scripts/](tools/research-scripts/README.md) | 24 one-off research scripts: the SAPPSTP series, EG disassemblers, EX1630 EX-MCU emulation, DSC BootLoader analysis |
| [`images/usb-live/`](images/usb-live/) | Photos of live USB debug sessions (embedded in [docs/usb-debugging.md, §5](docs/usb-debugging.md#5-live-session-photos)) |

**Ghidra, indexes and symbols live in the sibling repository
[z50-ghidra](z50-ghidra/README.md).** Moved there: the Ghidra 12.2 headless setup
(`docs/ghidra-setup`), the "how it was found" methodology (`docs/how-it-was-found`),
the headless export/import pipeline (`tools/ghidra/`), the full function index of the
EG C2.60 decompile ([`index/INDEX.csv`](z50-ghidra/index/INDEX.csv), 51,615 rows) and the symbol maps ([`symbols/`](z50-ghidra/symbols/),
including the hand-verified address map [`verified.json`](z50-ghidra/symbols/verified.json) and the T-Kernel svc tables).

## The workflow in one paragraph

1. **Decrypt.** Recover the three 256-byte XOR tables (T1/T2/T3) from the constant-fill
   space padding across four stock images, or reuse the published universal tables.
   Decrypt the body with a one-line per-256-byte-sector XOR; the module directory,
   per-module CRC16 and package CRC16 then validate the result ([`docs/xor-and-keys.md`](docs/xor-and-keys.md)).
2. **Decompile.** Ghidra headless on the decrypted EG module (`ARM:LE:32:v7`-class,
   base `0x10020000`, ~47k functions) — the setup recipe, the export pipeline and the
   server run are described in the sibling repository
   [z50-ghidra](z50-ghidra/README.md).
3. **Index.** The export becomes a browsable tree plus [`INDEX.csv`](z50-ghidra/index/INDEX.csv) (also
   [z50-ghidra](z50-ghidra/README.md), [`index/INDEX.csv`](z50-ghidra/index/INDEX.csv)). Look addresses up in the
   index — never grep the 47k-file decompile tree.
4. **Annotate.** Verify candidate functions statically (bytes, svc codes, string/xref
   chains), then in Unicorn, then in QEMU, then on the camera. Record each address with
   an evidence class in the symbol map
   [`../z50-ghidra/symbols/verified.json`](z50-ghidra/symbols/verified.json).
5. **Patch.** Edit module bytes at module-relative offsets, recompute the two CRC16s,
   keep the module length, name the package like Nikon does — the camera accepts a
   module on module-CRC16 alone ([`docs/module-pipeline.md`](docs/module-pipeline.md)).
6. **Debug live.** Flash a debug build once; after that read RAM/MMIO over the stock USB
   PTP channel (or the FEE0–FEE7 debug subcommands) while the camera is running
   ([`docs/usb-debugging.md`](docs/usb-debugging.md)).

Frames from the live USB sessions — shots taken **by the camera itself** (stock
DSC_nnnn numbering) while FEE reads ran over the cable: shooting and file writing go
on at the same time as remote RAM/MMIO reads.

| Live session | Ring buffer 40 | Working C2B session |
|---|---|---|
| ![Live USB session: a dark room in orange light, captured by the camera itself during FEE reads over the cable](images/usb-live/live-DSC0225.jpg)<br>*Frame DSC_0225 [CAM]: a dark room in orange light — the camera stays alive and keeps writing files while FEE reads run over the cable.* | ![Ring-buffer-40 session: glasses on a table in normal light, out of focus in the foreground](images/usb-live/ring40-DSC0239.jpg)<br>*Frame DSC_0239 [CAM]: the "glasses on a table" subject in normal light, glasses out of focus in the foreground, focus on the far plane.* | ![C2B session: room interior, a tripod with the mounted camera visible by the wardrobe on the right](images/usb-live/c2b-live-DSC0261.jpg)<br>*Frame DSC_0261 [CAM]: the same subject; a tripod with the mounted camera is visible by the wardrobe on the right — shooting and remote reads run in parallel.* |

The full row of live-session frames is in [docs/usb-debugging.md](docs/usb-debugging.md) (section 5).

## Related repositories

| Repository | Topic |
|---|---|
| [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.md) | open-gate patches (4K full-width) |
| [z50-linux](https://github.com/n510z/z50-linux/blob/main/README.md) | Linux on the camera SoC |
| [z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.md) | native QEMU model |
| [z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.md) | SAPP rescue channel |
| [z50-ghidra](z50-ghidra/README.md) | Ghidra: decompilation, indexes, symbols |
| [z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.md) | NKA app platform ([`z50_console.py`](mv10-workspace/apps/usb/z50_console.py) docs) |
| [z50-h264-codec](https://github.com/n510z/z50-h264-codec/blob/main/README.md) | video encoder RE |
| [z50-cpu-perf](https://github.com/n510z/z50-cpu-perf/blob/main/README.md) | CPU / performance facts |
| [nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.md) | GitHub scene survey |
| [z50-firmware-reconstruction](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.md) | readable C reconstruction of the EG module, symbol map, EG-RECON image |

## Credits (external work this builds on)

- **WonderLantern/nikon-fw-key-tool** — XOR table recovery, decrypt/repack with valid
  CRCs; five files of the project are copied verbatim into [`tools/nikon-fw-key-tool/`](tools/nikon-fw-key-tool/)
  (GPL-3.0; the license text is kept there too).
- **11ly322/nextz5-fw** — hardware-proven that the container digest is bypassed and a
  bare module is accepted on module-CRC16 alone; T1/T2/T3 masks are universal across
  Z5/Z6/Z7II/Z50/Z6II/Z8.
- **XinmiaoZhao/NikonFirmwarePatch** — Z8 open-gate/N-RAW patch anatomy (local clone
  studied; not redistributed here).
- **Origami-Forever/nikon-z50-3x3-grid** — independent data-only Z50 C2.60 patch whose
  EG module size matches our rebuild byte-for-byte.
- **summershrimp/NikonUnlock**, **Ekrynox/Nikon-Ekrynox-SDK** — MIT-licensed WPD/PTP
  transport references behind our independent [`tools/usb/z50_ptp.py`](tools/usb/z50_ptp.py).
- **tonyisgd/nikon-zf-firmware-probe** — negative result on the new (EXPEED 7) packaging.

## License and rights

This repository is published under a free license, **GNU GPL v3.0 or later**
(`GPL-3.0-or-later`); the license text is the [LICENSE](LICENSE) file in the
repository root. The license covers the own materials: the documentation, the
evidence tables, the own scripts and rebuild patches. Files without their own
SPDX header are covered by the repository license.

- Fourteen own files carry `GPL-3.0-or-later` SPDX headers (the headers are kept
  unchanged): [`tools/usb/z50_debug.py`](tools/usb/z50_debug.py), [`z50_ptp.py`](tools/usb/z50_ptp.py), [`z50_probe.py`](tools/usb/z50_probe.py), [`z50_record_test.py`](tools/usb/z50_record_test.py)
  and ten files of [`tools/fwpatch/`](tools/fwpatch/): `build_log155.py`, `build_log156.py`, `build_rmt152.py`,
  `build_rmt153.py`, `build_s149.py`, `build_usbwrite.py`, `log155.c`, `log156.c`,
  `rmt152.c`, `rmt153.c`; the headers match the repository license.

Files that carry another license keep it and are not relicensed:

| Files | License | Origin |
| --- | --- | --- |
| [`tools/nikon-fw-key-tool/`](tools/nikon-fw-key-tool/) — five verbatim copies of files of the third-party project (the upstream license text, `LICENSE`, is kept next to them) | GPL-3.0 | **WonderLantern/nikon-fw-key-tool** |

- The MIT-licensed `NikonUnlock` and `Nikon-Ekrynox-SDK` references are not copied here
  (our own transport code was written using them); the rest — see the links in the credits.
- Nikon firmware images are never committed to this repository.
- The pictures and frames of this research (including the frames showing a room interior)
  are published under the repository license by the maintainers' decision of 2026-12-06.

Anyone reusing the materials must name this repository and the original
repositories and projects listed in the Credits section.

## Provenance

The material was assembled from a local workspace; its original paths for reference:

- workspace: [EG reconstruction](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.md) — decompile tree (`firmware\auto`, 47k files),
  symbol maps, tooling; `firmware\INDEX.csv` now lives in z50-ghidra as [`index/INDEX.csv`](z50-ghidra/index/INDEX.csv).
- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — stock images and the chain rebuild tool; the
  `nikon-fw-key-tool` clone.
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — donor firmware research (unpacked Z6/Z8/Z9
  directories, stage reports — the originals of `docs/references/ZF-*`).
- workspace: [`emulator`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16) — QEMU model, debug-build engine, research notes
  (`docs\research\` — the original of `docs/references/PTP-DEBUGGER`);
- workspace: [`mv10`](mv10-workspace/) — the evidence tables (`evidence\` — the originals of
  [`evidence/`](evidence/)), the scripts that produced them (`tools\` — the originals of
  [`tools/evidence-tools/`](tools/evidence-tools/)) and the Socionext materials (`socionext-docs\`) used in the
  comparisons (November 2026).
- workspace: [`git/src/tools`](tools/usb/) — USB tools (the originals of [`tools/usb/`](tools/usb/)),
  Ghidra server recipes (now in z50-ghidra), NKA app sources.

## Update 2026-12-16

What was added after Dec 07 and where (in Russian): [UPDATE-2026-12-16.ru.md](UPDATE-2026-12-16.ru.md). Collection-wide summary: [../GAPS-AUDIT.md](https://github.com/n510z/z50-open-gate/blob/main/collection/GAPS-AUDIT.md).

## Guides and document catalogue (2026-12-16)

[DOCS-INDEX.md](DOCS-INDEX.md) — mv10 documents by topic; building firmware — [../z50-sd-mods/FIRMWARE-BUILD.md](https://github.com/n510z/z50-sd-mods/blob/main/FIRMWARE-BUILD.md).
