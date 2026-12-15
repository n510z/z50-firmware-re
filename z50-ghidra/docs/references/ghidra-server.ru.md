# Полный анализ EG в Ghidra на арендованном сервере

[English version](ghidra-server.md)

> Архивный документ. Первоисточник: [`Z:\proshivka\emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01.

01.11.2026, сервер vast.ai: AMD EPYC 7B12, 128 потоков (2,25 ГГц), ~500 ГБ ОЗУ, Ubuntu 24.04.
Анализируется стоковая C2.60 (`firmware/extracted/z50-eg-stock.bin`, sha `57e834fa…`).

## Как следить

* В браузере: **http://<vast-host>:<status-port>/** (обновляется каждые 30 с), JSON: `/status.json`.
* Из PowerShell в папке проекта:

```powershell
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 status   # один раз
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 watch    # каждую минуту до конца
powershell -ExecutionPolicy Bypass -File tools/ghidra_server.ps1 fetch    # скачать результат
```

Фазы (`phase`): `setup` → `analysis` (импорт, затравка из атласа, автоанализ; в основном один поток,
самая долгая часть) → `export` (декомпиляция всех функций в 120 потоков, `progress.done/total/eta_min`)
→ `index` (вызовы, ссылки, строки) → `packed`: готово, архив `/opt/z50/z50-ghidra-export.tar.gz`.
`failed` — смотреть `headless.log`/`script.log` (команда `status` показывает их хвост).

## Что получится (`reports/ghidra-full/export` после `fetch`)

* `c/<старшие 16 бит адреса>/<адрес>_<имя>.c` — псевдокод каждой функции;
* `functions.jsonl` — вход, имя, размер, сигнатура, вызываемые и вызывающие;
* `refs.jsonl` — ссылки на данные из каждой функции (таблицы, глобальные переменные, MMIO);
* `strings.jsonl` — строки, распознанные Ghidra.

Это реконструкция, а не исходный код Nikon. Косвенные вызовы и регистры, заполняемые во время работы,
разрешаются только частично. Атлас (`tools/eg_query.py`) и эта выгрузка дополняют друг друга.

## Устройство

`tools/ghidra-server/`: `run.sh` (JDK 25 Temurin, Ghidra 12.2, analyzeHeadless),
`Z50FullSeed.java` (блоки scatter-ОЗУ, Thumb-входы и модули из атласа: `make_entries.py`, около 31 тыс. входов),
`Z50FullExport.java` (параллельная декомпиляция, JSONL), `status_server.py` (страница статуса, порт 1111).
Подводные камни этой машины: 8080 занят Jupyter, 9119 — сервисом vast; Ghidra 12.2 требует JDK 25.

Безопасность: закрытый ключ был вставлен в чат. После работы удалить его в vast.ai и выпустить
новый. Локальная копия лежит в `%USERPROFILE%\.ssh\z50_vast_key`.

## Итог 01.11.2026

Полный анализ: около 14 минут автоанализа (после исправления кучи с 2 ГБ на 128 ГБ) плюс 4,7 минуты декомпиляции.
47 052 функции (47 007 декомпилированы), 393 382 ссылки на данные, 10 925 строк: `reports/ghidra-full/export`.
Быстрая выгрузка без анализа: 31 713 функций за 1,7 минуты: `reports/ghidra-quick/export`.
Ошибки, найденные по ходу: куча 2 ГБ (нужен `GHIDRA_HEADLESS_MAXMEM`), JDK 25, две ошибки скрипта затравки.
