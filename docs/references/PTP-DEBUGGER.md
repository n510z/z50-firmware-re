# Nikon Z50 USB debugger over PTP — findings and plan (2026-11-02)

[Русская версия](PTP-DEBUGGER.ru.md)

> Archival document. Original: [`Z:\proshivka\emulator\docs\research\PTP-DEBUGGER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/PTP-DEBUGGER-RU.md), 2026-11-02.

Goal: explore the 4K pipeline online over the cable, without SD-card reflashes per
question. Safety requirement: write to memory and call functions **in video mode only**,
never touch the photo path.

## The service channel in the firmware (the main finding)

tools/find_service_ops.py + tools/dump_ptp_optable.py: the **stock** Z50 (like the
Z6/Z7/Z30 C3.80) has an undocumented PTP service channel, the same scheme as NikonUnlock:

- Operations: `0x94FD` (no data), `0x94FE` (data to camera), `0x94FF` (data from camera).
  The Z50 operation table `0x11387fe0` (3 records of 0x1c bytes). The first PTP argument
  is the subcommand.
- The service subcommand table: `0x1138a154`, **146 records** of 0x1c bytes. A record:
  `+0x00` code (u16), `+0x04` flag, `+0x08` 0, `+0x0c` precondition (often `0x10328582`),
  `+0x10` begin handler, `+0x14` data handler, `+0x18` end handler (shared).
- The NikonUnlock subcommands are present: `0xF001` service enter, `0xF002` exit,
  `0xF006` region, `0xF02D` item8 read (0x1fffc bytes), `0xF02E` write, `0xF030` commit;
  plus the groups `0xF02x` (`0xF02D`=read), `0xF04x`, `0xF05x`, `0xF06x`, `0xF07x`,
  `0xF09x`, `0xF11x`–`0xF2Bx`. Readout ranges. The Z30/Z6/Z7 have the same channel
  (find_service_ops.py).

Important: the `0x1138a154` table sits in the EG image (CPU read-only), so it can be
edited in a firmware build the way we edit other tables. Free PTP opcode space for a
custom command: `0x9FF0–0x9FFF` (Nikon occupies 90C0–90CF, 9200–920F, 9400–9473,
9801–9805, and the Z50 also 9520–9533); free service subcommands inside `0x94Fx` are
those outside the occupied list.

## The PC side (done, step 1)

tools/z50_usb/z50_ptp.py — the WPD transport (Windows), exact GUIDs from
WpdMtpExtensions.h (category `{4D545058-1A2E-4106-A357-771E0819FC56}`) and
PortableDevice.h. Three phases: no data / read / write. Our own implementation, written
from two MIT references (Ekrynox/Nikon-Ekrynox-SDK C++, summershrimp/NikonUnlock Python,
validated on a Z6 C3.80). Verified on this machine: WPD loads, devices enumerate, the
DeviceInfo parser is correct. No camera here yet — never yet run against the camera.

tools/z50_usb/z50_probe.py — a read-only CLI for standard actions: `info`, `events`,
`liveview` (a JPEG frame), `movie start/stop` (with `--execute`), `service-list`. It does
not enter service mode and does not write memory. Instructions:
[tools/usb/INSTRUCTION.md](../../tools/usb/INSTRUCTION.md).

By its operation list the Z50 already supports `0x90C7` GetEvent, `0x9201/0x9203/0x9202`
LV, `0x920A/0x920B` movie recording, the events `0xC105` MovieRecordInterrupted /
`0xC108` Complete. So step 1 already gives online capability: start 4K recording, grab an
LV frame (pink or not), catch "recording interrupted" — without an SD card.

### Camera check 2026-11-02 (Z50, PID 0x0444, V2.60, via WPD)

- Camera **switched off** but connected over USB: DeviceInfo "MTP profile" — vendor ext
  0xFFFFFFFF `microsoft.com/DeviceServices: 1.0`, 11 operations
  (1001 1002 1003 1006 1007 1008 1014 1015 1016 90C7 941C), StartLiveView → `0x200F`
  (Access Denied). This list sits in the EG at `0x11df7210`, properties at `0x11df72e4`.
- Camera **powered on**: 73 operations, incl. 90C0–90CF, 9201–920F, 9400–9464 (941C,
  9428). `liveview` → a 640x360 JPEG frame (384-byte header), a normal picture
  (reports/usb-probe/lv1.jpg). `events` → 4008, 4006 (D0B5, 5001, D1A2, D1BB).
- Conclusion: the PC↔Z50 channel through the stock Windows driver works with no custom
  driver. The camera must be powered on.
- USB recording (the camera ran the latest build with pink 4K, S66–S68):
  StartLV 0x2001, LiveViewStatus D1A2 = 1, frames flowing; StartMovieRecord 0x920A →
  `0xA004` (Nikon InvalidStatus) both with ApplicationMode D1F0 = 0 and with D1F0 = 1.
  Unresolved: whether the cause is the build, the photo/video mode, or another property.
- D1F0 = 1 can be written (0x2001), but the camera will not return it to 0 (`0x200F`,
  even after EndLV). Presumed reset on power-off/USB disconnect — to be checked.
- 90CA returns 231 vendor properties (D015..D314). Values: D0B5 = 0x320, 500E = 3,
  D1A6 = 1, D10B = 0, D1BB = 0; D1A0 → 0x200A.
- Do not record 4K over USB on builds where 4K hangs the camera: flash S57 first.

### S57, USB recording works (2026-11-02)

- After a camera power cycle D1F0 is 0 again (reset confirmed).
- Cause of `0xA004`: MovRecProhibitCondition **D0A4 = 0x4000** (bit 14 = "not in
  ApplicationMode", per the libgphoto2 table; on the camera: after D1F0 = 1 the value
  became 0). D1A4 LiveViewProhibitCondition = 0. D0A4 is the first thing to read on a
  recording failure.
- Working sequence (tools/z50_usb/z50_record_test.py --app-mode): D1F0 = 1 →
  StartLV 9201 → D0A4 == 0 → StartMovieRecord 920A (0x2001) → frames 9203 during
  recording → EndMovieRecord 920B → events 4002 ObjectAdded (handle) + C108
  MovieRecordComplete.
- Result: DSC_0008.MOV, 83,459,144 bytes, header read over USB GetPartialObject 0x101B
  (reports/usb-probe/s57-1080/DSC_0008-head.bin): avc1 3840x2160, 120 frames, 24000/1001,
  5.00 s, sowt 48 kHz audio, **pasp 56:65** → S57 open-gate 4K24 active. The camera was
  set to 4K24, not 1080p: property D0A0 (range 0..12, UINT8) = 2. The D0A0-value-to-size
  mapping is unverified.
- So without pulling the card, over the cable: start/stop, LV frames, events, and the
  size and header of the MOV (SPS/pasp/frame count). The full file can be downloaded via
  GetObject 0x1009.

## The service channel dispatcher resolved (2026-11-02)

Resolved from the Ghidra export (reports/ghidra-full) + the atlas. The subcommand call
scheme:

- The `0x94FD/FE/FF` operation group — entry 2 in the group table; registered at startup
  (FUN_102f8904, group selection FUN_102f8a18 case 2 → `0x11387fe0`).
- The subcommand code = `request+0xc`. Record lookup: FUN_10347d70 → FUN_10328538
  (a linear scan of the `0x1138a154` table, 146 records of 0x1c bytes, by the +0 u16
  field).
- `0x94FF` (data from camera): winner → FUN_10347c1c. Checks the session FUN_10347bbc
  (== 0x2001), takes the record, calls the precondition `DAT_c18eb3d8`, then the
  record's begin handler `+0x10` via FUN_10328568. Unknown code → 0x201d; no record →
  0x200f.
- `0x94FE` (data to camera): the same + the data handler `+0x14`.
- The F02D (read) example: begin FUN_10348538 validates (addr=rec+0x10, len=rec+0x14,
  top of range from FUN_101db166 reg.8), the data phase FUN_1034858a sends the buffer
  via **FUN_104198fc(ctx, srcaddr, len, 5000)**. F02E (write): the data phase
  FUN_10348646 copies the received data with **blx 0x1017306c(dst, rxbuf, len)**;
  rxbuf = FUN_10419810() (`DAT_c18e9750+0xc`), max FUN_10419824() = `0x7fff4`.
- Response/parameter sending: FUN_1041998a(ctx, code, nparams, params, mode).

Camera probe (safe, the stock response to an unknown code): `0x94FF` with code FD01
(not in the table): 3 parameters → `0x2006` (OperationNotSupported), 5 parameters →
`0x201D` (InvalidParameter). The channel answers and cleanly rejects foreign
subcommands — a custom one can be added without endangering the stock ones.

### S69-dbg built but NOT VERIFIED — do not flash it to the camera

`output/usb-debug-s69/EG1630UB.BIN` (sha256 `a72b1f4a3e4d6e27…`, S57 + 5284 bytes),
builder `tools/build_usb_debug_s69.py`. The subcommand table is relocated wholesale into
the appended block (161 stock records unchanged + 3 new + terminator), the edit is a
single word `0x10328598`. Read-only subcommands only — no writes and no function calls:

| code | operation | what it does |
|---|---|---|
| `0xFEE1` | 0x94FD | no entry and no gate: response parameters = [0x2001, magic 'S69D', gate value] |
| `0xFEE2` | 0x94FD | 4 words at address param2 (4-byte alignment, whitelist, gate) in the response parameters |
| `0xFEE0` | 0x94FF | the param2/param3 block (≤ 0x8000) in the data phase; RAM only, because 0x104198fc is a memcpy |

Registers are read as words only (`0xFEE2`) because memcpy walks MMIO byte-wise.
The gate = `setting(0x2100) == 1` (the firmware's own predicate for the "video" property
D1A6): **NOT confirmed** as a photo/video discriminator, so `0xFEE1` is deliberately
gate-free — compare its value in photo and in video on the camera first, and only then
gate the writes.

Verified 2026-11-02 (the camera was NOT tested):
- [`emulator/test_usb_debug_s69.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/emulator/test_usb_debug_s69.py) (Unicorn, 14 tests, all passed): byte-exact rebuild;
  in the S57 body only the word `0x10328598` changed; the relocated table reproduces the
  161 stock records; the stock getter/lookup find the old and the new codes, the unknown
  FD01 — not; chk per the whitelists; FEE1 without a gate; FEE2 reads MMIO as words only
  and refuses with a closed gate / unaligned / foreign address; FEE0 begin/data repeat
  the shape of the stock 0x1034858a; r4–r11 and sp are preserved, the stack is 8-aligned
  at calls. External functions are stubs, USB is not modelled.
