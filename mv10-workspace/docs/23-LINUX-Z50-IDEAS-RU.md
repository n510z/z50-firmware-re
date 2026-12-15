# 23. Идеи: Linux на Nikon Z50, задействующий всё железо камеры

Дата: 2026-11-20. Опирается на [16-LINUX](16-LINUX-RU.md) (план и лестница), [17](17-SAPP-BOOTLOADER-RU.md)/[19](19-BRICK-RECOVERY-RU.md)/[20](20-SAPP-AUDIT-RU.md) (SAPP), [21](21-EMULATOR-BOOT-CHAIN-RU.md) (эмулятор),
[22](22-LINUX-SAPP-FINDINGS-2026-11-20-RU.md) (сводка находок: прецеденты GoPro/Ricoh/Nikon, GP2-ядро).
Здесь — целевые архитектуры, конкретика реализации и все ссылки. Классы: **[К] [S] [Р] [Г] [В]**, как в доке 22.

---

## 0. Три сценария и рекомендация

| Сценарий | Что это | Плюсы | Минусы | Вердикт |
|---|---|---|---|---|
| **A. SAPP → Linux прямой бут** | SAPP.BIN с карты поднимает DDR и грузит zImage сам, T-Kernel вообще не стартует | чистая машина (нет WDT/RTCS-задач/ARM926-активности), откат = вынуть карту, кнопочный вход уже подтверждён | нет USB-моста для заливки (только карта), нет консоли UART снаружи | **основной путь для «настоящего» Linux** |
| **B. AMP: ядро 0 = T-Kernel, ядро 1 = Linux** (или наоборот) | вендорская модель GoPro GP1/GP2, Ricoh GR, Nikon EXPEED 7 в миниатюре | фото-функции остаются живыми; IPCU+shmem-связь | сложность двойной ОС на 2 ядрах; старт Linux из T-Kernel писать самим | этап 2: после A, если понадобятся фото-функции из Linux |
| **C. Приложение-плагин в стоке** (NKA/VDLAB → Fenestra-класс) | свой код задачей T-Kernel поверх штатной прошивки | уже работает у нас (S147-USBW, LUTLAB); USB-мост и LCD даром | не Linux; потолок = API прошивки | текущий фронт работ, фундамент для A/B |

Рекомендация: **C развиваем параллельно всегда; A делаем как следующий большой этап** (он же — страховка
от кирпича: SAPP-loaдер умеет и оживлять, и грузить Linux); B — когда A заработает и захочется «Linux +
живая фотография».

## 1. Сценарий A: SAPP-Linux-лоадер (двухстейджевая схема)

Всё нужное уже отработано на камере по кускам (док 20). Сборка из готовых блоков:

**Stage 1 — SAPPLNX1.BIN (<511 байт)** [бюджет доказан, док 19 §165-167]:
1. Идентичность входа: SVC, A/I/F замаскированы, MMU/кэши выключены самим бутом, оба ядра в пейлоаде,
   ядро-1 паркуется на mailbox [0x04008FF8]==BABEBABE (док 17 §4).
2. Рестарт драйвера карты бутлоадера: 0x588 + 0x600(0x1D,0x714) + 0x6cc + GPIO 0xA9 (урок filelog-r2,
   док 20; иначе вечное ожидание SD IRQ 0xE6/тиков 0x1D).
3. Чтение секторов PIO с полным сравнением (SDHC→SDSC-фолбек, откат линий — filelog-r3): грузим
   **Stage 2** (LINLOAD.BIN, десятки КБ) в DDR, например 0xC0000000, проверяем магию/CRC32, прыжок.

**Stage 2 — LINLOAD (C/ASM, без ОС)**, порядок шагов — точные адреса из resume-r10…r12 (док 20):
1. Хвост 0xa838 (12 частей ROM, части 7/12 с 0x…C800 пропускать — resume-r9) → поднимает DDR-каналы
   бута (живо 0xA0000000–0xDFFFFFFF).
2. Окна DDR по коду WN 0x1002bdc4–0x1002be40 (0x20016020…, 0x20016D50…; исполнением кода из RAM-копии —
   как resume-r11) → **полные 2 ГиБ 0x80000000–0xFFFFFFFF** (32/32 точки доказаны).
