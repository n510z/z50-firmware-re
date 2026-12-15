# Скрипты Ghidra-пайплайна Nikon Z50

[English version](README.md)

Здесь лежат все инструменты, которыми прошивка Nikon Z50 (EXPEED 6, C2.60) разбиралась в
Ghidra: атлас образа, затравки и выгрузка headless-прогонов, сборка дерева декомпилята и
индекса [`INDEX.csv`](../index/INDEX.csv), карты символов, проверка дерева компилятором, граф вызовов и целевой
разбор отдельных функций. Скрипты работают с образами прошивки, которые читаются из
локального каталога прогона; сами образы в репозиторий не входят никогда. Полное описание
пайплайна — [docs/pipeline.ru.md](../docs/pipeline.ru.md), зависимости —
[docs/dependencies.ru.md](../docs/dependencies.ru.md), рецепты командных строк —
[docs/ghidra-setup.ru.md](../docs/ghidra-setup.ru.md).

Классы доказательности в комментариях и заметках скриптов (буквы `K`/`Q`/`U`/`S` и
метки `[S]` и т. п.) соответствуют тегам репозитория: `K` = [CAM] (подтверждено на
физической камере), `Q` = [QEMU] (исполнено нативным кодом в QEMU), `U` = [UNI]
(исполнено в Unicorn), `S` = [STATIC] (выведено из байтов образа или декомпилята,
не исполнено).

## Корень: пайплайн «образ → дерево → проверка»

| Скрипт | Что делает |
|---|---|
| [eg_atlas.py](eg_atlas.py) | атлас всего образа (вызовы, литералы, константы, строки) в SQLite; numpy |
| [eg_query.py](eg_query.py) | запросы к атласу: `func`, `callers`, `callees`, `xref`, `const`, `str`, `path`, `dis`; capstone для `dis` |
| [build_symbols.py](build_symbols.py) | единая карта символов [`symbols/symbols.json`](../symbols/symbols.json) из verified + RTTI + атласа эмулятора + svc |
| [gen_type_seed.py](gen_type_seed.py) | `type_seed.json` для [`Z50TypeSeed.java`](local/Z50TypeSeed.java): имена, сигнатуры `tk_*`, структуры, ARM-входы |
| [import_ghidra.py](import_ghidra.py) | выгрузка Ghidra → дерево `firmware/auto/<модуль>/`, прототипы, `_MODULE.md`, [`INDEX.csv`](../index/INDEX.csv) |
| [reexport_typed.py](reexport_typed.py) | локальный типизированный переэкспорт: сам строит затравки и дважды вызывает Ghidra |
| [apply_callgraph.py](apply_callgraph.py) | вживляет `build/callgraph.json` в дерево (секции `_MODULE.md`, колонки [`INDEX.csv`](../index/INDEX.csv)) |
| [repair_callgraph.py](repair_callgraph.py) | карта вызовов: классы рёбер `static`/`tail`/`fp`/`irq`/`runtime` → `build/callgraph.json` |
| [fix_thunk_protos.py](fix_thunk_protos.py) | прототипы переходников по их определениям и местам вызова |
| [check_tree.py](check_tree.py) | структурная проверка дерева (шапка, скобки, непустота) |
| [cc_check.py](cc_check.py) | выборочная компиляция gcc `-fsyntax-only`, режимы strict/relaxed |
| [cc_error_audit.py](cc_error_audit.py) | аудит классов ошибок cc-check (выборка, seed) |
| [cc_perfile.py](cc_perfile.py) | компиляционная проверка каждого файла дерева, отчёт по файлам |
| [arity_report.py](arity_report.py) | карта арности: определение против всех мест вызова |
| [detect_varargs.py](detect_varargs.py) | поиск printf-функций → `build/varargs.tsv` |
| [gen_data_protos.py](gen_data_protos.py) | extern-декларации данных (`data_decls.h`, `build/data_decls.json`) |
| [proto_consensus.py](proto_consensus.py) | прототипы по мажоритарной арности вызовов (`--apply`) |
| [proto_sync_defs.py](proto_sync_defs.py) | синхронизация прототипов с определениями (`--apply`) |
| [src_check.py](src_check.py) | компиляционная проверка курированных модулей `firmware/src` |
| [stats.py](stats.py) | статистика по [`INDEX.csv`](../index/INDEX.csv) |
| [merge_atlas_symbols.py](merge_atlas_symbols.py) | вливание проверенных меток атласа эмулятора в [`symbols/verified.json`](../symbols/verified.json) |
| [name_tkernel_svcs.py](name_tkernel_svcs.py) | имена svc-обёрток ядра Z50 по правилу «−6» (`--dry-run`) |
| [tk_svc_map.py](tk_svc_map.py) | карта svc-обёрток по бинарному скану и заголовкам T-Kernel 2.0 |
| [gap_entries_scan.py](gap_entries_scan.py) | начала Thumb-функций в промежутках между функциями дерева; capstone |
| [gap_entries_filter.py](gap_entries_filter.py) | отбраковка кандидатов скана промежутков; capstone |
| [paths.py](paths.py) | единая точка путей к рабочей среде эмулятора (`Z50_EMU_ROOT` → `../emulator`) |
| [ghidra_types.h](ghidra_types.h) | заголовок типов Ghidra, кладётся в `firmware/include/` для компиляции дерева |
| [fetch_ghidra.ps1](fetch_ghidra.ps1) | установка Ghidra 12.2 + Temurin JDK 25 в `-dest` (по умолчанию `toolchain\reverse`) |

