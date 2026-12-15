# SAPP resume-r2 на камере — 17.11.2026

[English version](result.md)

> Архивный документ. Первоисточник: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R2-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R2-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN 7df0ff78…, DIAGSTG.BIN 2297fa3c… (mv10/apps/out/sapp/resume-r2).
Диод (со слов): группы 1–6, затем горит.
BOOTLOG.BIN (sha256 e174cabe…): отметка 7; отметка 8 не записана.

Вывод: запись 8 после TLBIALL/0x854/0x6ec/0x5bc не прошла (вероятно, 0x854 = [0x28000000] 0 отключает контроллер карты), дальше лог молчал. 0xa838 не может зависнуть (0xbea8 ограничен счётчиком). Общая остановка r1/r2 — 0x10020394 после 0xa838; без 0xa838 (SAPPSTEP) она возвращалась. Следующая сборка: resume-r3.
