# Pentax K-1 Mark II (v2.51) и Ricoh Theta S: что видно в репозиториях

Дата заметки: 2026-11-13. Режим: только чтение (Read, Grep, Glob, ls, grep). Ни один скрипт не запускался, в репозиториях ничего не менялось.

Обозначения:
- **[файл]** — прочитано в файле, путь и номер строки указаны.
- **[предположение]** — мой вывод, в файлах прямо не написано.
- **[не найдено]** — поиск дал 0 совпадений; это факт поиска, а не доказательство отсутствия.

Пути:
- A = `Z:\proshivka\mv10\sources\Djoulzy_PentaxK1mark2` (в тексте ниже `k1II_v251\` опущено там, где понятно)
- B = `Z:\proshivka\mv10\sources\trolldbois_theta`

---

## 0. Главное в двух абзацах

1. Оба источника (Pentax и Theta) дают одну и ту же ОС-строку: **«SOFTUNE REALOS/ARM is REALtime OS for ARM. COPYRIGHT(C) FUJITSU SEMICONDUCTOR LIMITED 1999»**. В Pentax она есть в распакованном `main` (строки `strings-main.tsv:1808` и `:13933`), в Theta — в распакованной части `ap1_v130.frm.part2` (`ThetaS-contents.ipynb:24`, `ThetaS-firmware-interesting.ipynb:86`).
2. Предпосылка задачи («Milbeaut, T-Kernel / ITRON») в этих файлах **не подтверждается**: `T-Kernel`, `ITRON` (как имя ОС), `Milbeaut`, `Socionext`, `Ambarella`, `tk_`, `td_` в обоих репозиториях не найдены. Слово `iTRON` встречается только в имени Wi-Fi-драйвера Marvell (Pentax), см. раздел 1.5. Процессор ни в одном репозитории прямо не назван (кроме общего «ARM 32-bit LE/Thumb» у Pentax, `k1II_v251\README.md:55`).

---

## 1. Pentax K-1 Mark II, v2.51 (репозиторий A)

### 1.1. Корневой README

- [файл] `A\README.md:1` — `# PentaxK1mark2`, больше в файле ничего нет. Содержательный текст — в `k1II_v251\README.md`.

### 1.2. Формат `fwdc240b.bin`, сжатие, разделы, адреса, процессор и ОС (`k1II_v251\README.md`)

Документ на французском; ниже пересказ.

- **Файл**: `fwdc240b.bin`, 18 880 016 байт (`README.md:33`). SHA-256 приведён в `README.md:34`.
- **Заголовок и контроль целостности**: сигнатура `PENTAX XXXXX` (`README.md:39`; в коде `analysis\tools\extract_firmware.py:81`, `assert data.startswith(b'PENTAX XXXXX')`). Сумма всех little-endian слов u32 по модулю 2^32 равна 0 (`README.md:38`; код `extract_firmware.py:83-84`). Это проверка целостности, а не криптографическая аутентификация (`README.md:59`).
- **Шифрование**: отдельного шифрования автор не описывает. Ключ не понадобился: «Aucune clé de déchiffrement n’a été nécessaire» (`README.md:51`).
- **Сжатие**: блочный LZ-подобный алгоритм, по словам автора «compatible avec LZ à blocs» из публичного проекта `pentax-firmware-tool` (GPL-2.0) (`README.md:51`). В коде это видно так: `extract_firmware.py:23-74`, функция `decompress`. Размер блока — 2 байта big-endian, `0xe000` означает несжатый блок (`extract_firmware.py:33-35`). Внутри блока — маска из 16 бит и пары «длина/дистанция» (`extract_firmware.py:44-68`). Автор сверил выход с JavaScript-эталоном: вывод побайтно совпал (`README.md:51`; `upstream-verification.json`: `"identical": true` для main и sub).
- **Разделы** (`README.md:45-49`; смещения заголовка `extract_firmware.py:86`):
  - main: поток с `0x00000200`, конец по маркеру `0x00685db2`, распаковано 33 554 432 байта, 1365 блоков (`README.md:47`).
  - sub: поток с `0x007e0200`, конец `0x007e9209`, распаковано 131 072 байта, 5 блоков (`README.md:48`).
  - ресурсы (каталог): `0x00800200`, 106 файлов, логические диски `A:`, `B:`, `E:` (`README.md:49`).
  - Последние 10 МиБ образа main (с `0x01600000`) заполнены `0xff` (`README.md:53`).
- **Базовый адрес main**: `0x40000000`. Формула: адрес = `0x40000000` + смещение в `main.bin` (`README.md:27`). Подтверждение автора: адреса команд и результат дизассемблирования (`README.md:55`). В заголовке decompile-файла указано `ARM:LE:32:v7, base 0x40000000` (`analysis\decompiled\40906d8c_obs_DevelopmentMenu1.c`, строки 1-2).
- **Базовый адрес sub и его архитектура**: «L’architecture du bloc secondaire n’a pas été déterminée» (`README.md:55`). **Не определено.**
- **Процессор и ОС, заявленные автором** (`README.md:55`):
  - основной код: ARM 32-bit little-endian и Thumb (`README.md:55`);
  - «mentions SOFTUNE REALOS/ARM» по адресам `0x000f58f0` и `0x0067a560` (`README.md:55`) — подтверждено в `strings-main.tsv:1808` и `:13933`;
  - пути драйверов `M7M` (`README.md:55`) — подтверждено строками `strings-main.tsv:2541-2580`;
  - Wi-Fi-драйвер «Marvell/iTRON» (`README.md:55`) — подтверждено строкой `strings-main.tsv:9510` (см. 1.5).
  - Конкретная модель ядра (Cortex-A7 / ARM926 и т.п.) в README не названа. **Не установлено.**
- **Версия**: «Version 2.51» по смещению `main:0x001fff41` (`README.md:35`; `strings-main.tsv:2590`). Второй `Version 2.51` в `strings-main.tsv:65499` (`0x015fff41`). Поле `0x255` в заголовке автор считает идентификатором модели, а не версией (`README.md:43`; в `manifest.json` `header_words` `"0x18": "0x255"`).
- **Заголовочные слова** (`analysis\reports\manifest.json`, строки 8-20): `0x30 = 0x200` (начало main), `0x3c = 0x7e0200` (начало sub), `0x44 = 0x191730a` и далее. Это слова контейнера, не таблица векторов.

### 1.3. Каталог `k1II_v251\analysis` (перечисление)

Файлы верхнего уровня:
- `analysis\decompiled\` — 466 файлов `.c` и 466 `.asm` плюс `index.tsv` (всего 933 записи в каталоге). Подтверждено `validation.json` (`c_files: 466`, `asm_files: 466`). Имена `обс_*` — метки аналитика, префикс `cc_` — из таблицы `cmd_cc` (`README.md:240`).
- `analysis\extracted\` — `main.bin` (33 554 432), `sub.bin` (131 072), `resources\A\` (`cmd_cc.txt`, `cmd_dc.txt`, `KB597s.bin`, `Icon`, `Jpeg`, `LE`, `RT`, `Sound`), плюс `resources\B\` и `resources\E\`.
- `analysis\ghidra_project\` — `PentaxK1II.gpr` **нулевого размера** (0 байт), `PentaxK1II.rep\` с `idata\`, `project.prp`, `user\`, `versioned\`. Открыть проект по `.gpr` в таком виде не получится. Факт проверен через `ls -la`.
- `analysis\reports\` — около 30 файлов: `manifest.json`, `strings-main.tsv`, `strings-original.tsv`, `strings-sub.tsv`, `commands.tsv`, `targets.tsv`, `premium-features.json`, `feature-defaults.json`, `evidence-*.tsv`, `ui-english.tsv`, `ghidra*.log`, `main-blocks.json`, `main-entropy.json`, `sub-blocks.json`, `target-callers.json`, `upstream-verification.json`, `validation.json`, `vendor-sha256.json`.
- `analysis\tools\` — `extract_firmware.py`, `build_reports.py`, `verify_upstream.js`, `run_ghidra.sh`, `PentaxDecompile.java`, каталог `__pycache__`.
- `analysis\vendor\` — `LICENSE-pfwtool`, `ghidra-release.json`, `index.js`, `pfwtool.js`, каталог `python\` (не открывал).

### 1.4. Строки и смещения

#### 1.4.1. Что лежит в `strings-original.tsv` (важно для сравнения с Z50)

- [файл] `analysis\reports\strings-original.tsv`, строки 440–560 (прочитаны). Строка 486: `0x0008415f  SOFTUNE REAL`; 487: `0x0008416c  @OS/ARM is`; 488: `0x00084188  .COPYRIH`; 489: `0x00084193  T(C) FUJITSU SEM`; 490: `0x000841a5  ICONDUCTOR LIMIT`; 491: `0x000841b6  DED 1999`. Текст разбит на куски — это фрагменты, а не полная строка.
- Строки 440–485 и 492–560 — мусор из сжатых данных (например, `0x00083e3f  |{zyxwvvutsrqqpo`, строки 480–485 — это последовательность байтов, а не текст).
- [файл] `strings-original.tsv`, строка 1: `0x00000000  PENTAX XXXXX`; последняя строка 9032: `0x00d855de  com.ricohimaging.imagesync`. Диапазон смещений доходит до `0x00d8…`, то есть файл покрывает весь `fwdc240b.bin` (18.8 МБ).
- [файл] `analysis\tools\extract_firmware.py:98-100` пишет строки только для `main` и `sub` (цикл `for name, start, limit in [('main',…),('sub',…)]`, строка 91). Файла с именем `strings-original.tsv` скрипт не создаёт. Кроме того, скрипт пишет заголовок `offset\ttext` (строка 99), а в `strings-original.tsv` первая строка — это данные, без заголовка.
- **Вывод (предположение):** `strings-original.tsv` — это сканирование сырого сжатого `fwdc240b.bin` кодом, которого нет в `tools\`. Поэтому его фрагменты — это случайные литералы внутри сжатого потока. Для сравнения с Z50 надёжнее использовать `strings-main.tsv` и `strings-sub.tsv`, которые генерирует `extract_firmware.py`.

#### 1.4.2. Результаты поиска по списку ключевых слов

Подсчёт совпадений по трём файлам (`original` / `main` / `sub`). Поиск через `grep -c` (case-sensitive, если не указано иное).

| Термин | original | main | sub | Строки и смещения |
|---|---|---|---|---|
| T-Kernel / eT-Kernel | 0 | 0 | 0 | [не найдено] |
| TRON | 1 | 1 | 0 | только в `iTRON`: original `:2262` (`0x001bb3a4`); main `strings-main.tsv:9510` (`0x00420bee`) |
| ITRON (заглавными) | 0 | 0 | 0 | [не найдено] |
| REALOS | 1 | 2 | 0 | original `:3688` (`0x002f9d0c`, фрагмент `NE REALOS/ARM`); main `:1808` (`0x000f58f0`) и `:13933` (`0x0067a560`) — полная фраза |
| SOFTUNE | 1 | 2 | 0 | original `:486` (`0x0008415f`, фрагмент); main `:1808`, `:13933` |
| Fujitsu | 1 | 1 | 0 | original `:6119` (`0x0059de79`, `Fujitsu v.2`); main `:23668` (`0x00d7ed05`, `Video Image Stabilisation Filtering Library M7-M for Fujitsu v.2.2.1.4 HJB- CONFIDENTIAL`) |
| FUJITSU (заглавными) | 2 | 2 | 0 | original `:489` (`0x00084193`) и `:3689` (`0x002f9d34`); main `:1808`, `:13933` |
| Socionext | 0 | 0 | 0 | [не найдено] |
| Milbeaut | 0 | 0 | 0 | [не найдено] |
| MB86 | 0 | 0 | 0 | [не найдено] |
| PrFILE | 0 | 0 | 0 | [не найдено] |
| eSOL | 0 | 0 | 0 | [не найдено] |
| Copyright | 3 | 6 | 1 | original `:4110` (`0x003b0784`, `@CopyrightInf`), `:6121` (`0x0059dea1`, `Copyright (c)`), `:6951` (`0x007e026a`); sub `strings-sub.tsv:2` (`0x000000b0`, `Copyright (C) RICOH COMPANY, LTD`) |
| COPYRIGHT (заглавными) | 1 | 2 | 0 | фрагмент `.COPYRIH` original `:488`; main `:1808` и `:13933` |
| Version | 0 | 26 | 0 | main, примеры: `:2590` (`0x001fff41`, `Version 2.51`), `:65499` (`0x015fff41`, `Version 2.51`), `:6188` (`0x002fc284`, `Lens FW Version : %01d.%02d.%02d.%02d`), `:29275` (`0x00df71bc`, `Firmware Version`) |
| tk_ | 0 | 0 | 0 | [не найдено] |
| td_ | 0 | 0 | 0 | [не найдено] |
| TSysPrNum | 0 | 0 | 0 | [не найдено] |
| TMaxTskId | 0 | 0 | 0 | [не найдено] |
| IPCU | 0 | 0 | 0 | [не найдено] |
| XDMAC | 0 | 2 | 0 | main, см. строки в `strings-main.tsv` |
| HDMAC | 4 | 58 | 0 | original `:69` (`0x0000992e`, `XHDMACPeri`), `:436` (`0x0007aa9d`, `Dd_HDMAC1_Ctrl`), `:632`, `:654` (`0x000968bc`, `HDMAC1_Ctrl_Trns`) |
| EXIU | 0 | 0 | 0 | [не найдено] |
| USIO | 0 | 1 | 0 | main `:12332` (`0x005540fc`, `USIO5CH`) |
| FotoNation | 0 | 0 | 0 | [не найдено] |
| MODSET | 0 | 0 | 0 | [не найдено] |
| DEBUG (без учёта регистра) | много | много | 0 | см. 1.6 |

Для каждого термина `grep -c` в `strings-original.tsv` дал число строк; в таблице — именно эти числа.

#### 1.4.3. Признаки задачной модели и драйверов в `strings-main.tsv`

- [файл] `strings-main.tsv:177` (`0x00009468`): `Last Running Task: %s (ID: %d)`.
- `:1356` (`0x000dba98`) — `Task.cpp`; `:1357` (`0x000dbaa4`) — `m_iTaskId <= 0`; `:1359` — `@m_iTaskId > 0`.
- `:1362` (`0x000dc343`) — `@display task status`; `:1366` (`0x000dc3ac`) — `Task Name : %s`; `:1367` (`0x000dc3c4`) — `Task ID : %d`; `:1368` — `Task State : %s`; `:1369` (`0x000dc3f4`) — `Task Priority : %d`.
- `:1400` (`0x000dcd7c`) — `Wait Task Name`; `:1410` — `Lock Task Name`; `:1448` — `change task's priority`; `:1452` (`0x000de370`) — `suspend task`; `:1454` (`0x000de4e0`) — `resume task`.
- **Что это значит:** строки показывают, что есть объект «задача» с ID, приоритетом, состоянием, ожиданием и операциями suspend/resume. Имени ядра в строках нет. **[предположение]** это диагностика RTOS-задач, и по ней можно искать таблицу управляющих блоков задач.
- Команды `cc_SYS_tskt` (`0x400dc0a4`, 1644 байта) и `SYS_tskt` (`0x4068ae28`, 1692 байта) — есть в `analysis\decompiled\index.tsv`. Прямо о таблице задач README не пишет.

- [файл] `strings-main.tsv:2541-2580`: пути вида `D:/dev/KR712/KB551DC/System/M7M/M7M_API/Project/DeviceDriver/…`, файлы `dd_gic.c` (`:2541`, `0x00117cb4`), `dd_uart.c` (`:2542`), `dd_csio.c` (`:2543`), `dd_hdmac1.c` (`:2544`), `dd_top.c` (`:2580`). **[предположение]** имя `dd_gic.c` обычно относится к контроллеру прерываний GIC в ARM-системах. Прямого подтверждения в файлах нет.
- [файл] `strings-main.tsv:23668`: `Video Image Stabilisation Filtering Library M7-M for Fujitsu v.2.2.1.4 HJB- CONFIDENTIAL`. Название `M7-M` в файлах не раскрыто. **[предположение]** это библиотека для ISP/видео Fujitsu, но проверить это по репозиторию нельзя.

#### 1.4.4. Подпрограмма `sub` (`strings-sub.tsv`)

- [файл] `strings-sub.tsv:2` — `0x000000b0  Copyright (C) RICOH COMPANY, LTD`; `:3` — `0x000000e0  PENTAX`; `:4` — `0x00000100  FirmwareLoaderService_UpdateCpuDspFirmware`.
- Список имён команд: `c2dtest`, `reset`, `getport`, `setport`, `pdump`, `gpscom`, `siauto`, `powersel`, `ledtest`, `pacdmp`, `pacflt`, `gpstest`, `dcomdmy`, `g200p`, `memdump` (смещения `0x00000174`…`0x000002a4`).
- **Что это значит:** sub содержит Ricoh-код: загрузчик прошивки CPU/DSP и набор диагностических команд. Архитектура sub по строкам не определяется; README говорит то же самое (`README.md:55`).

### 1.5. Лицензии и состав ПО (`k1II_v251\oss_license`)

- [каталог] `oss_license\openssl\3.0.1\LICENSE.txt` — текст Apache License 2.0 (первые строки файла, `LICENSE.txt:1-5`). Версия OpenSSL 3.0.1 — по имени каталога.
- [каталог] `oss_license\zxing\LICENSE.txt` и `oss_license\zxing\NOTICE.txt`. В NOTICE перечислены `NOTICES FOR BARCODE4J` (`NOTICE.txt:2`) и `NOTICES FOR JCOMMANDER` (`NOTICE.txt:14`). Сам текст LICENSE.txt ZXing я не открывал полностью.
- [файл] `README.md:57`: «Le dossier livré mentionne OpenSSL 3.0.1 et ZXing. Des noms C++ ZXing figurent aussi dans le programme. Le nom du dossier de licence ne suffit pas à déterminer précisément la version…».
- Декомпрессор `pfwtool` (GPL-2.0): `extract_firmware.py:4-6` и `vendor\LICENSE-pfwtool`.
- Строка `Wi-Fi Marvell/iTRON`: `strings-main.tsv:9510` — `*AMARVELL iTRON AP DRIVER VER.0101`. **Это имя драйвера, а не признак ОС.** Использование «iTRON» здесь — название вендорского SDK.

### 1.6. Инструменты, что сделано, моды, отладка

**Инструменты** (`README.md:231-238`, `README.md:244-268`):
- Python 3, без внешних зависимостей: `extract_firmware.py`, `build_reports.py` (`README.md:248-249`).
- Node.js: `verify_upstream.js` — сравнение с эталонным JavaScript-декомпрессором (`README.md:251-252`, `:259`). Автор пишет, что Node запускался из приложения ChatGPT (`README.md:260`).
- Ghidra 12.2 официальная, скрипт `run_ghidra.sh` и `PentaxDecompile.java` (`README.md:254-255`; `tools\PentaxDecompile.java:1-20`). Ghidra не нашла нативный декомпилятор для macOS ARM, поэтому автор собрал `ghidra_opt` из исходников (`README.md:260-268`).

**Что сделано**: распаковка main, sub и ресурсов; проверка контрольной суммы; верификация по эталонному декомпрессору; декомпиляция 466 целей (425 из таблиц команд и 41 дополнительная; `README.md:240`).

**Пересборки и патчей нет.** В `extract_firmware.py` есть только `decompress` (строки 23-74), функции сжатия нет. Автор прямо пишет: «Aucun déverrouillage, changement de mémoire du boîtier ni commande de maintenance n’a été exécuté» (`README.md:272`).

**Моды и «скрытые функции»** (то, что описано и что не доказано):
- Четыре функции из меню с ID 2, 11, 14, 17: `Grad ND Simulator`, `Star AF`, `Remote Ctrl. Focus Fine Adj.`, `Astrophoto Image Processing` (`README.md:88-93`). Их активация по коду описана (`README.md:103-117`), но реальная активация на серийном аппарате **не установлена** (`README.md:25`, `:146`).
- Четыре сезонных профиля с принудительной активацией через `ForcedActivationSpring/Katen/Autumn/Winter` (`README.md:123-148`). Работа в полевых условиях не проверялась.
- Расширенная видеосъёмка, ограничение 25 мин / 4 ГБ, rafale — **не установлено** (`README.md:216-225`).

**Отладочные меню** (`README.md:156-166`): 9 меню. Название меню 1: `0x009070ec`. В `strings-main.tsv:15911-15912` (`0x00907103` и `0x0090711c`) есть `DEBUG MODE <EN>` и `DEBUG MODE <DIS>`. В `:29022-29024` (`0x00df5438`…) есть `DEBUG MODE DISABLE`, `Release the Debug Mode`, `Disable Debug Mode`.
- **Как включается:** в README не описано. В decompile-файле `40906d8c_obs_DevelopmentMenu1.c` видна конечная машина состояний (`if (*(char *)(param_1 + 0x5c) == '\0')`, `switch(uVar1)` по `FUN_405d8d14()`), но условие входа автор не разобрал. **Не установлено.**
- Консоль команд: `A:\cmd_dc.txt` — 346 записей, `A:\cmd_cc.txt` — 79 записей; формат строки `имя , 0xадрес` (CRLF). Пример: `SYS_rtc , 0x40222bd0`, `cc_SYS_help 0x40007a70` (`extracted\resources\A\cmd_dc.txt:1`, `cmd_cc.txt:1`). Доступ по USB/Wi-Fi не доказан (`README.md:174`).
- Строки `Shell`, `serial debugging shell` (`ThetaS-firmware-interesting.ipynb` в репозитории B, см. раздел 2) — это другой проект, не путать.

**Файл `SYSPARAM.TXT`** (`README.md:188-206`): путь `C:\SYSPARAM.TXT`, чтение до 1024 байт, разбор параметров (`STOREBAYER`, `DISABLE_ALL_NR`, `DISABLE_DARK_SUBTRACT`, `DISABLEDPC`, `ENABLE_ROLLING_STILL` и др.). Строки конфигурации есть в `strings-main.tsv`, например `[SysParam] DISABLE ATTITUDE CORRECT` (`evidence-debug.tsv`, offset `0x00336413`). Эффект не измерен (`README.md:204`).

**Скрипты и сеть** (`README.md:208-212`): движок скриптов `ScriptApplication`, `startup.ttl`/`shutdown.ttl`; HTTP-маршруты `/v1/apis`, `/v1/camera/shoot`, `/v1/liveview`. Опрос аппарата не выполнялся (`README.md:212`).

**Таблица строк с кодировкой меню**: тексты меню закодированы сдвигом `+30` (`README.md:86`). Поиск по plain ASCII их не находит.

### 1.7. Ограничения Pentax-анализа
- Проверки выполнялись только по файлам; скрипты не запускались. Python в Windows не запускается (`python3` отсутствует), а по условию задачи выполнять ничего не нужно было.
- Ghidra-проект поврежден или неполный (`.gpr` 0 байт). Декомпиляция проверена только через файлы `analysis\decompiled\*.c`.
- README на французском; пересказ мой, цифры из README я не перепроверял по исходным байтам, кроме указанных выше мест.

---

## 2. Ricoh Theta S (репозиторий B)

### 2.1. README

- [файл] `B\README.md:1` — `# theta`. Больше ничего нет.
- Ноутбуки: `ThetaS-contents.ipynb` (1375 строк JSON), `ThetaS.ipynb` (975), `ThetaS-firmware-opening.ipynb` (784), `ThetaS-firmware-interesting.ipynb` (1265), `ThetaS-firmware-better-xor.ipynb` (3216), `Theta-kt-attack.ipynb` (655), `Theta-key-bit-pattern.ipynb` (2202).
- ВАЖНО: в `B\firmwares\` есть только каталог `keys\` (`bitgen-attack.pkeys`, `bitgen-attack-corrected.pkeys`). Файлов `.frm`, `parts/`, `unxor/` в репозитории **нет**. Ноутбуки воспроизвести нельзя; все числа из выводов ячеек я не могу проверить.

### 2.2. ThetaS-contents.ipynb, первые ячейки (строки 22–30 JSON)

Строки 22–30 — это комментарии автора в ячейке `cell-0`:

- `ThetaS-contents.ipynb:23`: `# ap1_v130.frm.part2.unxor.2`
- `:24`: `# 000eff30 SOFTUNE REALOS/ARM is REALtime OS for ARM.COPYRIGHT(C) FUJITSU SEMICONDUCTOR LIMITED 1999`
- `:25`: `# 000f80d0 Shell Execute and RICOH`
- `:26`: `# 000fada0 H:/z01firm and 192.168.1.1, 255.255.255.0`
- `:27`: `# 000fe270 wlan/_ptpip_operation.c`
- `:28`: `# 001071e0 IPL Mount`
- `:29`: `# 0010ae20 RICOH Theta`
- `:30`: `# 0x0010ae9c-> 0x0010c816 Certificate bundle + private key`

Выше (строки 17–18) вывод `openssl`: `Subject: DC=local, DC=wifilabs, CN=Users, CN=wifi-user`; отпечаток `0B:C1:85:…:58:23`. Команда `dd` с `skip=1093276 bs=1 count=6522` — строка 32. Команда `openssl x509` — строка 33.

**Прочитано в файле:** автор отметил адреса внутри распакованного `ap1_v130.frm.part2.unxor.2`. Это смещения в файле, а не адреса памяти камеры.

Продолжение списка в `ThetaS-firmware-interesting.ipynb:86-137` (те же адреса плюс): `0x00114440 acsensor`, `0x00119b00 usb charging`, `0x0011a300 audio`, `0x0011ebb0 CtrlUpdater.c`, `0x00121270 JobSystem, NUMOF_SECTIONS`, `0x00123990 serviceSetID, passphrase, cameraSerialNumber`, `0x00127b00 DSCProperty.c`, `0x00128020 b:\P_MY00.bin b:\P_BOX00.bin`, `0x0014eac0 Thermo_f.bin`, `0x0015ceb0 Ricoh` (строка 112), `0x0017ca00 RawCompress` (строка 114). Отметки «bad decode» — строки 105, 113 и 115.

### 2.3. Формат прошивки (UNITY)

- [файл] `ThetaS-firmware-opening.ipynb:61` — дамп заголовка: `UNITY FILE V1.10 / RICOH COMPANY`; `:128-132` — hex-дамп: `0000 55 4e 49 54 59 20 46 49 4c 45 20 56 31 2e 31 30 UNITY FILE V1.10`, `0040 00 00 00 04 00 2a 52 40 7a 30 31 66 69 72 6d 36 .....*R@z01firm6`.
- [файл] `ThetaS-firmware-better-xor.ipynb:519-520` — то же самое.
- [файл] `ThetaS-firmware-interesting.ipynb:66-67`: `0x0 UNITY file header at 0x0 - clear text`, `## 0x46 *R@z01firm6`. `:78-79`: `0x2a5c00 UNITY file header - clear text`, `## 0x48 z01firm8`. `:75`: `#x 0x2a3c00 filenames, archive-like`.
- [файл] `ThetaS.ipynb:156-179` — класс `FirmwareHeader`:
  - `:157` — `SECTION_SIZE = 0x200`, `:158` — `HEADER_SIZE = 0x800`;
  - `:163` — размер (BE u32 по смещению `0x20`), `:164` — число файлов (`0x24`);
  - `:169-173` — записи по `0x40` байт: `+0x04` размер, `+0x08…0x14` имя (например `z01firm6`);
  - `:179` — `self.end = info_files[0][0] + 0x800`.
- [файл] `ThetaS.ipynb:183-190` — класс `FirmwarePart`: секции по `0x200` начиная с `HEADER_SIZE` (`:189`).
- [файл] `Theta-kt-attack.ipynb:44-48`: «5 files, 3 for theta m15 and 2 for the theta S»; «In each file we can see a part delimitor 'UNITY FILE V1.10'»; «The part header seem to be 0x800 bytes long. Then XOR obfuscation starts.»
- [файл] `Theta-kt-attack.ipynb:121-144` — размеры частей (`<Part 'ap1_v130.frm.part2', size: 0x0024dc00>` на `:131`, `<Part 'ap1_v130.frm.part1', size: 0x004f3800>` на `:133`, `gy1_v130.frm.part1` — `0x00619e00` на `:123`, `gy1_v121.frm.part1` — `0x00619e00` на `:128`). Вложенные подфайлы `z01firm8 size:0x24d254` и `z01firm6 size:0x2a5240` (`:132-144`).

### 2.4. XOR: как его сняли

- [файл] `ThetaS.ipynb:98-106` — функция `xor(data, key)`; `:111-150` — класс `Section`, `:141-146` — `xor`.
- [файл] `Theta-key-bit-pattern.ipynb:10-12`: «there is an data-independant algorithm to generated the 4 bytes XOR keys, no cycle or pattern was found while looking at the keys themselves».
- [файл] `Theta-key-bit-pattern.ipynb:48-52`: «From the known text attack we known XOR keys for sections: 1562 keys updated from 0x9b0a0 (1236) to 0x15e2a0 (2797) in ap1_v130.frm.part1; 1551 keys … gy1_v121.frm.part1»; «we know XOR keys are 4 bytes, covering 0x200 bytes sections».
- [файл] `Theta-key-bit-pattern.ipynb:1424-1482` — `change_key('corrected', N, '…')` с пометками источника: `# kt @0x00000830`, `# revcase @0x00002c00`, `# flipbits @0x00006600` и т.п. Пример: строка 1460 `key_manager.change_key('corrected', 1021, 'a4ffcd59') # kt @0x00080220`.
- [файл] `Theta-key-bit-pattern.ipynb:1533-1552` — вывод: `ap1_v130.frm.part2 ... 4714/4714 sections Xor-ed` и аналогичные строки для всех пяти прошивок.
- [файл] `Theta-key-bit-pattern.ipynb:282-700` — набор классов `CyclicalTicker` / `BinaryCyclicalTicker`, которые моделируют генератор ключей (автор подбирает состояния по образцу битов).
- [файл] `Theta-kt-attack.ipynb:105`: «we verified that the same XOR keys generator is used for both version of product».
- [файл] `Theta-kt-attack.ipynb:167`: «## XOR key heuristic based on NULL values»; `:183-202` — выводы `N sections/keys and N distinct keys` по каждой части.

**Что это значит:** ключ 4 байта на секцию 0x200. Ключи получены тремя путями: известный текст (KT-атака), эвристика по нулям и подбор генератора. **Прочитано в файле.**

### 2.5. Known-text attack и low-entropy блоки

- [файл] `Theta-kt-attack.ipynb:226` — «low entropy sections … alternating blocks of 0x380 bytes of 0xff or 0x00».
- `:267-277`: `known_good_start = 0xf98a0`, `supposed_start = 0x9ae00`, `start_blocks_addr` вычисляется шагом `0x380`; `:270` — `# part2 confirms with clear text at 0x9b7e0`; `:277` — `# entropy.png was generated from binwalk`.
- `:316-328` (для gy1): `# 0x0017be00 starts a 0x380 section of 0x00.` (`:316`); `# good decryption in part2` (`:320`); `known_good_start = 0x00185ab0` (`:321`), `supposed_start = 0x0017c000` (`:323`).
- `:350`: «Except at 0x000d4600 +0x200*32 (0x000d8600)».
- `:383-384` (вывод): `1562 keys updated from 0x9b0a0 (1236) to 0x15e2a0 (2797) in ap1_v130.frm.part1`, `1551 keys updated from 0x17c0b0 (3036) to 0x23ddb0 (4586) in gy1_v121.frm.part1`.
- `:502-506`: KT-атака из `m15` на все файлы.
- `ThetaS-firmware-opening.ipynb:22` — `!binwalk ap1_v131.frm`; `:46-47`, `:646-647` — `entropy.png` «was generated from binwalk»; `:705` — `!binwalk firm.xor.1`.

### 2.6. Содержимое part1 (файловая система внутри)

- [файл] `ThetaS-contents.ipynb:719` — `# last file is 0x390c00-> 0x00391ab8 (0xeb8)`.
- `:726` и `:774` — `# start is offseted by 0xa00.`
- `:727` и `:775` — вывод: `%s - %d files - total 0x%x bytes`.
- `:790` — `start = part.HEADER_SIZE + 0x200 + _start`. То есть смещение файла внутри части = `0x800 + 0x200 + start`, что даёт смещение `0xa00`.
- Примеры записей, которые автор вывел из part1 (`ThetaS-contents.ipynb:78-269`, фрагмент):
  - `:78` — `A:/fix/Sys_F.bin  start:00000200 size:00000100`;
  - `:91` — `A:/rosetta/loader.bin  start:0011f200 size:00000204`;
  - `:92-100` — `A:/fix/Hack_F.bin`, `FECL_F.bin`, `AE_F.bin`, `AWB_F.bin` (`start:00120000`), `Sensor_F.bin`, `Proc_F.bin`;
  - `:121-134` — `PwrLi_F.bin`, `PwrAc_F.bin`, `PwrNo_F.bin`, `PwrAd_F.bin`, `PwrPrm_F.bin`, `Button_F.bin`, `Thermo_F.bin`, `USBC_F.bin`, `LEDC_F.bin`, `Accel_F.bin`, `Cmpss_F.bin`.
- **Прочитано:** в part1 есть каталог файлов (`A:/…`) с полями start/size/u2-u4. Назначение `A:` в разделе 1 Pentax (`A:\cmd_dc.txt`) — то же самое имя тома. **[предположение]** это похожая схема логических дисков.

### 2.7. ОС и процессор (что подтверждено, что нет)

- **Подтверждено строкой:** `SOFTUNE REALOS/ARM is REALtime OS for ARM … FUJITSU SEMICONDUCTOR LIMITED 1999` — `ThetaS-contents.ipynb:24`, `ThetaS-firmware-interesting.ipynb:86`. Смещение `0x000eff30` внутри `ap1_v130.frm.part2.unxor.2`. Это распакованный файл, а не RAW.
- **Другой контекст:** `ThetaS-firmware-interesting.ipynb:118-120`: `# Freescale embedded web server`, `#/mqx.html`, `#/mcf51cn128.html`. Автор кладёт их в блок `# strings` без привязки к части прошивки. **[предположение]** MQX и MCF51CN128 — из мира Freescale/NXP (ColdFire); это внешние знания, в файлах не подтверждено. Это значит, что в камере могут быть несколько процессоров или компонентов.
- **Serial shell:** `ThetaS-firmware-interesting.ipynb:133-137`: `# Starting basic xmodem transfer...`, `# there must be some sort of Serial debugging shell`, `# Shell>`, `# ../os/../firm/shell/shell.c`, `# serial_rea_dat(TASK_PORTID, &cPtr, 1)`. Это полезный маркер для поиска консоли.
- **Совпадения, которых нет:** T-Kernel, ITRON, TRON, Milbeaut, Ambarella, Socionext, RTOS, Cortex, MIPS: 0 совпадений по всем ноутбукам (`grep -c`).
- **Fujitsu в верхнем регистре:** 2 совпадения (`ThetaS-contents.ipynb:24`, `ThetaS-firmware-interesting.ipynb:86`). Строчное `Fujitsu` в ноутбуках не найдено.
- **Загрузочный адрес в памяти:** не определён. `0xa00` — это смещение внутри файла (см. 2.6), а не адрес загрузки.
- **Точка входа:** не определена.
- **Метки `ap1`/`gy1`:**
  - `Theta-kt-attack.ipynb:44` и `:102`: «3 for theta m15 and 2 for the theta S»;
  - `Theta-kt-attack.ipynb:156`: `firmwares_parts_m15 = … if "ap1" in fname`; `:157`: `firmwares_parts_s = … if "gy1" in fname`;
  - но `ThetaS-contents.ipynb:24` (ap1_v130) назван «RICOH Theta», а `ThetaS-firmware-opening.ipynb:68` разбирает `ap1_v131.frm` в ноутбуке с именем `ThetaS`.
  - **Конфликт в самом репозитории:** по одним ноутбукам `ap1` — это m15, по другим — S. Какая метка верна, по файлам не решается.
  - Метка `Ricoh M15` есть в `Theta-kt-attack.ipynb:240` и `:275`, метка `Ricoh Theta S` — в `:292` и `:331`.

### 2.8. Ноутбуки и окружение

- [файл] `ThetaS-contents.ipynb:1356-1369` и `Theta-key-bit-pattern.ipynb:2182-2196`: ядро `Python 2` (`python2`). В коде есть `print` без скобок, например `ThetaS-contents.ipynb:727`, `Theta-key-bit-pattern.ipynb:184`.
- `Theta-key-bit-pattern.ipynb:425` — комментарий `#[4] is at 0x000b0000`.
- `Theta-key-bit-pattern.ipynb:91` — `s_valid_slice_1 = slice(1300, 1364) # from ap1/theta m15`.

---

## 3. Приёмы, которые можно перенять (для Z50 и обоих файлов)

Все пункты — **[предположение]** о применимости к Z50; в файлах перечислено только то, что там было сделано.

1. **Опознавание контейнера по сигнатуре и контрольной сумме.** Pentax: `PENTAX XXXXX`, сумма LE u32 mod 2^32 = 0 (`extract_firmware.py:81-84`). Theta: `UNITY FILE V1.10` и заголовок 0x800 с записями по 0x40 байт (`ThetaS.ipynb:156-179`). Для Z50 полезно проверить, есть ли сумма или таблица записей.
2. **Распаковка по блочной структуре.** Pentax: 2-байтный размер big-endian, `0xe000` — блок без сжатия (`extract_firmware.py:33-35`). Такие блоки удобно искать по паттерну «размер + маска».
3. **Поиск текста по смещениям и перевод в виртуальный адрес.** Pentax: `адрес = 0x40000000 + смещение` (`README.md:27`), строки в `strings-main.tsv` (`extract_firmware.py:98-100`). Важно: в сыром сжатом файле строки бесполезны (см. 1.4.1), сначала распаковать.
4. **Таблица команд или функций как карта.** Pentax: `cmd_dc.txt` (346) и `cmd_cc.txt` (79) содержат `имя , адрес` (`extracted\resources\A\`). Таблица задаёт список целей для декомпиляции (`toolsPentaxDecompile.java:20` читает `targets.tsv`). Для Z50: если в прошивке есть таблица «имя → указатель», её можно использовать для быстрого восстановления адресов функций.
5. **Определение базового адреса по таблицам.** Pentax: базовый адрес подтвержден адресами команд и успешной дизассемблировкой (`README.md:55`). Для Z50 — проверить, какие указатели в таблицах попадают в диапазон образа.
6. **Поиск таблицы задач.** Pentax: строки `Task Name / Task ID / Task Priority` (`strings-main.tsv:1366-1369`) и команда `SYS_tskt` (`index.tsv`). Для Z50 — искать такие же строки или структуру «ID + приоритет + состояние».
7. **Поиск точки входа.** В обоих репозиториях не сделано. Предложение: проверить первые слова образа (вектора ARM) и указатели на `main`/инициализацию. В Pentax заголовочные слова (`manifest.json:8-20`) — это структура контейнера, а не вектора.
8. **Known-plaintext XOR.** Theta: известный текст или строка «SOFTUNE REALOS» даёт ключ (`Theta-kt-attack.ipynb:270`, `:320-323`). Для Z50 — искать секции с известным заголовком или строками из ОС.
9. **Энтропия и поиск однородных блоков.** Theta: binwalk entropy и поиск чередующихся блоков `0x00/0xff` размером 0x380 (`Theta-kt-attack.ipynb:226`, `:277`). Pentax: `main-entropy.json` (есть в `reports\`).
10. **Сравнение версий.** Theta: поиск одинаковых секций между v110/v130/v131 (`ThetaS-contents.ipynb:1344` — «find similar files at different offset»; `Theta-kt-attack.ipynb:105`). Pentax: `validation.json` и хэши по частям.
11. **Поиск консоли по строкам.** Theta: `Shell>`, `serial_rea_dat`, `xmodem` (`ThetaS-firmware-interesting.ipynb:133-137`). Pentax: `DEBUG MODE <EN>` (`strings-main.tsv:15911`) и меню 1 (`README.md:158`). Для Z50 — искать одновременно строки консоли и переходы на них.
12. **Файловая система внутри образа.** Theta: part1 содержит каталог `A:/…` с полями start/size (`ThetaS-contents.ipynb:78-134`). Pentax: ресурсы `A:`, `B:`, `E:` (`README.md:49`). Для Z50 — искать записи вида «путь + смещение + размер».
13. **Сверка с эталоном.** Pentax: распаковка сверена побайтно с JavaScript-эталоном (`README.md:51`), SHA-256 исходного файла сохранён (`README.md:34`). Этот приём стоит повторить.

---

## 4. Что не удалось прочитать или проверить

- Прошивки Theta (`.frm`, `parts/`, `unxor/`) в репозитории отсутствуют: в `B\firmwares\` только `keys\`. Числа из выводов ячеек не проверены.
- `strings-original.tsv`: генератор не найден в `tools\` (см. 1.4.1), поэтому его содержимое нельзя считать декодированными строками.
- Ghidra-проект Pentax: `PentaxK1II.gpr` 0 байт. Проект не открывался.
- `analysis\vendor\python\` (Pentax) и `ghidra-release.json` не открывались.
- Файлы `.pkeys` (Theta) не открывались.
- Файл `oss_license\zxing\LICENSE.txt` прочитан только по имени.
- Для Z50 ничего не сравнивалось: по заданию нужно было только описать, что видно в этих двух репозиториях.
- Ни один из двух проектов не даёт прямого названия процессора (кроме «ARM 32-bit» у Pentax). Утверждение о Milbeaut и T-Kernel в этих файлах не подтверждено.
