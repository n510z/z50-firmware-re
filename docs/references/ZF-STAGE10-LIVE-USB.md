# The first live USB snapshot of the Z50, 13 November 2026

[Русская версия](ZF-STAGE10-LIVE-USB.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE10-LIVE-USB-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE10-LIVE-USB-RU.md), 2026-11-13.

The camera identified itself as a Nikon Z 50 with the standard version string `V2.60`.
The debug interface answers with the magic `S70R`, gate=1; the property D1A6=1
before the read and after it. The magic denotes the protocol, not the exact build.

Three stretches of live memory matched the saved S138
`emulator/output/open-gate-s138/EG1630WB.BIN`:
`11D89370` (32 bytes), `1067D8B0` (16 bytes), `11E17784` (64 bytes).
This is a sample-based confirmation of S138, not a SHA check of the whole installed image.
96 bytes of the function `10127E50` matched the original EG C2.60.

No setting changes, memory writes, video recording starts, applications,
firmware updates or MMIO reads were performed. Used were DeviceInfo,
GetDevicePropValue, FEE1 and limited FEE2 ROM/RAM reads.
The first run never reached the camera because of a missing comtypes; afterwards the
existing project library was used. All three read sessions completed successfully.

## The measured state

The mode-8 table at `C18B29E0` kept the initial channel numbers 0.
One cannot conclude from it that recording goes through channel 0.
The allocator bit mask at `C1D87900` equals `0x100`: context 8 is active.
Context 8 and internal mode 8 are different indices.

In the context at `C1D878A0` the field +2C points to `C2353AA0`.
There, the list `C18B00E0`, node count 21. The list corresponds to the configuration
of internal mode 5 according to the previously disassembled function `1012E0CE`.

In the current list, the type-0 nodes have the following values:

| Node ID | Assigned channel | State | Y/second-plane strides | Size from the state | state+21 / +22 code |
|---|---:|---|---|---|---|
| 2 | 8 | C18AF170 | 1392 / 1392 | 1392×782 | 2 / 0 |
| 20 | 1 | C18AFB08 | 1920 / 1920 | 1920×1080 | 2 / 0 |
| 21 | 2 | C18AFB48 | 768 / 768 | 720×404 | 2 / 0 |
| 22 | 3 | C18AFB88 | 1024 / 1024 | 1024×576 | 2 / 0 |
| 27 | 4 | C18AFCF0 | 1920 / 1920 | 128×896 | 2 / 0 |

These are raw DMA state fields, not a list of available video formats.
The purpose of each output was not checked separately. For example, 128×896 must not
be presented as the resolution of the recorded video.

The busy mask of type-0 resources = `0x011E`, which exactly corresponds to the channels
1, 2, 3, 4 and 8 of the found list. The limit of type-0 candidates in RAM is 16.
Thus the statically reconstructed resource-allocation mechanism received an independent
confirmation from live data.

The snapshots are sequential, not atomic. No video was started; the state
during real encoding has not been captured yet. These data do not establish
the MIDR, the SoC/video-codec model, or 4:2:2/10-bit/HEVC support.
The previously selected area D0395EC0 did not yield the expected meaningful mode words;
it is kept as raw data and was not used for conclusions.

## Artefacts

- `stage10_live_ram.py`: three limited read profiles, a 25-second limit
  per process; no retry on timeout and no overwriting of reports.
- `stage10-live-ram-20261113.json`: the initial tables and code.
- `stage10-live-identity-20261113.json`: the S138 identity features.
- `stage10-live-active-20261113.json`: the working list and channel states.

The next useful measurement is to compare the working list and the encoder input before,
during and after a short recording. That would investigate the recording path itself,
not an inactive table. RAM reading by itself does not provide the CPU register MIDR:
that requires executable diagnostic code or another kind of CPU-debug access.
