# SAPP resume-r5 на камере — 18.11.2026

[English version](result.md)

> Архивный документ. Первоисточник: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R5-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R5-2026-11-18/RESULT-RU.md), 2026-11-18.

SAPP.BIN 5bdefc7e…, DIAGSTG.BIN 12555faf… (mv10/apps/out/sapp/resume-r5).
Диод (со слов): 1–6, 1, 7, затем погас; экрана нет; по USB камера не определяется.
BOOTLOG.BIN (sha256 bb72463e…): отметка 8; итог проверки DDR (точки 0x80000100+i·64 МиБ) под настройкой бутлоадера:
- работают: 0xA0000100 … 0xDC000100 (маска 0x00FFFF00) — 1 ГиБ;
- не работают: 0x80000100 … 0x9C000100 и 0xE0000100 … 0xFC000100 (маска 0xFF0000FF); в 0x80000100 читается 0xB034F8C7 (мусор, не зеркало).

Вывод: на служебном пути бутлоадер поднимает только 0xA0000000–0xDFFFFFFF; прошивке нужны 2 ГиБ (HWPROBE-2 писал в 0xE2…/0xFFEC9000), значит, её настройка DDR 0x10020394 обязательна. Следующая сборка resume-r6.
