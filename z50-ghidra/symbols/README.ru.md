# Карты символов и модулей (EG C2.60)

[English version](README.md)

Карты имён, модулей и затравочных списков для декомпилята прошивки Nikon Z50 (EG1630,
C2.60): по ним [`scripts/import_ghidra.py`](../scripts/import_ghidra.py) переименовывает `FUN_`/`DAT_`-имена дерева и
назначает модули, а [`scripts/gen_type_seed.py`](../scripts/gen_type_seed.py) готовит сид имён и типов для Ghidra.
Слияние карт делает [`scripts/build_symbols.py`](../scripts/build_symbols.py). Модульный разбор дерева и карты описаны в
[docs/pipeline.ru.md](../docs/pipeline.ru.md), §2 и §4; состав записей —
[docs/dependencies.ru.md](../docs/dependencies.ru.md), §3.3.

## Легенда классов доказательности

В JSON-картах класс записан одной буквой в поле `evidence`/`class` каждой записи:

| Буква | Тег репозитория | Смысл |
|---|---|---|
| `K` | [CAM] | подтверждено на физической камере (лог, файл, фото) |
| `Q` | [QEMU] | исполнено нативным кодом прошивки в QEMU |
| `U` | [UNI] | исполнено в Unicorn / на хост-стенде |
| `S` | [STATIC] | выведено из байтов образа / дизассемблирования / декомпилята — не исполнено |
| `H` | [HYP] | гипотеза, не проверено |

Заметки (`note`/`desc`) унаследованы от рабочих файлов и частично содержат повреждённую
кодировку кириллицы — на машинную читаемость полей (`name`, `module`, `origin`, адреса)
это не влияет.

## Файлы

| Файл | Содержание |
|---|---|
| [verified.json](verified.json) | рукотворная карта проверенных адресов (схема 1): 416 функций, 22 объекта ОЗУ, 36 регистров, 15 сообщений, 3 PTP-операции; каждая запись — `[имя, класс, заметка]`, легенда классов — в самом файле (`evidence_legend`) |
| [symbols.json](symbols.json) | слитая карта, 3 147 записей (3090 функций, 22 объекта, 35 регистров): происхождение `verified` 473, `rtti` 2367, `manual` 48, `cam-api` 115, `cam-main` 144; именно её читают [`build_symbols.py`](../scripts/build_symbols.py) → [`import_ghidra.py`](../scripts/import_ghidra.py) |
| [modules.json](modules.json) | карта модулей главного CPU: 51 микро-диапазон из проверенных сессий, 96 префиксов старших 16 бит адреса, 2 области данных; определяет `<модуль>` в дереве и [`INDEX.csv`](../index/INDEX.csv) |
| [symbols-arm926.json](symbols-arm926.json) | та же схема для сопроцессора ARM926 (линк `0xc1000000`): 528 записей (`cam-api` 219, `ipcu-table` 154, `manual` 78, `source-match` 65, `callgraph` 12) |
| [modules-arm926.json](modules-arm926.json) | 76 диапазонов модулей ARM926 (по строкам исходников, тегам логов и характерным сообщениям) + список грузов в конце кода (Bluetooth/WLAN прошивки чипа Broadcom/Murata — в дереве не хранятся, только адреса) |
| [main-extra-entries.txt](main-extra-entries.txt) | Thumb-входы главного CPU, пропущенные Ghidra ([`cam_missing_entries.py`](../scripts/local/cam_missing_entries.py)): вызовы `Arm926Cam_*` — добавляются к `entries.tsv` перед прогоном |
| [main-extra-arm-entries.txt](main-extra-arm-entries.txt) | ARM-входы ядра вне дерева (консоль ядра, пути фатальных ошибок) |
| [main-prev-entries.txt](main-prev-entries.txt) | входы функций прежних деревьев (run3d/run3h), которые Ghidra теряет после добавления gap-входов; сеются явно |
| [arm926-extra-entries.txt](arm926-extra-entries.txt) | Thumb-входы ARM926, на которые ведут только таблицы IPCU ([`ipcu_map.py`](../scripts/local/ipcu_map.py)) |
| [tkernel/](tkernel) | заголовки T-Kernel 2.0 ([`tkernel.h`](tkernel/tkernel.h), [`syscall.h`](tkernel/syscall.h), [`tkfncd.h`](tkernel/tkfncd.h), [`tdfncd.h`](tkernel/tdfncd.h), лицензия T-License, сохранены как есть) + [z50-svc.json](tkernel/z50-svc.json) — 132 записи карты svc-обёрток ядра Z50 (нумерация сдвинута относительно официальной T-Kernel 2.0, правило «−6»; сверка ОС — [tkernel-os](../../docs/tkernel-os.ru.md) в z50-firmware-re) |

## Использование

```bash
python scripts/build_symbols.py      # verified + RTTI + атлас -> symbols/symbols.json
python scripts/import_ghidra.py      # переименование дерева по symbols.json
python scripts/gen_type_seed.py      # сид имён/типов для Z50TypeSeed.java
```

Приоритет источников: `verified` не перебивается ничем; далее `rtti`, `manual`, `cam-api`,
`cam-main`, `svc-wrapper`. `*-extra-entries.txt` добавляются к `entries.tsv` (формат
`адрес<TAB>пролог<TAB>callers<TAB>метка` или просто адрес) перед следующим прогоном Ghidra
([scripts/local](../scripts/local/README.ru.md)).

## Зависимости

JSON-карты самодостаточны (стандартная библиотека Python). Сборка заново требует
выгрузки Ghidra и, для части источников, рабочей среды эмулятора (`atlas.json`,
`tkernel-abi-s27.json` — зависимость только рабочей среды, не входит) —
[docs/dependencies.ru.md](../docs/dependencies.ru.md), §1.3.

## Первоисточники

workspace: firewere\symbols\verified.json (только локально), symbols.json, modules.json, modules-arm926.json, symbols-arm926.json, tkernel\*, 2026-11-12
workspace: firewere\build\varargs.tsv (только локально), arm_entries.txt (списки входов), 2026-11-07…2026-11-12
