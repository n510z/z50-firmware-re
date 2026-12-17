# Реверс-инжиниринг прошивки Nikon Z50: контейнер, XOR-ключи, конвейер модулей, USB-отладка, T-Kernel

[English version](README.md)

<!-- quick-start -->
**RU**  Этот проект документирует устройство пакета обновления Nikon Z50 и разбор его модулей. Начните с проверки того, как программа отличает корректные контейнеры от повреждённых.

**EN**  Explore the Nikon Z50 update package and its modules. Start by testing how the parser distinguishes valid containers from damaged ones.

## Проверка на ПК · Check on your PC

| Русский | English |
|---|---|
| Python 3.12 и NumPy. Тестовые контейнеры создаются на ПК. Файл Nikon и подключение USB не нужны. | Use Python 3.12 and NumPy. Tests use synthetic containers on your PC. No Nikon download or USB connection required. |
| `CONTAINER-PASS` означает, что пройдены 18 тестов. Для разбора реальной прошивки нужен свой пакет Nikon. | `CONTAINER-PASS` confirms 18 tests. To analyse a real firmware package, supply your own Nikon file. |

**Code → Download ZIP** · Распакуйте проект и откройте PowerShell в папке с [reproduce.py](reproduce.py). / Extract the project and open PowerShell in the folder containing [reproduce.py](reproduce.py).

```powershell
py -3.12 -m pip install numpy
py -3.12 -B reproduce.py
```

**RU** · [Контейнер](docs/container-format.ru.md) · [Модули](docs/module-pipeline.ru.md) · [Ghidra](z50-ghidra/README.ru.md)

**EN** · [Container](docs/container-format.md) · [Modules](docs/module-pipeline.md) · [Ghidra](z50-ghidra/README.md)

[Опыты по теме / Related tests (reports in Russian)](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/README.ru.md) · [Все 12 серий / All 12 series](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/README.ru.md)

<!-- /quick-start -->

[Ghidra и индексы функций](z50-ghidra/README.ru.md)