- [`emulator/photo_safety_probe.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/emulator/photo_safety_probe.py) → reports/s69-photo-safety.json: photo_safe true,
  QEMU boot to the checkpoint, only `0x10328598..9a` changed.
- [`emulator/s69_native_probe.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/emulator/s69_native_probe.py) → reports/s69-native-probe.json: in the real QEMU core
  the getter returns the new table, the lookup finds all codes, `0x10172412(0x2100)` is
  called from a task without a fault (in QEMU = 0 — that is no proof about the camera),
  chk executes from the appended block, no exceptions.
- `recording_lab` S57 vs S69 (reports/s69-recording-lab.json): identical results.
- The full `run_tests.py` (reports/tests-s69.json): 157 tests, all passed, 0 skipped.
  gcc must be in PATH: `.toolchain\msys64\mingw64\bin` (without it 2 C-model tests fail
  with FileNotFoundError before even starting).
Still missing: PC-side programs for the FEE0–FEE2 commands. Install and camera
verification: output/usb-debug-s69/INSTALL-RU.md. The plan (reads → gate confirmation →
S70 writes → S71 width, and what to capture for the emulator):
research/USB-DEBUG-PLAN-RU.md.
The gate can be checked already on S57: D1A6 in "photo" should give 0x200F, in "video"
0x2001 (the same function 0x1034eff4). On a powered-off camera (11 operations) everything
is closed — not usable.

