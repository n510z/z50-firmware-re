# Primary notes (references)

[Русская версия](README.ru.md)

Curated primary notes on which the repository's main documents are built
([`../container-format.md`](../container-format.md), [`../usb-debugging.md`](../usb-debugging.md), [`../tkernel-os.md`](../tkernel-os.md)). These are archival
copies from the workspace: the Russian text is kept as written — it is the historical
primary source; the English version is a full translation. Workspace paths inside the
notes (`reports/…`, `output/…`, `zf-research/…`) refer to the original workspace, not to
this repository; each note's original is named in its header and in the table below.

| Note | What it is about | Date | Original (workspace) |
|---|---|---|---|
| [PTP-DEBUGGER](PTP-DEBUGGER.md) · [ru](PTP-DEBUGGER.md) | Discovery of the 0x94FD/FE/FF service PTP channel, the WPD transport with no custom driver, the subcommand dispatcher analysis, the S69-dbg build (FEE0–FEE2), the USB debugger plan | 2026-11-02 | [`emulator/docs/research/PTP-DEBUGGER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/PTP-DEBUGGER-RU.md) |
| [ZF-DONORS-REPORT](ZF-DONORS-REPORT.md) · [ru](ZF-DONORS-REPORT.md) | Donor firmware for 10-bit/H.265: downloading and verifying Zf/Z50II/Z8/Z9, HEVC/VPU markers, donor selection, an honest portability assessment | 2026-11-12 | [`zf-research/REPORT-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/REPORT-RU.md) |
| [ZF-STAGE2-Z6-Z8-Z9-422](ZF-STAGE2-Z6-Z8-Z9-422.md) · [ru](ZF-STAGE2-Z6-Z8-Z9-422.md) | The Z6 / Z8 / Z9 firmwares as donors of 10 bit and 8-bit 4:2:2 for the Z50 (static analysis) | 2026-11-12 | [`zf-research/STAGE2-Z6-Z8-Z9-422-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE2-Z6-Z8-Z9-422-RU.md) |
| [ZF-STAGE3-REGISTER-TRACE](ZF-STAGE3-REGISTER-TRACE.md) · [ru](ZF-STAGE3-REGISTER-TRACE.md) | H.264 parameters traced down to the 0x2407xxxx hardware registers; the E30 register formula; a byte-level comparison with the Z6 | 2026-11-12 | [`zf-research/STAGE3-REGISTER-TRACE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE3-REGISTER-TRACE-RU.md) |
| [ZF-STAGE4-BUFFERS-HEVC-LIMITS](ZF-STAGE4-BUFFERS-HEVC-LIMITS.md) · [ru](ZF-STAGE4-BUFFERS-HEVC-LIMITS.md) | Deep dive: Z50 input frames, Z8/Z9 HEVC addresses, Z6 HDMI and the new packages | — | [`zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md) |
| [ZF-STAGE6-CAPABILITIES-ISP-HDMI](ZF-STAGE6-CAPABILITIES-ISP-HDMI.md) · [ru](ZF-STAGE6-CAPABILITIES-ISP-HDMI.md) | The source of the VPU flags (matched to Wave5), binding the Z50 recording buffer to the pool and the ISP handler, the Z6 HDMI entries, the new-packaging hypothesis limits | 2026-11-12 | [`zf-research/STAGE6-CAPABILITIES-ISP-HDMI-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE6-CAPABILITIES-ISP-HDMI-RU.md) |
| [ZF-STAGE8-CPU-ASICS-DRIVER](ZF-STAGE8-CPU-ASICS-DRIVER.md) · [ru](ZF-STAGE8-CPU-ASICS-DRIVER.md) | The CPU and EG startup (CP15/VBAR/MPIDR/CNTFRQ), what AH264Driver/H264EV1/SOFTUNE actually mean, H.264 register reads, the STM32F4-family EX controller | 2026-11-13 | [`zf-research/STAGE8-CPU-ASICS-DRIVER-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE8-CPU-ASICS-DRIVER-RU.md) |
| [ZF-STAGE10-LIVE-USB](ZF-STAGE10-LIVE-USB.md) · [ru](ZF-STAGE10-LIVE-USB.md) | The first live USB memory snapshot of the Z50: camera identification, sample matches against the S138 image, live-data confirmation of the resource allocator, channels and sizes of the type-0 nodes | 2026-11-13 | [`zf-research/STAGE10-LIVE-USB-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE10-LIVE-USB-RU.md) |
| [ZF-STAGE11-RECORDING-HARDWARE](ZF-STAGE11-RECORDING-HARDWARE.md) · [ru](ZF-STAGE11-RECORDING-HARDWARE.md) | A real recording cycle on the connected camera: mode 9 instead of the earlier candidate, channels and sizes during recording, the downloaded MOV file with the SPS parse (H.264 High@5.1, 4:2:0, 8 bit) | 2026-11-13 | [`zf-research/STAGE11-RECORDING-HARDWARE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE11-RECORDING-HARDWARE-RU.md) |

The evidence classes inside the notes follow the repository legend
([CAM]/[QEMU]/[UNI]/[STATIC]/[HYP] — see the [README](../../README.md)).
