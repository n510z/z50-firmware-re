# Nikon Z50: 10-bit video / H.265 donors

[Русская версия](ZF-DONORS-REPORT.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\REPORT-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/REPORT-RU.md), 2026-11-12.

Date: 2026-11-12. A static analysis of files was performed; the camera was not
reflashed.

## Conclusion

The Z8 and Z9 are more useful research donors than the Zf: their downloaded firmware
could be decrypted and verified. They contain the HEVC driver, tasks, 10-bit MOV
settings and hardware VPU diagnostics. This is not a ready portable codec: compatibility
with Z50 hardware is not established. There are currently no grounds to promise H.265 or
true 10-bit to the Z50's card. At the same time, the impossibility of any 10-bit Z50
mode is also not proven.

The Z50II is close in camera format but uses EXPEED 7 and the new firmware packaging.
The name overlap with the Z50 does not make its firmware compatible with the first Z50.

## What was downloaded and verified

All new BINs came from the official Nikon website. The originals are preserved in that
folder.

| Image | Size, bytes | Result |
|---|---:|---|
| Z_f_0301.bin | 107820261 | Marker at 0x260, not decrypted |
| Z50_2_0111.bin | 107828357 | Marker at 0x260, not decrypted |
| Z_8_0312.bin | 99051117 | Decrypted; directory, 5 module CRCs and package CRC verified |
| Z_9_0533.bin | 101846611 | Decrypted; directory, 6 module CRCs and package CRC verified |
| Z_50_0260.bin, existing original | 31972272 | Control comparison; directory, 3 module CRCs and package CRC verified |

SHA-256 of all images and extracted modules: `analysis.json`. Download sources for
Z50II/Z8/Z9: `*-download.json`; the download pages are also saved. The Zf page:
https://downloadcenter.nikonimglib.com/en/download/fw/586.html .

To recover the XOR transform, the existing pair of the original Z50 BIN and
`emulator/firmware/extracted/Z_50_0260.decrypted` was used. Before use, the CRCs of the
decrypted package were verified, then the recovered result was checked byte-for-byte
against that pair. With the same transform, the independent Z8/Z9 packages were
successfully verified. CRC confirms structural integrity, not a digital signature and
not install security.

Extracted `.payload` files exclude the last two module CRC bytes. Their hashes therefore
differ from the project's older CRC-preserving files; the executable data is unchanged.

## Check of the referenced repository

Local copy: `nikon-zf-firmware-probe`, commit `f8c75f32f1198318ddfbc6be5a78538780c01ff8`.
The legacy-parsing tool: the existing `z50-work/nikon-fw-key-tool`, commit
`33426e892afd329a3b366b73776bcf53b9ac4ee8`.

The whole `zf_firmware_probe.py` was reviewed: it searches for 32 spaces at 0x260,
normalizes 256-byte sectors, and tests the old XOR-table hypothesis. It does not recover
the tables itself. With tables supplied, it prints a result only after validating the
directory and CRCs.

Local run on the Zf: 421170 sectors, 0 repeated normalized sectors at different offsets.
On Zf + Z50II: 842372 sectors, also 0. Logs: `zf-probe.txt`, `new-scheme-probe.txt`.
This is the absence of one specific signature of the old recovery method, not a proof of
AES or of the absence of every XOR scheme. The Zf video encoder implementation could not
be recovered from these files.

## Donor selection

| Model | The needed video recording | Suitability for the current research |
|---|---|---|
| Z8 | H.265 10-bit and ProRes 422 HQ 10-bit in-camera | Primary donor: EG extracted, driver strings available |
| Z9 | H.265 10-bit in-camera | Second donor for matching common interfaces |
| Z50II | H.265 10-bit to card, SDR/HLG/N-Log | A useful functional reference, but the image is not decrypted |
| Zf | H.265 10-bit to card, SDR/HLG/N-Log | The same packaging problem |
| Z6 / Z6II | 10-bit N-Log over HDMI; the Z6II also HLG | More interesting for the EXPEED 6 pipeline research, but not ready donors for in-camera 10-bit recording |

Official sources:

- Z50, EXPEED 6: https://imaging.nikon.com/imaging/lineup/mirrorless/z_50/
- Zf, EXPEED 7 and in-camera recording: https://imaging.nikon.com/imaging/lineup/mirrorless/z_f/
- Z50II, EXPEED 7 and in-camera recording: https://imaging.nikon.com/imaging/lineup/mirrorless/z50_2/
- Z8, EXPEED 7 and in-camera recording: https://imaging.nikon.com/imaging/lineup/mirrorless/z_8/
- Z8, formats: https://onlinemanual.nikonimglib.com/z8/en/video_file_types_40.html
- Z9, H.265 modes: https://onlinemanual.nikonimglib.com/z9/en/06_video_recording_02.html
- Z6, EXPEED 6 and HDMI: https://imaging.nikon.com/imaging/lineup/mirrorless/z_6/
- Z6II, Dual EXPEED 6: https://imaging.nikon.com/imaging/lineup/mirrorless/z_6_2/index.html
- Z6II, 10-bit HDMI: https://imaging.nikon.com/imaging/information/products_history/

The Z6/Z6II firmware was not analyzed in this work. The table is not a claim that no
other Nikon with suitable modes exists; practically useful candidates were chosen.

## Concrete findings in the Z8/Z9

Below are **string offsets inside the extracted EG**, not function addresses and not
register addresses.

