# tools/zf-research — stage scripts of the Zf firmware research

[Русская версия](README.ru.md)

35 stage scripts (stage2…stage11) of the donor firmware research series of
12–13 November 2026: static analysis of the Zf images (the new EXPEED 7
packaging — the payload is not decrypted) and the Z6/Z8/Z9 donors, candidates
of H.264/ISP/HDMI structures, and — at stages 10–11 — the first live RAM
snapshots of the Z50 over USB. The stage 2–9 scripts write the text tables in
[`evidence/zf/`](../../evidence/README.md); the human-readable stage reports
are
[`docs/references/ZF-DONORS-REPORT.md`](../../docs/references/ZF-DONORS-REPORT.md),
[`ZF-STAGE3-REGISTER-TRACE.md`](../../docs/references/ZF-STAGE3-REGISTER-TRACE.md),
[`ZF-STAGE6-CAPABILITIES-ISP-HDMI.md`](../../docs/references/ZF-STAGE6-CAPABILITIES-ISP-HDMI.md),
[`ZF-STAGE8-CPU-ASICS-DRIVER.md`](../../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.md),
[`ZF-STAGE10-LIVE-USB.md`](../../docs/references/ZF-STAGE10-LIVE-USB.md) and
[`ZF-STAGE11-RECORDING-HARDWARE.md`](../../docs/references/ZF-STAGE11-RECORDING-HARDWARE.md).
The same-named copies of these scripts that used to sit in [`evidence/zf/`](../../evidence/zf/) have
been removed from there: [`evidence/zf/`](../../evidence/zf/) keeps data only.

## Files

