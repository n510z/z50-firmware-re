# Серверный прогон: скрипты `scripts/server/`

[English version](README.md)

Инструменты полного headless-прогона главного модуля EG (47 052 функции) на арендованном
Linux-сервере (vast.ai, Ubuntu 24.04, 128 потоков) и трёх параллельных исследований на том
же проекте: поток данных в регистры MMIO, сопоставление функций с прошивками камер-доноров
и дифференциальный прогон в Unicorn. История и результаты прогона —
[docs/server-run.ru.md](../../docs/server-run.ru.md); командные строки —
[docs/ghidra-setup.ru.md](../../docs/ghidra-setup.ru.md), §3.1.

Java-скрипты этого каталога — серверные варианты одноимённых из [../local/](../local/README.ru.md):
Ghidra ищет скрипт по имени класса, поэтому варианты различаются папкой и аргументами.

## Файлы

| Файл | Что делает |
|---|---|
| [run.sh](run.sh) | полный прогон на Linux-сервере (запуск от root): ставит Temurin JDK 25 и Ghidra 12.2 (адрес резолвит [`ghidra_url.py`](ghidra_url.py)), считает sha256 входа, запускает `analyzeHeadless` с затравкой и экспортом, упаковывает результат в архив. `bash run.sh <EG.bin> [threads] [full|quick]` (`quick` = `-noanalysis`); куча — `GHIDRA_HEADLESS_MAXMEM` (по умолчанию 128G) |
| [all.sh](all.sh) | три параллельных работы на уже проанализированном проекте: A — [`Z50MmioFlow.java`](Z50MmioFlow.java) (записи в MMIO, работа `work_flow`); B — полные прогоны EG доноров Z30/Z6/Z7 и [`match.py`](match.py) против Z50; C — дифференциальный свип [`diffexec.py`](diffexec.py) (таблица `0x1136b184`, ширина 3840 против 3328). Куча 96G, ставит `unicorn`/`capstone` |
| [Z50FullSeed.java](Z50FullSeed.java) | preScript серверного варианта: блоки scatter-ОЗУ, Thumb-входы атласа (~31 тыс.), метки модулей; аргументы `<work> <entries.tsv>`, пишет `phase.txt` |
| [Z50FullExport.java](Z50FullExport.java) | postScript серверного варианта: параллельная декомпиляция → `functions.jsonl`, `refs.jsonl`, `strings.jsonl`, `c/`; ход — `status.json`/`phase.txt`; аргументы `<work> <threads>` |
| [Z50MmioFlow.java](Z50MmioFlow.java) | postScript: каждая запись в память (STORE) с разрешением адреса и источника значения → `mmio_flow.jsonl` (диапазоны MMIO `0x04xxxxxx`, `0x2xxxxxxx` и значения из наблюдаемых таблиц) |
| [make_entries.py](make_entries.py) | список затравки `entries.tsv` (адрес, пролог, число вызывающих, модуль) из базы атласа [`eg_atlas.py`](../eg_atlas.py) |
| [ghidra_url.py](ghidra_url.py) | печатает адрес загрузки релиза Ghidra 12.2 PUBLIC через API GitHub (фолбэк — новейший 12.x) |
| [status_server.py](status_server.py) | read-only страница хода прогона `http://<сервер>:1111/` и `/status.json`: фаза, минуты в фазе, текущий анализатор, скорость и ETA декомпиляции, загрузка CPU/памяти |
| [ghidra_server.ps1](ghidra_server.ps1) | управление прогоном с клиента Windows: `upload` (entries + скрипты + образ → `/opt/z50/in`), `start`, `status`, `watch`, `fetch` (скачать и распаковать архив в `reports/ghidra-full`); SSH-ключ, `-ServerHost`, `-Port`, `-Firmware`, `-Atlas` |
| [match.py](match.py) | сопоставление функций двух образов EXPEED 6 по выгрузкам: подпись — Thumb-дизассемблирование (Capstone) с маскировкой целей переходов и больших immediates; `exact` по равенству, затем распространение по `callees` (`graph`); результат — JSONL `{a, b, method, size}` |
| [diffexec.py](diffexec.py) | дифференциальный прогон в Unicorn: каждая функция-кандидат исполняется дважды (сток и образ с заменой 3840 → 3328 в `0x1136b1b4`/`0x1136b1c0`), расходящиеся записи в память попадают в отчёт; переменные `DIFF_SEEDS`, `DIFF_SKIP_FUNCS`, `DIFF_OUT` |

## Запуск

На сервере — [`run.sh`](run.sh) и [`all.sh`](all.sh) (раскладка `/opt/z50/{ghidra,jdk,in,work,projects,scripts}`);
с клиента Windows — [`ghidra_server.ps1`](ghidra_server.ps1) (подробности и таблица результатов —
[docs/server-run.ru.md](../../docs/server-run.ru.md)):

```powershell
powershell -File scripts/server/ghidra_server.ps1 upload -Firmware <EG.bin> -Atlas <atlas.sqlite>
powershell -File scripts/server/ghidra_server.ps1 start
powershell -File scripts/server/ghidra_server.ps1 watch
powershell -File scripts/server/ghidra_server.ps1 fetch
```

## Зависимости

Linux: `tar`, `wget`, `unzip`, `sha256sum`, Python 3 (Ubuntu 24.04); Java-скрипты — Ghidra
12.2 + Temurin JDK 25 (ставит [`run.sh`](run.sh)). [`match.py`](match.py) — capstone, [`diffexec.py`](diffexec.py) — unicorn
([`all.sh`](all.sh) ставит их сам). Входы: расшифрованный стоковый образ EG и (для доноров) образы
Z30/Z6/Z7 — в репозиторий не входят; база атласа ([`eg_atlas.py`](../eg_atlas.py)). Полная таблица —
[docs/dependencies.ru.md](../../docs/dependencies.ru.md), §1.3. Серверный вариант [`run.sh`](run.sh)
для доноров (`run4.sh`) в архивах не сохранился; его роль теперь берёт на себя
`WORKDIR`/`ENTRIES`/`TAG` + [`run.sh`](run.sh).

## Безопасность

Доступ к серверу — по SSH-ключу. Прогон 2026-11-01: закрытый ключ оказался вставлен в чат —
после работы его удалили в личном кабинете провайдера и выпустили новый. Публичный адрес
сервера в документы не включён.

## Первоисточники

workspace: git\src\tools\ghidra-server\ (run.sh, all.sh, status_server.py, ghidra_url.py, make_entries.py, match.py, diffexec.py, Z50FullSeed.java, Z50FullExport.java, Z50MmioFlow.java), 2026-11-05
workspace: [`emulator\tools\ghidra_server.ps1`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/ghidra_server.ps1), 2026-11-01
