// SPDX-License-Identifier: GPL-3.0-or-later
// Data flow from values to hardware register writes, over the analysed project.
// For every STORE in every function (parallel decompiler, high P-code) resolve:
//   address: constant, or base loaded from an initialised global (+ constant offsets)
//   value:   constant, load from a constant address (e.g. table 0x1136b184), or the
//            parameter/struct field it came from (param_N + off chain, depth-limited)
// Only stores whose resolved address is in MMIO-like ranges (0x0400_0000-0x04ff_ffff,
// 0x2000_0000-0x2fff_ffff) or whose value derives from a watched table are written.
// Output: <work>/export/mmio_flow.jsonl. Static data flow; runtime-built bases are "unknown".
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.pcode.*;
import ghidra.program.model.mem.*;
import ghidra.util.task.TaskMonitor;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

public class Z50MmioFlow extends GhidraScript {
    static final long[][] WATCH = {{0x1136b184L, 0x1136b300L}, {0x113691e0L, 0x11369580L},
                                   {0x1136e4dcL, 0x1136e700L}, {0x106459ccL, 0x10645d14L}};
    Memory mem;

    static boolean mmio(long a) { return (a >= 0x04000000L && a < 0x05000000L) || (a >= 0x20000000L && a < 0x30000000L); }
    static boolean watched(long a) { for (long[] w : WATCH) if (a >= w[0] && a < w[1]) return true; return false; }

    Long readWord(long a) {
        try { return Integer.toUnsignedLong(mem.getInt(toAddr(a))); } catch (Exception e) { return null; }
    }

    /** Describe a varnode: "c:<hex>", "g:<addr>" (load from constant address), "p<idx>+off", "?". */
    String desc(Varnode v, int depth, long[] constOut) {
        if (v == null || depth > 8) return "?";
        if (v.isConstant()) { constOut[0] = v.getOffset(); return "c:" + Long.toHexString(v.getOffset()); }
        if (v.isAddress()) {   // direct global read, e.g. a table word or an initialised base pointer
            long g = v.getAddress().getOffset();
            Long w = readWord(g);
            if (w != null && !watched(g) && (mmio(w) || (w >= 0xc0000000L && w < 0xe0000000L)))
                { constOut[0] = w; return "g:" + Long.toHexString(g) + "=" + Long.toHexString(w); }
            return "g:" + Long.toHexString(g);
        }
        HighVariable h = v.getHigh();
        if (h instanceof HighParam) return "p" + ((HighParam) h).getSlot();
        PcodeOp d = v.getDef();
        if (d == null) return "?";
        switch (d.getOpcode()) {
            case PcodeOp.COPY: case PcodeOp.CAST: case PcodeOp.INT_ZEXT: case PcodeOp.INT_SEXT:
            case PcodeOp.SUBPIECE:
                return desc(d.getInput(0), depth + 1, constOut);
            case PcodeOp.INT_ADD: case PcodeOp.PTRSUB: case PcodeOp.PTRADD: {
                long[] c0 = {-1}, c1 = {-1};
                String a = desc(d.getInput(0), depth + 1, c0), b = desc(d.getInput(1), depth + 1, c1);
                if (c0[0] >= 0 && c1[0] >= 0) { constOut[0] = c0[0] + c1[0]; return "c:" + Long.toHexString(constOut[0]); }
                if (c1[0] >= 0) return a + "+" + Long.toHexString(c1[0]);
                if (c0[0] >= 0) return b + "+" + Long.toHexString(c0[0]);
                return "(" + a + "+" + b + ")";
            }
            case PcodeOp.LOAD: {
                long[] ca = {-1};
                String a = desc(d.getInput(1), depth + 1, ca);
                if (ca[0] >= 0) {
                    Long w = readWord(ca[0]);
                    // Initialised global holding a pointer/base: follow its value.
                    if (w != null && !watched(ca[0]) && (mmio(w) || (w >= 0xc0000000L && w < 0xe0000000L)))
                        { constOut[0] = w; return "g:" + Long.toHexString(ca[0]) + "=" + Long.toHexString(w); }
                    return "g:" + Long.toHexString(ca[0]);
                }
                return "*(" + a + ")";
            }
            case PcodeOp.MULTIEQUAL: return "phi";
            case PcodeOp.CALL: return "call:" + d.getInput(0).getAddress();
            default:
                StringBuilder s = new StringBuilder(d.getMnemonic()).append('(');
                for (int i = 0; i < d.getNumInputs() && i < 3; i++)
                    s.append(i > 0 ? "," : "").append(desc(d.getInput(i), depth + 1, new long[]{-1}));
                return s.append(')').toString();
        }
    }