3. DDR-init прошивки 0x10020394 четырьмя вызовами (0x100235d0(0,1), 0x10023cc4(1), 0x100235d0(0,2),
   0x10023cc4(2)) с прологом WN ([0x04264000]=0x21, [0x04264020]=0x153B0803, 0x100202b8, 0x1002d700,
   0x1002bd9c–0x1002bdc0) — если PLL DDR нужен; resume-r11 показал, что после окон достаточно.
4. FAT (драйвер бута после 0x588) → чтение с карты **`Z50LINUX/`**: `zImage` → 0x81000000, `dtb` →
   0x80F00000, `initrd` (опц.) → 0x82000000 [Р адреса; SAPP-пример записи в доке 17 §6 — 0x81000000].
5. Паркинг ядра-1: park_stub из [16-LINUX §C] (wfe; фильтр BABEBABE/0x12345678; приём только адресов
   окна Linux) по 0xF7F80000-аналогу → в нашей карте 0x9FF80000 [Р].
6. Остановка на ядре-0: GICD_CTLR=0/GICC_CTLR=0 (0x04301000/0x04302000), LED-статусы через GPIO
   0x2B000010 (код в доке 17 §5, цикл 0xa6b4), cache clean+inval, TLBIALL/BPIALL, TTBR0=TTBCR=0, VBAR=0.
7. Прыжок: `r0=0, r1=0xFFFFFFFF, r2=DTB, pc=zImage` — условия входа zImage из 16-LINUX §A уже соблюдены
   входом SAPP (MMU выкл и т.д.) — двойная работа не нужна.
8. Отказ на любом шаге → LED-код и/или возврат в штатный путь: перечитать карту, найти WN, выполнить
   resume-r12-подобный запуск стока (совмещённый лоадер «Linux/Stock» — наш SAPP-стенд уже умеет обе части).

**DTB**: база — проект из 16-LINUX §B, изменения для SAPP-пути: `memory@80000000 { reg = <0x80000000
0x80000000> }` (2 ГиБ после окон) или консервативно `0xA0000000 0x40000000` без шага окон; smp-sram-узел
0x04008f00/f8 + enable-method `socionext,milbeaut-m10v-smp` на шаге SMP; патч ядра `M10V_MAX_CPU 4→2`.

**Наблюдаемость без консоли**: (1) LED-коды до прыжка; (2) после прыжка — «кернел-мигалка» из 16-F шаг 3
(запись цвета OSD-плана 0x20144000: +0x204 размер, +0x210 адрес [S]); (3) LCD-scanout DMA продолжает
работать и после остановки T-Kernel (док 16 §E) — экран жив; (4) далее earlycon usio + RAM-лог на карту.

**Риски/откаты**: всё в ОЗУ, WN/NOR не трогаем — вынуть карту = сток-бут; худший случай = батарея.

## 2. Сценарий B: AMP 1+1 (GoPro/GR-модель на двух ядрах)

- Linux на ядре-1, T-Kernel WN на ядре-0: T-Kernel стартует как обычно, но его `TSysPrNum` (SYSCONF=2,
  `CORES-2-OR-4-RU.md`) заставляет держать ядро-1 в WFE-паркинге — наш NKA-плагин вместо паркинга
  выпускает его в zImage (те же park_stub/mailbox 0x04008FFC, что в 16-D, но в обратную сторону).
- Связь: **IPCU** — драйвер-донор `drivers/block/ipcu.c` + `drivers/snidsp/sni_dsp_ipcu_comm.c` из
  GP2-ядра; карта команд ARM926 у нас снята (`evidence/arm926-ipcu-command-map.txt`, `-handlers.txt`);
  модель юзера — `libcmfwk.so`/`libshmem_manager.so` Ricoh GR IV (FJ_IPCU_* + shmem).
- Выделенная shmem-область, как у GoPro (@0x31000000): у нас кандидаты — свободные окна DDR (док 13 §2.3).
- «Фотографический API» поверх IPCU: сначала узкий (спуск, экспозиция, LUT) — по образцу SDK
  `JKWTCN/z7ii-extensions` (`sdk/*.h`) и Fenestra SDK (`WonderLantern/Fenestra`, docs/porting.md).
