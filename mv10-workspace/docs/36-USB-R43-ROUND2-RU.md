# 36. USB «код 43» — раунд 2: почему r25 не сработал, розетт-камень M10V и план r27/r28

Дата: 2026-11-22/23. Исследование после провала r25 (сброс RAM_PD 0x04281058/5C в 0 не оживил RAM-слайс DWC3).
4 агента: полная трасса EG (`round2/trace`), механизмы родственников (`round2/interconnect`), Hasselblad/SJCAM-репо
(`round2/repos`, отчёт `sources/GITHUB-HASSELBLAD-SJCAM-2026-11-22-RU.md`), план Б (`round2/planb`, техсправочник
`planb/udc_reference.md`). Тулбокс реверса — отдельный док 37. Прошлое досье — док 35.
Метки: [S] статика/дизасм, [К] камера/дампы, [В] внешний, [Г] гипотеза, **[НОВОЕ]** — раунд 2.

## 0. Резюме (6 пунктов)

1. **r25 чистил НЕ ТЕ слова.** Полный дамп 0x04281000-0xFF: **+0x40=0xDD900900, +0x44=0xB03DB08A (bit7=1!),
   +0x48=0x00000080 (= ровно USB30_RAM_PD 0x80 вендорского dwc3-sn.c!), +0x4C=0x300BBBBB** — а 0x04281058/5C
   и так были 0 [К]. RAM_PD Z50-кандидаты = **0x04281044 (USB30 bit7, USB2 bit6) и 0x04281048 (0x80)**.
   Вендорский порядок: glue CKCTL → RFC_CTL → RCTL → **RAM_PD &= ~0x80** [S/В].
2. **PLL-фикс НИ РАЗУ не применялся на железе**: все прогоны r22-r25 «pll_fix 0» [К]; бит 4 статуса 0x0426A000 —
   read-only индикатор (0x1F при сток-PLL 0x153B0803, 0xF при HWBOOT-PLL 0x15080803), писателей нет (sweep
   EG/HWBOOT/ARM926/EX MCU) — **датчик, не выключатель** [S].
3. **Пропущенная EG-клок-инициализация найдена целиком**: функция **0x10053074** (init-таблица 0x10020378;
   у нас не выполнялась ни разу): GPIO-тени 0x04281138-4C, снятие битов 1,2,3,16,17 в 0x04281028 (SAPP
   0x310041DE vs сток 0x31004110), **спин на счётчике 0x04266008 (4800 тиков)**, серия 0x04281000-14,
   CLKSTOP 0x04280078-88, mailbox 0x04287000 arg 0/1/3 [S, Unicorn-эмуляция].
4. **РОЗЕТТ-КАМЕНЬ: `sources/m10v_ca7_rtos/.../MILB_API/MILB_Header/`** — полный регистровый хедер M10V:
   EXSTOP (RAM_PD +0x40: USB2=b6/USB3=b7, USB2-подблок +0x200: CKCTL/RCTL/ANPD/HFSEL/FSEL/IDVBUSCTL,
   USB3-подблок +0x280, DEBRSTX +0x10: USB VBUS/ID биты, SIGMON/DEBEN) + CHIPTOP (CLKSEL/PLLCNT/CLKSTOP1-14/
   PERSEL/PDR) + **disp (osd_*, mipi.h) и ISP jds*-макросы** = недостающие LCD-хедеры [НОВОЕ].
5. **Второй USB2-контроллер (UDC) существует**: глюе доказано в EG (ресурс 0xE8 = таблица пар регистров
   0x04281138-14C / 0x04281238-24C = USB2_HDMAC1/2, DMAFSM1/2 по m10v-карте); ядро-кандидат **0x2AA31000**
   (pg-dump6: MODE +0x4=0x2A device-конфиг, INTEN +0x8=0x08030300); у GR III тот же блок реально работает
   (CONFIG_USB_GADGET_SN_LAP=y, sn_usb20_udc.c) [S/В]. Запасной путь Б2.
6. **RAM-слайс DWC3 = BMU-домен**: GHWPARAMS7=0x0485054E → RAM1=1358+RAM2=1157 слов ≈10 КБ — RAM
   AXI Bus-Master Unit'а; мёртвы все адреса/пороги DMA. **Дебаг-порт читается**: GDBGBMU 0xC16C=0x20300000,
   GDBGLSPMUX 0xC170, GDBGLSP 0xC174=0x30000001 → тест «индекс→данные» различит «RAM мертва» vs «RAM жива,
   но мост закрыт» [S/В].

