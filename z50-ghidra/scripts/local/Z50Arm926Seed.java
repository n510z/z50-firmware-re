// SPDX-License-Identifier: GPL-3.0-or-later
// Z50Arm926Seed.java — сид для отдельной программы «прошивка ARM926» (2026-11-09, E-04).
//
// Блоб 0x119ec030..0x11c32ef0 образа EG главный CPU копирует в 0xc1000000 (задача
// 0x102f9874) и запускает второй процессор ARM926EJ-S. Программа Гидры: язык
// ARM:LE:32:v5t, база 0xc1000000. Входы — из атласа главного образа, пересчитанные
// в адреса ARM926 (scripts/local/prep_arm926.py): ARM-входы (векторы, push {..,lr}
// E92D) разбираются ПЕРВЫМИ в ARM-режиме, затем Thumb-входы; Thumb-вход внутри уже
// разобранного ARM-кода — ложный, пропускается.
// Аргументы: <workdir> <thumb.txt> <arm.txt>
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.lang.Register;
import ghidra.program.model.symbol.SourceType;
import java.math.BigInteger;
import java.nio.file.*;
import java.util.*;

public class Z50Arm926Seed extends GhidraScript {
    List<Address> read(String p) throws Exception {
        List<Address> out = new ArrayList<>();
        for (String l : Files.readAllLines(Paths.get(p))) {
            if (l.isBlank() || l.startsWith("#")) continue;
            out.add(toAddr(Long.parseLong(l.trim(), 16)));
        }
        return out;
    }

    public void run() throws Exception {
        String[] a = getScriptArgs();
        var mem = currentProgram.getMemory();
        Register tmode = currentProgram.getLanguage().getRegister("TMode");
        var ctx = currentProgram.getProgramContext();
        // блоб — код+данные ARM926 (только чтение не ставим: .data тоже здесь)
        AddressSet armSet = new AddressSet();
        for (Address x : read(a[2])) {
            if (!mem.contains(x)) continue;
            ctx.setValue(tmode, x, x, BigInteger.ZERO);
            armSet.add(x);
        }
        new ghidra.app.cmd.disassemble.ArmDisassembleCommand(armSet, null, false).applyTo(currentProgram, monitor);
        int made = 0, skipped = 0, n = 0;
        for (Address x : armSet.getAddresses(true)) {
            if (getFunctionAt(x) == null && createFunction(x, null) != null) made++;
        }
        createLabel(toAddr(0xc1000000L), "arm926_vectors", true, SourceType.USER_DEFINED);
        createLabel(toAddr(0xc1000060L), "arm926_reset", true, SourceType.USER_DEFINED);
        AddressSet th = new AddressSet();
        for (Address x : read(a[1])) {
            if (!mem.contains(x) || armSet.contains(x)) continue;
            if (getInstructionContaining(x) != null) { skipped++; continue; }
            ctx.setValue(tmode, x, x, BigInteger.ONE);
            th.add(x);
            n++;
        }
        new ghidra.app.cmd.disassemble.ArmDisassembleCommand(th, null, true).applyTo(currentProgram, monitor);
        for (Address x : th.getAddresses(true)) {
            if (getFunctionAt(x) == null && createFunction(x, null) != null) made++;
        }
        println("Z50Arm926Seed: ARM " + armSet.getNumAddresses() + ", Thumb " + n
            + " (inside ARM skipped " + skipped + "), functions " + made);
        Files.writeString(Paths.get(a[0]).resolve("phase.txt"), "analysis\nseeded, functions " + made + "\n");
    }
}
