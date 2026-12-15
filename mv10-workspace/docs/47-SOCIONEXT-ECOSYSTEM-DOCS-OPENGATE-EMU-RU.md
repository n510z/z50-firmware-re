# 47. Экосистема Socionext / Milbeaut: история → GitHub → документы → инструменты; open gate и «эмулятор-рекордер» (2026-11-24)

Отчёт по задаче 1 раунда 24.11 (плюс дополнительная охота за документами по списку сайтов).
Основа — документ «История, технологии и клиенты Socionext» (текст извлечён в
`isledovania\2026-11-24-socionext-lcd\docx\socionext-history.txt`, 318 абзацев, 117 ссылок; три иллюстрации
в docx — инфографика без технических данных) и всё, что уже было в [`Z:\proshivka`](https://github.com/n510z/z50-open-gate/blob/main/collection/README.ru.md).

Метки: **[Код]** прочитано в исходнике, **[API]** данные GitHub API, **[В]** внешний источник, **[Р]** расчёт,
**[К]** камера, **[S]** статика прошивки.

> Честно о степени готовности: работа шла семью агентами; они остановились по лимиту использования модели
> (сброс 16:58 у провайдера). Два направления успели только начаться — охота за документами (одна разведка,
> ни одного файла) и эмулятор-рекордер (анализ без прототипа). Эти две части доделаны координатором и помечены.
> Полнота по остальным — промежуточные отчёты агентов лежат в их папках (раздел 9).

---

## 0. Итог коротко

1. **Скачано 69 новых папок в [`mv10\sources`](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/docs/sources-mirror-index.ru.md)** (всего стало 186; проверено лично по списку): Nikon EXPEED 6/7
   (моды, QEMU-машины, SDK расширений), GoPro GP1/GP2, Pentax/Ricoh, Leica, Sigma, Olympus/OM. Из них 4 —
   только дерево (без чекаута), 2 — с неполным чекаутом.
2. **Ближайший серийный прецедент «Linux на том же кремнии» был у нас всё время**:
   `sources\m10v_mono\linux-bsp\linux-4.4.15` — GPL Linux Pentax K-3 III Mono (SC2000A = M-10V). Дисплей там
   выводит **RTOS**, а Linux только рисует и шлёт списки регистров через IPCU (`mlb_ipcu_fb.c`). То же у GoPro
   GP1 (в DTB Linux-стороны узлов дисплея нет). Для нас это довод в пользу схемы AMP (см. docs/48 §6).
3. **Регистровых даташитов Milbeaut в открытом доступе нет** (поиск в сети — 0 попаданий по CLKSTOP/JDSDISP/
   SC2006A). Лучшая замена даташиту — GPL-исходники: `_chiptop.h`, `__jdsdisp_*.h`, `Peri\_spi.h`, `im_disp.h`,
   `clk-mlb01.c`. Список из 202 PDF socionextus.com (Wayback) получен; ~20 кандидатов к скачиванию отобраны,
   но **не скачаны**.
4. По списку сайтов: **сохранено 6 PDF** (OSS NA ISP-драйверы, лекция Stanford, статья Socionext Milbeaut 2016,
   NXP FTF ADAS-камера, бриф SC2000, пресс-релиз M10V). Остальное — 403/пусто/нерелевантно (раздел 4.3).
5. **Open gate Z50: потолок уже измерян на камере — 3840×2560 3:2 при 24/25p.** Для новых режимов найдены
   свободные строки 20–23 таблицы видеорежимов `0x106459CC` (штатно не используются). N-RAW/HEVC в EG Z50 нет.
6. **Эмулятор-рекордер**: кодер H.264 в эмуляторе — заглушка, поэтому MOV не появится, пока не смоделирован
   кодер. Написан и проверен исполнением хост-рекордер `emurec.py` (кадры scanout ЖК → MP4 через PyAV/libx264).

---

## 1. История Socionext → поколения чипов → где смотреть

Socionext основана 02.03.2015 (слияние LSI-бизнесов Fujitsu и Panasonic при участии DBJ). Линия Milbeaut —
с 2000 года. По данным документа и открытых источников:

| Поколение / бренд | Чипы | Кто применяет | Что есть у нас / найдено |
|---|---|---|---|
| Milbeaut M-1…M-7 (Fujitsu, FR-ядро) | MB91683 (M-4), MB91696AM (M-6), MB86S22AA (M-7, 55 нм DDC) | Pentax (PRIME), Nikon FR-эпоха | `Pinksert_D300/D90/D200-firmware-analysis`, `Penth4x_k10d-firmware-c`, `yunhyok_pentax-*`, `fujitsu-find-24-1e-milbeaut-m4-mb91680.pdf` (в socionext-docs) |
| M-8M | MB86S27 | компактные камеры, K-3 II | брифы AD04 в socionext-docs; `yunhyok_pentax-k3ii-firmware-analysis` |
| **M-10V** | **SC2000A / SC2000** (4× Cortex-A7 660 МГц + Cortex-M0, 28 нм; SLVS-EC, MIPI D-PHY/C-PHY, subLVDS; USB3.0 Device; HEVC+H.264) | GoPro GP1 (HERO6/7 Black), Pentax K-3 III (+Mono), Ricoh GR III/IV; **Nikon Z50 (EXPEED 6, 2× A7 — тот же класс)** | `m10v_mono`, `m10v_ca7_rtos`, `hypoxic_*`, `stubby-1.60.1`, `GR-*`, `yunhyok_pentax-k3iii-*` |
| M-11S | SC2002 | — | factsheet в списке Wayback (не скачан) |
| m20v = GP2 | 12FFC, 4×A53, CEVA-XM6 | GoPro HERO11/12 | `hypoxic_GP2-linux-4.19.124`, тексты hypoxic GP2 |
| GP3 | 5 нм, 2026 | GoPro | только тексты (`dcrainmaker_gopro_gp3.md`) |
| Nikon EXPEED | EXPEED 6 = наш класс; EXPEED 7 (TSMC N16/N12, 125,06 мм², intoPIX TicoRAW) | Nikon Z | `WonderLantern_z7-qemu`, `tylermcm_WonderLanternZ7`, `youyli03_z5mod`, `RdWing_z63patch` … |
| Leica MAESTRO I–III | Milbeaut | Leica M8…M11 | `matnetik_m11-firmware-notes`, `Issue421_leica-m10-toolkit`, `LeicaM8-*` |
| Sigma TRUE | MB91680A-T (FR80) | Sigma fp | `wjhrdy_fpl-modkit`, `charlatanshost_fp-codec-lab` |
| Panasonic UniPhier / MN103 | — | Olympus/OM (TruePic) | `flatpanda_om-emu`, `Meghnus_oly-truepic-harness`, `nsud-dev_ghidra-mn103` |
| Дистрибуторы | KAGA FEI (21,8 % выручки), CRS | — | на сайте KAGA FEI Europe техники Socionext нет (раздел 4.3) |

Die shot EXPEED 6/Milbeaut в открытом доступе нет (у Kurnal Insights только EXPEED 7 — сохранено).

---

## 2. Что найдено на GitHub (по семьям)

Полная таблица с оценками 0–5 и путями: [`a1-github\INTERIM-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a1-github/INTERIM-RU.md) §1–2. Ниже — только то, что важно для Z50.

### 2.1 Nikon EXPEED 6 (наш класс)

| Репо (папка в [`mv10\sources`](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/docs/sources-mirror-index.ru.md)) | Что даёт | Заметка координатора |
|---|---|---|
| `WonderLantern_z7-qemu` | QEMU Z7 «RAW/ISP/LCD» | [Код] `qemu\nikon-z7-lab.c` (~2464–2845) моделирует `0x20140000–0x2014C000` **с той же раскладкой блоков, что у Z50** (чтение 3 в `0x20141100`/`0x20145100`, «hold» `0x2014d100`, `0x2014c0a0`) — семейство EXPEED 6 делит IP дисплея |
| `tylermcm_WonderLanternZ7` | расширения прошивки Z7 C 3.80 (grids, battery %, «LCD DISP…») | [Код] есть `CLEAN_DISPLAY_RESEARCH.md` и трассы событий съёмки — образец того, как сток рисует оверлеи |
| `youyli03_z5mod` | SDK SD-модулей + патчер прошивки Z5 | Z5 — EXPEED 6: патчер/загрузчик того же класса, что наш NKA/SAPP; не разобран |
| `nightglasses_z7ii-qemu`, `new-Beginner_nikon-z62-qemu`, `Fly-beep-256_z62_qemu` | QEMU Z6II/Z7II | Fly-beep — чекаут неполный |
| `simeonpilgrim_nikon-firmware-tools` | классика реверса Nikon | только дерево (blobless) |
| `missingno7_nevtoraw` | экстрактор кадров N-RAW (NEV) | справочно: N-RAW у Z50 нет |

### 2.2 GoPro GP1 = SC2000A (тот же кремний) — самое близкое к AMP

- `hypoxic_gopro-HERO7` — артефакты с Linux-стороны GP1: `cmdline`, `config`, `dmesg`, `memmap`, `rtos_boot`,
  **`rtos_tasks`** (список задач T-Kernel: CACHE0–2, PMU0–2, H265SRCN, CAP_CTRL, LTM_*, R2Y_INT, CNR_OTF …),
  `mcu gpio defines`, `fdt`. [Код] в `fdt` нет ни одной строки lcd/panel/dsi/display → **дисплеем владеет RTOS**.
  Файл `silver\45_dtbdump_…APQ8053_Tasmania.dts` — это HERO7 Silver на Qualcomm, не Milbeaut.
- `ADCDS_gopro-root` — root-шелл на HERO8 Black (GP1) через сервисную команду gpNet: метод «искать
  factory-команду в сетевом сервисе» (аналог cmd65 у Hasselblad).
- `hypoxic_m16c-interface` — программатор Renesas M16C через UART-boot: метод для чтения чужого MCU.
- Тексты: [`a1-github\web\hypoxic_gp1_sc2000a_study.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a1-github/web/hypoxic_gp1_sc2000a_study.md) и др. (кто стартует Linux, T-Kernel на 3 ядрах, IPCU).

### 2.3 Pentax / Ricoh (Milbeaut + Linux + RTOS)

`ahonn_GRKit` — нативный код, грузится с SD без правки прошивки (GR III/IIIx/IV), live preview и оверлеи —
**самый ценный образец «как рисовать на экране на этом кремнии из чужого кода»**; сейчас только дерево
(110 МБ, чекаут не сделан). `Nielk74_ricoh-gr3-doom` — нативный DOOM на GR III с живым видом.
`radium-wang_ricoh-gr4-firmware-analysis-and-feature-expansion`, `yunhyok_pentax-k3iii-firmware-analysis`
(«verified Socionext UART source»), моды GR IV (`cqkking_ricoh-gr4-hlg-mod`, `GR4-XPanUnlock` — смена окна
считывания, родственная open gate задача).

### 2.4 EXPEED 7 — справочно и методы

`RdWing/Fenestra` (ветки `z63-c201-port`, `wip/z63-video-modules-fork-20261110`, `codex/zf-c301-link81`):
`native_display.c`, `display_profile.c`, у Zf профили `linux_profile`/`rtos_profile` — явная модель
«RTOS + Linux» в EXPEED 7. **Ветки не склонированы.** `He0xD4C0_Nikon_Z5_2-firmware-research` — OSS-пакет
Linux/BusyBox для Z5II, `FirmwareChkLib.c` (чекаут неполный). Остальное — в отчёте A1.

---

## 3. Что скачано и в каком состоянии

- [`mv10\sources`](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/docs/sources-mirror-index.ru.md): **186 папок, 69 новых за 24.11** (список имён — [`a1-github\INTERIM-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a1-github/INTERIM-RU.md) §2).
  Только дерево: `ahonn_GRKit`, `gopro_OpenGoPro`, `i-am-shodan_PHDK`, `simeonpilgrim_nikon-firmware-tools`.
  Неполный чекаут: `Fly-beep-256_z62_qemu`, `He0xD4C0_Nikon_Z5_2-firmware-research`.
- Веб-архив (20+ текстов, `a1-github\web\`): Wikipedia Milbeaut/EXPEED, hypoxic GP1/GP2/GP3, TechInsights GP2,
  Leica MAESTRO II, die shot EXPEED 7, Grokipedia Milbeaut (поколения чипов).
- `isledovania\2026-11-24-socionext-lcd\a6-docs\web-hunt\pdf\` — 6 PDF раздела 4.3 (+ тексты в `pdf\txt\`).

---

## 4. Документы и даташиты: чего у нас нет

### 4.1 Чего нет в принципе в открытом доступе

- Регистровая спецификация SC2000A/M10V (LSI Specification): в сети не индексируется. «SC2006A LSI
  Specification» упомянута только в `GP2-linux-4.19.124/Documentation/driver-api/clk-m10v.rst` — не найдена.
- Даташиты Fujitsu MB9xxxx (FR-эпоха) сверх `fujitsu-find-24-1e-milbeaut-m4-mb91680.pdf`; Leopard LI-M10V-* —
  имеющиеся 3 файла всё.
- Die shot / TechInsights по EXPEED 6 и Leica MAESTRO.

### 4.2 Чем заменяется (и это работает)

GPL-исходники и SDK на тот же IP — фактически «даташит без NDA»: `m10v_ca7_rtos\…\MILB_Header\include\`
(`Top\_chiptop.h` — 14 регистров CLKSTOP с именами полей; `Image\__jdsdisp_{dcore,lch,grch,dsi}.h` — IP
дисплея; `Peri\_spi.h`; `Exs\…`; `pmc.h`), `MILB_API\include\{im_disp.h, dd_top.h}`, `m10v_mono\linux-bsp\…`
(`clk-mlb01.c`, `sc2000-clk.h`, `disp8m-fb.c`, `spi-sn-usio.c`, `pinctrl-milbeaut.c`, `mlb_ipcu_fb.c`).
В раунде это дало: карту регистров дисплея (docs/48 §2), поля SPI, 2-битные поля CLKSTOP.
⚠ Полярность и раскладка полей из SDK **не всегда совпадают с поведением Z50** (пример — CLKSTOP, docs/48 §3.2):
подтверждать по коду стока и съёмкам с камеры.

### 4.3 Охота за документами по списку сайтов — что вышло

| Источник | Итог | Класс* |
|---|---|---|
| OSS NA 2020 `static.sched.com/…/ISP-presentation.pdf` | скачан (1,34 МБ): Helen Koike (Collabora), «ISP Drivers & How to merge one upstream» — rkisp1, media framework, libcamera | C (методика написания драйвера ISP/дисплея в Linux) |
| Stanford `cs231m/lectures/lecture-11-camera-isp.pdf` | скачан (15,7 МБ): Kari Pulli, «Camera Processing Pipeline» — оптика и этапы ISP | D (учебное) |
| Socionext Milbeaut, ITEJ 70(1) 53 (2016), J-Stage | скачан (1,27 МБ, открытый доступ): Iga/Sei/Kajiki/Tsutsumi (Socionext Milbeaut BU) — rolling shutter, HDR, LTM, шумоподавление; **по-японски**, алгоритмы без регистров | C |
| NXP FTF 2016 `AUT-N1807 Camera Processing for ADAS` | скачан (4,6 МБ): ISP S32V234 — назначение, архитектура, программирование | D (чужой SoC) |
| Socionext PR `pr2017055-socionext-m10v.pdf` | скачан: SC2000 = M10V, 4×A7 660 МГц, 1,2 Гпикс/с, HEVC+H.264, USB3.0 Device | B (спецификация семейства) |
| SC2000 product brief (`socionextus.com`) | скачан (2,5 МБ) | B |
| Crossref / OpenAlex по «Milbeaut ISP for Digital Cameras» | Crossref — нет такой записи; OpenAlex — только японские статьи Fujitsu 2012 и ITEJ 2016 | — |
| ResearchGate 290606607 | 403 (защита от ботов) | — |
| IEEE Xplore 7783755 | пустой ответ | — |
| manuals.plus `deep-search?query=Milbeaut` | 403 | — |
| kagafei.com | HTTPS не соединяется; kagafeieurope.com → `eu.kagafei.com` | — |
| eu.kagafei.com `/vendor/socionext/`, `/download-center/` | **техники Socionext нет**: «No products found», в Download Center только AGF-15S/AMF-07S | — |
| edn.com/author/socionext | листинг доступен (13 страниц): «Image Signal Processor Milbeaut», «Milbeaut Imaging for Cameras & Robotics», «Center Console Display LSI», MB86M30; сами статьи по curl — таймаут | C (маркетинг) |
| docs.amd.com `search?query=m10v` | JS-оболочка; для m10v ничего ожидать не стоит; Xilinx TRM/MIPI/DRM — общий справочный материал (фрагменты ZynqMP TRM уже в sources) | D |
| Infineon CX3 / FX3 SDK | не скачивались: это мост USB3↔MIPI-CSI-2 для периферии, к SoC Z50 отношения не имеет; FX3 SDK за регистрацией | E (справочно для «кадры по USB»: примеры UVC-дескрипторов) |
| ovt.com | не изучался: сенсор Z50 не OmniVision | E |
| global.fujitsu / fujitsu.com (Wayback) | не доведено: 429 напрямую; CDX-очередь в `a6-docs\lists\` | — |

**Финал A6 (25.11):** FIND (тома 18–24) и весь архив FSTJ (931 PDF) открыты через CDX по префиксу хоста; IEEE 7783755 — НЕ Milbeaut (MICRO-49, открытый аналог — диссертация Vasilyev сохранена); Infineon CX3 даташет скачан; docs.amd.com `/api/khub/maps` открыт — верифицированы UG1085 (DWC3) и PG285/286/231/278/016/243/232/260/202/435/436/432 (LUT/демозаик/видеотракт/MIPI/ISP); из FSTJ 49-1: MBG046 (Milbeaut Mobile) и платформа MB86S62 (Linux BSP + RGB/DSI HAL). Итог: [`a6-docs\web-hunt\DOC-HUNT-REPORT-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a6-docs/web-hunt/DOC-HUNT-REPORT-RU.md) (38 PDF). Регистровых данных M10V в открытой части по-прежнему нет.

\* Классы: A — напрямую применимо к Z50; B — спецификация семейства; C — методика; D — учебное/чужой SoC;
E — справочно; «—» — не получено.

Вывод: **новых даташитов/регистровых документов, которых у нас не было, список сайтов не дал** (кроме
пресс-релиза и брифа SC2000 и японской статьи Milbeaut). Ценность — три методических PDF.

### 4.4 Очередь даташитов (отобраны по Wayback CDX `a6-docs\lists\cdx-socionextus-pdf.txt`, 202 файла; НЕ скачаны)

`Socionext_Milbeaut_Final_12-01-15_web.pdf` (буклет Milbeaut 2015), `socionext_flyer_M6M2_v1.2.pdf`,
`socionext_flyer_M7M_v1.2_-eng-2.pdf`, `360_OmniView_AppNote.pdf`, `Socionext_360_Omniview.pdf`,
`MB86M24_M25_M26_datasheet.pdf` (+Product Specifications, Low-delay Encoding Specifications),
`FS_SC2M50_AD04-00117-1E-1.pdf`, `SC2002-M11S-Factsheet_2020-.pdf`, `MB86M30_factsheet-07_2020.pdf`,
`LSI-Line-up_AD04-00082-2E-2020-1-1.pdf`, `Socionext_PlatformSoC_Catalog.pdf`, неопознанные
`AD04-00085/00086/00087-1E`, `AD04-00078-2E`, `AD04-00129-4E-2020`; пресс-релизы GP1 `sn_pr20171002_01e`,
MB86S27 `sn_pr20151022_01e`, `pr2017069`, `sn_pr20180320/20180928/20190717_01e`. Формальный отчёт о пробелах:
[`a6-docs\lists\gap-report-wayback.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a6-docs/lists/gap-report-wayback.md) (196 «нет», из них ~40 — те же файлы под другими именами).

---

## 5. Реверс-инструменты и методы других — что применимо к Z50

| Метод / инструмент | Где | Для Z50 | Пробовали? |
|---|---|---|---|
| Linux-fb поверх IPCU к RTOS (рисует Linux, выводит RTOS) | `m10v_mono\…\mlb_ipcu_fb.c`, GoPro GP1 (RTOS-задачи), `Fenestra` | прямо: схема AMP (docs/48 §6) | нет — **новое** |
| Списки регистров с рукопожатием сброса GR | там же, `#ifdef TEST_DISP` | порядок инициализации OSD-слоя | нет |
| QEMU-машина с ЖК на EXPEED 6 | `WonderLantern_z7-qemu`, `nightglasses_z7ii-qemu` | сверить модель `0x2014xxxx` со своей | своя модель есть |
| Код на камере через SD-script / AutoRun-карту / SD-модули | `ahonn_GRKit`, `uben001_fp-ELZone…`, `youyli03_z5mod`, `xioi_z6iifw_patch` | наш NKA-загрузчик того же класса; GRKit — образец рисования | да (NKA/SAPP) |
| Root через сервисную сетевую команду | `ADCDS_gopro-root` | искать factory-команду в USB/Wi-Fi сервисах | аналог cmd65 |
| Дамп MCU через UART-бутлоадер | `hypoxic_m16c-interface` | EX MCU (STM32F4) имеет свой бутлоадер | частично |
| Контейнер + hash chain, восстановление сборки | `matnetik_m11-firmware-notes`, `He0xD4C0…` | кросс-проверка нашей модели контейнера (docs/32) | да |
| Ghidra-модуль процессора с декомпилятором | `nsud-dev_ghidra-mn103` | если встретится неизвестное ядро (EX MCU?) | нет |
| «Снимок-с-трассой» на стоке (NKA-приложение поллит регистры и пишет изменения с временем) | [`mv10\apps\lcdsnap`](../apps/lcdsnap/) → `LCDSNAP.TXT` | **метод, который в этом раунде нашёл динамические последовательности** (docs/48 §2.3) | да |
| Эмуляция чужого ISP-ядра, Unicorn-проверка геттеров | `flatpanda_om-emu`, `Meghnus_oly-truepic-harness`, `Aristyo2006` | как у нас (Unicorn/QEMU) | да |
| Die shot / FCC photo | Kurnal (только EXPEED 7) | нет | нет |

Прежние 20 приёмов (парсеры, крипто-методики, QEMU-приёмы, живая отладка, каналы) — [`docs/37-RE-TOOLBOX-RU.md`](37-RE-TOOLBOX-RU.md).

---

## 6. Open gate и повышенные разрешения: что можно и чем ограничено

Полный план: [`a2b-opengate\notes\OPEN-GATE-PLAN-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a2b-opengate/notes/OPEN-GATE-PLAN-RU.md) (почти готовый документ). Выжимка.

### 6.1 Пределы, измеренные на камере [К]

| Звено | Предел |
|---|---|
| Сенсор | окно 5600×3780 на 24/25/30p читается; скорость ~711 Мпикс/с максимум по штатным режимам (open gate 30p ≈ 635) |
| Ресайзер T1/T2 | ширина T2 обязана быть 4000; высота 2688 строк работает |
| IMP, пул 0x1B | выход 3984×2656 |
| Финальный скейлер | ширина 3840 работает, 3856 роняет запись (блок не найден) |
| Кодер H.264 | ≈1,28–1,31 млн макроблоков/с; 3840×2560@25p записан и декодируется; `level_idc` оставлять 0x33 |
| Фазовые строки | старт окна 26 обязателен (предел 3439,5 < L < 3451) |

**Итог: потолок Z50 по видео уже достигнут живыми правками — 3840×2560 (3:2) 24p/25p** (док 25 §6–7).
Выше тракт не даёт; 4K50/60 — 1,62/1,94 млн макроблоков/с против 1,28–1,31 измеренных. N-RAW, HEVC,
ProRes RAW в EG Z50 не существует (строк `hvc1/hev1/hvcC/HEVC/H265` — 0).

### 6.2 Где брать место под новые режимы [S]

- Таблица видеорежимов Z50 `0x106459CC`: 30 записей по 0x1C (Ш, В, время, длительность кадра, 0, M, N,
  максимум, среднее). Селектор `0x103542DC` разобран (вход — размер, частота, качество).
- **Строки 20–23 (1280×720 60p/50p) в меню Z50 не используются** — четыре свободные записи High/Normal × 2 частоты.
- Z30 C 1.20 (`0x10713154`): содержимое то же, записей 3:2 нет. Образа Z50II/Zfc локально нет.
- Полезные таблицы: видов размера `0x1066F7B0`, лестница показа (вид 16, записи по 0x18 с `0x1066F7F4`),
  области фото `0x11369AF8` (5568×3712, 5568×3132, 3712×3712, 5600×3728).

**Скрытых строк в меню размера кадра в Z50 нет** (у RdWing/Z6III на этом держался весь патч): страница `0x11D8936C`
содержит ровно 13 строк и 13 событий — по числу режимов захвата; таблица `0x11E17EA0` и слоты `0x3D/0x3E` — это
дописанная область S144, не сток. Код размера 3 занят в данных стока: на стоке он при любой частоте даёт строку 6.

### 6.3 Идеи по рангу (шанс / усилия / риск)

| № | Идея | Шанс | Усилия | Риск |
|---|---|---|---|---|
| 1 | Open gate 3:2 3840×2560 24p/25p в сборку (рецепт [`c2.py`](../apps/live/c2.py): старт 26, обрезка 2640, пирамида 660, T1/T2 7/5, кольцо 40×`0xEB4400`, опорный кадр в `0xF236B000`); для 2640 строк обязательны четыре правки: `0x1136E134` (2268 → 2688), код `0x101245E2` (`40 F6 DC 00` → `40 F6 80 20`), `0x11369496` (2240 → 2656), строки пирамиды (567 → 660, 284 → 330) — только таблиц даёт 2 конфликта памяти [U] | высокий (ядро доказано [К]) | средние | средний |
| 2 | Отдельные строки таблицы 20–23 под 3:2 (код размера 3 → строки 20–23) — **патч собран и проверен исполнением на Unicorn**: `a2b-opengate\out\og-rows-c\eg1630_026000.og-rows.bi` (модуль EG, 31 404 090 Б, SHA-256 `36d903bc…e022ac`); селектор сверен на всех 5632 входах — 0 расхождений со стоком, расходится ровно в 8 входах | высокий | сделано | низкий как файл; на камере не проверялся; без пункта меню и геометрии тракта ничего не включает |
| 3 | Битрейт для 3:2 ≥ 170/140 Мбит/с | высокий | малые | низкий |
| 4 | 3:2 30p (кодер 1,152 млн из 1,28–1,31 млн [Р]) | средний | малые | средний |
| 5 | Пункт меню и сохранение выбора: скрытых строк в меню Z50 нет (страница `0x11D8936C` — ровно 13 строк по числу режимов захвата), нужно расширять таблицы страницы, как в S136 | средний | средние | низкий |
| 6 | Остаточные артефакты 3:2 (цветные двойники вверху, ~12 строк без шумоподавления внизу) | средний | средние | низкий |
| 7 | Фото: дополнительные пропорции (таблицы `0x11369AF8`, `0x1066F7B0`) | средний | большие | средний |
| 8 | FullHD 3:2 1920×1280 60p (нужно ≈1270 Мпикс/с от сенсора — не доказано) | низкий | большие | высокий |
| 9 | 4096×2731 DCI, 6K | низкий | большие | высокий |
| 10 | N-RAW / ProRes RAW / HEVC | отсутствует | — | — |

### 6.4 Поправки к постановке и уроки чужих работ

- **RdWing z63patch (Z6III, EXPEED 7, N-RAW) никогда не запускался на камере** — только эмулятор, сенсор и
  RAW-кодер подставные. Переносимы идеи: скрытые строки меню уже есть в прошивке; данные меняются только
  между «штатным» и «открытым» значением через CAS; бюджет бит на пиксель в open gate снижают на 18 %;
  AF переводят на фото-раскладку точек.
- **cqkking ricoh-gr4-4k-mod — это SC2000a (M10V) с кодеком WAVE520, не EXPEED 6**: его числа не пределы
  нашего кремния, а прецедент метода. Уроки: `level_idc` 5.2 ломает воспроизведение на самой камере; 4K из
  полного кадра с даунскейлом на этой школе процессоров существует; менять одну подсистему за раз;
  подтверждать покрытие матрицы привязкой к полноразмерному фото.
- **Aristyo2006 z50-HighBitrate**: только данные (битрейты строк 0/2/4, 6/8, 10/12/14 + CRC `crc_hqx`);
  геттер записи проверен в Unicorn; на камере 4K 23,98p — 177 Мбит/с.

- **Готовый модуль «строки 20–23 → 3:2 3840×2560» (только файл, не прошивка).** Строки 20 и 22 → 3840×2560,
  23,98p / 25p: tb 24000/1001 и 25000/1000, M=1, N=12, 180/150 Мбит/с (High/Normal); строки 21 и 23 → те же частоты,
  90/75 Мбит/с. Код: `0x103542EC` (`cmp r4,#2` → `cmp r4,#3` — код размера 3 заходит в обработчик строк 20–23),
  обработчик `0x103543A6` (частота 3 → 25p, 4 → 24p). Три сборки байт-в-байт одинаковы, CRC модуля пересчитан.
  Чего нет: пункта меню, геометрии тракта (окно/IMP/скейлер — это идея 1), прошиваемого контейнера; не найдено место,
  где индекс режима захвата превращается в тройку для селектора. Скрипт: `a2b-opengate\src\make_og_rows.py`,
  diff: `out\og-rows-c\eg1630_026000.og-rows.bi.diff.txt`. На камере ничего не прошивалось.

### 6.5 Проверка исполнением и финальные выводы (агент A2b, 24.11)

- **Селектор `0x103542DC` прогнан на Unicorn на родном коде стока**: 176 входов и полный перебор 5632 — 0 расхождений
  с картой §6.2; 0 ошибок исполнения.
- **Самопроверка патча строк 20–23:** штатные размеры 0 и 1 (44 входа) дают те же строки, что сток; различие ровно
  в 8 входах из 5632: размер 2, частоты 0/1 → строка 6 (код 2 теряет свои строки 720p), размер 3, частоты 3/4 →
  строки 22/23 и 20/21 (3840×2560, 25p и 23,98p). Файл: `a2b-opengate\out\selfcheck\diff-stock-vs-patched.txt`.
- **Контракт высоты 2640 (вариант v3):** сток — конфликтов нет; «высокий» вариант с четырьмя правками — конфликтов
  нет; с правкой только таблиц — 2 конфликта (`out\contract-tall-2640-v3.json`).
- **Кроп-факторы (веб):** 4K 30/25/24p и 1080p60 — без кропа; замедление 1080p 120p/100p — кроп 1,5×. У Z50II, Z30
  и Zfc open gate нет (сводки поиска, страницы не открывались).
- **Атлас дал имена** (`mode_row_index`, `mode_row_copy`, `movie_mode_index` `0x1041834C`, `movie_mode_derive`
  `0x103E7FEA`, `screen_rects_calc`), но не AF. Кандидаты на «финальный скейлер»: `post_isp_crop_read` `0x10125248`,
  `post_isp_buffer_select` `0x10126074` (код не разбирался).
- **Где индекс режима захвата превращается в код размера — не найдено:** выдать код 3 некому, поэтому патч строк сам
  по себе ничего не включает.
- Полный план (85 КБ, SHA-256 `ea047b31…fda6`): [`a2b-opengate\notes\OPEN-GATE-PLAN-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a2b-opengate/notes/OPEN-GATE-PLAN-RU.md).

**Статус критериев приёмки для эмулятора-рекордера (раздел 7.3) на 24.11:**

| Критерий | Статус |
|---|---|
| Файл 3840×2560 от прошивки | не закрыт: единственный MP4 — запись экрана 720×480, собранная хостом |
| Какая строка таблицы взята | частично: на Unicorn проверено; в QEMU строки 20–23 проверить некому |
| Геометрия, память, кадр с метками | частично: IMP без пикселей, финальный скейлер не моделируется |
| Цепочка закрытия файла | не закрыт: REC отклоняется до сервиса записи |
| Независимое декодирование | инструмент готов (`emurec.py`, PyAV) |
| Дифференциал со стоком | есть базовая линия экрана (эталон S167) |

---

## 7. «Эмулятор, который записывает видео»

### 7.1 Почему сейчас файла нет [Код, A2a]

| Звено | Состояние в [`Z:\proshivka\emulator\emulator\`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/emulator) |
|---|---|
| Сенсор | синтетический трапециевидный Bayer (`qemu\nikon-z50-v6-models.h:730`); можно подставить готовую сцену из файла 5600×3728 LE16 через `Z50_FRAME_SCENE` (`nikon-z50-frame-device.h:85-96, 245-255`) |
| RAW → ресайзер | моделируется (`frame-device.h:114-132`), выход `resizer.raw12` один раз за прогон |
| IMP 0x20380000 | только регистры, пикселей нет (`v6-models.h:1412-1513`) |
| Кодер H.264 0x24070000 | **заглушка**: «Codec register protocol and DMA destination are not established», `z50_v6_h264_synthesize_access_unit` = `return 0` (`v6-models.h:1371-1410`); `0x240704f0` читается как 0 |
| Запись | через кнопку REC отклоняется прошивкой (S167); прямой вызов MOVS_RM доходит до «идёт запись» и ждёт кадров → `Z50_LAB_UNMODELED read 0x240704f0` (`emulator\README-RU.md:348-375`) |
| ЖК scanout | кадр 720×480 → `Z50_FRAME_DIR/gui-latest.ppm`, перезаписывается (`display.c:3298, 3350-3363`), пишется и **без** флага; с `Z50_LCD_SCANOUT_TEST=1` прошивка показывает диалог «Error. Turn camera off…», а кадр повёрнут на 180° [Q, A2a] |

То есть кино-файл не появляется не из-за карты и не из-за меню — **не смоделирован кодер** (протокол
регистров, DMA, IRQ, битстрим) и транспорт кадра в его входной буфер.

### 7.2 Что сделано в этом раунде: хост-рекордер (проверен исполнением)

`…\isledovania\2026-11-24-socionext-lcd\main\emu-video\emurec.py` (PyAV 19.0.2, libx264):

```
python -I -X utf8 emurec.py --selftest 30                 # 30 кадров → MP4 → декодировать → сверить: OK
python -I -X utf8 emurec.py --watch out\gui-latest.ppm --fps 10 --seconds 20 --out take.mp4
python -I -X utf8 emurec.py --seq "frames\f_*.png" --fps 24
python -I -X utf8 emurec.py --pipe --width 720 --height 480 --pixfmt rgb24 --fps 10
python -I -X utf8 emurec.py --watch gui-latest.ppm --idle 20 --segment 10 --out take.mp4
```

Проверки исполнением:
- координатор (`emu-video\test_emurec.sh`, лог `out\TEST-LOG-v3-RU.txt`): selftest обычный и фрагментированный —
  30/30 кадров, 720×480; `--watch` с автовыходом `--idle` — 10/10 кадров; аварийный `kill -9` с `--segment` — обе
  закрытые части читаются (19 и 20 кадров), без сегментов файл не читается (нет moov) — поэтому и появились `--segment`/`--idle`;
- **на настоящем QEMU (агент A2a, `a2-emulator\src\emu_watch.py`)**: `out\emu\watch-lcd-default.mp4` — **613 кадров,
  720×480, декодируется** (проверено координатором), т.е. связка «scanout эмулятора → MP4» работает; `watch-boot.mp4`
  того же агента не читается — рекордер сняли принудительно до закрытия файла.
  Третий прогон с `emurec.py` v3 (`--idle 20 --segment 10`): 9 частей, 186 кадров, все читаются (проверено
  координатором; `out\emu\watch-lcd-v3-part001…009.mp4`). На записи — штатный экран видеосъёмки с мигающим «Err»;
  нажатие REC экран не меняет, `frame_dma_transfers` = 0, кодер не обращался — то, что снято, не видеотракт;

Особенности v3: кадр обнаруживается по **содержимому** файла (ключ «mtime+размер» на этой ФС давал и повторы, и
пропуски: 26 событий на 20 кадров); ничего не перезаписывается (существующему файлу добавляется суффикс времени);
`--frag` — фрагментированный MP4. Для длинных прогонов: `--idle 20 --segment 10`. `Z50_FRAME_DIR` держать на
локальном диске (на сетевом `Z:` запись `gui-latest.ppm` один раз падала с `OSError 22`).

Это закрывает задачу «эмулятор показывает кадр → появляется видео-файл» на уровне **того, что видно на ЖК
эмулятора** (меню, рамки, live view с подставленной сценой), и уже пригодится для проверки open gate
(наложить кадр с разметкой, записать, декодировать).

### 7.3 Дорожная карта «кадры внутрь → видеофайл наружу»

| Шаг | Что | Состояние |
|---|---|---|
| У1 | Хост-рекордер scanout → MP4 | **готов, проверен (в т. ч. на настоящем QEMU: 613 кадров)** |
| У2 | «Транслируем картинку»: конвертер фото → сцена `Z50_FRAME_SCENE` (Bayer 5600×3728 LE16, 4 паттерна) | написан и проверен агентом A2a: `a2-emulator\src\mkscene.py`, selftest 13/13; **в эмулятор сцена не подавалась** — штатная модель читает один файл за прогон, для видео-входа нужна правка-копия `frame-device.h` |
| У3 | «Виртуальный рекордер»: модель кодера принимает команды драйвера, забирает кадр из гостевой RAM, кодирует на хосте (libx264), кладёт битстрим и поднимает IRQ; файл на карту пишет сама прошивка | **куски исполнены**: регистры конфигурации кодера (Unicorn, 89 записей), модель регистра статуса (`a2-emulator\src\encmodel.*`, 45 проверок PASS на хосте), сборщик и «измеритель» файла (`src\mp4build.py`, 5 сценариев). Не сделано: встраивание в QEMU, забор кадра, кодирование из модели. Готовый образец того же блока — `sources\abaeyens_qemu-expeed\qemu\expeed6_h264.c` (§7.4) |
| У4 | Настоящий протокол кодера H.264 (регистры `0x24070E00/E04/C80` через `0x102AA8B2`, дескрипторы DMA, заголовок битстрима, IRQ) по прошивке | не начато; нужно только для бит-точной эмуляции |

Критерии приёмки для open gate (из плана A2b §7), которые виртуальный рекордер обязан выдавать: файл с
`tkhd`/`stsd` = план (3840×2560), SPS 240×160 макроблоков, `level_idc` 51, `pasp` 1:1, 24000/1001 или 25 к/с;
номер строки таблицы режимов для каждой тройки (размер, частота, качество), включая новый код размера →
строки 20–23; согласованность геометрии окно → T1/T2 → IMP → кодер (изотропия ≥ 99,5 %); контракты памяти
(слот 0x1B, кольцо 40 × слот ≤ пул 0x2D, пирамида 660/330); кадр с разметкой (полосы + сетка координат);
закрытие файла (бит 6 статуса ISP → `0x2240` → `moov`); независимая проверка декодированием; дифференциал
со стоком — байт-в-байт для фото/1080p/4K при выключенном open gate.

### 7.4 Кодер видео: что известно и готовый образец (A2a, 24.11)

**Регистры кодера Z50 (`0x24070000`), снятые исполнением** — стенд проекта `encoder_geometry_lab.py` в Unicorn на
стоковом EG, 89 записей (`a2-emulator\out\enc\encoder-lab.json`):

| Регистр | Значение | Смысл |
|---|---|---|
| `+0xE00` / `+0xE04` | `0x8000 \| W` / H | ширина и высота кодирования |
| `+0xC80` | 32400 при 3840×2160 | макроблоков на кадр |
| `+0xE30` / `+0xE34` | 100 / 41 или 51 | профиль High, уровень |
| `+0xE10` | 0x100F | младшие 12 бит = GOP (15) |
| `+0xC84` | 4100 / 16400 / 20500 | зависит от размера и частоты, **не битрейт**; смысл неизвестен |

Стенд не задаёт регистр битрейта, входной буфер YUV и протокол пуск/стоп/статус; у драйвера 8 мест чтения статуса.

**Готовый образец того же блока.** В репозитории `sources\abaeyens_qemu-expeed` (Arne Baeyens, GPL-2.0+, эмулятор
Nikon Z 6II на двух EXPEED 6, прошивка 1.70: живой вид, меню, воспроизведение, съёмка фото) есть модель
**H.264-кодера EXPEED 6 по тому же адресу `0x24070000`** — `qemu\expeed6_h264.c`: регистровый файл, сторона
прерываний и генерация access-юнитов. Определения из файла: `STATUS 0xC28`, `ACK 0xC30`, `IRQ_EN 0xC24`,
`ENABLE 0x454`, `CMD 0xC00`, GIC IRQ 110; при кодировании кадра читаются банки `0x470/0x474` (или `0x490`), их размеры
`0x494/0x49C`, кольцо `0x4B0/0x4B4` и его размеры `0x4C4/0x4C8`, GOP = `0xE10 & 0xFFF`; запись: `ENABLE ← 1` — пуск,
`ENABLE ← 2`, `CMD ← 0x2000`; счётчик в `0xEA4`, смещение банка в `0x4AC`, бит 15 в `0x4FC`. Поток собирается из
макроблоков I_PCM (IDR) и пропущенных P-кадров, то есть «повтор предыдущего». Это ровно недостающая часть У3 — но
**совпадение протокола с Z50 не проверено**: у нас драйвер читает статус в `0x240704F0/0x4F4`, а в модели статус `0xC28`.
У моделей `WonderLantern_z7-qemu`, `nightglasses_z7ii-qemu`, `new-Beginner_nikon-z62-qemu` кодера нет.

**Как это сделано у RdWing (Z8/Z6III):** модель Wave5-совместимого VPU на `0x16010000` принимает команды драйвера,
забирает YUV из гостевой RAM, кодирует x265/x264 на хосте, кладёт битстрим обратно и поднимает IRQ; хост создаёт
только пустой exFAT-образ, готовый файл пишет сама прошивка. Для Z50 карта и запись прошивкой уже есть
(`create_sd.py`, SDHCI) — не хватает всего, что до неё.

**Два решения за владельцем проекта** (без них У3 не двигается):
1. Разрешение менять модель эмулятора ([`Z:\proshivka\emulator`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16)) — или работать копией в `isledovania` и отдавать
   патч для ручного применения. По действующим правилам папка эмулятора для агентов закрыта.
2. Приоритет: быстрый уровень «кадры ресайзера + заглушка ISP на хосте» (проверять геометрию open gate уже сейчас)
   или полный У3 (прошивка сама доходит до файла).

---

---

## 8. Что делать дальше (по приоритету)

1. ЖК под Linux — опыты docs/48 §4 (t1, u1, t2; критерий `0x20145214`).
2. Open gate 3:2 в сборке (идея 1) + строки 20–23 (идея 2) — ядро доказано на камере.
3. Виртуальный рекордер У3 в эмуляторе — иначе патчи видео нечем принимать.
4. `ahonn_GRKit` (выборочный чекаут исходников) и `Fenestra` (ветки) — образцы рисования на экране и RTOS+Linux.
5. Завершить неполные клоны (`Fly-beep-256_z62_qemu`, `He0xD4C0_…` — longpaths).
6. Скачать даташиты из очереди 4.4 в `a6-docs\web-hunt\pdf\` (прямые ссылки — в `cdx-socionextus-pdf.txt`).
7. По списку сайтов осталось не доведено: Wayback по fujitsu.com (FIND, MB9xxxx), e-consystems.

---

## 9. Файлы

- [`isledovania\2026-11-24-socionext-lcd\a1-github\INTERIM-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a1-github/INTERIM-RU.md) — таблица находок, 67 папок, hypoxic/RdWing, даташиты.
- `…\a2b-opengate\notes\OPEN-GATE-PLAN-RU.md`, `src\find_videotables.py`, `out\videotables-report.{txt,json}`.
- `…\a2-emulator\notes\INTERIM-RU.md` — анализ конвейера эмулятора (разделы 1.1–1.5; конец файла оборван).
- `…\a6-docs\web-hunt\DOC-HUNT-REPORT-RU.md` (черновик-разведка агента), `lists\cdx-socionextus-pdf.txt`,
  [`lists\gap-report-wayback.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/isledovania/2026-11-24-socionext-lcd/a6-docs/lists/gap-report-wayback.md), `tools\*.py` (не проверены), `pdf\` — 6 PDF + `pdf\txt\`.
- `…\main\emu-video\emurec.py`, `out\TEST-LOG-RU.txt`, `out\*.mp4`.
- `…\docx\socionext-history.txt`, `image1–3.png`.
- ЖК — [`mv10\docs\48-LCD-LINUX-ROOT-CAUSE-AND-TESTS-RU.md`](48-LCD-LINUX-ROOT-CAUSE-AND-TESTS-RU.md).