## 1. Почему r25 не сработал — ревизия

1. **RAM_PD-слова не те** (см. §0.1): r25 писал 0 в 0x04281058/5C, которые уже были 0; настоящие
   RAM_PD-подобные слова — 0x04281040-0x4C [К, dump-1/gpio_04281_full.bin].
2. **PLL так и остался HWBOOT-овским** (0x15080803) во всех прогонах — r26-шаг A это первый настоящий тест [К].
3. **Полный EG-USB3 replay в r25 НЕ выполнялся** (только r12+RAM_PD+reset-release) [К, run25 KERNLOG].
4. **Клок-инит 0x10053074 не выполнялся никогда** (39 записей; под SAPP в 0x04281028 висят лишние биты
   1,2,3,16,17) [S].
5. Домены EG: таблица 9 доменов в статике VA **0x11D14298** → RAM 0xC1806C84 (0x04281028 биты 2/5/4/6/8/10;
   0x0428102C биты 0/4-6; 0x04281030 bit0; мостовые **0x04281048 биты 20/24**); USB = домен id=2 через
   resource_get(0xE8) → FUN_101d91da(res,7,0x11) [S]. «Клоки через RTOS-mailbox» — ОТВЕРГНУТО для семейства
   (mb86s7x-only; IPCU ARM926 = только BT-команды; stubby гейтит CLKSTOPC/CLKSTOPS напрямую) [S/В].

## 2. Розетт-камень: Z50-блоки ↔ M10V-хедер (m10v_ca7_rtos MILB_API)

| Z50 | M10V-хедер | Семантика |
|---|---|---|
| 0x04281000-страница | EXSTOP 0x1B110000 (_jmlexs.h) | RAM_PD +0x40: **USB2=b6, USB3=b7** (1=power-down; Z50-аналоги: +0x44/+0x48!), USB2-подблок +0x200 (CKCTL b0 HDC/b8 HO_HCLKEN, RCTL, **ANPD 0x208**, HFSEL, FSEL, IDVBUSCTL 0x230), USB3-подблок +0x280, SOFTRESET2=**DEBRSTX** +0x10 (USB2VBUS b5/USB2ID b6/USB3VBUS b7/USB3ID b8), SIGMON 0x18, DEBEN 0x1C |
| 0x04280000-блок | CHIPTOP 0x1D020000 (_chiptop.h) | CLKSTOP1-14 (0x54-0x88; у Z50 0x78-0x88), CLKSEL-делители, **PERSEL pinmux + PDR/DDR** (Z50 0x04280030/34/38/3C/40/44), CRSWR/CRRRS/CRRSM |
| 0x2AA31000-кандидат | usb2m9m UDC (sc2000.dtsi 0x1b050000) | MODE +0x4 (0x2A=DEV_EN|ADDR_LD_MODE), INTEN +0x8, CONF, EPCMD, DEVC, OTGC, EPCTRL, EPCONF, EPCOUNT (карта в planb/udc_reference.md) |
| LCD-блок | disp (osd_*, mipi.h) + **jds*-ISP-макросы (jdspro/r2y/shdr/ltm/iip/jp7/disp3a/cnr)** | недостающие «jdsdisp»-хедеры для LCD-задачи найдены |

⚠️ Расхождение бита USB: m8m-код Linux b5 vs M10V-хедер b6/b7 — **сверить S70L-дампом стока до/после включения
USB** (закрыть и вопрос раскладки, и битов).

## 3. Рецепт r27 (объединённый)

