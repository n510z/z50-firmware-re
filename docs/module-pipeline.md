# The EG module patch and rebuild pipeline

[Русская версия](module-pipeline.ru.md)

How the EG1630 module (the main Z50 C2.60 application) is patched and how a build reaches
the camera. Two independent patch mechanisms: (A) modifying/replacing an **existing
container module**, and (B) **appended bytes + a hook** inside the module — the project's
historical path (S20–S122), which also carries the app loader.

## 1. The patch unit

- A module in the decrypted body = payload + BE16 CRC16 (see
  [container-format.md](container-format.md)). **The module size must not change** —
  extents are gapless and the directory is fixed.
- A patch is described as `MODULE:OFFSET:HEXBYTES` — the offset is **inside the module
  payload**, not the file. The module name is full or an unambiguous prefix (Z6II/Z7II
  have two `eg` modules; beware: an earlier tool version shifted selectors by one
  descriptor and old commands now exit with code 9).
- Repack order: byte patches → module replacements → recompute module CRCs → package CRC
  → header digest.

## 2. Mechanism A: editing/replacing a container module

Via `nikon-fw-key-tool` (clone in `z50-work/`; owned by WonderLantern):

```bash
python3 repack_firmware.py --key key.json [--sig sig.json] \
  --firmware Z_8_0311.bin --out Z_8_0312.bin \
  --patch-module eg:0x1000:deadbeef \
  --replace-module vr=patched_vr.bin
```

- `--replace-module` requires a file **exactly as long as the payload** (module length
  minus the two CRC bytes).
- `--selftest` — repack without edits; the output must match the input byte-for-byte.
- Output is written through a temporary file; the package name follows the vendor
  pattern with a bumped version.
- Independent validation: the Origami-Forever/nikon-z50-3x3-grid patch for our own Z50
  C2.60 (grid counters at 0x106627C2–0x1066280E) is a data-only EG edit whose module size
  matches our `eg1630_026000` rebuild exactly. That is an external check that we
  understood the module boundaries correctly.

## 3. Mechanism B: appended bytes + hook (the S-build path)

This is how all diagnostic and open-gate builds of the project work (S20…S122, the
S78–S101 chain):

1. Take a working stock basis (`z50-eg-stock.bin`, sha `57e834fa…`) or a working build.
2. **Append** machine code to the end of the first module's payload — the camera loads
   the module tail as code (proven repeatedly, [CAM]).
3. Place **one hook** at the needed point: an `ldr.w pc,[pc]` trampoline into the
   appended block (the S36/S73 technique). The hook decides when to act (e.g. gated by
   `settings_get(0x158e)==1`).
4. Tables (e.g. the PTP service subcommand table at `0x1138a154`) are relocated wholesale
   into the appended block + one pointer word is patched (the S69 example: 161 stock
   records unchanged + 3 new + terminator; the edit is a single word at `0x10328598`).
5. Recompute the module CRC and package CRC, assemble the container package.

The builders are `build_*.py` in the workspace ([`emulator/tools/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/emulator/tools), outside this repo);
finished builds land in `output/…/EG1630U*.BIN`. `tools/container/chain_rebuild.py`
rebuilds the S78–S101 chain in order and stops at the first failure — the chain is
sequential.

## 4. The verification pyramid before the camera

```
byte-exact selftest repack
  → Unicorn: handler tests (the S69 example: 14 tests; r4–r11/sp preserved, stack
    aligned, foreign addresses rejected)
    → QEMU: boot on the native model, checkpoint (16/16 selftests), photo_safety_probe
      → camera: one SD card, short session, log over USB
```

- `photo_safety_probe.py` (workspace [`emulator/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16)) records: only the declared bytes
  changed, the photo path is untouched.
- QEMU success ≠ camera; CRC ≠ signature; "it flashed" ≠ "it works".

## 5. Safety rules (learned the hard way)

- Never touch NVRAM or the 0x2016/0x2017/0x202c blocks.
- No bitrate sweeps ≥180 Mbps on the camera.
- Hooks only in non-critical paths (video mode / playback), never in the photo path.
- Apps/loaders run as tasks below the service priority, with a cooperative exit.
- A SAPP brick is rescued through the SAPP channel (press 3 buttons BEFORE inserting the
  battery) — see the sibling repo `z50-sapp` and WonderLantern/z5-sapp-rescue.

## 6. Apps on top of the patch layer (NKA)

The patch layer carries the `NKA1` loader (an "Apps" row in the video-mode menu, file
`A:\SNAKE.NKA`): header + relocations + CRC16/XMODEM — the same trailer format as the
firmware modules; an app is a T-Kernel task via `app_api_t` (a table of firmware function
pointers). Full platform documentation lives in the sibling repo **z50-apps-menu**; the
pipeline place: the loader shipped in build S138+ and Snake runs on the camera [CAM].

## 7. Typical pipeline mistakes

1. Patching by **file** offset instead of **module** offset — lands in a neighbouring
   module.
2. A forgotten module CRC: the updater rejects the package (the most common "it won't
   flash" cause).
3. A changed module size: the directory requires `48+32*count` and gapless extents — the
   camera will not accept it.
4. An output filename outside the vendor pattern — the camera ignores the package.
5. A hook in linear code that "looks alive" in the decompile but is dead in traces —
   cross-check against the disassembly and traces before hooking.

## Related documents

[xor-and-keys.md](xor-and-keys.md) · [usb-debugging.md](usb-debugging.md) ·
[how-it-was-found.md — in z50-ghidra](../z50-ghidra/docs/how-it-was-found.md)
