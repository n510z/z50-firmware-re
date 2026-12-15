# tools/evidence-tools — скрипты извлечения таблиц-доказательств

[English version](README.md)

Скрипты, которыми получены маленькие текстовые таблицы из [`evidence/`](../../evidence/README.ru.md)
в этом репозитории: таблицы имён прерываний, чтения CP15, разбор загрузочной
последовательности EG, карта команд IPCU вспомогательного ядра ARM926 (Bluetooth-стек),
таблицы входов EGL/OpenVG, сопоставление идентификаторов с публичным SDK Socionext m10v,
а также извлечение текста из PDF о SoC. Скрипты читают локальные файлы и печатают
таблицы в stdout/файл; в камеру они не ходят (`tron_media_inventory.py` ходит только
в публичный REST API tron.org).

## Файлы

| Файл | Что делает | Как получаются данные |
|---|---|---|
| [`compare_irq_mb86s7x.py`](compare_irq_mb86s7x.py) | Сравнивает SPI-номера из DTS MB86S70/73 (LKML) с таблицей прерываний Z50 | разбор HTML DTS + чтение [`evidence/irq-name-table-z50-z6-z30.txt`](../../evidence/irq-name-table-z50-z6-z30.txt) |
| [`dump_ranges.py`](dump_ranges.py) | Дизассемблирует диапазоны ARM/Thumb из образа EG | capstone по файлу образа |
| [`dump_sysconf.py`](dump_sysconf.py) | Печатает текстовую таблицу SYSCONF T-Kernel (0x10552080: TSysPrNum/TKerPrNum и соседи) | прямое чтение байтов образа |
| [`extract_pdfs.py`](extract_pdfs.py) | Полное извлечение текста выбранных PDF о SoC (по списку страниц) в текстовые файлы | PyMuPDF (`fitz`) |
| [`find_bl_xrefs.py`](find_bl_xrefs.py) | Все прямые вызовы BL/BLX заданных адресов в образе | побайтовый разбор ARM-кодовых слов |
| [`find_secondary_core_start.py`](find_secondary_core_start.py) | Литералы почтового ящика вторичных ядер 0x04008FFC и магии 0xBABEBABE + дизассемблирование окружения | struct-поиск + capstone |
| [`identify_pdfs.py`](identify_pdfs.py) | Идентификация PDF-коллекции: метаданные, число страниц, текст первых страниц | PyMuPDF (`fitz`) |
| [`tron_media_inventory.py`](tron_media_inventory.py) | Инвентарь медиафайлов tron.org (WordPress REST API) и дифф с локальной выгрузкой `links.tsv` | `curl` к публичному API |

## Использование

Все пути к рабочим файлам передаются аргументами командной строки — готовые команды:

```bash
python -m pip install capstone pymupdf     # сторонние зависимости, один раз

python -I tools/evidence-tools/compare_irq_mb86s7x.py \
       --dts-html <mb86s70-dts-lkml-2014.html> \
       --irq-table evidence/irq-name-table-z50-z6-z30.txt
python -I tools/evidence-tools/dump_ranges.py --image <z50-eg-stock.bin> \
       "0x10020000:0x10020400,0x1002bc00:0x1002c040" arm
python -I tools/evidence-tools/dump_sysconf.py --image <z50-eg-stock.bin>
python -I tools/evidence-tools/find_bl_xrefs.py --image <z50-eg-stock.bin> 0x10127e50
python -I tools/evidence-tools/find_secondary_core_start.py --image <z50-eg-stock.bin>
python -I tools/evidence-tools/identify_pdfs.py <папка-с-PDF> <выходной.txt>
python -I tools/evidence-tools/extract_pdfs.py <папка-с-PDF> <выходная-папка>
python -I tools/evidence-tools/tron_media_inventory.py --out <inventory.json> --links <links.tsv>
```

`<z50-eg-stock.bin>` — расшифрованный модуль EG Z50 C2.60 из локальной рабочей среды;
образы прошивки в репозиторий не входят никогда (см. [`README`](../../README.ru.md)).

## Зависимости

- Python 3, стандартная библиотека — все скрипты;
- `capstone` — `dump_ranges.py`, `find_secondary_core_start.py`;
- `pymupdf` (импорт `fitz`) — `extract_pdfs.py`, `identify_pdfs.py`;
- внешний `curl` в PATH — `tron_media_inventory.py`.
- Рабочая среда-зависимость (не входит в репозиторий): расшифрованный образ EG
  `z50-eg-stock.bin`; HTML с DTS MB86S70/73; папка PDF о SoC; файл `links.tsv`.

## Лицензии (факты)

Скрипты лицензионных заголовков не имеют; ничего не добавлялось и не удалялось.
Лицензия репозитория — GNU GPL v3.0 или новее (файл [LICENSE](../../LICENSE) в корне репозитория); файлы без заголовка покрыты ею.

## Первоисточники

- workspace: [`mv10/tools`](../../mv10-workspace/tools/) — оригиналы скриптов (ноябрь 2026);
- workspace: [`mv10/evidence`](../../mv10-workspace/evidence/) — рабочие копии таблиц, копии которых
  лежат в [`evidence/`](../../evidence/README.ru.md);
- workspace: [Указатель документации Socionext](https://github.com/n510z/z50-open-gate/tree/main/collection/nikon-research-landscape/docs/socionext-docs) — PDF о SoC, HTML DTS
  и выгрузки tron.org (сами PDF — публичные документы Socionext/TRON, в
  репозиторий не копируются);
- workspace: `Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin` (только локально) — образ,
  который читают `dump_ranges.py`, `dump_sysconf.py`, `find_bl_xrefs.py`,
  `find_secondary_core_start.py`.
