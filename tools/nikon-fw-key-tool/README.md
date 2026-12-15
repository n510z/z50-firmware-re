# tools/nikon-fw-key-tool — keys, decryption, container repacking

[Русская версия](README.ru.md)

Four scripts and a test from the research series of 5 November 2026 that
powered the whole decryption of this repository: recovery/extraction of the
T1/T2/T3 XOR keys, container decryption, repacking a legacy image with valid
CRCs, and recovery of the eight-byte header-digest key. What the scheme is and
how the keys are recovered from space padding is described in
[`docs/xor-and-keys.md`](../../docs/xor-and-keys.md); the container layout —
in [`docs/container-format.md`](../../docs/container-format.md). The original
is the
[WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)
project (see the credits in the root README): five files are copied here
verbatim, under the GPL-3.0 license of the original project.

## Files

| File | What it is |
|---|---|
| [`decrypt_firmware.py`](decrypt_firmware.py) | Container decryption; rejects an existing output unless replacement is explicitly enabled |
| [`extract_key.py`](extract_key.py) | Key extraction: known-sufficient coverage of all 256 T3 padding blocks; used in the error hints |
| [`repack_firmware.py`](repack_firmware.py) | Repacks a legacy Nikon image with updated CRCs and header digest |
| [`solve_signature_e7.py`](solve_signature_e7.py) | Recovers the eight-byte header-digest key for legacy Z 8 / Z 9 images |
| [`tests/test_validation.py`](tests/test_validation.py) | Small synthetic containers; no firmware images or recovered keys required |
| `LICENSE` | GNU General Public License version 3 text from the original project |

## How to run

Python 3, `numpy` — the only external dependency (the imports column of
`FILES.tsv`); the test imports `decrypt_firmware` and `repack_firmware` from
the parent folder.

```bash
python -m pip install numpy
python tools/nikon-fw-key-tool/decrypt_firmware.py --help
python -m pytest tools/nikon-fw-key-tool/tests/
```

**Workstation paths:** none of the 5 scripts carries hard-coded paths — all
paths are passed as arguments. **Firmware images:** no script references
images included in the repository — decryption and repacking are applied to
the camera owner's own stock file, which is not, and never will be, part of
the repository.

## Status

Historical research scripts: kept as the record of how each result was
obtained (the key tables, the bare-module acceptance on module-CRC16 alone,
the digest bypass); not maintained. [`tests/test_validation.py`](tests/test_validation.py) checks the
validation logic on synthetic containers and needs no real images.

## Licenses (facts)

All five files are verbatim copies from the WonderLantern/nikon-fw-key-tool
project (<https://github.com/WonderLantern/nikon-fw-key-tool>, commit
`33426e892afd329a3b366b73776bcf53b9ac4ee8`), distributed under the GNU General
Public License, version 3; the license text is `LICENSE` in this folder. No own
headers were added to the scripts. The repository license is GNU GPL v3.0 or later (the [LICENSE](../../LICENSE) file in the repository root);
these five files remain under GPL-3.0.

| File | SHA-256 |
|---|---|
| [`decrypt_firmware.py`](decrypt_firmware.py) | `c569feeffc48d021e5875af96986b3a67681d3fa50890c7d183e5332159e8923` |
| [`extract_key.py`](extract_key.py) | `ac18d1ee37b58f248060f0e4e5782e472f0108c48a57d4ea4f7e130369bff654` |
| [`repack_firmware.py`](repack_firmware.py) | `97cc02da3d1fbf8f4ceb82c6d0e01ec45565e43294f9aa2f4a3018709bfc9909` |
| [`solve_signature_e7.py`](solve_signature_e7.py) | `c364d25d0bc25967a1219d2a08639ce4af470485994f5d300ac78bbb302524c5` |
| [`tests/test_validation.py`](tests/test_validation.py) | `80cf7a1451747f9a4bec310f50f53694f11f14e2c377a6486a9ae28f1211a535` |
| `LICENSE` | `230184f60bae2feaf244f10a8bac053c8ff33a183bcc365b4d8b876d2b7f4809` |

## Provenance

- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — the local `nikon-fw-key-tool` clone;
- file dates: 2026-11-05 (from `FILES.tsv`).