В z50_usb_bringup до of_platform_populate (точки: z50-stages.c:945-1064):
```
1. PLL: [0x04264000]=0x21; [0x04264020]=0x153B0803; пауза 100 мс; читать назад (проба 0x0426A000 → ожидание 0x1F)
2. Пробы: счётчик 0x04266008 дважды с 100 мс (дельта); 0x04268000+0 (сток 1); 0x04266000+0/+C (сток 3/1)
3. Клок-инит 0x10053074 (порядок Unicorn-эмуляции):
   GPIO-тени 0x04281138-4C (6 слов из таблицы ресурса 0xE8)
   [0x04281028] &= 0xFFFCFFFD; &= ~4; СПИН-ОЖИДАНИЕ счётчика 0x04266008 (4800 тиков → в Linux: чтение
   с таймаутом и печатью дельты, не вешать ядро); &= ~8
   [0x04281000]=0x00508880; [+0x04]=0x80808888; [+0x08]=0x80300000; [+0x0C]=0x00008008; [+0x10]=0xB0100010;
   [+0x14]=0x00980009; [+0x24]=1
   CLKSTOP: [+0x04280078]=0x73FFFFFF; [+0x7C]=0xFFFFFFFF; [+0x80]=0x01FFC1FF; [+0x84]=0x31FFFFFF; [+0x88]=0x000004EE
   mailbox 0x04287000: arg 0, 1, 3 (протокол [+0x10]=0xA1; ждать [+0x04]&1; [+0x04]=1)
4. RAM_PD по вендорскому порядку dwc3-sn (Б1, ГЛАВНОЕ):
   glue CKCTL: [0x2AA20000] = (v&~0xF)|3 (=0x403); RFC_CTL [+0x10]=1; RCTL [+0x04]=0x101
   [0x04281044] &= ~0xC0   // USB30 bit7 + USB2 bit6
   [0x04281048] &= ~0x80   // второй USB30-кандидат
   (вариант: [+0x4C] &= ~0x80; по результату расширить карту)
   udelay(1..1000)
5. [0x04281020]=0x90000; PRTCAPDIR=DEVICE ([0x2AA0C110]=(v&~0x3000)|0x2000); DCTL.CSFTRST + полл
6. EG-USB3 replay (tmp/usb43-fix-2026-11-21/dwc3/eg-usb3-replay-r25.md) + r26-шаги (GCTL/DCTL-ресеты,
   RAMCLKSEL=1/2 тест) — по результатам r26
7. Диагностика: RAM-тест 0x2AA10040←0x5A5AA5A5; GEVNTADR 0xC400←0xA0001000;
   НОВОЕ: GDB-порт — GDBGLSPMUX 0xC170 ← индексы 0..15, читать GDBGLSP 0xC174 (меняется = RAM жива);
   дампы 0x2AA20000-3FFFF (кабель в/вне — OTGSTS +0x310 bit10 VBUS_VLD), 0x2AA10000-страница,
   0x19000000-FFFF (GPV), 0x1D021000 (CCU-проба одним чтением), 0x04266000/8000, 0x2B100040-FF
```
Критерии: (1) 0x2AA10040 держит; (2) GEVNTADR держит; (3) GEVNTCOUNT>0; (4) дескриптор уходит (COM-порт).
Каждый шаг — с RAM-тестом в журнале (бисекция по шагам 3-5 при успехе/провале).

## 4. План Б/В (если r27 не оживит)

| # | Путь | Что делать | Оценка |
|---|---|---|---|
| Б2 | **Второй UDC 0x2AA31000** | r28-пробы: полный дамп 0x2AA20000-3FFFF (кабель в/вне; OTGSTS bit10 VBUS_VLD = smoking gun); SRAM-тест base+0x8100 (EP SRAM 8K держится только у живого UDC); CONF bit2 SOFT_RESET self-clearing; потом драйвер: port sn_usb20_udc.c (bulk-минимум EP0+1 bulk), init = mlb01_udc2_reset (reset-exstop.c): ANPD=0, CKCTL=1, RCTL=1, HDMAC1/2=0x300, IDVBUSCTL=0x01000000, RAM_PD&=~bit6, LMODSET=4, RCTL|=0x100 + EXS-клоки | средняя; глюе уже доказано в EG |
| В1 | EG-resume + мост | SAPP стартует EG-резюме, EG поднимает USB штатно, Linux как со-процессор | высокая работоспособность, компромисс архитектуры |
| В2 | Штатный PTP/MTP + co-процессор | PTP уже работает в стоке; MTP-мост в наш Linux через RAM/DMA-раздел | 1-2 нед |
| — | RIb/GPV-алиасы | в EG ноль следов («usb30regs» строки — от WiFi/BT-модуля); эмпирическая проверка только дампом 0x19xxxxxx в r27 | снято со счётчиков статикой |
| — | FX3-путь (Hasselblad X1D) | внешний USB-чип — архитектурный ответ «мёртвой» RAM; для Z50 не вариант без железа | справочно |

