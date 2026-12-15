# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only USB probe for the Nikon Z50 over WPD (Windows). No firmware change.

Subcommands:
  list                       list portable devices (pick --device from here)
  info                       DeviceInfo: model, firmware, supported operations/events
  events                     drain the Nikon event queue (GetEvent 0x90C7), decode movie events
  liveview --out f.jpg       start live view, grab one frame (GetLiveViewImage 0x9203), end
  movie start | stop         StartMovieRecord 0x920A / EndMovieRecord 0x920B (needs --execute)
  service-list               print which service sub-commands the firmware exposes (offline EG read)

Only standard, already-supported Nikon operations are sent. Movie start/stop is the camera's
own action and is the whole point of the online 4K workflow, but because it changes camera
state it requires --execute. This tool never enters service mode, never writes camera memory
or NVRAM; those belong to the separate, video-mode-gated debug build (docs/references/PTP-DEBUGGER.ru.md).
Run on the PC with the camera connected and its USB setting = MTP/PTP.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from z50_ptp import WpdCamera, PtpError, PTP_OK  # noqa: E402

# Nikon operation codes (nikon_enum.hpp, Ekrynox SDK) relevant to the movie workflow.
OP_GET_EVENT = 0x90C7
OP_CHANGE_CAMERA_MODE = 0x90C2
OP_START_LV, OP_GET_LV_IMAGE, OP_END_LV = 0x9201, 0x9203, 0x9202
OP_START_MOVIE, OP_END_MOVIE = 0x920A, 0x920B
OP_DEVICE_READY = 0x90C8

EVENTS = {0xC105: "MovieRecordInterrupted", 0xC108: "MovieRecordComplete",
          0xC10A: "MovieRecordStarted", 0xC10C: "LiveViewStateChanged",
          0xC104: "PreviewImageAdded", 0x4006: "DevicePropChanged", 0x400D: "CaptureComplete"}


def open_camera(args):
    return WpdCamera(device_id=args.device)


def cmd_list(args):
    for d in WpdCamera.devices():
        print(d)


def cmd_info(args):
    with open_camera(args) as cam:
        info = cam.device_info()
        print(f"Manufacturer : {info['manufacturer']}")
        print(f"Model        : {info['model']}")
        print(f"Firmware     : {info['version']}")
        print(f"Serial       : {info['serial']}")
        print(f"Operations   : {len(info['operations'])} supported")
        for grp, lo, hi in (("standard", 0x1000, 0x2000), ("Nikon 90xx", 0x9000, 0x9300),
                            ("Nikon 94xx", 0x9400, 0x9500), ("service 9Fxx", 0x9F00, 0xA000)):
            codes = [f"{c:04X}" for c in info['operations'] if lo <= c < hi]
            if codes:
                print(f"  {grp:<12}: {' '.join(codes)}")
        print(f"Events       : {' '.join(f'{c:04X}' for c in info['events'])}")


def decode_events(data):
    import struct
    if len(data) < 2:
        return []
    n = struct.unpack_from("<H", data, 0)[0]
    out = []
    off = 2
    for _ in range(n):
        if off + 6 > len(data):
            break
        code, param = struct.unpack_from("<HI", data, off)
        off += 6
        out.append((code, param))
    return out


def cmd_events(args):
    with open_camera(args) as cam:
        data, resp = cam.read(OP_GET_EVENT)
        if resp[0] not in (None, PTP_OK):
            raise PtpError(*resp)
        evs = decode_events(data)
        if not evs:
            print("(no events queued)")
        for code, param in evs:
            print(f"  {code:04X} {EVENTS.get(code, '?'):<24} param=0x{param:08X}")


def cmd_liveview(args):
    with open_camera(args) as cam:
        cam.device_info()
        code, _ = cam.send(OP_START_LV)
        if code != PTP_OK:
            raise PtpError(code)
        try:
            # The camera needs a moment to produce the first frame.
            import time
            time.sleep(0.5)
            data, resp = cam.read(OP_GET_LV_IMAGE)
            if resp[0] not in (None, PTP_OK):
                raise PtpError(*resp)
            # The Nikon LV payload has a header before the JPEG; find the JPEG SOI.
            soi = data.find(b"\xff\xd8\xff")
            jpg = data[soi:] if soi >= 0 else data
            Path(args.out).write_bytes(jpg)
            print(f"wrote {len(jpg)} bytes to {args.out} (header stripped: {soi} bytes)")
        finally:
            cam.send(OP_END_LV)


def cmd_movie(args):
    op = OP_START_MOVIE if args.action == "start" else OP_END_MOVIE
    name = "StartMovieRecord" if args.action == "start" else "EndMovieRecord"
    if not args.execute:
        print(f"[dry run] would send {name} (0x{op:04X}). Re-run with --execute to actually do it.")
        return
    with open_camera(args) as cam:
        code, params = cam.send(op)
        print(f"{name}: response 0x{code:04X} params={[hex(p) for p in params]}")
        if code != PTP_OK:
            raise PtpError(code, params)


def cmd_service_list(args):
    # Offline: read the Z50 EG service table so the user sees what exists without any USB risk.
    import subprocess
    root = Path(__file__).resolve().parents[2]
    py = sys.executable
    print("Service sub-command table in the Z50 firmware (offline EG read):")
    subprocess.run([py, str(root / "tools" / "dump_ptp_optable.py"), "--seed", "0x1138a1e0"], check=False)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--device", help="WPD device id (from `list`); omit if exactly one Nikon is connected")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("info")
    sub.add_parser("events")
    lv = sub.add_parser("liveview"); lv.add_argument("--out", default="liveview.jpg")
    mv = sub.add_parser("movie"); mv.add_argument("action", choices=("start", "stop")); mv.add_argument("--execute", action="store_true")
    sub.add_parser("service-list")
    args = p.parse_args()
    {"list": cmd_list, "info": cmd_info, "events": cmd_events, "liveview": cmd_liveview,
     "movie": cmd_movie, "service-list": cmd_service_list}[args.cmd](args)


if __name__ == "__main__":
    main()