| String | Z8 3.12 | Z9 5.33 |
|---|---|---|
| AHevcDriver | 0x4ccbefb | 0x4ccf4cb |
| HevcSem0 | 0x14f384c | 0x14ad8ac |
| HEVC_0 | 0x4ccde61 | 0x4cd1975 |
| HEVC_1 | 0x4ccde7d | 0x4cd1991 |
| eDSID_Setting_H265Mov10bitToneMode | 0x401ba33 | 0x33d8f32 |
| vdi_allocate_dma_memory | 0x14f3af0 | 0x14adb50 |
| ENC_SET_PARAM | 0x14f5094 | 0x14af0f4 |
| VCE_BIN_PIC_PARAM | 0x14f6419 | 0x14b0479 |

There is diagnostics of the VPU common buffer, physical/virtual DMA addresses, product
ID, SET_FRAMEBUF, INIT_VPU, VCE encoder registers, command queues, SRAM. Decoding
functions are nearby too; for example, `hevc_dec_parser_irq` must not be presented as
evidence of encoding. The presence of `ENC_SET_PARAM`, encoder-only diagnostics and the
HEVC driver gives more concrete entry points, but the recording call graph has not been
recovered yet.

`codec-marker-comparison.json` holds the exact search results. `Z_8_0312/hevc-vpu-context.txt`
and the analogous Z9 file preserve the context. In the Z50 EG none of the listed
HEVC/VPU markers were found; `H264EV1` was found at 0x29ee20. Absence of strings does
not prove the physical absence of a block or hidden code.

## What "10-bit color" means

Depth, subsampling, the tone curve and the codec are different parameters. 10 bits give
1024 possible codes per component versus 256 at 8 bits; the working video range may not
use all codes. This by itself does not guarantee a greater sensor dynamic range.

For the Zf Nikon documents YCbCr 4:2:0, H.265, long-GOP, MOV, Linear PCM audio and the
SDR/HLG/N-Log choice. In 4:2:0, one Cb and one Cr fall per 2x2 block of luma samples;
this is not RGB with three full-size color planes. Source:
https://onlinemanual.nikonimglib.com/zf/en/video_file_types_39.html . Analogous
parameters are documented for the Z50II and the Z8's H.265.

The principal chain: sensor → image processing with sufficient precision → tone curve
and YCbCr → buffers of the needed width → encoder → MOV multiplexer → card. The exact
memory format of the Zf/Z8 (packing, stride, tiles, DMA) cannot be established from a
specification alone. It must not be declared P010 without researching the driver.

Appending two zero bits to a finished 8-bit image does not restore the lost gradations.
Editing the MOV header does not turn H.264 into H.265. Raising the bitrate also does not
change the sample depth.

For scale: one dense 3840x2160 YCbCr 4:2:0 10-bit frame is 15552000 bytes; at 30 fps
that is 466560000 bytes/s before compression and without extra reads/writes. Storing
every sample in a 16-bit word raises the stream to 746496000 bytes/s. This is a format
calculation, not a measurement of a specific Nikon's memory.

## What was checked in the existing Z50 analysis

Reconstructed functions were reviewed (this is Ghidra C, not Nikon source):

- `0x101271c4 encoder_input_select`: plane sizes, alignment and addresses; the next
  plane's address is computed from width and height. Moving to wider samples will
  require checking this scheme.
- `0x10276bec encoder_parameters`: copying mode parameters, bitrate fields +8/+0xc,
  parameter switches. No H.265/10-bit switch was found here; assigning that meaning to
  an unknown byte is not allowed.
- `0x10276b42 encoder_buffer_layout`: fixed memory-area sizes for the mode variants.
  Depth cannot be increased without reconciling the sizes and consumers.
- `0x10276caa encoder_setup`: parameter assembly and submission via
  `encoder_service_submit`, event waits and buffer calculations.

The source files in `firewere/firmware/auto/services/capture` and `services/storage`
were checked. Function names are project annotations. Some decompilations contain
warnings, so instruction-level verification is required before any edits.

## Practical assessment and the next frontier

1. Directly copying the Z8/Z9 HEVC module into the Z50 is unjustified: VPU
   compatibility, register map, IRQs, microcode, memory and ABI are unknown. EXPEED 6
   versus EXPEED 7 deepens the doubts, but one marketing name of a processor is not full
   proof.
2. The most useful next donor work is recovering the xrefs of `AHevcDriver` and
   `ENC_SET_PARAM`, the constructor, operation tables, microcode loading, registers and
   depth fields. Then compare against the real Z50 H.264 driver. String search is not
   enough for this.
3. A separate branch is comparing the Z6 10-bit HDMI path with the Z50 on EXPEED 6. It
   may clarify where the bit width is lost; 10 bits over HDMI does not guarantee support
   by the in-camera encoder.
4. The result will be confirmed by a real Z50 recording to a card, correct
   codec headers / decoded-frame bit depth, and content verification that this is not
   stretched 8 bits. An emulator run and firmware CRCs do not prove this.

Stage summary: downloading, packaging verification, Z8/Z9 extraction, marker comparison
and a primary assessment are done. Full HEVC decompilation and porting are not done; no
working 10-bit/H.265 patch for the Z50 has been created.

## Reproduction

Python in that environment: an interpreter from the local tool cache —
`%USERPROFILE%/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`
(the path was machine-specific; any Python 3 with NumPy suffices).

```text
python zf-research/nikon-zf-firmware-probe/zf_firmware_probe.py zf-research/Z_f_0301.bin zf-research/Z50_2_0111.bin
python zf-research/analyze_donors.py
python zf-research/compare_codec_markers.py
```

`analyze_donors.py` needs NumPy and the existing Z50 control pair. It reads the
originals, verifies CRCs and writes only research results into `zf-research`. The
project's firmware builds are not modified.