- eSOL подтверждает жизнеспособность AMP на 2 ядрах (eT-Kernel MCE) [В].

## 3. Сценарий C: плагин в стоке (уже идёт)

VDLAB/NKA-платформа (доки 07/10/11), USB-мост S147-USBW, LUTLAB. Новые образцы 20.11:
`wonder-lantern-z50-firmware` (ha1vk) — **готовый Z50 C2.60 мод через штатное меню обновления** (пункт
SETUP-меню + WAV с карты) — шаблон для постоянных версий наших модов; `JKWTCN/z7ii-extensions` (SDK-слой,
pre-capture); `YCX81/fenestra-z8` v62 (MOV-playback). DOOM на Z6II (qemu-expeed) — доказательство
«своё приложение задачей T-Kernel» на родном EXPEED 6.

## 4. «Всё железо»: инвентарь блоков Z50 → источник драйвера

| Блок камеры | Адрес/канал [наши доки] | Драйвер Linux: источник | Статус/оценка |
|---|---|---|---|
| CPU 2×A7, GIC, arch-timer | CBAR 0x04300000; CNTFRQ 48 МГц [К 08] | mainline `mach-milbeaut`, `platsmp.c` + GP2 hotplug | готово (патч MAX_CPU 2) |
| UART (консоль, внутр.) | 0x2C090000, SPI 154/155 [S] | mainline `milbeaut_usio.c` | готово; внешних пин нет — консоль через RAM-лог/OSD |
| SD-карта | 0x2A100000, IRQ 198/199 [S] | **GP2 `sdhci-milbeaut.c`** (compatible m10v-sdhci-3.0/4.0; на EVB базы 0x1b0xxxxx — пересадить базу Z50) | драйвер есть; раскладку Z50 сверить FEE2-дампом |
| USB-C (gadget/PTP) | IP-блок не идентифицирован [Г 16 §E] | **GP2 DTS `f_usb30dr_fp_m10v`+dwc3**; gadget: libcomposite (модули 4.4.15 у GR III ровно так и собраны) | кандидат №1 по регистрам — проверить на камере |
| LCD/OSD | контроллер 0x20144000 (+0x204/+0x210) [S] | свой простой fbdev (`video/fbdev/nikon-z50-osd.c`) по образцу GR IIP-доступа; DMA-scanout уже живёт | 1–2 недели [Р] |
| EX MCU: кнопки, батарея, питание | serial 0x2c0a0000/0x2c0a0100, кадр 256 Б, каналы 2/4/0x10 [К 19 §9, 21 §3] | свой драйвер `input`/`power_supply`: приёмник каналов, декодеры 0x10242608/0x10242BAE/0x10245FD6 уже разобраны | протокол снят —.driver простой; **это ввод и питание Linux** |
| ARM926 (BT/WiFi, IPCU) | код 0xC1000000–0xC1246EC0, IPCU 0x04250000 [К 13 §2.3] | оставить жить его прошивку; общение — **GP2 IPCU-драйвер** + наша карта команд | средний риск; вопрос — кто грузит ARM926 при SAPP-буте (NOR-бут? проверить) [Г] |
| Сенсор + ISP (IMP) | IMP-конвейер, наши доки 03/09/11; у GR: IIP 0x28880000/0x29820000 | долгосрок: (а) реверс-параметры как `sedirk/nikon-z-astro-firmware`; (б) AMP+B — ISP остаётся у T-Kernel; (в) libcamera-подобный свой pipeline | самый тяжёлый блок — этап 3 |
| H.264/HEVC кодеки | блоки семейства M11S/M30 (PDF `socionext-docs/pdf/`) | v4l2 stateless (mainline имеет hantro/детальные образцы); регистров нет в публичных PDF | этап 3+, только после ISP |
| HDMI-выход | микро-HDMI, трансмиттер в SoC [Г] | поиск баз через FEE2/Ghidra; DRM-мост | этап 2–3 |
| NOR/флеш-настройки | 0x10000000-бут, 0x12A40000 флеш WN [S 08] | mtd + свой парсер секций (наши раскладки EG) | полезно для NVRAM-блока Linux |

