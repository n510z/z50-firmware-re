# Полный прогон EG на арендованном сервере и три параллельных исследования

[English version](server-run.md)

Главный модуль EG (47 052 функции) впервые был разобран целиком не на рабочей машине, а на
арендованном сервере: там хватает потоков для параллельной декомпиляции и памяти, чтобы
не зацикливать сборщик мусора. На том же сервере и на том же проекте затем выполнялись
ещё три исследования: поток данных в регистры MMIO, сопоставление функций с прошивками
камер-доноров и дифференциальный прогон в Unicorn. Все скрипты — в
[scripts/server](../scripts/server/README.ru.md); командные строки Ghidra — в
[ghidra-setup.ru.md](ghidra-setup.ru.md).

## 1. Машина и образ

| Что | Значение |
|---|---|
| Провайдер | vast.ai (аренда по часам) |
| CPU, память | AMD EPYC 7B12, 128 потоков (2,25 ГГц), ~500 ГБ ОЗУ |
| ОС | Ubuntu 24.04 |
| Образ | стоковый расшифрованный EG C2.60 (`z50-eg-stock.bin`), sha256 начинается с `57e834fa…` |
| Раскладка на сервере | `/opt/z50/{ghidra,jdk,in,work,work_quick,work_flow,work_diff,work_z30,work_z6,work_z7,work_match,projects,scripts}` |
| Результат | архив `/opt/z50/z50-ghidra-<mode>.tar.gz` (в архивной записке и в [`ghidra_server.ps1`](../scripts/server/ghidra_server.ps1) он назван `z50-ghidra-export.tar.gz`) и, для `all.sh`, `z50-research-pack.tar.gz` |

## 2. Как управлялся прогон

С клиента (PowerShell) — скрипт [scripts/server/ghidra_server.ps1](../scripts/server/ghidra_server.ps1)
(`-Action upload|start|status|watch|fetch`, `-ServerHost`, `-Port 22`, `-Key`,
`-Firmware`, `-Atlas`):

| Действие | Что делает |
|---|---|
| `upload` | собирает `entries.tsv` из атласа (`make_entries.py`), заливает по `scp` в `/opt/z50/in/`: [`run.sh`](../scripts/server/run.sh), [`status_server.py`](../scripts/server/status_server.py), [`ghidra_url.py`](../scripts/server/ghidra_url.py), `make_entries.py`, `Z50FullSeed.java`, `Z50FullExport.java`, список входов и образ; печатает sha256 образа |
| `start` | поднимает страницу статуса на порту **1111** (если не поднята) и запускает [`run.sh`](../scripts/server/run.sh) через `nohup` |
| `status` | фаза, `status.json`, uptime, хвосты журналов, наличие архива |
| `watch` | то же каждые 60 с до фазы `packed` или `failed` |
| `fetch` | скачивает архив и распаковывает в `reports/ghidra-full` |

[scripts/server/status_server.py](../scripts/server/status_server.py) — read-only страница
`http://<vast-host>:<status-port>/` (обновляется каждые 20 с) и `/status.json`: по каждой
работе фаза, минуты в фазе, текущий анализатор, скорость и ETA декомпиляции, число
предупреждений, последние ошибки, имя результата; по машине — загрузка CPU, квота ядер,
load average, память. Порты 8080 (Jupyter) и 9119 (сервис хостера) на этой машине заняты.

## 3. `run.sh`: что запускалось

```bash
bash run.sh <EG.bin> [threads] [full|quick]
```

1. Ставит Temurin JDK 25 (Linux x64, API Adoptium) и Ghidra 12.2 (адрес резолвит
   `ghidra_url.py`: релиз `Ghidra_12.2_build`, ассет `*PUBLIC_*.zip` без `src`).
