# SAPP resume-r4 on the camera — 2026-11-17/18

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R4-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R4-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN db572a52…, DIAGSTG.BIN df3cda42… (mv10/apps/out/sapp/resume-r4).
LED (by verbal report): 1–6, then "8" (most likely a single one + 7), then the LED went out; no display for more than a minute.
BOOTLOG.BIN (sha256 c028b3c2…): mark 8, checksum correct.

Conclusion: the LED goes out only after the verification of the repeated copy immediately before 0x12a5c — control was passed to the fixed firmware for the first time. Past that point the firmware shows no display. Only DDR 0xCC400000–0xCCAFFFFF has been checked; the next build, resume-r5, checks all of DDR under the bootloader's configuration.
