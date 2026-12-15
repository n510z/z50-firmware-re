# Tools

[Русская версия](README.ru.md)

Small host-side tools of this repository. [`tools/usb/`](usb/) — the PTP/WPD transport, probe
and debug client for live USB work with the camera (details in
[`docs/usb-debugging.md`](../docs/usb-debugging.md)). [`tools/container/`](container/) — scripts for
analyzing the firmware container and donor firmware (details in
[`docs/container-format.md`](../docs/container-format.md),
[`docs/xor-and-keys.md`](../docs/xor-and-keys.md)). The scripts handle files carefully:
they read local files and never write to the camera without an explicit flag
(`--execute`, `--app-mode`).

## tools/usb/ — USB debugging (Windows, camera in MTP/PTP mode)

| File | What it is |
|---|---|
| [`z50_ptp.py`](usb/z50_ptp.py) | A Windows WPD transport on top of the stock MTP driver (no driver replacement); the three PTP phases, GUIDs from `WpdMtpExtensions.h` |
| [`z50_probe.py`](usb/z50_probe.py) | The read-only probe: `list`, `info`, `events`, `liveview`, `movie start/stop` (with `--execute`), `service-list` |
| [`z50_record_test.py`](usb/z50_record_test.py) | The USB recording test: `D1F0=1 → StartLV → frames → End`, event log; the `--app-mode` mode |
| [`z50_debug.py`](usb/z50_debug.py) | The FEE0–FEE7 debug-build client: `identify`/`capture` with profiles (`quick`, `full`, `imp-deep`, `playback`), address whitelists, an audit log |
| [`z50_firmware_identity.py`](usb/z50_firmware_identity.py) | Identifies which build the camera runs: matches selected ROM words against a local build catalog (SHA-256 manifests required) |
| [INSTRUCTION.md](usb/INSTRUCTION.md) | Step-by-step instructions for step 1 (English) |

Usage (from the repository root, Python 3):

```bash
python -m pip install comtypes          # the dependency
python tools/usb/z50_probe.py info      # model / firmware / operation list
python tools/usb/z50_debug.py identify --profile quick
```

Dependencies: Windows (WPD), Python 3, `comtypes`. Read-only by default: no writes
without the flags; memory writes and function calls exist only in the debug builds and
only in video mode. Workspace-only dependencies (not included): `emu_camera.py` for the
`--emu` bridge in `z50_debug.py`; the `output/…/*.BIN` build catalog with `.json`
manifests for `z50_firmware_identity.py`; `tools/dump_ptp_optable.py` for the
`service-list` subcommand of `z50_probe.py`.

## tools/container/ — container and donor analysis

| File | What it is |
|---|---|
| [`download_donors.py`](container/download_donors.py) | Official downloads of the donor firmware (Z50II/Z8/Z9) from the Nikon pages, with a SHA-256 each |
| [`analyze_donors.py`](container/analyze_donors.py) | Recovers the XOR tables from the Z50 control pair, decrypts and fully CRC-verifies the donors, extracts modules and strings |
| [`compare_codec_markers.py`](container/compare_codec_markers.py) | Searches for HEVC/VPU markers in the extracted EG modules; writes [`codec-marker-comparison.json`](container/codec-marker-comparison.json) |
| [`disasm_slice.py`](container/disasm_slice.py) | A disassembly slice (capstone: ARM/Thumb/A64) from an extracted payload |
| [`a64_callers.py`](container/a64_callers.py) | All direct calls (BL) of a given address in an A64 image |
| [`chain_rebuild.py`](container/chain_rebuild.py) | Rebuilds the S78–S101 build chain by invoking the builders in order; `--root <workspace>` |
| [`analysis.json`](container/analysis.json) | The donor parse results: sizes, SHA-256s, packaging scheme, modules |
| [`codec-marker-comparison.json`](container/codec-marker-comparison.json) | The exact marker search results (Z50/Z8/Z9) |
| [`mux-template-inspection.json`](container/mux-template-inspection.json) | Static MOV-box byte patterns (avc1/avcC etc.) found in the donor images: offsets, context, marked "not a recorded movie" |

Usage (the scripts expect the firmware files next to themselves — images are never part
of the repository):

```bash
python -m pip install numpy capstone
python tools/container/compare_codec_markers.py
python tools/container/chain_rebuild.py --root <path-to-emulator-workspace>
```

