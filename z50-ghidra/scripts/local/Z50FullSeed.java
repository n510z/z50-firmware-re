// SPDX-License-Identifier: GPL-3.0-or-later
// Pre-analysis seed for a whole-EG Ghidra run: RAM scatter blocks, Thumb entries from the
// static atlas (scripts/eg_atlas.py), module labels from Nikon source-file strings.
// Seeds are candidates; Ghidra's own analysis decides the final function bodies.
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.lang.Register;
import ghidra.program.model.symbol.SourceType;
import java.io.*;
import java.math.BigInteger;
import java.nio.file.*;
import java.util.*;

public class Z50FullSeed extends GhidraScript {
    void status(Path dir, String phase, String detail) throws IOException {
        Files.writeString(dir.resolve("phase.txt"), phase + "\n" + detail + "\n" + System.currentTimeMillis() + "\n");
    }

    public void run() throws Exception {
        Path work = Paths.get(getScriptArgs()[0]);
        Path entries = Paths.get(getScriptArgs()[1]);
        status(work, "seed", "creating RAM blocks and Thumb entries");
        var mem = currentProgram.getMemory();
        mem.getBlock(toAddr(0x10020000L)).setWrite(false);
        // Initialized RAM copies from the image scatter table (same rule as scripts/targeted/Z50Export.java).
        for (int off : new int[]{0x14000, 0x14010, 0x14020}) {
            Address row = toAddr(0x10020000L + off);
            long source = Integer.toUnsignedLong(mem.getInt(row));
            long destination = Integer.toUnsignedLong(mem.getInt(row.add(4)));
            int size = mem.getInt(row.add(8));
            if (mem.getInt(row.add(12)) != 0x1002006c) { println("scatter table differs, skipped"); break; }
            if (mem.contains(toAddr(destination))) continue;
            byte[] bytes = new byte[size]; mem.getBytes(toAddr(source), bytes);
            mem.createInitializedBlock("scatter_" + Integer.toHexString(off), toAddr(destination),
                new ByteArrayInputStream(bytes), size, monitor, false);
        }
        Register thumb = currentProgram.getLanguage().getRegister("TMode");
        var ctx = currentProgram.getProgramContext();
        var st = currentProgram.getSymbolTable();
        List<String> lines = Files.readAllLines(entries);
        int made = 0, n = 0;
        AddressSet seeds = new AddressSet();
        // [2026-11-09] 3-й аргумент (необязателен): ARM-входы (scripts/local/fix_entries.py).
        // Режим ставится ДО дизассемблирования: после него контекст TMode уже не меняется
        // (так Z50TypeSeed молча пропускал arm_entries — «arm=0 (skipped 1)»).
        AddressSet armSeeds = new AddressSet();
        int skippedInArm = 0;
        if (getScriptArgs().length > 2) {
            for (String line : Files.readAllLines(Paths.get(getScriptArgs()[2]))) {
                if (line.isBlank() || line.startsWith("#")) continue;
                Address a = toAddr(Long.parseLong(line.trim(), 16));
                if (!mem.contains(a)) continue;
                ctx.setValue(thumb, a, a, BigInteger.ZERO);
                armSeeds.add(a);
            }
            new ghidra.app.cmd.disassemble.ArmDisassembleCommand(armSeeds, null, false).applyTo(currentProgram, monitor);
            for (Address a : armSeeds.getAddresses(true)) {
                if (getFunctionAt(a) == null && createFunction(a, null) != null) made++;
            }
            println("Z50FullSeed: ARM entries " + armSeeds.getNumAddresses() + ", functions " + made);
        }
        for (String line : lines) {
            if (line.startsWith("#") || line.isBlank()) continue;
            String[] f = line.split("\t");
            Address a = toAddr(Long.parseLong(f[0], 16));
            if (!mem.contains(a) || armSeeds.contains(a)) continue;
            // вход атласа внутри уже разобранной ARM-функции — ложный Thumb-вход, пропуск
            if (getInstructionContaining(a) != null) { skippedInArm++; continue; }
            ctx.setValue(thumb, a, a, BigInteger.ONE);
            seeds.add(a);
            if (f.length > 3 && !f[3].isEmpty()) {
                String mod = f[3].replaceAll("[^A-Za-z0-9_]", "_");
                st.createLabel(a, mod + "_" + f[0], SourceType.ANALYSIS);
            }
            if (++n % 5000 == 0) status(work, "seed", n + " entries marked");
        }
        // ArmDisassembleCommand honours the TMode context set above (Thumb entries).
        new ghidra.app.cmd.disassemble.ArmDisassembleCommand(seeds, null, true).applyTo(currentProgram, monitor);
        status(work, "seed", "disassembled " + n + " entries, creating functions");
        for (Address a : seeds.getAddresses(true)) {
            if (getFunctionAt(a) == null && createFunction(a, null) != null) made++;
            if (made % 5000 == 1) status(work, "seed", "created " + made + " functions");
        }
        println("Z50FullSeed: Thumb entries " + n + ", skipped inside ARM code " + skippedInArm);
        status(work, "analysis", "seeded " + n + " entries, created " + made + " functions; auto-analysis running");
    }
}
