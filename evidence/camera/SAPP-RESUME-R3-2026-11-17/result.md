# SAPP resume-r3 on the camera — 17.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R3-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R3-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN e0ac8997…, DIAGSTG.BIN 7f644866… (mv10/apps/out/sapp/resume-r3).
LED (as reported): 1–6, then two single flashes, then lit.
BOOTLOG.BIN (sha256 7e912eb6…): mark 0xB, checksum correct; PLL 0x20024100/0x20044100 = 3, status +0x200 = 0 (unchanged).

Conclusion: the lightweight deinitialization and 0x100235d0(0,1) pass; the stop is in 0x10023cc4(1) — switching off and waiting for the lock of the DDR PLL 0x20024000 ([0x20024300] bit 0), which is not locked on the service path. The next build resume-r4: the DDR is not re-initialized.
