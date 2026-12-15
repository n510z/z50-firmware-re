# Controlling the Nikon Z50 from a PC over USB — step 1 (read-only, no firmware change)

[Русская версия](INSTRUCTION.ru.md)

This is the first, safe part of the debugger: a PC program that talks to the camera over
a cable through the stock Windows driver. **No firmware change is needed.** The camera
stays on any working firmware (stock or a diagnostic build). The program never touches
camera memory.

## What it can already do

- `info` — model, firmware version, supported operations and events;
- `events` — the camera's event queue (incl. "recording started / interrupted / complete");
- `liveview` — grab one live-view frame as a JPEG;
- `movie start` / `movie stop` — start and stop recording (a stock camera action);
- `service-list` — an offline list of the service subcommands found in the Z50 firmware.

This exists so that 4K recording can be started and frames grabbed from the PC without
touching the card. Resizer register reads arrive in the next step (a separate debug
firmware, video mode only).

## Setup

The PC needs Python 3 with the `comtypes` library (Windows only):

```bash
python -m pip install comtypes
```

Type the commands below in a terminal from the repository root; `<python>` is your
Python interpreter (`python`, `python3`, or the path to `python.exe`).

## Preparing the camera

1. On the camera: "Setup menu → Connect to PC (USB)" = **MTP/PTP** (not "Wi-Fi
   transfer", not "Webcam"). This matters: otherwise the commands will not go through.
2. A charged battery.
3. Connect the camera to the PC with a data-capable cable (not "charge only").
4. Close the Nikon programs (NX Studio, Webcam Utility) so they do not hold the camera.

## Commands

```bash
<python> tools/usb/z50_probe.py list
```
Lists devices. The line with `vid_04b0` is the Nikon. If there is exactly one Nikon, the
other commands do not need `--device`.

```bash
<python> tools/usb/z50_probe.py info
```
Model, firmware and, most importantly, the operation list. Check that `9201`, `9203`,
`920A`, `920B`, `90C7` are in the list — then live view and USB recording are supported.

```bash
<python> tools/usb/z50_probe.py liveview --out lv.jpg
```
Puts the camera into live view and saves one frame to `lv.jpg`. The frame shows online
what the 4K pipeline is doing (pink screen or a normal picture).

```bash
<python> tools/usb/z50_probe.py movie start --execute
<python> tools/usb/z50_probe.py movie stop --execute
```
Start/stop recording. Without `--execute` it only prints what would be sent and does
nothing. Response `0x2001` = success.

Important: the camera records over USB only in the "remote control" mode (property
D1F0 = 1), otherwise it answers `0xA004`. A ready-made test that enables the mode and
records a clip with frames and events:

```bash
<python> tools/usb/z50_record_test.py --seconds 5 --app-mode --out-dir reports/usb-probe/rec
```

The camera does not allow returning D1F0 = 0 over USB — the mode resets when the camera
is powered off.

```bash
<python> tools/usb/z50_probe.py events
```
Shows the camera's events. After a `movie start` with a 4K problem,
`MovieRecordInterrupted` appears here — the online failure signal, instead of pulling
the battery.

## If something goes wrong

- The camera must be **powered on**. A powered-off but connected camera answers with a
  reduced list of 11 operations, and live view returns `0x200F` (access denied).

- `Pick one device...` — there is more than one Nikon, or it is not in MTP/PTP mode.
  Pass `--device "<string>"` from `list`, or switch the camera's USB mode.
- `HRESULT 0x...` — another program holds the camera, or it is in charging/webcam mode.
- Any response `0x2005` = operation not supported, `0xA00B` = not in live view.

## Safety

The program sends only stock commands the camera performs anyway when connected to a PC.
It does **not** enter service mode, does **not** write memory or NVRAM. The service
channel (`service-list`) is shown for reference only; writing through it will arrive
only in a separate debug build with a video-mode gate and after emulator verification.
