// SPDX-License-Identifier: GPL-3.0-or-later
// Z50VarArgs.java — пометить функции printf-типа как variadic ПЕРЕД экспортом.
//
// Вход: build/varargs.tsv (scripts/detect_varargs.py): addr \t named \t reason.
// Признак [S] — ARM-пролог variadic: r(named)..r3 сбрасываются в стек вплотную
// к стековым аргументам, адрес первого уходит как va_list (vsnprintf и т.п.).
// Без пометки Гидра считает такие функции 4-аргументными, а места вызова
// передают 1..16 аргументов (логгеры 0x11a04a80, 0x11a7d414, sprintf 0x10172e70…).
// Сигнатура: named параметров undefined4 + "...", источник USER_DEFINED —
// Decompiler Parameter ID её больше не трогает; места вызова декомпилятор
// печатает с фактическим числом аргументов.
// Аргументы скрипта: <varargs.tsv>
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.program.model.data.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.SourceType;
import java.nio.file.*;
import java.util.*;

public class Z50VarArgs extends GhidraScript {
    public void run() throws Exception {
        List<String> lines = Files.readAllLines(Paths.get(getScriptArgs()[0]));
        int done = 0, miss = 0;
        for (String line : lines) {
            if (line.isBlank() || line.startsWith("#")) continue;
            String[] f = line.split("\t");
            Function fn = getFunctionAt(toAddr(Long.parseLong(f[0], 16)));
            if (fn == null) { miss++; continue; }
            int named = Integer.parseInt(f[1].trim());
            var params = new ArrayList<ParameterImpl>();
            for (int i = 0; i < named; i++) {
                params.add(new ParameterImpl("param_" + (i + 1), Undefined4DataType.dataType,
                    currentProgram, SourceType.USER_DEFINED));
            }
            fn.replaceParameters(params,
                Function.FunctionUpdateType.DYNAMIC_STORAGE_FORMAL_PARAMS, true,
                SourceType.USER_DEFINED);
            fn.setVarArgs(true);
            done++;
        }
        println("Z50VarArgs: variadic " + done + ", не найдено функций " + miss);
    }
}
