> Обновление 2026-11-22: r39 загрузился; USB всё ещё не работает. Результаты, исправления прежних выводов и r40 — в [документе 42](42-USB-R39-RESULT-R40-RU.md).

# 40. Sony ZV-E10 как ключ к USB Z50, обзор репозиториев ZV-E10 и что из них взять

Дата: 2026-11-22. После провала r29c, r30, r31 (код 43). Источники скачаны в
`mv10/sources/zve10-2026-11-22/` (12 репозиториев, zip веток по умолчанию) и
`mv10/sources/sony-zve10-gpl-2.02/` (GPL-ядро Sony ZV-E10 2.02, 3.0.27, с сервера Sony
`prodgpl.blob.core.windows.net/download/DI/ZV-E10_Ver.2.02/linux-kernel.tar.gz`; распакованы только USB-части).

## 1. Главное: у Sony CXD90045 тот же USB-блок, что у Z50

| Что | Sony ZV-E10 / A6400 (CXD90045) | Z50 (EXPEED 6) |
|---|---|---|
| DWC3 | 0xF0200000, GSNPSID 0x5533290A | 0x2AA00000, 0x5533290A |
| GHWPARAMS1 | 0x0160C93B | 0x0160C93B (бит в бит) |
| ADDITIONAL PCNTL1 (база+0x20000) | TXVREFTUNE=3 → 0x403 | 0x2AA20000 = 0x403 |
| ADPADDR/ADPDATA (база+0x31080) | 0x1026 / 1 | 0x2AA31080 = 0x1026 / 1 |
| GUSB3PIPECTL | 0x11080002 | 0x11080002 |
| Сбросы линка/PHY | CLKRST_3 IPRESET2_SET бит 9 (ARESETN), бит 10 (PHY) | 0x2B100000 = 0x100 → 1 мс → 0x101 (EG FUN_103697CA) |
| **Клок AXI-мастера DWC3** | **CLKRST_3 IPCLKEN1_SET бит 14 (USB30DRD_ACLK)** | **в USB-коде EG нет** → только при загрузке |

Драйвер Sony: `sony-zve10-gpl-2.02/src/linux-kernel/drivers/usb/f_usb/usb_otg.c:304-327` (Socionext/Fujitsu
FUSB, тот же IP, что f_usb30dr у Z50). Порядок: REFCLK (OTG+0x100 бит 16, только SS) → IPRESET2 бит 9 →
IPCLKEN1 бит 14 → PCNTL1 → IPRESET2 бит 10 → 20 мс → GUSB3PIPECTL → ADPADDR/ADPDATA.
Рабочий bare-metal аналог (поднимает USB из состояния после boot ROM и перечисляется на ПК):
`cokeenet_zve10-qemu/.../fastboot/stage1/src/{usb_phy.c,dwc3.c}`.

Вывод: у нас мёртва ровно та часть DWC3, что работает на ACLK (BMU: GEVNTADR, DEPCMDPAR, GTXTHRCFG,
GDBGBMU), а линк на клоке PHY жив. Клок/сброс AXI под SAPP не включён.

## 2. Где у Z50 этот клок: 0x04281038–4C

Это слова «включение клока / выпуск из сброса» IP-блоков с алиасами SET (+0x100) и CLR (+0x200), как
CLKRST у Sony (не пины GPIO, как считалось раньше). Драйверы EG дёргают свои биты через
`gpio_power_bits` 0x101D9250 (CLR) / 0x101D9288 (SET), desc = (индекс слова << 16) | бит; таблица алиасов
RAM 0xC1806D14 из 0x11D14328. Карта вызовов: `scratchpad scan_clkrst.py` (список ~200 мест: дисплей, TG,
app-a/b/c, kernel-a/b, svc-b). **Из USB-модулей EG (0x10336000–0x10378000) вызовов нет.**

