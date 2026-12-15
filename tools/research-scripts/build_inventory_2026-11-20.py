# -*- coding: utf-8 -*-
"""Build INVENTORY-2026-11-20.md from GitHub search JSON (pages 1-3, 50/page).
Usage: python -I build_inventory_2026-11-20.py <json_dir> <out_md>
"""
import json, sys, io, os

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

json_dir, out_md = sys.argv[1], sys.argv[2]

# full_name -> (status, verdict)
# status: "БЫЛ" (в MD 2026-11-15) | "НОВОЕ"
V = {
"kuolas/raw-files": ("БЫЛ", "некамерное: generic RAW-библиотека (мимо, решение 11-15)"),
"missingno7/nevtoraw": ("НОВОЕ", "КАМЕРНОЕ: экстрактор кадров из NEV (N-RAW видео); репо ПУСТОЕ (0 KB) — не клонировано, следить"),
"piedecave/nikon-live-meter": ("НОВОЕ", "некамерное: веб-экспонометр для Z6III"),
"ducklove/nikon-value": ("БЫЛ", "некамерное: трекер цен eBay"),
"lukaj99/ticoraw": ("НОВОЕ", "КАМЕРНОЕ (RAW): clean-room bit-exact декодер Nikon HE/HE* NEF (TicoRAW/JPEG XS) в DNG — СКЛОНИРОВАНО"),
"FocusPointsLrC/Focus-Points": ("БЫЛ", "некамерное: Lightroom-плагин точек фокуса"),
"darkgrade/darkgrade": ("БЫЛ", "некамерное: локальный AI-софт"),
"Fish-yuS/z30nikon-price-monitor": ("БЫЛ", "некамерное: монитор цен"),
"YCX81/lut-to-np3": ("НОВОЕ", "КАМЕРНОЕ (LUT): оффлайн .cube LUT → Nikon Flexible Color .NP3; автор YCX81 (fenestra-z8/z8-qemu) — СКЛОНИРОВАНО"),
"JKWTCN/z7ii-extensions": ("БЫЛ", "КАМЕРНОЕ: SD-плагины Z7II (главная находка 11-15); клоны ОБНОВЛЕНЫ 11-19: subject tracking, wide-AF presets, filtered playback, JPEG pre-capture, silent shutter sound"),
"ThomasHMD/retro-ingenierie-boitiers": ("БЫЛ", "некамерное (film-look JPEG — мимо, решение 11-15)"),
"kasunmalith/bw-raw-organizer": ("НОВОЕ", "некамерное: сортировщик B&W ARW/NEF по метаданным"),
"A2Sumie/NijiN.converters": ("НОВОЕ", "КАМЕРНОЕ (прошивка!): clean-room C17-прошивка электронного переходника Sony E→Nikon Z (BORYOZA, HC32F460 Cortex-M4F) + host-инструменты — СКЛОНИРОВАНО"),
"Thresher1861/NikonAIControl": ("НОВОЕ", "КАМЕРНОЕ (tethering): Android USB-OTG контроллер/cinema monitor/AI-ассистент Nikon DSLR/Z — СКЛОНИРОВАНО"),
"Andrew58555/PKG_2026_Nikonchuk_11b": ("НОВОЕ", "некамерное: учебный JS-пакет, без описания"),
"alandolt/faro-aoki": ("НОВОЕ", "некамерное: микроскопы лаборатории Aoki"),
"CowBug/nikon-z30-guide": ("БЫЛ", "некамерное: гайды по Z30"),
"sputier/raw-net": ("НОВОЕ", "камерно-смежное (RAW): чистый managed .NET-читалка NEF (метаданные, превью, мозаика) — СКЛОНИРОВАНО"),
"kinyokun/sift": ("БЫЛ", "некамерное: culling фото"),
"YCX81/fenestra-z8": ("БЫЛ", "КАМЕРНОЕ: Fenestra-порт Z8 (эмуляция); ОБНОВЛЕНО 11-19: v54–v62 — native MOV playback, Log menu, Live shutter fixes, RAW peer playback"),
"lewisfab/holdpoint": ("НОВОЕ", "некамерное: прицельные сетки Nikon riflescopes"),
"myasirghaffar/nikonikos": ("НОВОЕ", "некамерное: JS без описания"),
"JSAmedeo/camera-flight-check": ("БЫЛ", "некамерное: чек-лист калибровочных станций"),
"BioNanomics/nis-elements-mcp": ("НОВОЕ", "некамерное: MCP для микроскопии NIS-Elements"),
"sedirk/nikon-z-astro-firmware": ("НОВОЕ", "КАМЕРНОЕ (прошивка!): Nikon Z6 C3.80 astro-прошивка Modified23 — bypass Star-Eater, подавление concentric rings (реконструкция ISP-конвейера!), выдержки >30 c, interval-timer — СКЛОНИРОВАНО (GPL-3.0)"),
"wmx1033/nikon-shortcut": ("НОВОЕ", "некамерное: macOS-快捷指令 водяные знаки"),
"Vontilenek/convpaint-ga3": ("НОВОЕ", "некамерное: микроскопия (napari-convpaint в GA3)"),
"teoteo/focus-stack": ("БЫЛ", "некамерное: фокус-стекинг на микроскопе"),
"AleLosco/OpenEXPEED-Nikon-D90-Firmware-Research": ("БЫЛ", "КАМЕРНОЕ: D90 EXPEED; ОБНОВЛЕНО 11-18: Ghidra-скрипты D90Record8Wait* (прогресс ~45→55%)"),
"erik-sutton95/OpenZCine": ("БЫЛ", "камерно-смежное: iOS/Android клиент Z-cinema поверх штатного SDK — не клонируем (решение 11-15)"),
"aadarshvipprajput-ui/AADARSH_NIKON": ("НОВОЕ", "некамерное: пустое, без описания"),
"WonderLantern/wonder-lantern-z30": ("БЫЛ", "КАМЕРНОЕ: Z30 C1.20 расширения; ОБНОВЛЕНО 11-18: PR36 — gyro e-VR, 3D-tracking AF, цвет рамок AF, портретный UI (i-menu, гистограмма, слайдеры)"),
"acta-lgtm/nikon-z-display5-persistence-case-zf": ("БЫЛ", "некамерно-смежное: TeX-заметка о Zf Info-display — мимо (решение 11-15)"),
"A2Sumie/NijiN.WaveletRawDec": ("НОВОЕ", "КАМЕРНОЕ (RAW): clean-room C++20/C99 wavelet-декодер TicoRAW R0 (NEV N-RAW, NEF HE/HE*, .jxs) + Sony ARW 6.0; NEON/AVX2 — СКЛОНИРОВАНО"),
"LuoStickmin/D850-QEMU": ("НОВОЕ", "КАМЕРНОЕ (эмуляция): D850 (EXPEED 5) QEMU boot-chain: reset word 0x1037CBA8, init 0x1035CE30, LPAE-таблицы, FlashWindow 32 MiB @0x10000000 — СКЛОНИРОВАНО"),
"cantgetalonggta-png/nikon-forestry-pro-ii-ad": ("НОВОЕ", "некамерное: рекламная страница дальномера"),
"roxproductions/camera-import": ("НОВОЕ", "некамерное: macOS-импорт с камер"),
"jpereiranet/nef-inject": ("НОВОЕ", "камерно-смежное: научный синтез NEF (Bayer+DNG-профили) для микроскопии — НЕ клонировано (вне наших задач)"),
"kosma/coolscan-mods": ("НОВОЕ", "камерно-смежное: моды плёночных сканеров Coolscan (железо+драйверы) — НЕ клонировано (сканеры, не камеры)"),
"MJ-best/np3-lab": ("БЫЛ", "КАМЕРНОЕ (NP3): менеджер рецептов Flexible Color; ОБНОВЛЕНО 11-17 (Play Store docs, privacy)"),
"WonderLantern/wonder-lantern-z5": ("БЫЛ", "КАМЕРНОЕ: Z5 C1.50 расширения; ОБНОВЛЕНО: релиз A39 — timed Bulb + custom DISP, фикс burst-зависания, меню ZH"),
"wchyumo2009/nikon": ("БЫЛ", "некамерное: метроном Android"),
"AchooLuv/NikonLink": ("БЫЛ", "КАМЕРНОЕ (tethering): PTP/IP Wi-Fi; ОБНОВЛЕНО 11-17 (gradle-refresh, ~2.8k строк)"),
"Nikon59/Nikon59": ("НОВОЕ", "некамерное: профиль-README (5 KB)"),
"peterdepaola4/PeterPiper": ("БЫЛ", "некамерное: ND2-трекинг клеток"),
"YCX81/z8-qemu": ("БЫЛ", "КАМЕРНОЕ (эмуляция): Z8 QEMU; ОБНОВЛЕНО 11-19: переписанные EN/ZH гайды со скриншотами, v62-portrait histogram lab"),
"thangnguyenvan110200-lab/nikon-shopee-analytics": ("НОВОЕ", "некамерное: Shopee-дашборд"),
"pingcheater/nikon_a-gps": ("БЫЛ", "некамерное: A-GPS файлы D5300/P900"),
"iant4093/TruongStream": ("НОВОЕ", "камерно-смежное (tethering/webcam): универсальный webcam-клиент Canon/Sony/Nikon/Fuji (Rust) — СКЛОНИРОВАНО"),
"PIPA12344/Fenestra-Z8-C311-source": ("БЫЛ", "КАМЕРНОЕ: Fenestra Z8 C3.11 исходники; ОБНОВЛЕНО 11-17 (CI выключен, Z8-PORT-INVENTORY.json)"),
"PIPA12344/z8-full-pool-shutter-sound": ("НОВОЕ", "КАМЕРНОЕ (мод): Z8 C3.11 shutter sound на весь PCM-пул (1360 ms), на базе South-Bridge/z8-custom-shutter-sound — СКЛОНИРОВАНО"),
"PIPA12344/z8-card-wav": ("НОВОЕ", "КАМЕРНОЕ (мод): Z8 C3.11 карточный WAV-звук затвора; извлечено из NikonFirmwarePatch 04.23, upstream s3lemming/z9-firmware-patch — СКЛОНИРОВАНО (важно: ссылка на НОВЫЙ upstream z9!)"),
"PIPA12344/NikonFirmwarePatch-04.18": ("НОВОЕ", "КАМЕРНОЕ (мод): форк NikonFirmwarePatch → 04.23: Log3G10/RWG, S-Log3/S-Gamut3 + View Assist (подтверждено на железе 2026-11-04), card-WAV — СКЛОНИРОВАНО"),
"LuoStickmin/E4_HQ_VID": ("БЫЛ", "КАМЕРНОЕ (мод): EXPEED4 HQ-видео; ОБНОВЛЕНО 11-16/17: профили D4S/D5500/D5600/D810A, D750 1.15 — camera-tested"),
"LuoStickmin/D750-QEMU": ("БЫЛ", "КАМЕРНОЕ (эмуляция): ОБНОВЛЕНО 11-17: high-bitrate workstream удалён, репо сфокусирован на QEMU-only"),
"jeiang/overshoot": ("НОВОЕ", "некамерное: iPhone-приложение-эмулятор старых камер"),
"activexray/nkscan": ("БЫЛ", "некамерное: драйверы плёночных сканеров"),
"tokim25/spektrafilm-camera-emulations": ("НОВОЕ", "камерно-смежное: Portra-160 эмуляция на Zf — НЕ клонировано (film-look, как ThomasHMD)"),
"Maiengelei/Nikon_USB_Export": ("НОВОЕ", "камерно-смежное (tethering): Swift USB-экспорт — СКЛОНИРОВАНО (описания нет, смотрим код)"),
"Maiengelei/Nikon_Pixel_Merge": ("НОВОЕ", "камерно-смежное (RAW): C++ pixel-merge (пиксельный сдвиг?) — СКЛОНИРОВАНО"),
"minosh-aluthge/NefDrop": ("НОВОЕ", "некамерное: NEF→JXL/JPEG + Discord-загрузка"),
"jhnnsrs/nd2-converter": ("БЫЛ", "некамерное: ND2-микроскопия"),
"fuziki/lens-list": ("БЫЛ", "некамерное: база объективов"),
"haotiandi1011-lgtm/1dlut-z30-filters": ("БЫЛ", "КАМЕРНОЕ (LUT): 1D LUT в C1–C9 Z30; pushed_at 11-16, но HEAD ветки без изменений (пуш в другую ветку) — Already up to date"),
"11OP-group/practice-Nikonorov_Roman": ("БЫЛ", "некамерное: учебные лабы"),
"MarinChen99097/raw-editor": ("БЫЛ", "некамерное: браузерный RAW-редактор"),
"ChrisZqaq/NiKConnect": ("БЫЛ", "некамерное: пусто"),
"18818474455/camera-connect-sdk": ("БЫЛ", "некамерное: закрытый mobile SDK"),
"Pinksert/D300-emulator-analysis": ("БЫЛ", "КАМЕРНОЕ (эмуляция): D300 (Fujitsu FR, uITRON); ОБНОВЛЕНО 11-16: frbox svc89–91 трассировки"),
"LuoStickmin/nikon-d200-to-e3-evidence": ("НОВОЕ", "КАМЕРНОЕ (формат прошивок!): доказательства Firmware A/B split от D200 (2008) до EXPEED 4/5: 8-байтовый build-stamp + CRC-16/CCITT, заголовки модулей — СКЛОНИРОВАНО"),
"hurui200320/nsg": ("БЫЛ", "некамерное: GPS-железо для Z"),
"dddian-Phil/Nikon-Recipe-Library": ("НОВОЕ", "некамерное: браузер рецептов"),
"thonoselmar-dotcom/Nikon-marketing-plan": ("НОВОЕ", "некамерное: пустое (0 KB)"),
"gerard662/nikon-picture-control-matcher": ("НОВОЕ", "камерно-смежное (LUT/NP3): Claude-скилл для сборки .NP3 под Fuji-look через рендер NX Studio — СКЛОНИРОВАНО (22 KB)"),
"LuoStickmin/Nikon-Expeed-4-and-5-firmware-tool": ("БЫЛ", "КАМЕРНОЕ (формат прошивок): ОБНОВЛЕНО 11-15/16: K8-ключи D5600 C1.20 (5 моделей), keys/d850_0131_k8.json, t1/t2.hex, auto-select K8 при repack"),
"AbhinavA10/Keeper": ("НОВОЕ", "некамерное: сортировка фото"),
"Aspis0/phaseit-readers": ("БЫЛ", "некамерное: микроскопия-форматы"),
"onkelchentobi/Foto-RAW": ("НОВОЕ", "некамерное: браузерный RAW→DNG"),
"JAY201368/zf2lumix": ("НОВОЕ", "некамерное: конвертер NEF→RW2 (под Lumix)"),
"Findefor/Z6ModKit": ("БЫЛ", "КАМЕРНОЕ (service protocol Z6II); ОБНОВЛЕНО 11-15 16:34 UTC (после нашего клона 13:04): trace AVC configuration + special-mode SPS, analyze_video_path.py"),
"huangsam/photohaul": ("НОВОЕ", "некамерное: менеджмент фото"),
"noahengelking/nikon-d7500-firmware-notes": ("НОВОЕ", "КАМЕРНОЕ (формат прошивок!): D7500 (EXPEED 5): контейнер, 3 XOR-таблицы (те же на 15 телах!), SHA1(body||K8), repack проходит CRC+digest оффлайн, m0_unicorn.py — СКЛОНИРОВАНО"),
"3159398370/Nikon-Toolbox": ("НОВОЕ", "некамерное: неясный веб-тулбокс (нет описания)"),
"sa1to-asuka/Zync": ("БЫЛ", "некамерное: дубль NikonLink (мимо, решение 11-15)"),
"AstroWimSara/SolarEclipseWorkbench": ("БЫЛ", "некамерное: затменные скрипты"),
"RdWing/z63patch": ("БЫЛ", "КАМЕРНОЕ (Z6III open-gate; AGPL): без изменений (pushed 11-14)"),
"mohameddekzi/nikon-institute": ("БЫЛ", "некамерное: сайт"),
"xtd1145/z6ii-fw-lab": ("БЫЛ", "КАМЕРНОЕ (Z6II EG1850): без изменений"),
"carminegallina/NiwaCore-public": ("БЫЛ", "некамерное: RPi-хаб"),
"969981/NikonConnect-Android": ("БЫЛ", "некамерное: пустой клон"),
"alperkaganavci/nikon-raw-playback": ("БЫЛ", "КАМЕРНОЕ (N-RAW декодер): без изменений"),
"L-Mic/nikon-recipe-sidecar": ("БЫЛ", "некамерное: пусто"),
"symeng4442/SZCrack": ("БЫЛ", "некамерное: датасет трещин (507 MB)"),
"terraseraph/nikon-remote": ("БЫЛ", "КАМЕРНОЕ (tethering): без изменений"),
"LuoStickmin/nikon-l-data": ("БЫЛ", "КАМЕРНОЕ (L-контейнер): без изменений"),
"KatsuraIwamoto/z-mount-product-database": ("БЫЛ", "некамерное: база Z-оптики"),
"LuoStickmin/FAILED_RESEARCHING": ("БЫЛ", "КАМЕРНОЕ (отрицательные доказательства): без изменений"),
"lcqqhahaha-gif/nikon-refurb-sniper": ("БЫЛ", "некамерное: цены"),
"tanyaflos76/OS_labs_Nikonova": ("БЫЛ", "некамерное: лабы"),
"2kpurple/nikon-cloud-res": ("БЫЛ", "некамерное: пусто"),
"tokim25/nikon-z30-research": ("НОВОЕ", "КАМЕРНОЕ (Z30!): offline research scaffold: wide-panorama framing guide + subject tracking; близнец нашего z50-направления — СКЛОНИРОВАНО"),
"xiaoqingfeng0526/z62-qemu-lab": ("БЫЛ", "КАМЕРНОЕ (Z62/Z72 QEMU): без изменений"),
"gphoto/libgphoto2": ("БЫЛ", "камерное (PTP-библиотека), НЕ клонировано: PTP-слой закрыт своими NikonUnlock+z50_ptp (решение 11-15 в силе); вернуть при необходимости"),
"AbroadUmedaShota/A0CameraStitcher": ("БЫЛ", "некамерное: стичинг микроскопии"),
"diydewey/scope-holds": ("БЫЛ", "некамерное: прицельные сетки"),
"khoimr11/Nikon-_-Report-B2C": ("БЫЛ", "некамерное: пусто"),
"patchingfailed/Nikon-windows-hotspot-ftp-transfer": ("БЫЛ", "некамерное: FTP-перекачка"),
"sergeymeng/AstroField": ("БЫЛ", "некамерное: астро-приложение macOS"),
"ldx-ckz/nikonikoni_blog": ("БЫЛ", "некамерное: блог (283 MB)"),
"AdamRountrey/back-and-forth-releases": ("БЫЛ", "некамерное: КТ-софт релизы"),
"dormail/NikonMicroscope": ("БЫЛ", "некамерное: микроскопы"),
"11ly322/z5-fw-research": ("БЫЛ", "КАМЕРНОЕ (Z5 контейнер/KDF): без изменений"),
"WonderLantern/z5-qemu": ("БЫЛ", "КАМЕРНОЕ (Z5 QEMU): без изменений"),
"AmoghKumar/Python-microscope-valves": ("БЫЛ", "некамерное: микроскопы"),
"naharfg/protether-nx-android": ("БЫЛ", "некамерное: пустой tether"),
"abaeyens/qemu-expeed": ("БЫЛ", "КАМЕРНОЕ (Z6II double-EXPEED QEMU): без изменений"),
"AaronyfDesign/see-through-camera": ("БЫЛ", "некамерное: генератор водяных знаков"),
"xyl-g/Nikon-Pill": ("БЫЛ", "КАМЕРНОЕ (GUI-патчер Z8): без изменений"),
"QingSi1145/spektralab-nikon-he-nef-patch": ("БЫЛ", "некамерное: AI-generated unmaintained"),
"standinga/dark-sky-measurements": ("БЫЛ", "некамерное: измерения неба"),
"1162107757/nikon-camera": ("БЫЛ", "некамерное: мусор 380 MB без описания; >300 МБ — не клонируем в любом случае"),
"bp9889/shutterdex": ("БЫЛ", "некамерное: анимированные гайды"),
"lcat2000/nikon1-zhtw-language-patch": ("БЫЛ", "камерное, НЕ клонировано: языковые скрипты J5/V2, низкий приоритет (решение 11-15)"),
"XCQi/Nikon-1-custom-firmware": ("БЫЛ", "КАМЕРНОЕ (Nikon 1 J5 кастом): без изменений"),
"LuoStickmin/D780-QEMU": ("БЫЛ", "КАМЕРНОЕ (D780 E6 QEMU): без изменений"),
"XinmiaoZhao/NikonFirmwarePatch": ("БЫЛ", "КАМЕРНОЕ (Z8 патчер; ★432→489): код без изменений (pushed 11-10), аудит 04.23-форка см. PIPA12344"),
"siamakenna/tmem-neuron-aligner": ("БЫЛ", "некамерное: микроскопия (212 MB)"),
"liuzhh1/z8-transfer": ("БЫЛ", "некамерное: передача фото"),
"LORDHanashiro/nikon-z7ii-research": ("БЫЛ", "КАМЕРНОЕ (N-Log аудит): без изменений"),
"cwood1967/napari-nikon-nd2": ("БЫЛ", "некамерное: микроскопия"),
# --- позиции 131-150: бонус, вне диапазона страниц 1-13 ---
"FreexFox/project-arcoiris": ("БЫЛ", "КАМЕРНОЕ (D300s кастом): без изменений [бонус, вне топ-130]"),
"yunmin311/nikon-np3-recipes": ("БЫЛ", "некамерное: рецепты [бонус]"),
"janerikl/photonloom": ("БЫЛ", "некамерное: tether+ретушь [бонус]"),
"steemandavid/D3000-rocket-photography": ("БЫЛ", "некамерное: ESP32-кулибины [бонус]"),
"n3therlands/n3therlands.github.io": ("БЫЛ", "некамерное: витрина (машина z7-qemu скачана) [бонус]"),
"n3therlands/z7-qemu": ("БЫЛ", "КАМЕРНОЕ (Z7 QEMU): без изменений [бонус]"),
"nikon1313/nikon1313.github.io": ("БЫЛ", "некамерное: VS Code-тема [бонус]"),
"20Luisma/Nikoncoach": ("БЫЛ", "некамерное: асистент [бонус]"),
"WonderLantern/z8-qemu": ("БЫЛ", "КАМЕРНОЕ (Z8 QEMU, база портов): без изменений [бонус]"),
"errchka/os_labs_Nikonova": ("БЫЛ", "некамерное: лабы [бонус]"),
"GiacomoCunardi2005/AkeruOS": ("БЫЛ", "некамерное: COOLPIX ARC700, другая архитектура [бонус]"),
"new-Beginner/z62-qemu": ("БЫЛ", "КАМЕРНОЕ (Z62 QEMU): без изменений [бонус]"),
"waiw18/video-to-camera-mov": ("БЫЛ", "КАМЕРНОЕ (MOV для камеры): без изменений [бонус]"),
"angli339/NikonTiCtrl": ("БЫЛ", "некамерное: микроскопы [бонус]"),
"zetmar-collab/symulator-fotograficzny": ("НОВОЕ", "некамерное: симулятор экспозиции [бонус, вне топ-130]"),
"hajikko-yure/snapbridge-android-fix": ("НОВОЕ", "некамерное: фикс краша SnapBridge [бонус]"),
"mtk112456/NikonSync": ("НОВОЕ", "некамерное: Kotlin без описания (60 MB) [бонус]"),
"b-z/Nikon-Recipes-to-LR-Profiles": ("НОВОЕ", "некамерное: рецепты→LR-профили (152 MB) [бонус]"),
"pasinduPrabhath/keeper-raw-photo-culler": ("НОВОЕ", "некамерное: culler [бонус]"),
"p-janik/raw-compact": ("НОВОЕ", "камерно-смежное (N-RAW): усадка R3D/NE с сохранением RAW [бонус, вне топ-130 — не клонировано]"),
}