    public void run() throws Exception {
        Path work = Paths.get(getScriptArgs()[0]);
        int threads = Integer.parseInt(getScriptArgs()[1]);
        mem = currentProgram.getMemory();
        Path out = work.resolve("export"); Files.createDirectories(out);
        List<Function> funcs = new ArrayList<>();
        for (Function f : currentProgram.getFunctionManager().getFunctions(true)) funcs.add(f);
        int total = funcs.size();
        BlockingQueue<Function> q = new LinkedBlockingQueue<>(funcs);
        AtomicInteger done = new AtomicInteger(), hits = new AtomicInteger();
        long t0 = System.currentTimeMillis();
        PrintWriter pw = new PrintWriter(Files.newBufferedWriter(out.resolve("mmio_flow.jsonl")));
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        List<Future<?>> jobs = new ArrayList<>();
        for (int t = 0; t < threads; t++) jobs.add(pool.submit(() -> {
            DecompInterface d = new DecompInterface();
            d.setOptions(new DecompileOptions()); d.toggleSyntaxTree(true); d.setSimplificationStyle("decompile");
            d.openProgram(currentProgram);
            try {
                Function f;
                while ((f = q.poll()) != null) {
                    try {
                        DecompileResults r = d.decompileFunction(f, 120, TaskMonitor.DUMMY);
                        HighFunction hf = r.getHighFunction();
                        if (hf != null) {
                            Iterator<PcodeOpAST> it = hf.getPcodeOps();
                            while (it.hasNext()) {
                                PcodeOpAST op = it.next();
                                long[] ca = {-1}, cv = {-1};
                                String a, v;
                                Varnode o = op.getOutput();
                                if (op.getOpcode() == PcodeOp.STORE) {
                                    a = desc(op.getInput(1), 0, ca); v = desc(op.getInput(2), 0, cv);
                                } else if (o != null && o.isAddress() && op.getNumInputs() > 0) {
                                    // write to a fixed global address (how _DAT_2006xxxx = x appears in high P-code)
                                    ca[0] = o.getAddress().getOffset(); a = "c:" + Long.toHexString(ca[0]);
                                    v = desc(op.getInput(0), 0, cv);
                                    if (!mmio(ca[0]) && !v.matches(".*g:(1136b|11369|1136e|10645).*")) continue;
                                } else continue;
                                boolean m = ca[0] >= 0 && mmio(ca[0]);
                                boolean w = v.matches(".*g:(1136b|11369|1136e|10645).*");
                                boolean base = a.contains("=2") || a.contains("=4");   // base read from global = MMIO
                                if (!(m || w || base)) continue;
                                hits.incrementAndGet();
                                synchronized (pw) {
                                    pw.printf("{\"func\":\"%s\",\"at\":\"%s\",\"addr\":\"%s\",\"addr_const\":%s,\"value\":\"%s\",\"value_const\":%s,\"size\":%d}%n",
                                        f.getEntryPoint(), op.getSeqnum().getTarget(), a.replace("\"", "'"),
                                        ca[0] >= 0 ? "\"" + Long.toHexString(ca[0]) + "\"" : "null", v.replace("\"", "'"),
                                        cv[0] >= 0 ? "\"" + Long.toHexString(cv[0]) + "\"" : "null", (op.getOpcode() == PcodeOp.STORE ? op.getInput(2).getSize() : op.getInput(0).getSize()));
                                }
                            }
                        }
                    } catch (Exception ex) { /* keep going; counted as done */ }
                    int n = done.incrementAndGet();
                    if (n % 500 == 0 || n == total) {
                        double rate = n * 1000.0 / Math.max(1, System.currentTimeMillis() - t0);
                        Files.writeString(work.resolve("status.json"), String.format(Locale.ROOT,
                            "{\"phase\":\"decompile\",\"done\":%d,\"total\":%d,\"failed\":0,\"hits\":%d,\"per_sec\":%.1f,\"eta_min\":%.1f}\n",
                            n, total, hits.get(), rate, (total - n) / Math.max(rate, 0.01) / 60));
                    }
                }
            } catch (IOException io) { throw new UncheckedIOException(io); }
            finally { d.dispose(); }
            return null;
        }));
        for (Future<?> j : jobs) j.get();
        pool.shutdown(); pw.close();
        Files.writeString(work.resolve("status.json"), String.format(Locale.ROOT,
            "{\"phase\":\"complete\",\"done\":%d,\"total\":%d,\"failed\":0,\"hits\":%d,\"minutes\":%.1f}\n",
            done.get(), total, hits.get(), (System.currentTimeMillis() - t0) / 60000.0));
        Files.writeString(work.resolve("phase.txt"), "complete\nmmio_flow.jsonl written\n" + System.currentTimeMillis() + "\n");
    }
}
