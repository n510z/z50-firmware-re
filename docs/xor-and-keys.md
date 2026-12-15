# XOR keys T1/T2/T3: recovery, formula, the patch-acceptance model

[Русская версия](xor-and-keys.ru.md)

How the EXPEED 6 (legacy) container body encryption works, how the tables were
recovered, and why the camera accepts patched modules. CRC is not a signature.

## 1. The encryption formula

The body (everything after the 32-byte file header) is split into 256-byte sectors.
Sector `j` decrypts byte-wise as:

```text
plain[i] = body[i] ^ T1[i & 0xFF] ^ T2[j & 0xFF] ^ T3[(j >> 8) & 0xFF]
```

- T1 — a 256-byte period inside a sector;
- T2 — indexed by the low byte of the sector number;
- T3 — by the next byte (one T3 block = 256 sectors = 64 KiB);
- the file header (0x00..0x1F) and the 32-space "label" (body 0x00..0x1F) are plaintext.

As the one-liner used in `decrypt_firmware.py` (NumPy):

```python
plain = sectors ^ t1 ^ (t2[j & 0xFF] ^ t3[(j >> 8) & 0xFF])[:, None]
```

The tables are universal: the same T1/T2/T3 work on Z5/Z6/Z6II/Z7/Z7II/Z30/Z50/Zfc/Z8/Z9
— hardware-proven by the community (11ly322/nextz5-fw on the Z5, including a bitrate
table patch to 135 Mbps) and by us (Z50/Z6/Z8/Z9).

## 2. How the tables were recovered (space-fill known plaintext)

The key to recovery is constant fill: the vendor images contain constant-filled padding
regions plus the 32 ASCII-space label at body 0x00. Across a set of four images the
padding covers **all 256 T3 block indices**:

```text
Z_8_0311.bin  Z7_2_0170.bin  Z_6_0380.bin  Z_50_0260.bin
```

```bash
python3 extract_key.py --firmware-dir firmware/ --out key.json
```

The extractor validates each image and reports missing blocks; any set with full
coverage works. The tables are recovered once. We also had the control pair "encrypted
Z50 .bin → decrypted EG": after recovery the XOR output matched it byte-for-byte, and the
same transform then independently validated the Z8/Z9 packages.

The key file is JSON with T1/T2/T3 in hex plus `self_check` (SHA-256 of each table) — a
tampered or truncated table is caught on load.

## 3. The camera's patch-acceptance model (the crucial fact)

**A bare module is accepted on module-CRC16 alone; the container digest is bypassed.**
Hardware-proven by 11ly322/nextz5-fw on the Z5 (bitrate table patched to 135 Mbps), and
on our side by dozens of Z50 builds (the S78–S101 open-gate chain) installed through the
stock SD-card update flow.

Practical consequences:

- repacking only requires recomputing each modified module's CRC16 and the package CRC16;
- the 20-byte SHA-1 digest in the header is recomputed "for hygiene" but the camera does
  not verify it (the Z8/Z9 have a separate signature — see §5);
- **CRC proves integrity, not security**: it is a checksum, not a signature.

## 4. The two CRC16s

- **module CRC16** — two bytes at the end of each module's payload (inside the decrypted
  body); the algorithm matches the CRC16/XMODEM trailers our NKA app format also uses.
- **package CRC16** — two trailer bytes over the whole body.
- Extracted `.payload` files exclude the final two module CRC bytes — their hashes differ
  from CRC-inclusive files; the executable data is identical.

## 5. The Z8/Z9 signature (full repack)

For the Z8/Z9 (only) `nikon-fw-key-tool` can recover the signature key and repack with a
valid signature, module CRCs, package CRC and header digest:

```bash
python3 solve_signature_e7.py --key key.json --firmware Z_8_0300.bin Z_8_0311.bin --out sig.json
python3 repack_firmware.py --key key.json --sig sig.json --firmware Z_8_0311.bin --out Z_8_0312.bin --patch-module eg:0x1000:deadbeef
```

`--selftest` repacks without edits and requires byte-identical output — the mandatory
builder check before any patch. Zf/Z5II/Z50II/Z6III/ZR (new scheme) are not supported by
this tool.

## 6. Tools and provenance

- `nikon-fw-key-tool` (**WonderLantern**; the repo ships original scripts and no firmware
  or derived keys), GPL-3.0 — five files are copied verbatim into
  `tools/nikon-fw-key-tool/` together with the license text (commit `33426e8`);
  its README is the primary source for the format.
- `11ly322/nextz5-fw` — the hardware proof of module-CRC16-only acceptance and of table
  universality.
- Our scripts in `tools/container/`: `analyze_donors.py` (control pair + donor CRC
  parsing), `compare_codec_markers.py` (HEVC/VPU marker search), `download_donors.py`
  (official downloads), `disasm_slice.py`/`a64_callers.py` (disassembly slices).

## 7. What NOT to do

- Do not call the XOR "encryption" in the security sense: it is copy obfuscation.
- Do not test "whether the patch works" by flashing: the CRC is computed before the flash;
  the camera rejects a bad CRC but happily accepts a logically broken build.
- Do not mix the schemes: the 32-space marker at 0x260 means the new packaging; T1/T2/T3
  do not apply there.

## Related documents

[container-format.md](container-format.md) · [module-pipeline.md](module-pipeline.md)