2. Считает sha256 входа (`input.sha256`), копирует Java-скрипты в `/opt/z50/scripts`.
3. Задаёт кучу `GHIDRA_HEADLESS_MAXMEM` (по умолчанию в скрипте 128G).
4. Запускает `analyzeHeadless` (полная строка — в [ghidra-setup.ru.md](ghidra-setup.ru.md), §3.1).
5. При успехе упаковывает `export/`, `status.json`, `input.sha256`, `headless.log` в архив.

| Режим | Потоки | Автоанализ | Результат | Время |
|---|---|---|---|---|
| `full` | 120 (`nproc − 8`) | есть (`-analysisTimeoutPerFile 86400`, `-max-cpu <nproc>`) | **47 052 функции**, 47 007 декомпилированы, 393 382 ссылки на данные, 10 925 строк | **~14 минут анализ + 4,7 минуты декомпиляция** |
| `quick` | 120 | нет (`-noanalysis`) | 31 713 функция, меньше ссылок | **1,7 минуты** |

Время указано после исправления кучи (до этого 2 ГБ по умолчанию приводили к многочасовому
прогону). Параллельно с исправлением найдены: требование JDK 25 и две ошибки скрипта
затравки (какие именно — не записано).

Фазы в `phase.txt`: `setup → analysis (импорт, затравка, автоанализ — в основном один
поток, самая долгая часть) → export (декомпиляция всех функций) → index (вызовы, ссылки,
строки) → packed`; при ошибке — `failed` (смотреть `headless.log`, `script.log`).

## 4. `all.sh`: три параллельных исследования

Запускался на уже проанализированном проекте `z50full_*`; ставит `unicorn` и `capstone`
(`pip install --break-system-packages`), куча 96G.

### A. Поток данных в MMIO — `Z50MmioFlow.java`

```text
analyzeHeadless /opt/z50/projects <проект> -process z50-eg-stock.bin -noanalysis -readOnly
  -scriptPath /opt/z50/scripts -postScript Z50MmioFlow.java /opt/z50/work_flow 40
```

Для каждого STORE в каждой функции по высокому P-code разрешается адрес (константа, база
из инициализированного глобала со смещением) и источник значения (константа, чтение
константы, параметр `p<N>` с цепочкой смещений, глубина ≤ 8). Пишутся только записи в
диапазоны, похожие на MMIO, или со значением из наблюдаемых таблиц. Результат
`mmio_flow.jsonl` (5 273 238 байт, формат — в [pipeline.ru.md](pipeline.ru.md), §1.4):

| Показатель | Значение |
|---|---|
| Записей | 40 409 из 1 049 функций |
| Размер записи | 4 байта — 38 191, 1 байт — 2 204, 2 байта — 14 |
| Константное значение | в 556 записях |
| По регионам адреса | `0x22Axxxxx` — 21 959; `0x220xxxxx` — 13 057; `0x225xxxxx` — 1 601; `0x224…` — 846; `0x22B…` — 690; `0x223…` — 530; `0x22C…` — 446; `0x229…` — 236; `0x22E…` — 208; `0x04xxxxxx` — 600; `0x228…` — 113; `0x221…` — 111; `0x226…` — 12 |

Это статика: база, собранная во время исполнения, помечается `unknown`.

### B. Доноры Z30 / Z6 / Z7 — полные прогоны и `match.py`

```text
WORKDIR=/opt/z50/work_<M> ENTRIES=/opt/z50/in/entries-<M>.txt TAG=<M> GHIDRA_HEADLESS_MAXMEM=64G
  bash run4.sh /opt/z50/in/<M>-eg-stock.bin 16 full
python3 match.py z50-eg-stock.bin work/export/functions.jsonl <M>-eg-stock.bin work_<M>/export/functions.jsonl
  work_match/z50-<M>.jsonl 16
```

`run4.sh` — серверный вариант `run.sh` для доноров; в архивах не сохранился.
`match.py` подписывает каждую функцию дизассемблированием Thumb (Capstone): мнемоники и
регистры сохраняются, цели переходов и литералов и immediates > `0xfff` маскируются;
уникальные равные подписи — совпадение `exact`, затем совпадения распространяются по
callees одинаковой длины (`graph`).

