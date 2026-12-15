# Формат INDEX.csv

[English version](INDEX-FORMAT.md)

`INDEX.csv` (51 616 строк, ~9.4 МБ) — индекс полного декомпилята EG C2.60, который
строит `scripts/import_ghidra.py` из выгрузки Ghidra. **Адреса ищутся здесь;
рекурсивный grep по дереву из 47 тысяч файлов — никогда.**

Колонки:

| колонка | смысл |
|---|---|
| `addr` | вход функции, hex без 0x |
| `module` | назначенный модуль/подсистема (kernel/core, services/..., drivers/...) |
| `file` | путь декомпилированного C-файла в auto-дереве |
| `name` | назначенное имя (`FUN_…`, если безымянная; переименована по картам символов) |
| `origin` | класс происхождения (auto / seed / verified…) |
| `evidence` | класс доказательности K/Q/U/S (может быть пустым для голого auto-имени) |
| `size` | размер функции в байтах |
| `callers` / `callees` | степени графа вызовов из выгрузки Ghidra |
| `status` | статус строки дерева |
| `signature` | сигнатура из декомпилята |
| `callers_resolved` / `callees_resolved` | счётчики разрешённых связей |

Пример строки:

```csv
10020180,kernel/core,firmware\auto\kernel\core\10020180_FUN_10020180.c,FUN_10020180,auto,,108,0,0,OK,"undefined __stdcall FUN_10020180(int param_1, int param_2, int param_3)",0,0
```

## INDEX-arm926.csv

[INDEX-arm926.csv](INDEX-arm926.csv) — индекс функций сопроцессора ARM926: 6 359 функций
(6 360 строк с заголовком, ~1,3 МБ); модуль `arm926/…`, дерево декомпилята
`firmware\auto-arm926\`. Колонки — те же, что у `INDEX.csv`, без
`callers_resolved`/`callees_resolved` (11 колонок):
`addr,module,file,name,origin,evidence,size,callers,callees,status,signature`.

Пример строки:

```csv
c1000060,arm926/sys/startup_debug,firmware\auto-arm926\arm926\sys\startup_debug\c1000060_arm926_reset.c,arm926_reset,auto,,216,0,1,OK,undefined __stdcall arm926_reset(void)
```

Файл генерируемый (пересоздаётся `python scripts/import_ghidra.py --fresh` после выгрузки
Ghidra); само дерево декомпилята в репозиторий не попадает никогда. Легенда колонок
`evidence`/`origin` (буквы `K`/`Q`/`U`/`S` = [CAM]/[QEMU]/[UNI]/[STATIC], пусто — имя без
проверки) — [README.ru.md](README.ru.md).