## 5. Дистрибутив и GUI (реалистично для 2×A7 @400 МГц, 1–2 ГиБ, без GPU/NEON)

- **Buildroot** (не Yocto) + своё внешнее дерево; initramfs 4–8 МБ в zImage, rootfs на SD (ext4/F2FS).
- GUI: **SDL2 на fbdev** (без X11) или **LVGL** — единицы МБ, ввод через evdev; наш OSD-fbdev + EX-MCU-кнопки
  = «графическая оболочка» без иксов. Full desktop (Ubuntu/GNOME, Wayland/sway) — **не** для этого железа
  (llvmpipe на 2×A7 без NEON — слайд-шоу); «Ubuntu-подобие» достигается Alpine/armv7 + своим UI [Р].
- Альтернатива GUI — **web-интерфейс по образцу Z CAM E2** (webapid у Ricoh GR IV — Crow-сервер): камера =
  точка/клиент, управление с телефона; канал — USB-гаджет (RNDIS/NCM) или WiFi-модуль через ARM926.
- Ввод: кнопки/диски камеры через EX-MCU-драйвер (протокол уже снят); USB-host клавиатура — под вопросом
  (порт заточен под gadget) [Г].
- [В]: https://buildroot.org , https://lvgl.io/docs/open/integration/embedded_linux ,
  https://discourse.libsdl.org/t/sdl-on-linux-without-x/5034 , https://github.com/imaginevision/Z-Camera-Doc

## 6. Дорожная карта (модификация лестницы 16-F; каждая ступень с откатом «вынуть карту/батарея»)

1. (ПК) Собрать 6.1-ядро: multi_v7 + ARCH_MILBEAUT + конфиг 16-A + бэкпорты GP2 (sdhci, i2c, pinctrl);
   DTB-Z50-SAPP (memory@80000000); `dtc`; прогон zImage в `qemu-system-arm -M virt` + Unicorn-харнесс
   park_stub (как 16-F-1, тесты из `apps/test_hwprobe.py`).
2. (камера, сценарий C) NKA-прыгатель 16-C остаётся параллельной веткой: заливка zImage мостом S147-USBW,
   readback, прыжок в «мигалку OSD» (16-F-3/4/5).
3. (камера, сценарий A) **SAPPLNX1+LINLOAD**: без Linux — только DDR-окна 2 ГиБ + LED-коды + PIO-чтение
   `Z50LINUX/`-файлов в DDR + CRC + «мигалка OSD» из прочитанного образа (объединяет доказанные шаги r-серии).
4. (камера, A) zImage+DTB из SAPP: индикация стадий на OSD-плане (16-F-5), earlycon usio в RAM-лог.
5. (камера, A) SMP: M10V_MAX_CPU=2, enable-method m10v-smp, smp-sram 0x04008f00/f8 (16-F-6).
6. SD-драйвер в ядре (GP2 sdhci-milbeaut, база 0x2A100000) → rootfs с карты (16-F-7 упрощён).
7. OSD-fbdev + EX-MCU кнопки/батарея → «камерный» Linux: консоль на экране, управление дисками.
8. USB-гаджет (f_usb30dr) → PTP/NCM: tethering и web-UI.
9. Этап 3: ISP/кодеки/HDMI (через AMP-B или реверс) — «всё железо» полностью.

## 7. Ссылки

