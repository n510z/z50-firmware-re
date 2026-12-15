# SPDX-License-Identifier: GPL-3.0-or-later
"""Record a short movie over USB and log every step (Z50, WPD).

Prints device state (ApplicationMode D1F0, LiveViewStatus D1A2), starts live view, starts
recording, grabs one LV frame per second, drains GetEvent, stops, drains again. Frames go to
--out-dir. Without --app-mode the camera's ApplicationMode is left as is; with it, D1F0 is set
to 1 first (the camera may refuse to set it back to 0 over USB; a power cycle resets it).
Usage: python tools/usb/z50_record_test.py --seconds 5 --out-dir reports/usb-probe/s57-1080
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from z50_ptp import WpdCamera  # noqa: E402
from z50_probe import decode_events, EVENTS  # noqa: E402


def get_prop(cam, code):
    data, resp = cam.read(0x1015, (code,))
    return data.hex(), resp[0]


def events(cam, tag):
    data, resp = cam.read(0x90C7)
    print(f"[{tag}] GetEvent 0x{resp[0]:04X}")
    for code, param in decode_events(data):
        print(f"   {code:04X} {EVENTS.get(code, '?'):<24} 0x{param:08X}")


def wait_ready(cam, tag):
    code = None
    for _ in range(50):
        code, _ = cam.send(0x90C8)
        if code != 0x2019:  # DeviceBusy
            break
        time.sleep(0.1)
    print(f"   DeviceReady({tag}) 0x{code:04X}")


def frame(cam, path):
    data, resp = cam.read(0x9203)
    soi = data.find(b"\xff\xd8\xff")
    if resp[0] == 0x2001 and soi >= 0:
        path.write_bytes(data[soi:])
        print(f"   frame {path.name} {len(data) - soi} B")
    else:
        print(f"   GetLiveViewImage 0x{resp[0]:04X}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=int, default=5)
    p.add_argument("--out-dir", default="reports/usb-probe/rec")
    p.add_argument("--app-mode", action="store_true", help="set ApplicationMode D1F0=1 first")
    args = p.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with WpdCamera() as cam:
        info = cam.device_info()
        print(f"{info['model']} {info['version']}, {len(info['operations'])} ops")
        for code in (0xD1F0, 0xD1A2, 0xD1A6, 0x500E):
            print(f"   prop {code:04X} = {get_prop(cam, code)[0]}")
        events(cam, "before")
        if args.app_mode:
            resp = cam.write(0x1016, (0xD1F0,), b"\x01")
            print(f"set D1F0=1 0x{resp[0]:04X}")
            wait_ready(cam, "app-mode")
        code, _ = cam.send(0x9201)
        print(f"StartLiveView 0x{code:04X}")
        wait_ready(cam, "lv")
        frame(cam, out / "f0-before.jpg")
        # MovRecProhibitCondition: 0 = recording allowed (bit 14 = not in application mode).
        print(f"   prop D0A4 MovRecProhibitCondition = {get_prop(cam, 0xD0A4)[0]}")
        t0 = time.time()
        code, params = cam.send(0x920A)
        print(f"StartMovieRecord 0x{code:04X} {params}")
        if code == 0x2001:
            try:
                for i in range(args.seconds):
                    time.sleep(1)
                    frame(cam, out / f"f{i + 1}.jpg")
                events(cam, "during")
            finally:
                code, params = cam.send(0x920B)
                print(f"EndMovieRecord 0x{code:04X} {params} after {time.time() - t0:.1f} s")
            time.sleep(3)
            wait_ready(cam, "after")
            events(cam, "after")
        code, _ = cam.send(0x9202)
        print(f"EndLiveView 0x{code:04X}")


if __name__ == "__main__":
    main()