| Донор | Функций донора | Сопоставлено с Z50 | Из них `exact` |
|---|---|---|---|
| Z30 | 49 163 | 23 674 | 16 490 |
| Z6 | 46 450 | 27 453 | 19 224 |
| Z7 | 46 306 | 27 470 | 19 370 |

Строка результата: `{"a": "0x…", "b": "0x…", "method": "exact|graph", "insns": N}`.
Совпадения — кандидаты для переноса адресов; каждое проверяется дизассемблированием.

### C. Дифференциальный прогон — `diffexec.py`

```text
DIFF_SEEDS=400 python3 diffexec.py z50-eg-stock.bin work/export/functions.jsonl work_diff 60
```

Вопрос: какие записи в память зависят от ширины кадра 4K в таблице `0x1136b184`?
Кандидаты — окрестность 19 акцессоров геометрии (`0x101e60e4`…`0x101e6306`) в графе
вызовов: 3 уровня вверх по вызывающим, затем 2 уровня вниз по вызываемым, только код
`0x10020000…0x10560000`. Каждая функция прогоняется в Unicorn дважды — сток и образ с
заменой 3840 → 3328 в `0x1136b1b4` и `0x1136b1c0` — на синтетических структурах,
заполненных по затравке; фиксируются все записи. Расхождение, воспроизведённое дважды,
попадает в результат; зависший процесс убивается супервизором через 20 с (собственный
таймаут Unicorn в некоторых нативных циклах не срабатывал — на сервере однажды встали все
рабочие).

Результат `diffexec-all.jsonl` (26 строк, 19,9 КБ):

| Показатель | Значение |
|---|---|
| Функций с расхождениями | 2: `0x10127b68` (14 затравок), `0x101271c4` (12 затравок) |
| Расхождения в MMIO | **0** |
| Куда пишутся различия | только область синтетических структур `0xd800xxxx…0xd802xxxx` |
| Значения | 3840 → 3328 (68 из 82 записей), производные (2160×3840 = 8294400 → 2160×3328 = 7188480 и т. п.) |
| Число записей в стоке и с патчем | одинаково (32…36) |
| Число функций-кандидатов | не записано |

Расхождение доказывает зависимость от данных только внутри этого синтетического
контекста — это указатель для проверки дизассемблированием и на камере, не доказательство
поведения железа.

Итоговый пакет: `work_flow/export`, `work_diff/diffexec.jsonl`, `work_diff/status.json`,
`work_match`, `functions.jsonl` доноров → `z50-research-pack.tar.gz`.

## 5. Безопасность

Доступ к серверу — по ключу SSH (`%USERPROFILE%\.ssh\z50_vast_key` в записке того
времени). Закрытый ключ был вставлен в чат: после работы его следовало удалить в личном
кабинете провайдера и выпустить новый. Публичный адрес сервера в документы не включён.

## Связанные документы

[ghidra-setup.ru.md](ghidra-setup.ru.md) · [pipeline.ru.md](pipeline.ru.md) ·
[dependencies.ru.md](dependencies.ru.md) · [ghidra-server.ru.md](references/ghidra-server.ru.md) (архивная записка)

## Первоисточники

workspace: [`git\src\tools\ghidra-server\run.sh`](../scripts/server/run.sh), all.sh, status_server.py, ghidra_url.py, make_entries.py, match.py, diffexec.py, Z50FullSeed.java, Z50FullExport.java, Z50MmioFlow.java, 2026-11-05
workspace: [`emulator\tools\ghidra_server.ps1`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/ghidra_server.ps1); [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
workspace: [`emulator\docs\server-research\diffexec-all.jsonl`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/server-research/diffexec-all.jsonl), mmio_flow.jsonl, match\z50-z30.summary.json, match\z50-z6.summary.json, match\z50-z7.summary.json, 2026-11-05