### Designing a custom memory-read subcommand (in progress)

- A free code inside the `0x94Fx` subcommands: take one outside the occupied list (e.g.
  `0xFEE0` read_mem), add a record to the `0x1138a154` table (the way we edit other EG
  tables) + a trampoline in the appended block, following the diag-build pattern
  (tools/build_diag_s20.call, assemble).
- Read: begin stores (addr,len) from `request+0x10/+0x14`, the data phase calls
  FUN_104198fc(ctx, addr, len, 5000). Constrain the address range (RAM/MMIO, not EG).
- Video mode: the gate `state[0]==1` at the start of the handler (as in the loggers /
  photo_safety_probe), otherwise the response is 0x200f/0xa004. Memory writes and
  function calls only behind this gate.
- Pre-flash checks: QEMU (the handler is called, photo mode refuses) +
  emulator/photo_safety_probe.py on a finished EG based on S57.

## The memory debugger plan (step 2, carefully)

1. Step 1 is verified on the camera (info/liveview/movie) — the PC↔Z50 channel works.
2. Add a custom service subcommand to the EG (the `0x1138a154` table edit + trampoline
   code in the appended block, as in our diag-builds): read_mem(addr,len) via `0x94FF`,
   and video-mode-only write_mem and call(func) via `0x94FE`, with the `state[0]==1`
   check at the start of the handler (as in the loggers and photo_safety_probe);
   otherwise the response `0x2005`/`0xA004`.
3. Verify in QEMU (the handler is called, photo mode refuses) and photo_safety_probe
   before release. Only then — one flash to the SD card; everything after runs over the
   cable.
4. With that: read the resizer/ISP/CPU registers `0x20069xxx`, `0x2038xxxx` live during
   4K recording, change them and watch the LV frame — no reflash loops.

Not done yet: the custom subcommand and its QEMU verification. It must be prepared
carefully: service enter `0xF001` and the item8 write change NVRAM on Z6/Z7, so the
custom command is made separate, not through `0xF02E`, and strictly with the video-mode
check.