rows = []
for p in (1, 2, 3):
    d = json.load(open(os.path.join(json_dir, f"page-{p}.json"), encoding="utf-8"))
    rows.extend(d["items"])

seen, items = set(), []
for it in rows:
    fn = it["full_name"]
    if fn in seen:
        continue
    seen.add(fn)
    items.append(it)

lines = []
lines.append("# Инвентарь GitHub-поиска «nikon» (repositories, updated=desc) — 2026-11-20")
lines.append("")
lines.append("Запрос: `search/repositories?q=nikon&sort=updated&order=desc&per_page=50` (API), страницы 1–3 = 150 уникальных репо.")
lines.append("Целевой диапазон задачи: **первые 130 позиций** (эквивалент веб-страниц p=1..13 по 10); позиции 131–150 приведены бонусом.")
lines.append("Всего по запросу: 1898 репо. Сырой JSON: `page-1.json`, `page-2.json`, `page-3.json` рядом с этим файлом.")
lines.append("")
lines.append("Легенда статуса: **НОВОЕ** = отсутствовало в топ-100 скана 2026-11-15 (`GITHUB-NIKON-2026-11-15-RU.md`); **БЫЛ** = было.")
lines.append("СКАЧАНО НОВОЕ = `git clone --depth 1` в `../<Owner>_<Repo>` 2026-11-20 (18 репо). Существовавшие клоны с новыми коммитами обновлены `git pull --ff-only`.")
lines.append("")
lines.append("| № | Репо (full_name) | Язык | ★ | pushed_at | fork | size KB | Статус 11-15 | Вердикт (камерность/действие) |")
lines.append("|---|---|---|---|---|---|---|---|---|")

