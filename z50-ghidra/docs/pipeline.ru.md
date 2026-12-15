# Пайплайн: от образа до дерева декомпилята и INDEX.csv

[English version](pipeline.md)

Путь от расшифрованного образа до того, что лежит в этом репозитории, состоит из пяти
этапов. Ниже каждый этап: какие скрипты его делают, что подаётся на вход, что получается,
в каком формате и сколько это занимает времени.

```text
расшифрованный образ (EG / EX MCU / блоб ARM926)
  │ 1. eg_atlas.py ────────────► SQLite-атлас (кандидаты входов, вызовы, литералы, строки)
  │    make_entries.py ────────► entries.tsv (затравка)
  ▼ 2. analyzeHeadless: Z50*Seed → автоанализ → Z50FullExport
     functions.jsonl + c/<aaaa>/<aaaaaaaa>_<имя>.c   (+ refs.jsonl, strings.jsonl на сервере)
  ▼ 3. import_ghidra.py ───────► firmware/auto/<модуль>/*.c, protos/, _MODULE.md, INDEX.csv
  │    fix_thunk_protos.py, apply_callgraph.py
  ▼ 4. build_symbols.py ───────► symbols/symbols.json (имена и классы доказательности)
  ▼ 5. check_tree.py, cc_check.py, arity_report.py ──► проверка дерева
```

## 1. Выгрузка Ghidra (Java-скрипты)

Все Java-скрипты — наследники `GhidraScript`, получают аргументы через `getScriptArgs()`.
Как их запускать — в [ghidra-setup.ru.md](ghidra-setup.ru.md).

### 1.1 Скрипты