## 5. Дерево решений по результатам r26/r27

- **r26 (уже на карте)**: TG-проба 0x04294000 на 190 с читается+пишется → RAM_PD-механизм работает, USB-бита
  нет в 0x58/5C → r27-шаг 4 (0x04281044/48) становится главным. Журнал оборвался на TG → RAM_PD не работает
  вообще → след уходит на клок-инит 0x10053074 + EXS-клоки родичей.
- **r27**: PLL+клок-инит+RAM_PD 0x44/48+EG-USB3-replay. Если RAM-тест жив → идти по бисекции (какой шаг
  оживил). Если мёртв → GDB-порт покажет «RAM мертва vs мост закрыт»; дальше Б2 (UDC) или В1/В2.
- 0x0426A000 после правильного PLL = 0x1F ожидается; если 0xF при правильном PLL — под-клоковый домен не
  оживлён (счётчик 0x04266008 тоже мёртв?) → след на PLL-каналы (биты 16/17/20/21) либо клок-инит.

## 6. Hasselblad/SJCAM (детали в sources/GITHUB-HASSELBLAD-SJCAM-2026-11-22-RU.md)

Скачано 13 репо. X1D-50c = NXP i.MX6Q + Yocto, USB через **внешний Cypress FX3** (fx3_wedge-*.bin в контейнере)
— архитектурный ответ «мёртвой» RAM контроллера; X1DII/X2D/X2DII = **ARM64 Android (DJI-платформа, kernel
5.4-rt)**; UVC-gadget на X2DII работает, кривости чинят **kprobe-модулями** (uvc_ssp_guard, uvc_iso_recover,
kheaders с камеры, CONFIG_MODVERSIONS off); ADB включается без прошивки: RNDIS→TCP:30303→cmd65 root-shell→
setprop sys.usb.config; CIM-контейнер вскрыт полностью (AES-128-CBC статический ключ, IV=MD5(salt‖дата),
CBC-ресет 4096 Б, без асимметричной подписи). SJCAM: новые = Allwinner V3 + Android 4.4, старые = Novatek RTOS.

## 7. Лакуны

1. База UDC-ядра Z50 не доказана (кандидат 0x2AA31000 — или это его HDMAC): нужен железный тест (§4 Б2).
2. Битовая карта RAM_PD-подобных слов 0x04281040-0x4C — гипотеза по m10v-битам (USB2 b6/USB30 b7); биты 20/24
   слова +0x48 (мосты) не разведены.
3. Роль пары страниц глюе +0x138-14C vs +0x238-24C (два контроллера? тень?) — из EG-таблиц не выводится.
4. GDBGLSPMUX-семантика v2.90a (какие биты выбирают RAM1/RAM2) — перебор индексов на камере.
5. Значения, которые EG пишет в 0x04281138-4C (клок-инит), снять с трейса r26/r27 (таблица ресурса 0xE8).
6. Не решено: смысловая связь бита 4 статуса 0x0426A000 ↔ PLL-канал (корреляция 100 %, причинность — прогона
   с правильным PLL не было).

## 8. Источники

Агентские артефакты: `tmp/usb43-fix-2026-11-21/round2/{trace,interconnect,planb,repos}` (sweep_literals_report,
callers2, FINDINGS-RU, udc_reference.md, decode_clkstop.py, scan_stock_dumps.py, eg-usb3-replay-r25.md).
Доки 35 (карта раунда 1), 37 (тулбокс реверса), 22/23 (Linux), 32 (SAPP). Дампы: [`линукс/out/debug-s70l/`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/linux-r1-r102/out/debug-s70l)
(pg-dump6, dump-1/gpio_04281_full.bin), `линукс/out/camera-runs/run22-r25`, release-sapp2-r24.
Вендорские: `sources/m10v_ca7_rtos/.../MILB_API/MILB_Header/` (розетт-камень), `sources/m10v_mono/linux-bsp/`
(dwc3-sn.c, reset-exstop.c, sn_usb20_udc.c, sc2000.dtsi), `sources/hypoxic_GP2-linux-4.19.124/`, stubby-1.60.1.
Веб: mainline dwc3 core.h/debugfs.c, docs.kernel.org dwc3, ARM NIC-400 TRM.
