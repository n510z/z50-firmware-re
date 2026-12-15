# Z50 (C2.60): справочник разработчика — входная точка

Дата: 2026-11-14. Здесь — что где лежит и главные выводы. Подробности по темам — в `docs/`.

Классы доказательств во всех документах: **[К]** видели на камере; **[Q]** исполнено в QEMU на настоящем ядре;
**[U]** исполнено в Unicorn; **[S]** выведено из байтов прошивки; **[Р]** расчёт; **[Г]** гипотеза.
Утверждение без [К] на камере не проверено.

Документы `docs/` — сводка уже записанных материалов проекта. Новых опытов на камере для них не делалось.

## 1. Документы по темам

| Файл | О чём |
|---|---|
| [docs/01-HARDWARE-LIMITS-RU.md](docs/01-HARDWARE-LIMITS-RU.md) | чип, процессоры, карта памяти, блоки, предел кодера, вердикты «можно / нельзя» |
| [docs/02-OPEN-GATE-RU.md](docs/02-OPEN-GATE-RU.md) | тракт записи, история сборок, три предела, пути к большему разрешению |
| [docs/03-LUT-RU.md](docs/03-LUT-RU.md) | четыре пути к своим LUT и порядок работ |
| [docs/04-USB-RU.md](docs/04-USB-RU.md) | ограничения USB, штатные операции, служебный канал, отладчик |
| [docs/05-ARM926-RU.md](docs/05-ARM926-RU.md) | второй процессор: IPCU, команды, события, свой код, состояние геймпада |
| [docs/06-EXTERNAL-SOURCES-RU.md](docs/06-EXTERNAL-SOURCES-RU.md) | что дают исходники M10V, T-Kernel, моды для родственных камер, документы Socionext |
| [docs/07-APPS-AND-FIRMWARE-DEV-RU.md](docs/07-APPS-AND-FIRMWARE-DEV-RU.md) | приложения NKA, правка прошивки, проверки, ловушки |
| [docs/08-HWPROBE-AND-LINUX-RU.md](docs/08-HWPROBE-AND-LINUX-RU.md) | зонд железа HWPROBE (ядра, частота, ОЗУ, кэши), карта памяти из прошивки, оценка Linux |
| [docs/11-LUT-LOG-PLUGINS-RU.md](docs/11-LUT-LOG-PLUGINS-RU.md) | LUT в видео, Log, 10 бит / 4:2:2, каркас расчётных модулей, архитектура автозагрузки с карты |

## 2. Главные выводы

| Вопрос | Ответ |
|---|---|
| Что за чип | заказной Nikon: 2× Cortex-A7 + ARM926, только H.264. Не SC2000/M10V |
| Предел кодера | уровень 5.1: 983 040 макроблоков/с, 36 864 на кадр [Р] |
| Open gate сейчас | 3216×2160, 99,1 % × 99,96 % матрицы, квадратный пиксель [К] |
| Настоящий предел open gate | по кодеру ≈3744×2496 при 24/25p; на деле выше 2160 строк не работала ни одна сборка: держат буферы ISP |
| LUT | 1D — штатным Picture Control уже сейчас; в видео — подменой таблиц ISP (не сделано); 3D на фото — перенос с Z30 |
| USB | только устройство; отладчик читает ОЗУ и регистры в видеорежиме |
| ARM926 | управляется 115 командами `CAM_*` и сокетами через IPCU; свой код ставится в нулевую область ОЗУ |
| Исходники M10V | справочник по ядру и устройству блоков; собрать или запустить на Z50 нельзя |
| Свои программы | работают: файл `A:\SNAKE.NKA`, строка Apps в меню видеорежима |
| Геймпад | находится, связь есть, сопряжение не проходит; S151 ждёт проверки на камере |

## 3. Что где лежит

### 3.1 `Z:\proshivka`

| Папка | Что это | С чего читать |
|---|---|---|
| `emulator` | QEMU-эмулятор Z50, сборщики прошивок S40–S144, USB-отладчик, платформа NKA до S145 | `AGENTS.md`, [`docs/research/APPS-PLATFORM-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/APPS-PLATFORM-RU.md), `docs/research/S1xx-RU.md` |
| `firewere` | реконструкция прошивки в исходники, справочники по ядру | `docs/AI-NAVIGATION-RU.md`, `docs/TKERNEL2-MANUAL-RU.md`, `docs/ARM926-RU.md` |
| `mv10` | чип, внешние исходники, Bluetooth, NES с геймпадом S146–S151 | этот файл |
| `zf-research`, `z50-work` | ранние исследования | [`zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md) |

