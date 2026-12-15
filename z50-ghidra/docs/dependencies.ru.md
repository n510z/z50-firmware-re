# Зависимости: инструменты, карты вызовов, ключевые функции

[English version](dependencies.md)

Страница отвечает на три вопроса. Что нужно поставить, чтобы скрипты репозитория
работали. Как по адресу функции узнать, кто её вызывает, кого вызывает она и кто
ссылается на адрес или константу. Какие функции прошивки используются в остальных
репозиториях коллекции и откуда о них известно. Всё приведено в том объёме, в каком
это зафиксировано в скриптах, журналах и документах; незаписанное помечено прямо.

## 1. Зависимости по инструментам

### 1.1 Что нужно установить

| Компонент | Версия, использовавшаяся в работе | Где взять | SHA-256 | Требуется для |
|---|---|---|---|---|
| Ghidra | 12.2 PUBLIC, сборка 2026-10-16 (`application.version=12.2`, `application.java.min=25`, ревизия `8ca9077040cc…`) | `https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip` (резолвится скриптом [`ghidra_url.py`](../scripts/server/ghidra_url.py)) | не записан | все Java-скрипты; установка — [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`fetch.ps1`](../scripts/local/fetch.ps1), [`run.sh`](../scripts/server/run.sh) |
| JDK | Eclipse Temurin 25: `25.0.5.1+2-LTS` (Windows x64, 2026-11-17), `25.0.5+8` (вторая машина), Linux x64 (сервер, сборка не записана) | `https://api.adoptium.net/v3/binary/latest/25/ga/<os>/<arch>/jdk/hotspot/normal/eclipse` | не записан | Ghidra 12.2 (`application.java.min=25`) |
| Python | 3.12 на машине локального прогона; Ghidra 12.2 объявляет поддержку 3.9–3.15 | `https://www.python.org/` | — | все Python-скрипты (только стандартная библиотека, кроме перечисленного ниже) |
| numpy | версия не записана | `https://numpy.org/` | — | [`eg_atlas.py`](../scripts/eg_atlas.py) |
| capstone | версия не записана | `https://www.capstone-engine.org/` | — | [`server/match.py`](../scripts/server/match.py), [`eg_query.py`](../scripts/eg_query.py) (команда `dis`), [`gap_entries_scan.py`](../scripts/gap_entries_scan.py), [`gap_entries_filter.py`](../scripts/gap_entries_filter.py), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) |
| unicorn | версия не записана | `https://www.unicorn-engine.org/` | — | [`server/diffexec.py`](../scripts/server/diffexec.py); на сервере ставился как `pip install unicorn capstone` |
| gcc (MSYS2 mingw64, хостовый x86_64) | версия не записана | `https://www.msys2.org/` | — | [`cc_check.py`](../scripts/cc_check.py), [`cc_error_audit.py`](../scripts/cc_error_audit.py), [`cc_perfile.py`](../scripts/cc_perfile.py), [`src_check.py`](../scripts/src_check.py) |
| PowerShell 5+ и OpenSSH (`ssh`, `scp`) | — | штатные компоненты Windows | — | [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`fetch.ps1`](../scripts/local/fetch.ps1), [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) |
| `tar`, `wget`, `unzip`, `sha256sum` | — | Ubuntu 24.04 | — | [`server/run.sh`](../scripts/server/run.sh), [`server/all.sh`](../scripts/server/all.sh) |

GNU ARM Embedded (`arm-none-eabi-`) и QEMU в работе использовались (сборка курированных
модулей, запуск сборок), но ни один скрипт этого репозитория их не требует.

### 1.2 Переменные окружения