n_new130 = n_old130 = n_cam130 = 0
cloned_new = 0
for i, it in enumerate(items, 1):
    fn = it["full_name"]
    st, verdict = V.get(fn, ("???", "???"))
    desc = (it.get("description") or "").replace("|", "/").replace("\n", " ").strip()
    if len(desc) > 220:
        desc = desc[:217] + "..."
    lang = it.get("language") or "—"
    fork = "fork" if it["fork"] else "—"
    url = it["html_url"]
    in_scope = i <= 130
    tag = "" if in_scope else " *(131+)*"
    lines.append(f"| {i}{tag} | [{fn}]({url})<br>{desc} | {lang} | {it['stargazers_count']} | {it['pushed_at'][:10]} | {fork} | {it['size']} | {st} | {verdict} |")
    if in_scope:
        if st == "НОВОЕ":
            n_new130 += 1
            if "СКЛОНИРОВАНО" in verdict:
                cloned_new += 1
        else:
            n_old130 += 1
        vl = verdict.lower()
        if vl.startswith("камерн"):
            n_cam130 += 1

lines.append("")
lines.append("## Сводка")
lines.append("")
lines.append(f"- Уникальных репо в выдаче (топ-150): **{len(items)}**; в целевом диапазоне (топ-130): **130**.")
lines.append(f"- НОВЫХ с 2026-11-15 в топ-130: **{n_new130}**; уже были: **{n_old130}** (1 репо из старого топ-100 выпало: A2Sumie/NijiN.LiteBurstSuite).")
lines.append(f"- Камерных/камерно-релевантных в топ-130 (всего, старые+новые): **{n_cam130}**.")
lines.append(f"- Новых склонировано 2026-11-20: **{cloned_new}** (все < 25 МБ, лимит 300 МБ не задет).")
lines.append("- Репо >300 МБ в выдаче: 1162107757/nikon-camera (389 995 KB, мусор), symeng4442/SZCrack (507 528 KB, датасет) — не клонируются.")
lines.append("")
lines.append("## Внепоисковые клоны, проверенные отдельно (нет в выдаче)")
lines.append("")
lines.append("| Директория | remote | Состояние на 2026-11-20 |")
lines.append("|---|---|---|")
lines.append("| ../WonderLantern_z9-qemu | github.com/WonderLantern/z9-qemu | актуален (HEAD 02990ab от 10-23) |")
lines.append("| ../WonderLantern_Fenestra | github.com/WonderLantern/Fenestra | ОБНОВЛЕН pull → 55c0f19 (11-19, README) |")
lines.append("| ../wonder-lantern-z50-firmware | github.com/ha1vk/wonder-lantern-z50-firmware | актуален (ad9681c от 10-31) |")
lines.append("| ../m10v_mono | github.com/killsmm/m10v_mono | актуален (cebff06 от 07-12) |")
lines.append("| ../z5-qemu, ../11ly322_z5-fw-research | WonderLantern/z5-qemu, 11ly322/z5-fw-research | актуальны (11-12) |")
lines.append("| ../linux-mainline-milbeaut, ../m10v_ca7_rtos, ../tkernel | — | НЕ git-репозитории (распакованные исходники): git-проверка невозможна, сверка по дате архива |")

open(out_md, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
print(f"written {out_md}: {len(items)} rows, new_in_130={n_new130}, old_in_130={n_old130}, camera_130={n_cam130}, cloned_new={cloned_new}")