### 3.2 `mv10`

| Путь | Что |
|---|---|
| [`docs/`](docs/) | справочник по темам (таблица выше) |
| [`REPORT-EXPEED6-HARDWARE-RU.md`](REPORT-EXPEED6-HARDWARE-RU.md) | доказательства по чипу, SYSCONF, стартовый код, сверка с SDK M10V |
| [`GUIDE-NEW-FINDINGS-RU.md`](GUIDE-NEW-FINDINGS-RU.md) | OpenVG, LUT, предел кодера, Linux, приёмы из чужих репозиториев |
| [`ARM926-BT-LAB-RU.md`](ARM926-BT-LAB-RU.md) | стенд ARM926, команды и события Bluetooth, запуск стека |
| [`GAMEPAD-8BITDO-PRO2-RU.md`](GAMEPAD-8BITDO-PRO2-RU.md) | план и разбор стека для геймпада |
| [`apps/README-RU.md`](apps/README-RU.md) | журнал опытов BTSCAN v2–v7 и NES S145–S151 |
| [`apps/nes146/nes/`](apps/nes146/nes/) | исходники NES; [`bt/hidh926.c`](apps/nes146/nes/bt/hidh926.c) — код для ARM926, [`bt/btpad.h`](apps/nes146/nes/bt/btpad.h) — сторона основного процессора |
| `apps/build_*.py`, `apps/test_nes15x.py` | сборка и стенды |
| `apps/out/nesNNN/SNAKE.NKA` | готовые файлы для карты; последняя — `nes151` |
| [`evidence/`](evidence/) | таблицы прерываний, карты команд ARM926, листинги старта; [`camera/`](evidence/camera/) — журналы с камеры; [`scripts/`](evidence/scripts/) — скрипты |
| [`notes/`](notes/) | разборы чужих проектов: T-Kernel, zhaoo/m10v, Pentax и Theta |
| `socionext-docs/` | PDF Socionext и три обзора |
| `sources/` | 33 клона внешних репозиториев |
| [`tools/`](tools/) | мелкие скрипты: SYSCONF, поиск ссылок, сравнение прерываний |

### 3.3 Куда идти по задаче

| Задача | Документ |
|---|---|
| Написать приложение | `docs/07`, затем [`emulator/docs/research/APPS-PLATFORM-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/APPS-PLATFORM-RU.md) |
| Вызвать функцию ядра | [`firewere/docs/TKERNEL2-MANUAL-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL2-MANUAL-RU.md), [`TKERNEL-Z50-SVC-MAP-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL-Z50-SVC-MAP-RU.md) |
| Найти функцию прошивки по назначению | [`firewere/docs/AI-NAVIGATION-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), атлас [`emulator/reports/eg-atlas`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/reports/eg-atlas) |
| Править тракт видео | `docs/02`, [`emulator/docs/research/S125-RESEARCH-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/S125-RESEARCH-RU.md) |
| Снять значения с живой камеры | `docs/04`, [`emulator/tools/z50_usb/INSTRUCTION-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/z50_usb/INSTRUCTION-RU.md) |
| Bluetooth, Wi-Fi, сеть | `docs/05`, [`firewere/docs/ARM926-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/ARM926-RU.md) |
| Перенести мод с Z30 или Z5 | `docs/06` §3, `sources/wonder-lantern-z30/docs/` |
| Понять, возможна ли функция в принципе | `docs/01` §8 |

## 4. Открытые вопросы

| Вопрос | Чем закрыть |
|---|---|
| Сопряжение геймпада | журнал S151 с камеры |
| Open gate выше 2160 строк | путь A из `docs/02` §5 (анаморфный 3840×2160), затем пул кодера |
| Где ISP хранит таблицы цвета, есть ли 3D LUT | трасса регистров в QEMU при смене Picture Control |
| Объём ОЗУ (2 ГБ — гипотеза), линии GIC, свободная память пулов | HWPROBE 2; частота (400 МГц) и число ядер (2) измерены, `docs/08` §7 |
| Можно ли звать OpenVG из приложения | проба в QEMU со своим контекстом EGL |
| Привязка задачи ко второму ядру | проба `assprc` в QEMU |
| Аварийный вход в обновление кнопками | поиск ветки в загрузчике |
| Адреса HDMAC, XDMAC, EXIU в Z50 | сверка с заголовками SDK |
| Сеть из приложения через сокеты ARM926 | проба сервиса 6 при поднятом Wi-Fi |
