# SAPP resume-r1 на камере — 17.11.2026

[English version](result.md)

> Архивный документ. Первоисточник: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R1-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R1-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN 25a6af11…, DIAGSTG.BIN cdf3d7c6… (mv10/apps/out/sapp/resume-r1).
Диод (со слов): группы 1–6, затем горит постоянно.
BOOTLOG.BIN: отметка 7, контрольная сумма верна; регистры те же, что в r3 (SCTLR 0x00C50878, PLL 3/0).

Вывод: зависание после закрытия лога — в 0xa17c, 0xa838 или 0x10020394 (до группы 7).
Найдено: WN перед 0x10020394 выполняет пролог ([0x04264000]=0x21, [0x04264020]=0x153B0803, 0x100202b8, 0x1002d700), которого в resume-r1 не было. Следующая сборка: resume-r2.