**Локальные доки/исходники:** план — [16-LINUX-RU.md](16-LINUX-RU.md); SAPP — [17](17-SAPP-BOOTLOADER-RU.md),
[19](19-BRICK-RECOVERY-RU.md), [20](20-SAPP-AUDIT-RU.md); эмулятор — [21](21-EMULATOR-BOOT-CHAIN-RU.md),
[15](15-EMULATOR-RU.md); железо/адреса — [08](08-HWPROBE-AND-LINUX-RU.md), [01](01-HARDWARE-LIMITS-RU.md),
[13](13-OC-LINUX-AUTOLOADER-RU.md); EX MCU — [18](18-EXMCU-POWER-RU.md), док 19 §9; карта IPCU —
`evidence/arm926-ipcu-*.txt`; ядро-донор — `sources/hypoxic_GP2-linux-4.19.124`; mainline-вырезка —
`sources/linux-mainline-milbeaut`; T-Kernel — `sources/tkernel/`, `sources/m10v_ca7_rtos`,
[`notes/tkernel-api-from-sources.md`](../notes/tkernel-api-from-sources.md); SMP-спека — `sources/tkernel/SMP-T-Kernel-spec-1.00.01-en.pdf`;
Ricoh-референс — `sources/gr3x-fw-hack`, `sources/cqkking_ricoh-gr4-4k-mod`, `sources/zhaoo_m10v`,
[`notes/zhaoo-m10v.md`](../notes/zhaoo-m10v.md); Z50-мод — `sources/wonder-lantern-z50-firmware`; феномен SD-плагинов —
`sources/JKWTCN_z7ii-extensions`, `sources/WonderLantern_Fenestra`; PDF SoC — `socionext-docs/pdf/`
(топ — `ru-M10V-public-register-sources-summary.pdf`, `SC2000-M10V-SNA-Info-spec-table-2018.pdf`).

**Внешние (ключ):**
- GoPro GP1/SC2000A (T-Kernel×3 + Linux×1, карта памяти): https://gethypoxic.com/blogs/technical/socionext-gp1-sc2000a-study
- GoPro GP2 (Linux×1+T-Kernel×3): https://gethypoxic.com/blogs/technical/socionext-gopro-gp2-research
- GPL-ядра GoPro: https://github.com/hypoxic/GP2-linux-4.19.124 и https://community.gopro.com/s/article/Open-Source-Software
- Stubby (бутлоадер SD для Milbeaut): https://github.com/hypoxic/stubby-1.60.1
- Mainline DTS M10V: https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/plain/arch/arm/boot/dts/socionext/milbeaut-m10v.dtsi
- Серия патчей Socionext (LKML): https://lkml.iu.edu/hypermail/linux/kernel/1902.3/02441.html
- eT-Kernel Multi-Core Edition (AMP на 2 ядрах): https://www.esol.com/embedded/product/et-kernel_mce.html
- MP T-Kernel: https://www.tron.org/tron-project/what-is-t-kernel/mp-t-kernel ; исходники T-Kernel: https://github.com/tron-forum/tkernel_2
- Nikon z63-qemu (RTOS×3+Linux×1, EXPEED 7): https://github.com/WonderLantern/z63-qemu
- z30-qemu (наш EXPEED 6): https://github.com/WonderLantern/z30-qemu ; qemu-expeed + DOOM на Z6II:
  https://github.com/abaeyens/qemu-expeed , https://arnebaeyens.com/blog/2026/doom-on-nikon-z6ii
- Fenestra: https://github.com/WonderLantern/Fenestra ; портинг: docs/porting.md в репо
- Magic Lantern (архитектура плагина в прошивке): https://magiclantern.fm/forum/index.php?topic=4852.0
- Sony OpenMemories: https://github.com/ma1co/Sony-PMCA-RE
- Linux-камеры: Apertus AXIOM https://github.com/apertus-open-source-cinema/axiom-firmware ; Z CAM https://github.com/imaginevision/Z-Camera-Doc
- libcamera: https://libcamera.org ; OpenIPC (мини-Linux для камер): https://openipc.org
- GUI-минимализм: https://lvgl.io/docs/open/integration/embedded_linux ; SDL2-без-X: https://discourse.libsdl.org/t/sdl-on-linux-without-x/5034
- SMP bring-up (Bootlin, PDF): https://bootlin.com/pub/conferences/2014/elc/clement-smp-bring-up-on-arm-soc/clement-smp-bring-up-on-arm-soc.pdf
- Z6-астро-мод (ISP-инъекции EXPEED 6): https://github.com/sedirk/nikon-z-astro-firmware
- Дельта GitHub-скана 20.11: ../sources/GITHUB-NIKON-2026-11-20-RU.md (`../sources/GITHUB-NIKON-2026-11-20-RU.md`)
