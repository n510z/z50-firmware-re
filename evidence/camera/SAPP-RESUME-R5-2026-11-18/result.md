# SAPP resume-r5 on the camera — 2026-11-18

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R5-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R5-2026-11-18/RESULT-RU.md), 2026-11-18.

SAPP.BIN 5bdefc7e…, DIAGSTG.BIN 12555faf… (mv10/apps/out/sapp/resume-r5).
LED (by verbal report): 1–6, 1, 7, then went out; no display; the camera is not detected over USB.
BOOTLOG.BIN (sha256 bb72463e…): mark 8; result of the DDR check (points 0x80000100+i·64 MiB) under the bootloader configuration:
- working: 0xA0000100 … 0xDC000100 (mask 0x00FFFF00) — 1 GiB;
- not working: 0x80000100 … 0x9C000100 and 0xE0000100 … 0xFC000100 (mask 0xFF0000FF); at 0x80000100 the value 0xB034F8C7 is read (garbage, not a mirror).

Conclusion: on the service path the bootloader brings up only 0xA0000000–0xDFFFFFFF; the firmware needs 2 GiB (HWPROBE-2 wrote to 0xE2…/0xFFEC9000), so its DDR configuration at 0x10020394 is mandatory. Next build: resume-r6.