Dependencies: Python 3; NumPy (`analyze_donors.py`), capstone (`disasm_slice.py`,
`a64_callers.py` — looked up in a `python-libs` folder next to the scripts, not part of
the repository). Workspace-only dependencies (not included): the `decrypt_firmware`
module from the `nikon-fw-key-tool` clone and the Z50 control pair
(`z50-work/Z_50_0260.bin` + the decrypted EG) for `analyze_donors.py`; the
`tools/build_open_gate_s*.py` builders and the `output/` tree for `chain_rebuild.py`.

## tools/evidence-tools/ — extraction of the evidence tables

Small scripts that produced the text tables under [`evidence/`](../evidence/) in this repository:
interrupt name tables, CP15 reads, the EG boot disassembly, the IPCU command map of
the ARM926 core, the EGL/OpenVG entry tables, the m10v SDK identifier comparison and
PDF text extraction. All paths are CLI arguments; details, the file table and usage —
in [tools/evidence-tools/README.md](evidence-tools/README.md); the tables themselves
are described in [evidence/README.md](../evidence/README.md) and
[docs/evidence-tables.md](../docs/evidence-tables.md).

## tools/fwpatch/ — builders of modified modules and SAPP images

29 builders of the S147–S156 series (USB writes, remote screen and keys,
touch, power journals, IMP memory) and the SAPP rescue series; applied to the
camera owner's own decrypted stock file, images are never part of the
repository. Details, the file table and usage —
[tools/fwpatch/README.md](fwpatch/README.md); the patch technique —
[`docs/module-pipeline.md`](../docs/module-pipeline.md).

## tools/zf-research/ — stage scripts of the Zf research

35 stage scripts (stage2…stage11) of the Zf donor firmware research, from
statics to the first live Z50 RAM snapshots over USB; the same-named copies
that used to sit in [`evidence/zf/`](../evidence/zf/) have been removed from there — only the
data remains. The reports are
[`docs/references/ZF-*`](../docs/references/README.md); details and the file
table — [tools/zf-research/README.md](zf-research/README.md).

## tools/nikon-fw-key-tool/ — keys, decryption, repacking

Working copies of the four scripts and the test of the original
WonderLantern/nikon-fw-key-tool project: XOR key extraction, container
decryption, legacy image repacking with valid CRCs, the header-digest key.
Described in [`docs/xor-and-keys.md`](../docs/xor-and-keys.md) and
[`docs/container-format.md`](../docs/container-format.md); details —
[tools/nikon-fw-key-tool/README.md](nikon-fw-key-tool/README.md).

## tools/research-scripts/ — one-off research scripts

24 scripts: the rescue SAPPSTP series, one-off EG disassemblers and scanners,
EX1630 EX-MCU emulation on Unicorn (`exemu/`, `exemu2/`), NVRAM PDAF parsing
and the DSC BootLoader study (`research-fwupd-2026-11-20/`). Details, the
file table and usage —
[tools/research-scripts/README.md](research-scripts/README.md).

## Licenses (facts)

- `z50_debug.py`, `z50_ptp.py`, `z50_probe.py`, `z50_record_test.py` carry the
  `GPL-3.0-or-later` SPDX header — kept unchanged.
- The other scripts carry no headers; none were added or removed. The repository license
  is GNU GPL v3.0 or later (the [LICENSE](../LICENSE) file in the repository root); the files without a header are covered by it.

## Provenance

- workspace: [`git/src/tools/z50_usb`](usb/) — the originals of [`tools/usb/`](usb/)
  (2026-11-02 onwards);
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — the working copies of the donor scripts and
  their results (`analysis.json`, `codec-marker-comparison.json`, 2026-11-12);
- workspace: [`emulator/tools`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/tools) — the builders invoked by
  `chain_rebuild.py` (the S78–S101 chain, November 2026);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — the originals of [`tools/evidence-tools/`](evidence-tools/)
  (November 2026);
- workspace: the S147–S156/SAPP build series of the workspace — the originals
  of [`tools/fwpatch/`](fwpatch/) (2026-11-15…18);
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — the originals of
  [`tools/zf-research/`](zf-research/) (2026-11-12…13);
- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — the `nikon-fw-key-tool` clone whose
  working copies make up [`tools/nikon-fw-key-tool/`](nikon-fw-key-tool/) (2026-11-05);
- workspace: the SAPPSTP/EXEMU/fwupd series of the workspace — the originals
  of [`tools/research-scripts/`](research-scripts/) (2026-11-17…20).