> **[Поддержать проект](https://donatr.ee/zondst/)** · Разработка заняла почти два месяца. Ваша поддержка поможет продолжить исследования Nikon Z50, тестировать новые функции на камере и выпускать обновления.

Справочник по устройству прошивки камеры Nikon Z50 (EXPEED 6, C2.60): как устроен
контейнер прошивки и его XOR-схема, как модуль патчится и пересобирается, как камера
отлаживается по USB-кабелю без перепрошивок и какая ОС работает внутри главного модуля.
К документам прилагаются небольшие инструменты ([`tools/usb/`](tools/usb/), [`tools/container/`](tools/container/),
[`tools/evidence-tools/`](tools/evidence-tools/)), таблицы-доказательства из байтов образа ([`evidence/`](evidence/)),
первичные исследовательские записки ([`docs/references/`](docs/references/)) и фото живых USB-сессий.

**Честная рамка.** Здесь нет исходников Nikon. Реконструированный C — это вывод
декомпиляции, имена функций — исследовательские аннотации. «Расшифровка» контейнера —
это XOR-схема, у которой проверки целостности — CRC16, а не подписи: CRC подтверждает
структуру, а не безопасность установки. Классы доказательности приведены в таблице
(легенда ниже).

> **Безопасность.** Записи в память и вызовы функций по USB разрешены **только в
> видеорежиме** (свойство `D1A6==1`, отладочный гейт `0x158e`/`0x2100`), фото-путь не
> трогается. Не трогать NVRAM, блоки 0x2016/0x2017/0x202c, никаких свипов битрейта
> ≥180 Мбит/с на камере. Рекомендуемая проверка включает побайтный `--selftest`, Unicorn, QEMU и photo-safety. Результаты нужно сверять по отчёту конкретной сборки.

## Статус

- Проверено на камере: приём «голого» модуля по одному module-CRC16; техника
  «дописанные байты + хук»; служебный PTP-канал и отладочные подкоманды FEE0–FEE7
  (чтения RAM/MMIO в видеорежиме, в просмотре — при открытом гейте); загрузчик NKA1
  и приложение на камере; SMP T-Kernel и правило «−6» в нумерации syscall'ов.
- Никогда не тестировалось на камере: новая упаковка Zf/Z5II/Z50II/Z6III/ZR (полезная
  нагрузка не расшифрована), перенос HEVC-кодека или 10-битного режима из Z8/Z9 в Z50,
  запись в MMIO вне белых списков, вывод консольной задачи ядра T-Kernel (куда он
  уходит на Z50 — не проверено).

## Легенда статусов

| Метка | Значение |
|---|---|
| **[CAM]** | подтверждено на физической камере |
| **[QEMU]** | исполнено нативным кодом прошивки в QEMU |
| **[UNI]** | исполнено блоком кода в Unicorn |
| **[STATIC]** | статика: байты образа / декомпилированный C, не исполнялось |
| **[STATIC/QEMU]** | вывод из байт образа, исполнение проверено в QEMU |
| **[HYP]** | гипотеза, непроверено; не подавать как рабочее |
| **[SDK]** | вторая сторона сопоставления — публичные исходники SDK (Socionext m10v) |
| **[EMU]** | только модель: Unicorn / QEMU / стенд |

## Состав репозитория

| Путь | Что это |
|---|---|
| [docs/container-format.ru.md](docs/container-format.ru.md) | Контейнер прошивки EXPEED 6: заголовок, каталог модулей, CRC16-трейлер; статус новой (EXPEED 7) упаковки |
| [docs/xor-and-keys.ru.md](docs/xor-and-keys.ru.md) | XOR-маски T1/T2/T3, восстановление ключей по пробелам, приём модуля только по module-CRC16, работа с прошивками-донорами |
| [docs/module-pipeline.ru.md](docs/module-pipeline.ru.md) | Конвейер «патч → пересборка → проверка» для модулей EG; техника «дописанные байты + хук»; пересборка цепочки сборок |
| [docs/usb-debugging.ru.md](docs/usb-debugging.ru.md) | Служебный PTP-канал 0x94FD/FE/FF, таблица подкоманд, отладочная прошивка FEE0–FEE7, живые чтения RAM/MMIO по кабелю |
| [docs/tkernel-os.ru.md](docs/tkernel-os.ru.md) | ОС внутри модуля EG: SMP T-Kernel, правило «−6» в нумерации syscall'ов, регистратор сервисов, стартовая последовательность |
| [docs/evidence-tables.ru.md](docs/evidence-tables.ru.md) | Путеводитель по таблицам-доказательствам: семейства таблиц, выдержки, что из них следует |
| [docs/references/](docs/references/README.ru.md) | Первичные курированные записки, на которых построены документы выше (рус. оригиналы + англ. переводы) |
| [docs/archive/](docs/archive/README.ru.md) | архив исходных отчётов исследований: дословные русские оригиналы и полные английские переводы (адреса, журналы экспериментов, пробы) |
| [evidence/](evidence/README.ru.md) | 17 текстовых таблиц-доказательств: IRQ, CP15/старт EG, IPCU и Bluetooth-стек ядра ARM926, EGL/OpenVG, общие идентификаторы с SDK m10v |
| [evidence/camera/](evidence/camera/) · [описание](evidence/README.ru.md) | 40 журналов живых сессий на камере: HWPROBE, btscan v2–v7, NES S146–S150, LUTLAB, SAPP-RESUME r1–r13, SAPP-FILELOG |
| [evidence/zf/](evidence/zf/) · [описание](evidence/README.ru.md) | 17 текстовых файлов данных этапов исследования Zf (выходы скриптов [`tools/zf-research/`](tools/zf-research/)) |
| [tools/usb/](tools/usb/) · [описание](tools/README.ru.md) | Хостовый PTP/WPD-транспорт и отладчик ([`z50_ptp.py`](tools/usb/z50_ptp.py), [`z50_debug.py`](tools/usb/z50_debug.py), [`z50_probe.py`](tools/usb/z50_probe.py), [`z50_record_test.py`](tools/usb/z50_record_test.py), [`z50_firmware_identity.py`](tools/usb/z50_firmware_identity.py)) |
| [tools/container/](tools/container/) · [описание](tools/README.ru.md) | Скрипты анализа контейнера и прошивок-доноров ([`analyze_donors.py`](tools/container/analyze_donors.py), [`chain_rebuild.py`](tools/container/chain_rebuild.py), …) |
| [tools/evidence-tools/](tools/evidence-tools/README.ru.md) | Скрипты, которыми получены таблицы [`evidence/`](evidence/) (дизассемблировка диапазонов, скан BL/BLX, SYSCONF, сравнение IRQ с DTS, PDF) |
| [tools/fwpatch/](tools/fwpatch/README.ru.md) | 29 строителей изменённых модулей и SAPP-образов серии S147–S156 поверх собственного расшифрованного стока владельца; образы прошивки не входят |
| [tools/zf-research/](tools/zf-research/README.ru.md) | 35 скриптов этапов исследования прошивки Zf (stage2…stage11); отчёты — [docs/references/ZF-*](docs/references/README.ru.md) |
| [tools/nikon-fw-key-tool/](tools/nikon-fw-key-tool/README.ru.md) | Дословные копии пяти файлов стороннего проекта (GPL-3.0): извлечение ключей, расшифровка, пересборка, решение дайджеста ([docs/xor-and-keys.ru.md](docs/xor-and-keys.ru.md), [docs/container-format.ru.md](docs/container-format.ru.md)) |
| [tools/research-scripts/](tools/research-scripts/README.ru.md) | 24 разовых исследовательских скрипта: SAPPSTP-серия, дизассемблеры EG, эмуляция EX-MCU EX1630, разбор DSC BootLoader |
| [`images/usb-live/`](images/usb-live/) | Фото живых USB-отладочных сессий (встроены в [docs/usb-debugging.ru.md, §5](docs/usb-debugging.ru.md#5-фото-живых-сессий)) |

**Ghidra, индексы и символы — в соседнем репозитории
[z50-ghidra](z50-ghidra/README.ru.md).** Туда перенесены: установка Ghidra 12.2
headless (`docs/ghidra-setup`), методика «как всё искалось» (`docs/how-it-was-found`),
конвейер headless-экспорта/импорта (`tools/ghidra/`), полный индекс декомпилята EG
C2.60 ([`index/INDEX.csv`](z50-ghidra/index/INDEX.csv), 51 615 строк) и карты символов ([`symbols/`](z50-ghidra/symbols/), включая
рукотворную карту верифицированных адресов [`verified.json`](z50-ghidra/symbols/verified.json) и таблицы svc T-Kernel).

## Весь конвейер одним абзацем

1. **Расшифровать.** Восстановить три 256-байтные XOR-таблицы (T1/T2/T3) по
   константному заполнению пробелами на четырёх стоковых образах или взять
   опубликованные универсальные таблицы. Тело расшифровывается построчным XOR
   на 256-байтные секторы; каталог модулей, CRC16 каждого модуля и CRC16 пакета
   валидируют результат ([`docs/xor-and-keys.ru.md`](docs/xor-and-keys.ru.md)).
2. **Декомпилировать.** Ghidra headless по расшифрованному модулю EG
   (класс `ARM:LE:32:v7`, база `0x10020000`, ~47 тыс. функций) — рецепт установки,
   конвейер экспорта и серверный прогон описаны в соседнем репозитории
   [z50-ghidra](z50-ghidra/README.ru.md).
3. **Проиндексировать.** Выгрузка превращается в обозримое дерево плюс [`INDEX.csv`](z50-ghidra/index/INDEX.csv)
   (тоже [z50-ghidra](z50-ghidra/README.ru.md), [`index/INDEX.csv`](z50-ghidra/index/INDEX.csv)). Адреса ищутся
   в индексе — дерево декомпилята из 47 тыс. файлов греппать не нужно.
4. **Аннотировать.** Проверять кандидатов статически (байты, svc-коды, цепочки
   строк/xref'ов), затем в Unicorn, затем в QEMU, затем на камере. Каждому адресу —
   класс доказательности в карте символов
   [`../z50-ghidra/symbols/verified.json`](z50-ghidra/symbols/verified.json).
5. **Патчить.** Править байты модуля по смещениям внутри модуля, пересчитать два
   CRC16, сохранить длину модуля, назвать пакет как Nikon — камера принимает модуль
   по одному module-CRC16 ([`docs/module-pipeline.ru.md`](docs/module-pipeline.ru.md)).
6. **Отлаживать живьём.** Один раз прошить отладочную сборку; дальше читать RAM/MMIO
   по штатному USB PTP-каналу (или подкомандам FEE0–FEE7), пока камера работает
   ([`docs/usb-debugging.ru.md`](docs/usb-debugging.ru.md)).

Кадры живых USB-сессий — снимки, сделанные **самой камерой** (штатные номера
DSC_nnnn), пока по кабелю шли FEE-чтения: съёмка и запись файлов идут одновременно
с удалённым чтением RAM/MMIO.

| Живая сессия | Кольцевой буфер 40 | Рабочая сессия C2B |
|---|---|---|
| ![Живая USB-сессия: тёмная комната в оранжевом свете, снято самой камерой во время FEE-чтений по кабелю](images/usb-live/live-DSC0225.jpg)<br>*Кадр DSC_0225 [CAM]: тёмная комната в оранжевом свете — камера жива и пишет файлы, пока по кабелю идут FEE-чтения.* | ![Сессия с кольцевым буфером 40: очки на столе при нормальном освещении, очки в расфокусе на переднем плане](images/usb-live/ring40-DSC0239.jpg)<br>*Кадр DSC_0239 [CAM]: сюжет «очки на столе» при нормальном освещении, очки в расфокусе на переднем плане, резкость на дальнем плане.* | ![Сессия C2B: интерьер комнаты, справа у шкафа штатив с закреплённой камерой](images/usb-live/c2b-live-DSC0261.jpg)<br>*Кадр DSC_0261 [CAM]: тот же сюжет; справа у шкафа — штатив с закреплённой камерой, съём и удалённые чтения идут параллельно.* |

Полный ряд кадров живых сессий — в [docs/usb-debugging.ru.md](docs/usb-debugging.ru.md) (раздел 5).

## Связанные репозитории

| Репозиторий | Тема |
|---|---|
| [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.ru.md) | патчи открытого гейта (4K full-width) |
| [z50-linux](https://github.com/n510z/z50-linux/blob/main/README.ru.md) | Linux на SoC камеры |
| [z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.ru.md) | нативная модель QEMU |
| [z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.ru.md) | спасательный канал SAPP |
| [z50-ghidra](z50-ghidra/README.ru.md) | Ghidra: декомпиляция, индексы, символы |
| [z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.ru.md) | платформа NKA-приложений (документация [`z50_console.py`](mv10-workspace/apps/usb/z50_console.py)) |
| [z50-h264-codec](https://github.com/n510z/z50-h264-codec/blob/main/README.ru.md) | реверс видеокодировщика |
| [z50-cpu-perf](https://github.com/n510z/z50-cpu-perf/blob/main/README.ru.md) | факты о CPU и производительности |
| [nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.ru.md) | обзор GitHub-сцены |
| [z50-firmware-reconstruction](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.ru.md) | реконструкция модуля EG на читаемом C, карта символов, образ EG-RECON |

## Благодарности (чужая работа, на которой всё построено)

- **WonderLantern/nikon-fw-key-tool** — восстановление XOR-таблиц, расшифровка/пересборка
  с корректными CRC; пять файлов проекта скопированы в [`tools/nikon-fw-key-tool/`](tools/nikon-fw-key-tool/)
  дословно (GPL-3.0, текст лицензии лежит там же).
- **11ly322/nextz5-fw** — аппаратно доказано: digest контейнера обходится, «голый» модуль
  принимается по одному module-CRC16; маски T1/T2/T3 универсальны для Z5/Z6/Z7II/Z50/Z6II/Z8.
- **XinmiaoZhao/NikonFirmwarePatch** — анатомия патчей Z8 open-gate/N-RAW (локальный клон
  изучен; здесь не распространяется).
- **Origami-Forever/nikon-z50-3x3-grid** — независимый data-only патч для нашей Z50 C2.60,
  размер EG-модуля которого совпадает с нашей пересборкой байт-в-байт.
- **summershrimp/NikonUnlock**, **Ekrynox/Nikon-Ekrynox-SDK** — MIT-лицензированные образцы
  WPD/PTP-транспорта, по которым написан наш собственный [`tools/usb/z50_ptp.py`](tools/usb/z50_ptp.py).
- **tonyisgd/nikon-zf-firmware-probe** — отрицательный результат по новой (EXPEED 7) упаковке.

## Лицензия и права

Репозиторий публикуется под свободной лицензией **GNU GPL v3.0 или новее**
(`GPL-3.0-or-later`); текст лицензии — файл [LICENSE](LICENSE) в корне репозитория.
Лицензия покрывает собственные материалы: документацию, таблицы-доказательства,
собственные сценарии и патчи пересборки. Файлы без собственного SPDX-заголовка
покрыты лицензией репозитория.

- Четырнадцать собственных файлов несут SPDX-заголовок `GPL-3.0-or-later` (заголовки
  сохранены без изменений): [`tools/usb/z50_debug.py`](tools/usb/z50_debug.py), [`z50_ptp.py`](tools/usb/z50_ptp.py), [`z50_probe.py`](tools/usb/z50_probe.py),
  [`z50_record_test.py`](tools/usb/z50_record_test.py) и десять файлов [`tools/fwpatch/`](tools/fwpatch/): `build_log155.py`, `build_log156.py`,
  `build_rmt152.py`, `build_rmt153.py`, `build_s149.py`, `build_usbwrite.py`, `log155.c`,
  `log156.c`, `rmt152.c`, `rmt153.c`; заголовок совпадает с лицензией репозитория.

Файлы, несущие другую лицензию, сохраняют её и не переквалифицируются:

| Файлы | Лицензия | Происхождение |
| --- | --- | --- |
| [`tools/nikon-fw-key-tool/`](tools/nikon-fw-key-tool/) — пять дословных копий файлов стороннего проекта (рядом лежит текст лицензии upstream, `LICENSE`) | GPL-3.0 | **WonderLantern/nikon-fw-key-tool** |

- Образцы MIT `NikonUnlock` и `Nikon-Ekrynox-SDK` сюда не копируются (по ним
  написан собственный транспорт); остальные сторонние проекты — по ссылкам в
  разделе благодарностей.
- Образы прошивок Nikon в репозиторий не попадают никогда.
- Кадры и иллюстрации исследования (включая кадры, на которых виден интерьер комнаты)
  опубликованы под лицензией репозитория по решению сопровождающих проекта от 2026-12-06.

При повторном использовании материалов необходимо указывать этот репозиторий,
а также оригинальные репозитории и проекты, перечисленные в разделе
«Благодарности (чужая работа, на которой всё построено)».

## Первоисточники

Материалы собраны из локальной рабочей среды; ниже её исходные пути для сверки:

- workspace: [Реконструкция EG](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.ru.md) — дерево декомпилята (`firmware\auto`, 47 тыс.
  файлов), карты символов, тулинг; `firmware\INDEX.csv` теперь лежит в z50-ghidra как
  [`index/INDEX.csv`](z50-ghidra/index/INDEX.csv).
- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — стоковые образы и инструмент пересборки цепочки;
  клон `nikon-fw-key-tool`.
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — исследование прошивок-доноров (распакованные
  каталоги Z6/Z8/Z9, отчёты по этапам — оригиналы `docs/references/ZF-*`).
- workspace: [`emulator`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16) — модель QEMU, движок отладочных сборок,
  исследовательские записки (`docs\research\` — оригинал `docs/references/PTP-DEBUGGER`);
- workspace: [`mv10`](mv10-workspace/) — таблицы-доказательства (`evidence\` — оригиналы
  [`evidence/`](evidence/)), скрипты их получения (`tools\` — оригиналы [`tools/evidence-tools/`](tools/evidence-tools/))
  и материалы Socionext (`socionext-docs\`) для сопоставлений (ноябрь 2026).
- workspace: [`git/src/tools`](tools/usb/) — USB-инструменты (оригиналы [`tools/usb/`](tools/usb/)),
  серверные рецепты Ghidra (теперь в z50-ghidra), исходники NKA-приложений.

## Обновление 16.12.2026

Что добавлено после 07.12 и где лежит — [UPDATE-2026-12-16.ru.md](UPDATE-2026-12-16.ru.md). Сводка по всей коллекции — [../GAPS-AUDIT.ru.md](https://github.com/n510z/z50-open-gate/blob/main/collection/GAPS-AUDIT.ru.md).

## Инструкции и каталог документов (16.12.2026)

[DOCS-INDEX.ru.md](DOCS-INDEX.ru.md) — документы mv10 по темам; сборка прошивки — [../z50-sd-mods/FIRMWARE-BUILD.ru.md](https://github.com/n510z/z50-sd-mods/blob/main/FIRMWARE-BUILD.ru.md).
