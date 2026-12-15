// SPDX-License-Identifier: GPL-3.0-or-later
// Z50ParamIdOn.java — preScript: включить анализатор "Decompiler Parameter ID".
//
// Зачем (2026-11-09): аудит cc-check показал, что ~3/4 ошибок компиляции дерева —
// рассинхрон числа аргументов: Гидра выводила разные параметры одной функции в
// определении и в местах вызова. Прошлые прогоны (2026-11-01, 2026-11-07) этот
// анализатор НЕ запускали (его нет в таблице времени анализа). Он декомпилирует
// каждую функцию и фиксирует (commit) выведенные параметры/возврат в сигнатуру,
// после чего все места вызова видят одну и ту же сигнатуру.
// Сигнатуры с источником USER_DEFINED (сид tk_* из Z50TypeSeed) не перезаписываются.
// @category Nikon
import ghidra.app.script.GhidraScript;

public class Z50ParamIdOn extends GhidraScript {
    public void run() throws Exception {
        setAnalysisOption(currentProgram, "Decompiler Parameter ID", "true");
        println("Z50ParamIdOn: Decompiler Parameter ID = "
            + getCurrentAnalysisOptionsAndValues(currentProgram).get("Decompiler Parameter ID"));
    }
}