| Переменная | Кто читает | Смысл |
|---|---|---|
| `Z50_REVERSE` | [`reexport_typed.py`](../scripts/reexport_typed.py) | каталог тулчейна с `ghidra*` и `jdk*` (иначе `toolchain/reverse` внутри репозитория) |
| `Z50_GHIDRA_WORK` | [`reexport_typed.py`](../scripts/reexport_typed.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py) | локальный рабочий каталог Ghidra (проект, кэш, экспорт); по умолчанию `%USERPROFILE%\z50-ghidra` |
| `Z50_GHIDRA_EXPORT` | [`import_ghidra.py`](../scripts/import_ghidra.py), [`build_symbols.py`](../scripts/build_symbols.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py) | каталог выгрузки `functions.jsonl` + `c/` (иначе `build/ghidra-typed/export`) |
| `Z50_ATLAS_DB` | [`reexport_typed.py`](../scripts/reexport_typed.py), [`repair_callgraph.py`](../scripts/repair_callgraph.py), [`ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | база атласа SQLite |
| `Z50_EMU_ROOT` | [`paths.py`](../scripts/paths.py) | корень рабочей среды эмулятора (стоковый образ, атлас, `python-libs`, toolchain); иначе соседний каталог `../emulator` |
| `Z50_MSYS_BIN`, `Z50_MSYS_SYSTEM` | [`paths.py`](../scripts/paths.py) | каталог `bin` с `gcc.exe` |
| `Z50_GCC` | [`cc_check.py`](../scripts/cc_check.py), [`src_check.py`](../scripts/src_check.py) | путь к `gcc.exe` первым кандидатом |
| `Z50_PYTHON_LIBS` | `gap_entries_*.py` | каталог с модулем `capstone`, если он не установлен |
| `Z50_TREE` | [`cc_check.py`](../scripts/cc_check.py), [`fix_thunk_protos.py`](../scripts/fix_thunk_protos.py), [`gen_data_protos.py`](../scripts/gen_data_protos.py), [`arity_report.py`](../scripts/arity_report.py) | `arm926` — работать с деревом ARM926 |
| `Z50_PYTHON` | [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | интерпретатор Python для `make_entries.py` (иначе `python` из `PATH`) |
| `DIFF_SEEDS`, `DIFF_SKIP_FUNCS`, `DIFF_OUT` | [`server/diffexec.py`](../scripts/server/diffexec.py) | число затравок (по умолчанию 48), пропуск первых N кандидатов для возобновления, имя файла результата |
| `WORKDIR`, `ENTRIES`, `TAG`, `GHIDRA_HEADLESS_MAXMEM` | [`server/run.sh`](../scripts/server/run.sh) | каталог работы, список входов, приставка имён, куча JVM (по умолчанию 128G) |

### 1.3 Какой скрипт что требует

| Скрипт | Помимо стандартной библиотеки | Входы из рабочей среды |
|---|---|---|
| [`eg_atlas.py`](../scripts/eg_atlas.py) | numpy | расшифрованный образ EG |
| [`eg_query.py`](../scripts/eg_query.py) | capstone (только `dis`) | база атласа; образ — для `dis`; `reports/z50.svd`, `reports/z50-reg-writers.json` — для `reg` (не входят) |
| [`fetch_ghidra.ps1`](../scripts/fetch_ghidra.ps1), [`local/fetch.ps1`](../scripts/local/fetch.ps1) | PowerShell, интернет | — |
| [`reexport_typed.py`](../scripts/reexport_typed.py) | Ghidra, JDK | стоковый образ; база атласа |
| [`import_ghidra.py`](../scripts/import_ghidra.py) | — | выгрузка; `symbols/*.json`; `firmware/include/{ghidra_types.h,tk_defs.h}`; при наличии `build/callgraph.json` |
| [`build_symbols.py`](../scripts/build_symbols.py) | — | [`symbols/verified.json`](../symbols/verified.json), [`symbols/modules.json`](../symbols/modules.json); выгрузка (RTTI-имена); при наличии `docs/firmware-atlas/atlas.json`, `docs/reports/tkernel-svc-wrappers.json` рабочей среды эмулятора |
| [`gen_type_seed.py`](../scripts/gen_type_seed.py) | — | [`verified.json`](../symbols/verified.json), [`symbols.json`](../symbols/symbols.json), [`symbols/tkernel/syscall.h`](../symbols/tkernel/syscall.h); заголовки T-Kernel 2.0 `dbgspt.h`, `sysmgr.h`, `tmonitor.h` (**зависимость только рабочей среды, не входит**); `build/arm_entries.txt` |
| [`gen_data_protos.py`](../scripts/gen_data_protos.py) | — | дерево, [`INDEX.csv`](../index/INDEX.csv), `symbols*.json`, `all_protos.h`, `firmware/include` |
| [`cc_check.py`](../scripts/cc_check.py), [`cc_error_audit.py`](../scripts/cc_error_audit.py), [`cc_perfile.py`](../scripts/cc_perfile.py), [`src_check.py`](../scripts/src_check.py) | gcc | дерево, `protos/all_protos.h`, `build/data_decls*.json`, `firmware/include` |
| [`repair_callgraph.py`](../scripts/repair_callgraph.py) | — | атлас, выгрузка, [`symbols.json`](../symbols/symbols.json), [`symbols/tkernel/z50-svc.json`](../symbols/tkernel/z50-svc.json), [`INDEX.csv`](../index/INDEX.csv), дерево |
| [`apply_callgraph.py`](../scripts/apply_callgraph.py), [`fix_thunk_protos.py`](../scripts/fix_thunk_protos.py), [`check_tree.py`](../scripts/check_tree.py), [`stats.py`](../scripts/stats.py), [`proto_consensus.py`](../scripts/proto_consensus.py), [`proto_sync_defs.py`](../scripts/proto_sync_defs.py), [`arity_report.py`](../scripts/arity_report.py), [`detect_varargs.py`](../scripts/detect_varargs.py) | — | дерево, прототипы, [`INDEX.csv`](../index/INDEX.csv) |
| [`merge_atlas_symbols.py`](../scripts/merge_atlas_symbols.py), [`name_tkernel_svcs.py`](../scripts/name_tkernel_svcs.py) | — | [`verified.json`](../symbols/verified.json), [`symbols.json`](../symbols/symbols.json); стоковый образ; атлас и `tkernel-abi-s27.json` рабочей среды эмулятора; `third_party` с исходниками |
| [`tk_svc_map.py`](../scripts/tk_svc_map.py) | — | образ, заголовки T-Kernel, исходники ядра |
| [`gap_entries_scan.py`](../scripts/gap_entries_scan.py), [`gap_entries_filter.py`](../scripts/gap_entries_filter.py) | capstone | образ, [`INDEX.csv`](../index/INDEX.csv) |
| [`local/prep_arm926.py`](../scripts/local/prep_arm926.py), [`local/fix_entries.py`](../scripts/local/fix_entries.py), `local/Z50*.java` | Ghidra, JDK | стоковый образ, `entries.tsv`, `symbols/*-extra-entries.txt` |
| [`local/cam_missing_entries.py`](../scripts/local/cam_missing_entries.py), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) | capstone ([`ipcu_map.py`](../scripts/local/ipcu_map.py)) | образ, дерево, `INDEX*.csv`, `arm926.bin` |
| [`server/run.sh`](../scripts/server/run.sh), `all.sh`, [`ghidra_url.py`](../scripts/server/ghidra_url.py), `make_entries.py`, [`status_server.py`](../scripts/server/status_server.py) | утилиты Linux, Python 3 | образ, база атласа |
| [`server/match.py`](../scripts/server/match.py) | capstone | два образа, две выгрузки `functions.jsonl` |
| [`server/diffexec.py`](../scripts/server/diffexec.py) | unicorn | стоковый образ, `functions.jsonl` |
| [`server/ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) | PowerShell, OpenSSH | доступ к серверу по ключу |
| [`targeted/Z50Export.java`](../scripts/targeted/Z50Export.java), [`targeted/Z50Inspect.java`](../scripts/targeted/Z50Inspect.java) | Ghidra | образ; список целей `targets/*-targets.txt` |

### 1.4 Данные, без которых скрипты не работают

| Данные | Откуда | В репозитории |
|---|---|---|
| Расшифрованный образ EG C2.60 (`z50-eg-stock.bin`, sha256 `57e834fa…`), модуль EX MCU, образы доноров | официальные пакеты Nikon + расшифровка ([container-format](../../docs/container-format.ru.md), [xor-and-keys](../../docs/xor-and-keys.ru.md)) | нет (и не будет) |
| SQLite-атлас | [`eg_atlas.py`](../scripts/eg_atlas.py) | нет (строится за секунды) |
| Выгрузка Ghidra (`functions.jsonl`, `c/`, `refs.jsonl`, `strings.jsonl`) | Java-скрипты | нет; для EX MCU есть [`index/functions-exm.jsonl`](../index/functions-exm.jsonl) |
| Карты символов и модулей | — | да, [`symbols/`](../symbols/) |
| Индекс дерева | [`import_ghidra.py`](../scripts/import_ghidra.py) | да, [`index/INDEX.csv`](../index/INDEX.csv) |
| Списки целей | — | да, [`scripts/targeted/targets/`](../scripts/targeted/targets/) |
| Заголовки T-Kernel 2.0 (T-License) | пакет T-Kernel 2.0 (TRON Forum) | частично: `symbols/tkernel/{tkernel.h,syscall.h,tkfncd.h,tdfncd.h}` |

## 2. Карты зависимостей кода: callers, callees, xrefs

Все адреса ниже — адреса стокового EG C2.60 (база `0x10020000`), если не сказано иное.

### 2.1 Шесть источников и когда какой использовать

| Вопрос | Источник | Как |
|---|---|---|
| Существует ли функция по адресу, её модуль, размер, сигнатура, сколько у неё вызывающих и вызываемых | [`index/INDEX.csv`](../index/INDEX.csv) | найти строку по `addr` (hex без `0x`, без бита Thumb) — [INDEX-FORMAT](../index/INDEX-FORMAT.ru.md) |
| Список вызывающих и вызываемых (адреса) | `functions.jsonl` выгрузки; для EX MCU — [`index/functions-exm.jsonl`](../index/functions-exm.jsonl) | поле `callers` / `callees` (десятичные адреса входов) — пример ниже |
| Кто вызывает кого: дерево вверх и вниз | атлас | `eg_query.py callers 0xАДРЕС -d N`, `eg_query.py callees 0xАДРЕС -d N` (N по умолчанию 2) |
| Карточка функции: вход, пролог, вызывающие, вызываемые, литералы, константы | атлас | `eg_query.py func 0xАДРЕС` |
| Кто ссылается на адрес или значение (литерал `ldr rX,[pc,#…]`, `adr`, `movw+movt`) | атлас | `eg_query.py xref 0xЗНАЧЕНИЕ --span N`; `eg_query.py const N` — точно равные константе |
| Кто использует строку | атлас; `strings.jsonl` + `refs.jsonl` выгрузки | `eg_query.py str ТЕКСТ`; в `refs.jsonl` — записи с `"to":<десятичный адрес строки>` |
| Кратчайший путь вызовов от A к B | атлас | `eg_query.py path 0xA 0xB -d N` |
| Дизассемблирование с подставленными литералами | атлас (Capstone) | `eg_query.py dis 0xАДРЕС -n 0x60` |
| Прямые и **косвенные** вызовы конкретной функции | [`targeted/Z50Inspect.java`](../scripts/targeted/Z50Inspect.java) | `calls.tsv`: `CALL`, `CALLIND`, `BRANCHIND` с выражением цели |
| Кандидаты в косвенные вызовы (адрес функции взят как данные), хвостовые вызовы, обработчики прерывений | `build/callgraph.json` | классы рёбер `fp`, `tail`, `irq` — [pipeline.ru.md](pipeline.ru.md), §6 |
| Какие записи в память зависят от поля таблицы | [`server/diffexec.py`](../scripts/server/diffexec.py) | дифференциальный прогон в Unicorn — [server-run.ru.md](server-run.ru.md), §4 |

Атлас строится так: `python scripts/eg_atlas.py --firmware <EG.bin>` →
`reports/eg-atlas/<первые 12 знаков sha256 образа>.sqlite` (для стокового образа —
`57e834fac8f9.sqlite`) и одноимённый `.json` с метаданными. Таблицы: `calls(site, target,
kind, func)` — `bl`/`blx`/`b.w`; `functions(addr, prologue, callers)`; `literals(site,
lit_addr, value, func)`; `adr(site, value, func)`; `imm(site, kind, value, func)` —
`movw`, `movt`, `movw+movt`; `strings(addr, text)` — ASCII ≥ 6 символов; `meta`. Каждый
сайт отнесён к ближайшему предшествующему входу (`func`). Область кода определяется по
плотности `bx lr` (не меньше 6 на блок 64 КиБ). Это индекс кандидатов, а не доказательство:
данные внутри кода дают ложные срабатывания, косвенные вызовы видны только как литералы.

Тот же запрос напрямую в SQL:

```sql
select site, func from calls where target = 0x100e271e;    -- кто вызывает
select target, site from calls where func = 0x100e19f2;    -- кого вызывает функция
select site, func from literals where value = 0x1136b184;  -- кто загружает адрес таблицы
```

Список вызывающих из выгрузки одной строкой (адреса в файле десятичные):

```bash
python -c "import json,sys;[print(hex(r['entry']),[hex(c) for c in r['callers']],[hex(c) for c in r['callees']]) for r in map(json.loads,open(sys.argv[1],encoding='utf-8')) if r['entry']==int(sys.argv[2],16)]" index/functions-exm.jsonl 0x080002b4
```

Даёт `0x80002b4 [] ['0x80002f8', '0x80037fc', '0x8000e3c', '0x80004e8']` — обработчик
сброса EX MCU (`vector_1`) никем не вызывается и зовёт четыре функции.

Окрестность графа, которую `diffexec.py` берёт в кандидаты, — готовый образец обхода:
3 уровня вверх по `callers` от 19 акцессоров геометрии `0x101e60e4…0x101e6306`, затем 2
уровня вниз по `callees`, только код `0x10020000…0x10560000`.

### 2.2 Правила чтения адресов

- Бит 0 — признак Thumb. В `INDEX.csv`, `functions.jsonl` и атласе адреса входов чётные;
  в таблицах обработчиков и списках целей записано `адрес|1`.
- В `functions.jsonl`, `refs.jsonl`, `strings.jsonl` адреса десятичные; в `INDEX.csv`,
  `mmio_flow.jsonl` и картах символов — hex.
- Если по чётному адресу строки нет — Ghidra не создала там функцию; смотреть ближайшие
  следующие адреса. Пример: обработчик `0x1041ce21` — в индексе есть `1041ce22` и
  `1041ce24`, самой строки `1041ce20` нет.
- Метка модуля в `INDEX.csv` определяется по диапазонам и префиксу адреса — это
  эвристика карты модулей, а не имя файла исходников Nikon.

## 3. Ключевые функции и кто их использует

### 3.1 Функции, на которые ссылаются репозитории коллекции

Колонки «callers / callees» — количества из `INDEX.csv` (из выгрузки / разрешённые графом).

| Адрес | Имя | Модуль в INDEX | Роль | Вызывающие | Используется в |
|---|---|---|---|---|---|
| `0x100e19f2` | `imp_config` [STATIC] | services/imp | `imp_config(handle, P, init, p4)`, P — 53 указателя; настройка задания IMP; size 1348; callers 4 / callees 74 | — | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.ru.md), [lut-from-zero](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-from-zero.ru.md) (точка 10-байтовой правки входа) |
| `0x100e271e` | — | services/imp | загрузка тон-кривых `0x100e271e(handle, S)`: 6 таблиц × 103 слова → `0x20383900…0x203842b8`; size 100; callers 1 / callees 1 | `imp_config`, сайт `0x100e1ca4` [STATIC]; по подсчётам перехвата LUTLAB — 1053 вызова за сеанс, с таблицами только 20 (lut-hooks, §4) | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.ru.md), [lutlab-app](https://github.com/n510z/z50-open-gate/blob/main/docs/lutlab-app.ru.md), [log-and-screen](https://github.com/n510z/z50-open-gate/blob/main/docs/log-and-screen.ru.md), [README](https://github.com/n510z/z50-open-gate/blob/main/README.ru.md) |
| `0x100e279a` | — | services/imp | цветовой блок G `0x100e279a(handle, G)`: матрица 3×3 + 9 полей → `0x20380b00…0x20380b10` (единица 512); size 140; callers 1 / callees 11 | `imp_config`, сайт `0x100e1c9c` [STATIC]; родная функция исполнена на Unicorn для проверки формата [UNI] | те же документы z50-open-gate, [LUTLAB](https://github.com/n510z/z50-open-gate/blob/main/apps/lutlab/README.ru.md) |
| `0x1038449a` | — | services/playback | `MENU_EVENT 0x1038449a(код)` — вход события меню; size 140; callers 4 / callees 8 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md), [qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.ru.md) |
| `0x1041c710` | — | services/ptp | отрисовка текущей страницы (`0x1041e094`, объекты через `PAGE_GETTER 0x1041468a`); size 970; callers 14 / callees 37 | путь нажатия: `0x1038449a` → `FUN_10384326` (маппинг) → `0x1041a43c` → `0x1041cada` → `0x1041c710` [STATIC] | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md), [roadmap](https://github.com/n510z/z50-apps-menu/blob/main/docs/roadmap.ru.md) |
| `0x1041ce21` | — | services/ptp (строки `1041ce22`, `1041ce24`) | общий обработчик пункта «открыть подстраницу»: запись `[0x270, 0x1041ce21, 0, id_страницы]` | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md), [tools](https://github.com/n510z/z50-apps-menu/blob/main/docs/tools.ru.md) (`tools/roots.py`) |
| `0x1041cb70` | — | services/ptp | `SELECT_CURRENT` — маркер «действующее значение»; size 86; callers 278 / callees 5 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md) |
| `0x1041a9ec` | — | services/ptp | `id → номер строки`; при незнакомом id берёт строку 0; size 44; callers 256 / callees 0 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md) |
| `0x10413658` | — | services/ptp | `SET_TEXT 0x10413658(текст, слот, стиль)` — ASCII, до 50 байт; при нулевом указателе буфера запись молча пропускается [UNI]; size 92; callers 318 / callees 3 | — | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md), [wo-a1-early-label](https://github.com/n510z/z50-apps-menu/blob/main/docs/wo-a1-early-label.ru.md) |
| `0x10208d02` | — | services/capture | `OPEN_MENU`; size 10; callers 0 / callees 1; в QEMU не достигается [QEMU] (см. цепочку в §3.2) | — | [z50-apps-menu: qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.ru.md) |

### 3.2 Цепочки, которыми пользуются те же репозитории

| Цепочка | Звенья | Источник |
|---|---|---|
| Конфигурация IMP для выбранного Picture Control | `imp_config 0x100e19f2(handle, P, init, p4)` → загрузчики: `0x100e279a` (блок G, `P[0x15]`, сайт `0x100e1c9c`), `0x100e271e` (6 кривых, `P[0x17]`, сайт `0x100e1ca4`), `0x10112b68` (кривая 257 точек, `P[0x22]`), `0x10112bac` (5 усилений × 129, `P[0x23…0x27]`), `0x10112bfe` (6 кривых × 65, `P[0x19]`), `0x10112928` (таблицы 162/130, `P[0x10]`/`P[0x11]`), `FUN_101111c2` (6 ступенных байтов) [STATIC] | [z50-open-gate: lut-hooks](https://github.com/n510z/z50-open-gate/blob/main/docs/lut-hooks.ru.md) §2 |
| Загрузчик одной кривой | `0x10112a10(handle, набор, канал, src)` — копия 103 слов, база таблиц + `[handle+4]<<18`; после перехвата матрицу пишет штатный загрузчик `0x10112960` | там же, §1 и §7 |
| Порядок ступеней видео | линейный 15-битный вход → кривые (`0x100e271e` → `0x20383900…`) → матрица CSC (`0x100e279a` → `0x20380b00…`) | там же, §3 |
| Путь нажатия MENU | `0x101ac8ac` worker клавиш → `0x101acb08` вызов подписчика → `0x10090eb6` маршрутизация ввода приложению → `0x10090f0a` доставка приложению → `OPEN_MENU 0x10208d02` → `MENU_EVENT 0x1038449a`; первые четыре точки в QEMU достигаются [QEMU], две последние — нет [QEMU] | [z50-apps-menu: qemu-menus](https://github.com/n510z/z50-apps-menu/blob/main/docs/qemu-menus.ru.md) §2 |
| Путь от события меню до обработчика строки | `0x1038449a` → `FUN_10384326` → `0x1041a43c` → `0x1041cada` → `0x1041c710` → `PAGE_GETTER 0x1041468a` → обработчик из таблицы событий строки; как обработчику передаётся номер строки — не установлено [HYP] | [z50-apps-menu: menu-data-model](https://github.com/n510z/z50-apps-menu/blob/main/docs/menu-data-model.ru.md) §4 |

### 3.3 Что лежит в `symbols/verified.json`

Рукотворная карта проверенных адресов (схема 1; источник — черновик реконструкции,
атлас эмулятора и поправка `bzero`, восстановлена 2026-11-07). Каждая запись —
`[имя, класс доказательности, заметка]`; легенда в самом файле: `K` — подтверждено на
физической камере, `Q` — исполнено нативно в QEMU, `U` — исполнено в Unicorn, `S` —
статика.

| Раздел | Записей | Состав |
|---|---|---|
| `functions` | 416 | `S` — 391, `Q` — 13, `U` — 9, `K` — 3 |
| `objects` | 22 | объекты ОЗУ (например `0xc1d36c40` — `evflag_0x2016`, `0xc1d53788` — `evflag_disvd00`, HDMI hotplug/EDID) |
| `registers` | 36 | например `0x2c000000` — `GIC` [QEMU], `0x2c0a0800` — `SENSOR_CH8_DATA` [STATIC] |
| `messages` | 15 | например `0x42180802` — IMP job setup, `0x42180803` — IMP job: done |
| `ptp_ops` | 3 | `0x94FD` debug no-data, `0x94FE` debug write, `0x94FF` debug read |

Функции с классами выше статического:

| Класс | Адреса |
|---|---|
| [CAM] | `0x101681f4` `screen_rects_calc`, `0x101683c5` `screen_rects_caller1`, `0x101683f1` `screen_rects_caller2` |
| [QEMU] | `0x10268fd2` `int132_dispatcher_0x2016`, `0x10268efc` `int132_isr_0x2016`, `0x10115578` `resizer_t1_write`, `0x10115704` `resizer_t2_write`, `0x102c23c4` `mux_avc1_write1`, `0x102c2506` `mux_avc1_write2`, `0x102c2700` `mux_box_colr`, `0x102c2708` `mux_box_gama`, `0x102c237c` `mux_box_setter`, `0x10251520` `disp_0x2016_transfer_engine`, `0x102693b4` `disp_0x2016_submit`, `0x10268eaa` `disp_0x2016_post`, `0x1036bf29` `hdmi_consumer_1036` |
| [UNI] | `0x10036444` `tk_sta_tsk`, `0x10172348` `malloc`, `0x1017235a` `free`, `0x10172fb4` `memcpy`, `0x10173018` `bzero`, `0x101db010` `cache_clean`, `0x101db04c` `cache_invalidate`, `0x101db080` `cache_clean_invalidate`, `0x10110c30` `imp_reset` |

Слитая карта `symbols/symbols.json` — 3 147 записей (3090 функций, 22 объекта, 35
регистров) с происхождением: `verified` 473, `rtti` 2367, `manual` 48, `cam-api` 115,
`cam-main` 144; классы: `S` 3040, `H` 82, `Q` 13, `U` 9, `K` 3. Для ARM926 —
`symbols-arm926.json`, 528 записей (`cam-api` 219, `manual` 78, `source-match` 65,
`callgraph` 12, `ipcu-table` 154).

### 3.4 Другие адреса, на которые опираются скрипты

| Адрес | Что | Откуда известно |
|---|---|---|
| `0x10172fb4`, `0x10173018`, `0x10172348`, `0x1017235a` | `memcpy`, `bzero`, `malloc`, `free` [UNI]; в [`INDEX.csv`](../index/INDEX.csv) у `memcpy` 1263 вызывающих, у `bzero` 3202 | [`verified.json`](../symbols/verified.json); контракты записаны в [`import_ghidra.py`](../scripts/import_ghidra.py) |
| `0x10036000` | `tk_def_int` — по её вызовам с литералом рядом строятся рёбра `irq` графа вызовов | [`repair_callgraph.py`](../scripts/repair_callgraph.py) |
| `0x10036090`, `0x10036334` | обёртки `tk_dly_tsk`, `tk_set_flg` (правило «−6»); карта svc — [`symbols/tkernel/z50-svc.json`](../symbols/tkernel/z50-svc.json), 132 записи | [`name_tkernel_svcs.py`](../scripts/name_tkernel_svcs.py), [`tk_svc_map.py`](../scripts/tk_svc_map.py) |
| `0x102f9874` | задача-загрузчик прошивки ARM926: `copy(0xc1000000, 0x119ec030, *(u32*)0x11c32ef0)`, копирование векторов в `0x04008000`, флаг `AM926EF` `0xc1d49418` [STATIC] | [`import_ghidra.py`](../scripts/import_ghidra.py), записка [typing-b1](references/typing-b1.ru.md) §4e |
| `0x1030b402`, `0x1030b382` | `Arm926Ipcu_Call(service, cmd, args, sync)`, `Arm926Ipcu_RegisterHandler(service, fn)` — вызовы между главным CPU и ARM926 [HYP] | [`symbols.json`](../symbols/symbols.json) (`manual`), [`local/ipcu_map.py`](../scripts/local/ipcu_map.py) |
| `0x101e60e4`…`0x101e6306` | 19 акцессоров геометрии — корни кандидатов [`diffexec.py`](../scripts/server/diffexec.py) | [`server/diffexec.py`](../scripts/server/diffexec.py) |
| `0x1136b184`, `0x1136b1b4`, `0x1136b1c0` | таблица размеров видео; слова ширины 4K (3840), заменяемые на 3328 | [`server/diffexec.py`](../scripts/server/diffexec.py), [`server/Z50MmioFlow.java`](../scripts/server/Z50MmioFlow.java) |
| `0x1136e4dc`, `0x1136e564`, `0x1136e828` | таблицы ресайзера T1/T2/T3 — по 17 дескрипторов областей `{base, count}` | [`gen_type_seed.py`](../scripts/gen_type_seed.py), [`modules.json`](../symbols/modules.json) |
| `0x11a04a80`, `0x10172e70`, `0x11a7d414`, `0x11aac558`, `0x101aaf4a` | лог-функции printf-типа (variadic); полное описание — в записке [typing-b1](references/typing-b1.ru.md) §4b [STATIC] | [`detect_varargs.py`](../scripts/detect_varargs.py), `build/varargs.tsv` (28 записей) |
| `0x102924fa`, `0x102e3642` | `file_write`, `file_path_open` [STATIC] | [`verified.json`](../symbols/verified.json) |

20 входов записи видео, которые разбирает `targeted/Z50Export.java`:
`0x1014cdb6` quality_property_callback, `0x1014ce4e` quality_disabled_callback,
`0x10255532` recorder_config, `0x1026cb6e` record_start_gate, `0x1026ee52`
files_per_recording, `0x1026ee8e` recordable_time_ms, `0x10275b0c`
movie_capacity_rate_a, `0x10275bdc` movie_capacity_rate_b, `0x10275cb4`
mode_capacity_rate, `0x10276b42` encoder_buffer_layout, `0x10276bec`
encoder_parameters, `0x10276caa` encoder_setup, `0x10277d18` mux_setup, `0x10292d32`
encoder_service_submit, `0x103542dc` mode_row_index, `0x103543c4` mode_row_copy,
`0x100c487c` property_get, `0x10291e92` service_request_dispatch, `0x10292a12`
service_worker, `0x10172fb4` memcpy_arm. Метки данных: `0x11382fb4`
movie_duration_ms_table, `0x11383104` movie_file_count_table, `0x106459cc`
movie_mode_rows (30 строк × 28 байт), `0xc1f76ec0` record_start_state,
`0xc24df40c` movie_quality_property_151c, `0xc288fe10` movie_config_source.

Списки целей в [scripts/targeted/targets](../scripts/targeted/README.ru.md) — 35 файлов
`*-targets.txt` с исследовательскими метками (KeptData, геометрия сенсора, запись,
хранение, питание и т. д.); формат `0xАДРЕС|1 метка`.

## 4. Зависимости внутри контейнера прошивки

Что о составе и связях частей прошивки фиксируют карты символов и документы соседнего
репозитория:

| Часть | Где | Связь |
|---|---|---|
| EG1630 — главный модуль | база `0x10020000`; код `0x10020000…0x10560000` и `0x119e0000…0x11c00000`; таблицы `0x10560000…0x119e0000`; строки `0x11c00000…0x11e10000` | из него берётся всё остальное |
| scatter-ОЗУ | строки `0x14000/0x14010/0x14020` образа (источник, назначение, размер, признак `0x1002006c`) — копируются в блоки `scatter_*` в Ghidra | код главного CPU в ОЗУ (от `0xc0000000`) |
| EX MCU (Cortex-M4) | отдельный модуль контейнера, 512 КиБ, база flash `0x08000000` | на функции с адресами ОЗУ `0x2003xxxx` ссылаются переходники `thunk_EXT_FUN_2003…`; самих функций в образе flash нет; как EX MCU связан с главным CPU, в этом репозитории не исследовано |
| Прошивка ARM926 | блоб EG `0x119ec030…0x11c32ef0` (`0x246ec0`), линк `0xc1000000…0xc1246ec0`; код до `0xc110c000` | копируется задачей `0x102f9874`; обмен через IPCU: сообщение `{seq, service 0..7, cmd, arg[4], sync}`, на стороне ARM926 — `FUN_c1018876` (вызов) и `FUN_c101886e` (регистрация обработчика) [STATIC] |
| CAM API сервиса 2 IPCU | 115 команд; на главном CPU — `Arm926Cam_*` (`0x1030bf…0x1030cc`) и `Arm926CamReq_*` (`0x102fa344…0x102fb018`) | имена в [`symbols.json`](../symbols/symbols.json) (`cam-api`, `cam-main`) и [`symbols-arm926.json`](../symbols/symbols-arm926.json) |
| Груз для чипа Wi-Fi/BT | за концом кода ARM926: `bt_patch_bcm4345c0.hcd` (`0xc110cf94…0xc111cdf9`), `wlan_43455c0_sta.bin` и `wlan_43455c0_apsta.bin` (база загрузки `0x00198000`, версия 7.45.244), NVRAM платы (`0xc1226e16…0xc122777b`) — Murata 1MW = Broadcom BCM43455c0 | ARM926 загружает их в чип; это сторонние прошивки, в дерево не входят и в репозиторий не копируются |
| Модули ARM926 | 76 диапазонов [`symbols/modules-arm926.json`](../symbols/modules-arm926.json) — по строкам исходников и тегам логов (`drv/*`, `bt/*`, `net/*`, `app/*`, `test/*`: iperf 2.0.2 и Wi-Fi Test Suite DUT, `lib/libc`) | границы между соседними модулями без якорей приблизительны (окно 4 КиБ) |

Формат контейнера и решётка CRC16 описаны в
[container-format](../../docs/container-format.ru.md) и
[module-pipeline](../../docs/module-pipeline.ru.md); ОС камеры и
нумерация syscall — в [tkernel-os](../../docs/tkernel-os.ru.md). Цепочка
сборок S78…S101 (25 шагов, каждый сборщик принимает образ предыдущего) перезапускается
скриптом `chain_rebuild.py` из `z50-firmware-re/tools/container/`; зависимости между
модулями контейнера этот скрипт не описывает.

## 5. Чего в картах зависимостей нет

- Косвенные вызовы статически не разрешаются: указатели функций в таблицах и
  runtime-стабы видны только как кандидаты (`fp`) или как факты сессий (`runtime`).
- Часть ARM926-кода по адресам `0xc0e1485c…0xc0ffc464` (1 030 адресов, 4 460 вызовов
  `BL` из `0x11b00000…0x11b7ffff`) отсутствует в EG; откуда оно берётся (ПЗУ, другой
  раздел), не установлено [HYP].
- Точная маркировка главного ASIC и модели ядра CPU: MIDR прошивка не читает.
- Версии pip-пакетов и контрольные суммы архивов Ghidra/JDK не записаны (см. §1.1).

## Связанные документы

[ghidra-setup.ru.md](ghidra-setup.ru.md) · [pipeline.ru.md](pipeline.ru.md) ·
[server-run.ru.md](server-run.ru.md) · [how-it-was-found.ru.md](how-it-was-found.ru.md) ·
[INDEX-FORMAT.ru.md](../index/INDEX-FORMAT.ru.md) · [symbols/README.ru.md](../symbols/README.ru.md)

## Первоисточники

workspace: [`git\src\tools\ghidra-server\diffexec.py`](../scripts/server/diffexec.py), match.py, Z50MmioFlow.java, Z50FullSeed.java; [`git\src\tools\ghidra\Z50Export.java`](../scripts/targeted/Z50Export.java), Z50Inspect.java, *-targets.txt, 2026-11-05
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1, 2026-11-05
workspace: [`firewere\tools\`](../scripts/) (`*.py`) (заголовки скриптов), firewere\build\varargs.tsv, arm_entries.txt, callgraph.json (размер), 2026-11-07…2026-11-12
workspace: firewere\symbols\verified.json (только локально), symbols.json, modules.json, modules-arm926.json, symbols-arm926.json, tkernel\z50-svc.json, 2026-11-12
workspace: [`firewere\docs\AI-NAVIGATION-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, TYPING-B1-RU.md, 2026-11-09
repository: z50-open-gate (README, docs/lut-hooks, lut-from-zero, lutlab-app, log-and-screen, apps/lutlab/README), z50-apps-menu (docs/menu-data-model, qemu-menus, tools, wo-a1-early-label, roadmap), z50-firmware-re (tools/container/chain_rebuild.py), 2026-12-05