| File | What it is |
|---|---|
| [`query_local.py`](query_local.py) | A small helper script (no first comment, no imports) |
| [`stage2_a64_refs.py`](stage2_a64_refs.py) | AArch64 ADR/ADRP+ADD candidates; does not assume execution or a load map |
| [`stage2_a64_scatter.py`](stage2_a64_scatter.py) | Infers candidate PC-to-rodata deltas; candidates require disassembly validation |
| [`stage2_match.py`](stage2_match.py) | Stage 2 script: matching (no first comment; capstone) |
| [`stage2_mux_templates.py`](stage2_mux_templates.py) | Stage 2 script: MOV-box templates (no first comment) |
| [`stage2_profile_readers.py`](stage2_profile_readers.py) | Stage 2 script: profile readers (no first comment; numpy) |
| [`stage2_scan.py`](stage2_scan.py) | Static evidence inventory; offsets are file offsets, not inferred addresses |
| [`stage2_xrefs.py`](stage2_xrefs.py) | Stage 2 script: cross-references (no first comment; capstone) |
| [`stage3_register_trace.py`](stage3_register_trace.py) | Read-only static evidence: Z50 encoder registers and matching Z6 code |
| [`stage4_evidence.py`](stage4_evidence.py) | Stage 4 script (no first comment; capstone) |
| [`stage4_hdmi_package.py`](stage4_hdmi_package.py) | Stage 4 script: the HDMI package (no first comment; numpy) |
| [`stage4_inspect.py`](stage4_inspect.py) | Stage 4 script: inspection (no first comment, no imports) |
| [`stage4_maps.py`](stage4_maps.py) | The Z8 3.11 external map is a hypothesis until verified against this version |
| [`stage4_movrefs.py`](stage4_movrefs.py) | Candidate AArch64 MOVZ/MOVK address references; validate with disassembly |
| [`stage4_wave5_calls.py`](stage4_wave5_calls.py) | Stage 4 script: Wave5 calls (no first comment; capstone, numpy) |
| [`stage4_wave5_reference.py`](stage4_wave5_reference.py) | Stage 4 script: the Wave5 reference (no first comment, no imports) |
| [`stage4_windows.py`](stage4_windows.py) | Stage 4 script: windows (no first comment, no imports) |
| [`stage5_evidence.py`](stage5_evidence.py) | Reproduces bounded instruction evidence; no firmware modification |
| [`stage5_trace.py`](stage5_trace.py) | Unsigned-offset STR Wt,[Xn,#0xb0] instructions; candidates only |
| [`stage6_directory_compare.py`](stage6_directory_compare.py) | Stage 6 script: directory comparison (no first comment, no imports) |
| [`stage6_evidence.py`](stage6_evidence.py) | Stage 6 script (no first comment; capstone) |
| [`stage6_hdmi_match.py`](stage6_hdmi_match.py) | Stage 6 script: HDMI matching (no first comment; capstone) |
| [`stage6_hdmi_refs.py`](stage6_hdmi_refs.py) | Stage 6 script: HDMI references (no first comment, no imports) |
| [`stage6_package_test.py`](stage6_package_test.py) | Rejects/validates concrete legacy-key hypotheses without writing decoded files |
| [`stage6_ram.py`](stage6_ram.py) | Stage 6 script: RAM (no first comment; capstone) |
| [`stage6_scan.py`](stage6_scan.py) | Stage 6 script: scan (no first comment; capstone) |
| [`stage6_xor_alignment.py`](stage6_xor_alignment.py) | Removes each row's first-byte XOR to cancel a possible sector-level scalar |
| [`stage7_dma_evidence.py`](stage7_dma_evidence.py) | Read-only Z50 DMA evidence; no firmware edits |
| [`stage8_detail.py`](stage8_detail.py) | All coprocessor reads in the bootstrap; instruction candidates only |
| [`stage8_encoder_reads.py`](stage8_encoder_reads.py) | Collects actual Thumb BL/B.W sites to the Z50 encoder MMIO reader |
| [`stage8_ex_controller.py`](stage8_ex_controller.py) | Stage 8 script: the EX controller (no first comment; capstone) |
| [`stage8_identity.py`](stage8_identity.py) | Aligned MIDR-like words; occurrence alone is NOT hardware identification |
| [`stage9_channel.py`](stage9_channel.py) | Read-only extraction of Z50 pipeline allocation evidence; not a hardware test |
| [`stage10_live_ram.py`](stage10_live_ram.py) | A bounded live Z50 RAM acquisition; no MMIO, writes, mode changes or capture commands |
| [`stage11_record_probe.py`](stage11_record_probe.py) | Z50 RAM snapshots around an explicitly requested five-second recording |

## How to run

Python 3; dependencies from the imports column of `FILES.tsv`: `numpy`,
`capstone` (no `unicorn` needed — the live stages 10–11 work through the
[`tools/usb/`](../README.md) modules of this repository: `z50_debug`,
`z50_probe`, `z50_ptp`; stage 2 uses `analyze_donors` from
[`tools/container/`](../README.md)).

```bash
python -m pip install numpy capstone
python tools/zf-research/stage2_scan.py --help
```

**Workstation paths:** none of the 35 scripts carries hard-coded paths — all
paths are passed as arguments. **Firmware images:** no script references image
files included in the repository — the unpacked donor directories stay in the
workspace and are never part of the repository.

## Status

Historical research scripts: kept as the record of how each result was
obtained; not maintained. The stage conclusions carry the evidence classes of
the reports: statics for stages 2–9, live USB facts [CAM] for stages 10–11
(the RAM snapshot and the recording loop on the connected camera). The new
EXPEED 7 packaging remains undecrypted — see the honest framing in
[`docs/references/ZF-DONORS-REPORT.md`](../../docs/references/ZF-DONORS-REPORT.md).

## Licenses (facts)

The scripts carry no license headers; none were added or removed. The repository license is
GNU GPL v3.0 or later (the [LICENSE](../../LICENSE) file in the repository root); the files without a header are covered by it.

## Provenance

- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — the stage scripts and reports (the
  originals of `docs/references/ZF-*`);
- file dates: 2026-11-12…2026-11-13 (from `FILES.tsv`).