## Подкаталоги

| Каталог | Содержание | Описание |
|---|---|---|
| [local/](local/README.ru.md) | Java-скрипты затравки/выгрузки и питон-помощники локального (типизированного) прогона, включая EX MCU и ARM926 | [local/README.ru.md](local/README.ru.md) |
| [server/](server/README.ru.md) | серверный прогон на Linux (run.sh, all.sh, статус-страница, match, diffexec) | [server/README.ru.md](server/README.ru.md) |
| [targeted/](targeted/README.ru.md) | целевой разбор отдельных функций ([`Z50Export.java`](targeted/Z50Export.java), [`Z50Inspect.java`](targeted/Z50Inspect.java)) и списки целей [`targets/`](targeted/targets/) | [targeted/README.ru.md](targeted/README.ru.md) |

### server/extra — альтернативные сценарии запуска сервера

Три сценария рядом с основным серверным прогоном ([server/](server/README.ru.md)):
[all.sh](server/extra/all.sh) — вариант «всё сразу»: три параллельных задания над разобранным
проектом (A — [`Z50MmioFlow.java`](server/Z50MmioFlow.java) по полному проекту: записи в MMIO и источники значений;
B — полные Ghidra-прогоны соседних EG z30/z6/z7 со сверкой [`match.py`](server/match.py) против Z50;
C — дифференциальный Unicorn-обход [`diffexec.py`](server/diffexec.py), таблица `0x1136b184`, ширина 3840 против
3328); [fix_entries.py](server/extra/fix_entries.py) — чистка сид-входов атласа перед
headless-анализом: реклассификация ARM-входов, размеченных как Thumb, и входов, вставших на
2 байта раньше функции (повод — аудит прогона 2026-11-09: ~1 000 функций `halt_baddata` и
~7 000 вызовов «в мусор»); [make_entries.py](server/extra/make_entries.py) — выгрузка списка
затравок (адрес, пролог, callers, модуль) из базы атласа [`eg_atlas.py`](eg_atlas.py) (SQLite).

## Запуск

Типовой порядок (подробности и время — [docs/pipeline.ru.md](../docs/pipeline.ru.md), §9):

```bash
python scripts/eg_atlas.py --firmware <EG.bin>     # атлас
python scripts/build_symbols.py                    # symbols.json
python scripts/reexport_typed.py --threads 8       # затравки, Ghidra, дерево + INDEX.csv
python scripts/repair_callgraph.py --no-docs       # build/callgraph.json
python scripts/apply_callgraph.py                  # граф в дереве
python scripts/check_tree.py                       # структурная проверка
```

Точные командные строки `analyzeHeadless` (EX MCU, EG, ARM926) —
[docs/ghidra-setup.ru.md](../docs/ghidra-setup.ru.md).

## Зависимости

Все Python-скрипты — стандартная библиотека, кроме: numpy ([eg_atlas.py](eg_atlas.py)),
capstone ([eg_query.py](eg_query.py) для `dis`, [gap_entries_scan.py](gap_entries_scan.py),
[gap_entries_filter.py](gap_entries_filter.py)), gcc MSYS2 для cc-скриптов. Java-скрипты
исполняются внутри Ghidra 12.2 (JDK 25). Полная таблица «скрипт → зависимость → входы» —
[docs/dependencies.ru.md](../docs/dependencies.ru.md), §1. Расшифрованный образ прошивки
(и любое иное содержимое контейнера) в репозиторий не входит; для ARM926-скриптов нужен
вырезанный блоб ([`prep_arm926.py`](local/prep_arm926.py) делает его из стокового образа). Рабочая среда
эмулятора нужна только [paths.py](paths.py), [merge_atlas_symbols.py](merge_atlas_symbols.py)
и [tk_svc_map.py](tk_svc_map.py) (зависимость только рабочей среды, в репозиторий не входит).

## Первоисточники

workspace: firewere\tools\*.py (корень scripts/), [`firewere\tools\ghidra-server\`](local/) (server/), [`git\src\tools\ghidra\`](targeted/) (targeted/), [`firewere\tools\arm926\`](local/) и восстановленные копии (local/), 2026-11-05…2026-11-12
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1, 2026-11-05