| Скрипт | Когда | Аргументы | Результат |
|---|---|---|---|
| [`SeedPre.java`](../scripts/local/SeedPre.java) ([scripts/local](../scripts/local/README.ru.md)) | до анализа, EX MCU | — | функции на Thumb-прологах и обработчиках векторов |
| `Z50FullSeed.java` ([scripts/server](../scripts/server/README.ru.md)) | до анализа, EG | `<work> <entries.tsv>` | блоки scatter-ОЗУ (строки `0x14000/0x14010/0x14020` образа: источник, назначение, размер, признак `0x1002006c`), режим Thumb и метки модулей для ~31 тыс. входов, дизассемблирование, создание функций; пишет `phase.txt` |
| `Z50FullSeed.java` ([scripts/local](../scripts/local/README.ru.md)) | до анализа, EG (типизированный прогон) | `<work> <entries.tsv> <arm_entries.txt>` | то же, но сначала разбирает ARM-входы в ARM-режиме; Thumb-входы внутри ARM-кода пропускает |
| [`Z50Arm926Seed.java`](../scripts/local/Z50Arm926Seed.java) | до анализа, ARM926 | `<work> <thumb.txt> <arm.txt>` | ARM-входы, затем Thumb-входы |
| [`Z50TypeSeed.java`](../scripts/local/Z50TypeSeed.java) | до/после анализа | `<type_seed.json>` | имена (`USER_DEFINED`), сигнатуры `tk_*`, структуры, режим ARM |
| [`Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java) | до анализа | — | включает Decompiler Parameter ID |
| [`Z50VarArgs.java`](../scripts/local/Z50VarArgs.java) | до экспорта | `<varargs.tsv>` | `named × undefined4 + …` функциям printf-типа |
| `Z50FullExport.java` | после анализа | `<outdir> <threads>` — серверный вариант; `<work> <threads>` — локальный | параллельная декомпиляция, `functions.jsonl`, `c/` |
| [`Z50MmioFlow.java`](../scripts/server/Z50MmioFlow.java) | после анализа, сервер | `<work> <threads>` | `mmio_flow.jsonl` |

### 1.2 Два варианта `Z50FullExport.java`

Оба лежат в репозитории и называются одинаково (Ghidra ищет скрипт по имени класса),
различаются папкой и содержимым.

| | [`scripts/server/Z50FullExport.java`](../scripts/server/Z50FullExport.java) | [`scripts/local/Z50FullExport.java`](../scripts/local/Z50FullExport.java) |
|---|---|---|
| Первый аргумент | рабочий каталог, выход в `<work>/export/` | каталог выхода напрямую |
| Сигнатура | `getPrototypeString()` — например `undefined __stdcall FUN_x(int param_1, …)` | `getSignature(false).toString()` |
| Заголовок C-файла | `/* Reconstructed by Ghidra from Z50 EG; not Nikon source. */` | без заголовка |
| Лимит декомпиляции | 120 с на функцию | 60 с, `setMaxInstructions(200000)` |
| Индексы | `functions.jsonl`, `refs.jsonl`, `strings.jsonl` | только `functions.jsonl` |
| Ход выполнения | `status.json`, `phase.txt` каждые 500 функций | печать в журнал каждые 5000 функций |
| Порядок записей | по адресу входа | по мере завершения (не отсортирован) |

### 1.3 Формат `functions.jsonl`

Одна запись JSON на строку, все адреса — **десятичные** числа (чтобы получить
привычный hex, переведите в базу 16 и добавьте `0x`).

| Поле | Тип | Смысл |
|---|---|---|
| `entry` | целое | адрес входа функции (без бита Thumb) |
| `name` | строка | `FUN_<addr8>`, `thunk_FUN_<addr8>` либо имя из сида/RTTI |
| `size` | целое | размер тела функции в байтах |
| `ok` | bool | декомпиляция завершилась |
| `callees` | массив целых | входы вызываемых функций |
| `callers` | массив целых | входы вызывающих функций |
| `signature` | строка | сигнатура из базы Ghidra |

Реальная запись из [index/functions-exm.jsonl](../index/README.ru.md) (EX MCU):
`entry` 134218506 = `0x0800030a`, один вызывающий 134221464 = `0x08000e98`:

```json
{"entry":134218506,"name":"thunk_EXT_FUN_2003d0c4","size":10,"ok":true,"callees":[],"callers":[134221464],"signature":"undefined thunk_EXT_FUN_2003d0c4(void)"}
```

C-файл каждой функции: `c/<старшие 4 hex-цифры адреса>/<8 цифр адреса>_<имя>.c`, все
символы имени вне `[A-Za-z0-9_]` заменяются на `_`.

### 1.4 Остальные файлы выгрузки (серверный вариант)

| Файл | Запись | Сколько (полный прогон 2026-11-01) |
|---|---|---|
| `refs.jsonl` | `{"func":<вход>,"from":<адрес>,"to":<адрес>,"type":"<тип ссылки>"}` — только ссылки на данные из тела каждой функции | 393 382 строки |
| `strings.jsonl` | `{"addr":<адрес>,"text":"…"}` — строки, распознанные Ghidra | 10 925 строк |
| `status.json` | `{"phase":"decompile","done":N,"total":N,"failed":N,"per_sec":x,"eta_min":x}`, в конце `{"phase":"complete",…,"minutes":x}` | — |
| `phase.txt` | три строки: фаза, пояснение, время в мс | фазы `seed → analysis → export → index → complete` |
| `mmio_flow.jsonl` | `{"func":"1002012c","at":"1002013c","addr":"c:4266000","addr_const":"4266000","value":"INT_AND(g:4266000,c:fffffffc)","value_const":null,"size":4}` | 40 409 записей из 1 049 функций |

`mmio_flow.jsonl` собирает каждую запись в память (STORE) или запись в фиксированную
глобальную переменную, у которой адрес — константа из диапазонов, похожих на MMIO
(`0x04000000–0x04ffffff`, `0x20000000–0x2fffffff`), либо значение происходит из одной из
наблюдаемых таблиц (`0x1136b184`, `0x113691e0`, `0x1136e4dc`, `0x106459cc`). Описание
значения: `c:<hex>` — константа, `g:<addr>` — чтение глобала, `p<N>` — параметр, `phi`,
`call:<addr>`, `?`. Базы, собранные во время исполнения, остаются `unknown`.

## 2. `import_ghidra.py`: дерево по модулям

[scripts/import_ghidra.py](../scripts/import_ghidra.py) читает выгрузку (источник не
копируется) и пишет относительно корня репозитория:

| Выход | Содержание |
|---|---|
| `firmware/auto/<модуль>/<addr8>_<имя>.c` | одна функция на файл: переименования по карте символов + шапка с классом доказательности |
| `firmware/protos/<модуль>/protos.h`, `all_protos.h` | прототипы для синтаксической проверки |
| `firmware/auto/<модуль>/_MODULE.md` | оглавление модуля: адрес, имя, доказательство, происхождение, размер, callers, сигнатура |
| `firmware/INDEX.csv` | индекс; опубликованная копия — [index/INDEX.csv](../index/INDEX-FORMAT.ru.md) |

Шапка файла (пример; значения взяты из строки `INDEX.csv` для `file_write`):

```c
/*
 * Reconstruction project — Nikon Z50 C2.60 (decoded EG, base 0x10020000, sha256 57e834fa...)
 * Auto-imported from Ghidra decompilation; NOT Nikon source.
 * Address:   0x102924fa (size 0x2e)
 * Module:    lib/fileapi
 * Name:      file_write [S] (verified)
 * Signature: undefined __stdcall file_write(...)
 * Callees:   2   Callers: 25
 * Source:    <export>/c/1029/102924fa_FUN_102924fa.c
 */
```

Опции: `--limit N` (первые N функций), `--module X` (только модули, содержащие X),
`--fresh` (удалить дерево перед генерацией), `--export-dir DIR`, `--target arm926`
(дерево `firmware/auto-arm926`, `protos-arm926`, `INDEX-arm926.csv`; карта —
`symbols-arm926.json`, `modules-arm926.json`).

Что делает с функциями:

- для главного CPU пропускает диапазон блоба ARM926 `0x119ec030…0x11c32ef0`; вне кодовой
  области (`0x10020000…0x10560000` и scatter-RAM от `0xc0000000`) оставляет только
  функции, достижимые вызовами из кода (остальное — артефакты Ghidra в данных);
- переименовывает `FUN_`, `DAT_`, `PTR_`, `UNK_`, `thunk_FUN_` по `symbols/symbols.json`;
  имена-ключи C (из RTTI) заменяет безопасными; `switchD_X::caseD_Y` делает плоским;
- переходники получают уникальное имя `thunk_<свой адрес>_<цель>`;
- прототип берёт из определения функции в тексте, а не из сырой сигнатуры; неизвестный
  возврат (`undefined`) объявляется `undefined4`;
- в конце вызывает `fix_thunk_protos.py` (прототипы переходников по определениям) и, если
  есть `build/callgraph.json`, `apply_callgraph.py`.

Модуль определяется по адресу: сначала **микро-диапазоны** (`symbols/modules.json`, 51
запись — точные зоны из проверенных сессий), затем **префикс** старших 16 бит (96 записи),
иначе `modules/gen/0xXXXX`. Время: 47 065 записей за 427,9 с (125 модулей).

## 3. INDEX.csv: как искать адрес

Формат описан в [index/INDEX-FORMAT.ru.md](../index/INDEX-FORMAT.ru.md). Коротко:
51 615 строк, 13 колонок, все адреса — hex без `0x`, без бита Thumb.

1. Снять бит Thumb: `0x1041ce21` → `1041ce20`.
2. Найти строку, начинающуюся с этого адреса: `grep '^1041ce20,' INDEX.csv` или
   `Select-String INDEX.csv -Pattern '^1041ce20,'`.
3. Если строки нет — Ghidra не создала там функцию; смотрят ближайшие следующие адреса
   (для `0x1041ce20` это `1041ce22` и `1041ce24`).
4. Списки вызывающих/вызываемых в индексе не хранятся — только количества (`callers`,
   `callees` из выгрузки и `callers_resolved`, `callees_resolved` из графа вызовов).
   Сами адреса берут из `functions.jsonl` выгрузки, из `build/callgraph.json` или из
   атласа (`eg_query.py callers`, см. [dependencies.ru.md](dependencies.ru.md)).

**Адреса ищутся в INDEX.csv, никогда — рекурсивным grep'ом по дереву из 47 тысяч
файлов.** Греп по такому дереву на сетевом диске медленный и бессмысленный: модуль, размер,
сигнатура и степени графа уже есть в индексе.

## 4. Карта символов

| Шаг | Скрипт | Что делает |
|---|---|---|
| 1 | — | [`symbols/verified.json`](../symbols/verified.json): рукотворные метки с классом доказательности (416 функций, 22 объекта ОЗУ, 36 регистров, 15 сообщений, 3 PTP-операции) |
| 2 | [scripts/build_symbols.py](../scripts/build_symbols.py) | verified → RTTI-имена из выгрузки → смыслы из атласа эмулятора → svc-обёртки; результат [`symbols/symbols.json`](../symbols/symbols.json) (3 147 записей) |
| 3 | [scripts/merge_atlas_symbols.py](../scripts/merge_atlas_symbols.py) | вливает проверенные метки атласа и ABI T-Kernel в [`verified.json`](../symbols/verified.json) (существующие записи не перебивает) |
| 4 | [scripts/name_tkernel_svcs.py](../scripts/name_tkernel_svcs.py) | имена обёрток `svc` ядра по правилу «−6» (`--dry-run` для просмотра) |
| 5 | [scripts/tk_svc_map.py](../scripts/tk_svc_map.py) | `<eg.bin> <заголовки T-Kernel> <исходники ядра> <out.md>`: карта обёрток по бинарному скану и официальным заголовкам |

Приоритет: `verified` не перебивается ничем; далее `rtti`, `manual`, `cam-api`, `cam-main`,
`svc-wrapper`. Вызов: `python scripts/build_symbols.py`, затем `import_ghidra.py` — без
этого переименования в дереве не будет.

## 5. Проверка дерева

| Скрипт | Что проверяет |
|---|---|
| [scripts/check_tree.py](../scripts/check_tree.py) | структура: шапка `Reconstruction project`, баланс фигурных скобок, непустой файл (`--jobs N`) |
| [scripts/cc_check.py](../scripts/cc_check.py) | выборку N файлов компилирует gcc `-fsyntax-only` (gnu89) с `all_protos.h` и декларациями данных; режимы `strict` / `relaxed` |
| [scripts/cc_error_audit.py](../scripts/cc_error_audit.py) | то же с классификацией ошибок (`--n 500 --seed 42`) |
| [scripts/cc_perfile.py](../scripts/cc_perfile.py) | результат по каждому файлу |
| [scripts/arity_report.py](../scripts/arity_report.py) | число аргументов определения против всех мест вызова |
| [scripts/detect_varargs.py](../scripts/detect_varargs.py) | функции printf-типа → `build/varargs.tsv` (найдено 28) |
| [scripts/gen_data_protos.py](../scripts/gen_data_protos.py) | extern-декларации данных (`data_decls.h`, `build/data_decls.json`) |
| [scripts/proto_consensus.py](../scripts/proto_consensus.py), [scripts/proto_sync_defs.py](../scripts/proto_sync_defs.py) | согласование прототипов с определениями (`--apply`) |
| [scripts/src_check.py](../scripts/src_check.py) | компиляция курированных модулей `firmware/src` |
| [scripts/stats.py](../scripts/stats.py) | статистика по [`INDEX.csv`](../index/INDEX.csv) |

Метрика strict = файл компилируется вместе со всеми прототипами и декларациями. Это
мера синтаксической целостности декомпилята, а не готовность к линковке. История:
52,2 % (2026-11-07) → 55,2 % (тип `code`) → 92,6 % (Parameter ID и починка генераторов) →
94,6 % после выноса ARM926; расхождений арности — 0 из 186 466 мест вызова. Заголовок
типов Ghidra для проверки — [scripts/ghidra_types.h](../scripts/ghidra_types.h)
(кладётся в `firmware/include/`).

## 6. Граф вызовов

[scripts/repair_callgraph.py](../scripts/repair_callgraph.py) (`--no-docs` — без
документов) сливает три источника рёбер в `build/callgraph.json` (191 725 рёбер, ~20 МБ —
в репозиторий не входит) с классом доверия:

| Класс | Источник |
|---|---|
| `static` | прямые `bl`/`blx` (атлас + `callees` выгрузки Ghidra) |
| `tail` | `b.w` на вход другой функции (хвостовой вызов) |
| `fp` | адрес функции взят как данные (литерал, `adr`) — **кандидат** в косвенные вызовы, не вызов |
| `irq` | `tk_def_int` (`0x10036000`) с литералом-обработчиком рядом с местом вызова |
| `runtime` | факты сессий и камеры, не выводимые статикой |

Попутно получаются таблица задач (`tk_cre_tsk`/`tk_sta_tsk` → вход задачи) и каталог
сообщений (константы `0x41xxxxxx` с отправителями и ожидающими).
[scripts/apply_callgraph.py](../scripts/apply_callgraph.py) вживляет граф в дерево без
повторного импорта: секция «Вызовы (callgraph)» в каждом `_MODULE.md` и колонки
`callers_resolved` / `callees_resolved` в `INDEX.csv`.

## 7. Поиск пропущенных входов

| Скрипт | Аргументы | Что делает |
|---|---|---|
| [scripts/gap_entries_scan.py](../scripts/gap_entries_scan.py) | `<eg.bin> <INDEX.csv> <out.tsv>` | ищет начала Thumb-функций в промежутках между функциями дерева (`0x10020000…0x10560000`): инструкция сразу после терминатора (`bx lr`, `pop {..pc}`, `b`, `ldr pc`, литеральный пул), которая является прологом `push {..lr}` или на которую есть ссылка (указатель `addr|1` или Thumb `BL`) |
| [scripts/gap_entries_filter.py](../scripts/gap_entries_filter.py) | `<eg.bin> <gap.tsv> <out.tsv>` | отбрасывает кандидаты, похожие на ASCII-текст, и те, где линейный разбор не доходит до терминатора за `0x400` байт |
| [scripts/local/cam_missing_entries.py](../scripts/local/README.ru.md) | — | входы главного CPU, вызывающие `Arm926Cam_*`, по ближайшему прологу → [`symbols/main-extra-entries.txt`](../symbols/main-extra-entries.txt) |

Найденные входы добавляются к `entries.tsv` перед следующим прогоном Ghidra.

## 8. Целевой разбор: `Z50Export.java` и `Z50Inspect.java`

Когда нужны не все 47 тысяч функций, а несколько конкретных, работают скрипты из
[scripts/targeted](../scripts/targeted/README.ru.md).

- `Z50Export.java <outdir> <marker>`: 20 поименованных входов записи видео (от
  `quality_property_callback` `0x1014cdb6` до `memcpy_arm` `0x10172fb4`), структуры
  `Z50RecorderConfig` и `Z50StartState`, блоки scatter-ОЗУ и BSS; на каждый вход — `<addr8>_<имя>.c`
  и `.txt` (Callers, Callees, Instructions), сводный `INDEX.md`.
- `Z50Inspect.java <outdir> <marker> <targets.txt>`: список целей `0xADDR|1 метка` (бит 0 —
  Thumb); на каждую цель — `.c`, `.txt` с дизассемблированием и `calls.tsv`
  (`function callsite kind target_or_expression`, где kind — `CALL`, `CALLIND`,
  `BRANCHIND`) — прямая карта вызовов выбранной функции, включая косвенные.

## 9. Порядок запуска

Локальный типизированный путь (шаги 2-3 `reexport_typed.py` делает сам: строит `entries.tsv`,
запускает `fix_entries.py` и `gen_type_seed.py`, дважды вызывает Ghidra, затем
`import_ghidra.py --fresh`):

```bash
python scripts/eg_atlas.py --firmware <EG.bin>          # 1. атлас (numpy)
python scripts/build_symbols.py                         # 4. symbols.json: имена и типы уходят в type_seed.json
python scripts/reexport_typed.py --threads 8            # 2-3. затравки, Ghidra, дерево + INDEX.csv
python scripts/repair_callgraph.py --no-docs            # 6. build/callgraph.json
python scripts/apply_callgraph.py                       #    колонки callers_resolved / callees_resolved
python scripts/check_tree.py                            # 5. структура
python scripts/gen_data_protos.py && python scripts/cc_error_audit.py --n 500
```

Серверный путь: `bash scripts/server/run.sh <EG.bin> [threads] [full|quick]`, затем
`python scripts/import_ghidra.py --fresh --export-dir <work>/export`.

## Связанные документы

[ghidra-setup.ru.md](ghidra-setup.ru.md) · [server-run.ru.md](server-run.ru.md) ·
[dependencies.ru.md](dependencies.ru.md) · [how-it-was-found.ru.md](how-it-was-found.ru.md) ·
[typing-b1.ru.md](references/typing-b1.ru.md)

## Первоисточники

workspace: [`firewere\tools\import_ghidra.py`](../scripts/import_ghidra.py), build_symbols.py, check_tree.py, apply_callgraph.py, repair_callgraph.py, gen_data_protos.py, gap_entries_scan.py, gap_entries_filter.py, Makefile, 2026-11-07…2026-11-12
workspace: firewere\build\import-typed-final.log (только локально), ghidra-typed\entries.tsv, cccheck_typed.log, 2026-11-07
workspace: [`git\src\tools\ghidra-server\Z50FullExport.java`](../scripts/server/Z50FullExport.java), Z50MmioFlow.java; emulator\docs\server-research\mmio_flow.jsonl, 2026-11-05
workspace: [`git\src\tools\ghidra\Z50Export.java`](../scripts/targeted/Z50Export.java), Z50Inspect.java, *-targets.txt; [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, 2026-11-05
workspace: [`firewere\docs\AI-NAVIGATION-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, TYPING-B1-RU.md, 2026-11-09