Сток / SAPP: 0x38 0x00860B00/0, 0x3C 0x0F070052/0, 0x40 0xDD900900/0x800, 0x44 0xB03DB08A/0x00200000,
0x48 0x80/0, 0x4C 0x300BBBBB/0. Биты, которые есть в стоке и не переключаются ни одним драйвером
(их ставит один раз 0x10053884 при загрузке): 0x3C 0x0F070000, 0x40 0xCC900100, 0x44 0xA019A000,
0x4C 0x20080A0B. r27 упал, когда поставил все загрузочные биты разом (включая биты TG/дисплея).

## 3. Проба r32 (на карте E:)

`out/linux-r32`: ядро/DTB r29c (rampd=0, pgdump=1); загрузчик `--eg-clkrst`: PLL, домен 2/3 (как r28/r29c,
когда линк видел SOF), затем через SET-алиасы только четыре маски выше, по слову на отметку
(0xB6, 0xC1–0xC4), 20 мс, 0xA7. Домен 6/7 (r30) и CLKSTOP (r31) убраны: в r30/r31 DSTS ни разу не увидел
SOF (0x920001, линк «отключён»), в r29c видел. Тест `sapp/test_r32_clkrst.py`.

Чтение: застряло на 0xC1..0xC4 → это слово уронило карту, дальше делить по битам; `RAM ALIVE` /
GEVNTADR держит → причина найдена, дальше g_serial; иначе сравнить GDBGBMU и 0x04281038–4C со стоком.

## 4. Обзор репозиториев (GitHub, поиск «Sony ZV-E10», стр. 1–3, 28 шт.)

Скачаны (полезные технически):

| Репозиторий | Что | Польза для нас |
|---|---|---|
| cokeenet/zve10-qemu | QEMU ZV-E10, BootROM-serial → bare-metal fastboot (DWC3 с нуля), порт меню | **USB-подъём (выше)**; QEMU-приёмы: fake-gles (`display/fake-gles`, программный framebuffer по ioctl GPE), карта загрузки, eMMC-спасение |
| dino2048/zv-e10-toolkit | то же fastboot stage1/stage2 + Linux-сервис, дамп BootROM | дубль USB-кода; дисциплина бэкапов/верификации |
| ivica00/bionz-x-research | эмулятор BIONZ X (QEMU+Unicorn), модель DWC3 `qemu-a6400/qemu-overlay/hw/usb/cxd90045_dwc3.c`, UVC/PTP | модель DWC3 2.90a под QEMU Z50 (виртуальный хост через сокет), `reports/a6400_hw_dump.txt` |
| chocotan/zve10-qemu, Markus-web/zve10-qemu-emulator | запуск родного AP, вывод родного меню 640×480 программной отрисовкой | приём для нашего эмулятора: перехват `notifyDraw/drawFramebuffer` вместо модели дисплея |
| nolan2628/ZVE10-Astra-Public | перенос UI нового поколения, QEMU, AI-skills | методика переноса символов/релокаций между поколениями |
| qn06142/zv-e10-re | UVC/RAW по USB, open gate (не подтверждён железом), OSAL/UIPC | open gate: только теория (тесты остановлены, подтверждены лишь цветные полосы); нашему S131 ничего не добавляет |
| nolan2628/Sony-ZVE-10-Camtool, XiaoQAQ10086, jaluma, dino2048/5GHz, ye-rm (индекс) | сервис-режим, бэкап-свойства, 5 ГГц, языки | шаблоны «ворот»/бэкапов для инсталлятора; к USB/эмулятору прямо не относятся |

Не скачивались (не по теме): Android-пульты, фотобудки, сайты, OBS/Slack-утилиты, xrecord, vibegrade,
creators-app-patcher, tether-studio.

## 5. Что дальше

1. Результат r32. Если USB оживёт — оставить в загрузчике только нужные биты (бисекция по 4 словам).
2. Для эмулятора: взять модель `cxd90045_dwc3.c` как основу DWC3 в [`emulator/emulator/qemu`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/emulator/qemu).
