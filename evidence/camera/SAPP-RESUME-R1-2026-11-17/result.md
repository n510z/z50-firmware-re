# SAPP resume-r1 on the camera — 2026-11-17

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R1-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R1-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN 25a6af11…, DIAGSTG.BIN cdf3d7c6… (mv10/apps/out/sapp/resume-r1).
LED (by verbal report): groups 1–6, then stays lit continuously.
BOOTLOG.BIN: mark 7, checksum correct; registers the same as in r3 (SCTLR 0x00C50878, PLL 3/0).

Conclusion: the hang after closing the log is at 0xa17c, 0xa838 or 0x10020394 (before group 7).
Found: the WN before 0x10020394 executes a prologue ([0x04264000]=0x21, [0x04264020]=0x153B0803, 0x100202b8, 0x1002d700) that was not present in resume-r1. Next build: resume-r2.
