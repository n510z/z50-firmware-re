# Индексы декомпилята: `index/`

[English version](README.md)

Опубликованные копии индексов, которые строит [`scripts/import_ghidra.py`](../scripts/import_ghidra.py) из выгрузки
Ghidra: индекс полного декомпилята главного модуля EG C2.60, индекс функций сопроцессора ARM926 и выгрузка EX MCU. **Адреса
ищутся здесь, а не рекурсивным grep'ом по дереву из 47 тысяч файлов** (которое в репозиторий
не входит и регенерируется [`import_ghidra.py`](../scripts/import_ghidra.py) за минуты). Как искать адрес —
[INDEX-FORMAT.ru.md](INDEX-FORMAT.ru.md); использование в запросах «кто кого зовёт» —
[docs/dependencies.ru.md](../docs/dependencies.ru.md), §2.

## Файлы

| Файл | Содержание |
|---|---|
| [INDEX.csv](INDEX.csv) | индекс полного декомпилята EG C2.60: 51 615 функций (51 616 строк с заголовком, ~9,4 МБ), 13 колонок — `addr,module,file,name,origin,evidence,size,callers,callees,status,signature,callers_resolved,callees_resolved`; адреса hex без `0x`, без бита Thumb; 73 модуля |
| [INDEX-arm926.csv](INDEX-arm926.csv) | индекс функций сопроцессора ARM926: 6 359 функций (6 360 строк с заголовком, ~1,3 МБ), те же 11 колонок без `callers_resolved`/`callees_resolved`; модуль `arm926/…`, дерево `firmware\auto-arm926\` |
| [functions-exm.jsonl](functions-exm.jsonl) | выгрузка EX MCU (Cortex-M4, прогон 2026-11-30): 1 664 записи `{"entry","name","size","ok","callees","callers","signature"}`, адреса десятичные |
| [INDEX-FORMAT.ru.md](INDEX-FORMAT.ru.md) / [INDEX-FORMAT.md](INDEX-FORMAT.ru.md) | описание колонок [`INDEX.csv`](INDEX.csv) и пример строки |

## Легенда

Колонка `evidence` (и поле `origin` карт символов) использует буквы классов
доказательности: `K` = [CAM] (подтверждено на камере), `Q` = [QEMU] (исполнено в QEMU),
`U` = [UNI] (исполнено в Unicorn), `S` = [STATIC] (статика, не исполнено); пусто — имя без
проверки (`FUN_…`). Полная легенда тегов — в [корневом README](../README.ru.md).

## Как перегенерировать

Индексы — производные данные; перегенерируются после выгрузки Ghidra:

```bash
python scripts/eg_atlas.py --firmware <EG.bin>      # атлас → затравка
python scripts/build_symbols.py                     # карты символов
python scripts/reexport_typed.py --threads 8        # Ghidra + import_ghidra.py --fresh
```

Подробный порядок — [docs/pipeline.ru.md](../docs/pipeline.ru.md), §9. Само дерево
декомпилята (`firmware/auto/`, 47 тысяч файлов) в репозиторий не попадает никогда.

## Первоисточники

workspace: firewere\firmware\INDEX.csv (только локально) (опубликованная копия индекса дерева); выгрузка EX MCU (%USERPROFILE%\z50-ghidra\out, прогон 2026-11-30)
