// SPDX-License-Identifier: GPL-3.0-or-later
// Whole-program export after auto-analysis: parallel decompilation of every function,
// call graph, data references and strings. Output is reconstructed C, not Nikon source.
// Progress: <work>/status.json (done/total/failed/rate/eta) for the status server.
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.util.task.TaskMonitor;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

public class Z50FullExport extends GhidraScript {
    static String esc(String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "").replace("\t", "\\t");
    }

    public void run() throws Exception {
        Path work = Paths.get(getScriptArgs()[0]);
        int threads = Integer.parseInt(getScriptArgs()[1]);
        Path out = work.resolve("export"); Path cdir = out.resolve("c");
        Files.createDirectories(cdir);
        Files.writeString(work.resolve("phase.txt"), "export\nanalysis finished, decompiling\n" + System.currentTimeMillis() + "\n");
        var fm = currentProgram.getFunctionManager();
        List<Function> funcs = new ArrayList<>();
        for (Function f : fm.getFunctions(true)) funcs.add(f);
        int total = funcs.size();
        AtomicInteger done = new AtomicInteger(), failed = new AtomicInteger();
        long t0 = System.currentTimeMillis();
        BlockingQueue<Function> queue = new LinkedBlockingQueue<>(funcs);
        ConcurrentHashMap<Long, Boolean> ok = new ConcurrentHashMap<>();
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        List<Future<?>> jobs = new ArrayList<>();
        for (int t = 0; t < threads; t++) {
            jobs.add(pool.submit(() -> {
                DecompInterface d = new DecompInterface();
                DecompileOptions o = new DecompileOptions(); d.setOptions(o);
                d.toggleCCode(true); d.toggleSyntaxTree(false);
                d.openProgram(currentProgram);
                try {
                    Function f;
                    while ((f = queue.poll()) != null) {
                        long e = f.getEntryPoint().getOffset();
                        String bucket = String.format("%04x", e >>> 16);
                        Path dir = cdir.resolve(bucket);
                        String text;
                        boolean good = false;
                        try {
                            DecompileResults r = d.decompileFunction(f, 120, TaskMonitor.DUMMY);
                            if (r.decompileCompleted() && r.getDecompiledFunction() != null) {
                                text = r.getDecompiledFunction().getC(); good = true;
                            } else text = "/* DECOMPILATION FAILED: " + r.getErrorMessage() + " */\n";
                        } catch (Exception ex) { text = "/* EXCEPTION: " + ex + " */\n"; }
                        if (!good) failed.incrementAndGet();
                        ok.put(e, good);
                        Files.createDirectories(dir);
                        Files.writeString(dir.resolve(String.format("%08x_%s.c", e, f.getName().replaceAll("[^A-Za-z0-9_]", "_"))),
                            "/* Reconstructed by Ghidra from Z50 EG; not Nikon source. */\n" + text);
                        int n = done.incrementAndGet();
                        if (n % 500 == 0 || n == total) {
                            double rate = n * 1000.0 / Math.max(1, System.currentTimeMillis() - t0);
                            Files.writeString(work.resolve("status.json"), String.format(Locale.ROOT,
                                "{\"phase\":\"decompile\",\"done\":%d,\"total\":%d,\"failed\":%d,\"per_sec\":%.1f,\"eta_min\":%.1f}\n",
                                n, total, failed.get(), rate, (total - n) / Math.max(rate, 0.01) / 60));
                        }
                    }
                } catch (IOException io) { throw new UncheckedIOException(io); }
                finally { d.dispose(); }
                return null;
            }));
        }
        for (Future<?> j : jobs) j.get();
        pool.shutdown();
        // Call graph, data references, strings (single thread, read-only program access).
        Files.writeString(work.resolve("phase.txt"), "index\nwriting functions.jsonl / refs.jsonl / strings.jsonl\n" + System.currentTimeMillis() + "\n");
        var rm = currentProgram.getReferenceManager();
        try (PrintWriter fw = new PrintWriter(Files.newBufferedWriter(out.resolve("functions.jsonl")));
             PrintWriter rw = new PrintWriter(Files.newBufferedWriter(out.resolve("refs.jsonl")))) {
            for (Function f : funcs) {
                long e = f.getEntryPoint().getOffset();
                StringBuilder calls = new StringBuilder();
                for (Function c : f.getCalledFunctions(TaskMonitor.DUMMY))
                    calls.append(calls.length() > 0 ? "," : "").append(c.getEntryPoint().getOffset());
                StringBuilder callers = new StringBuilder();
                for (Function c : f.getCallingFunctions(TaskMonitor.DUMMY))
                    callers.append(callers.length() > 0 ? "," : "").append(c.getEntryPoint().getOffset());
                fw.printf(Locale.ROOT, "{\"entry\":%d,\"name\":\"%s\",\"size\":%d,\"ok\":%b,\"callees\":[%s],\"callers\":[%s],\"signature\":\"%s\"}%n",
                    e, esc(f.getName()), f.getBody().getNumAddresses(), ok.getOrDefault(e, false), calls, callers,
                    esc(f.getSignature().getPrototypeString()));
                for (Address a : f.getBody().getAddresses(true)) {
                    for (Reference r : rm.getReferencesFrom(a)) {
                        if (r.getReferenceType().isData())
                            rw.printf("{\"func\":%d,\"from\":%d,\"to\":%d,\"type\":\"%s\"}%n", e, a.getOffset(),
                                r.getToAddress().getOffset(), r.getReferenceType());
                    }
                }
            }
        }
        try (PrintWriter sw = new PrintWriter(Files.newBufferedWriter(out.resolve("strings.jsonl")))) {
            for (Data d : currentProgram.getListing().getDefinedData(true)) {
                if (d.hasStringValue())
                    sw.printf("{\"addr\":%d,\"text\":\"%s\"}%n", d.getAddress().getOffset(), esc(String.valueOf(d.getValue())));
            }
        }
        Files.writeString(work.resolve("status.json"), String.format(Locale.ROOT,
            "{\"phase\":\"complete\",\"done\":%d,\"total\":%d,\"failed\":%d,\"minutes\":%.1f}\n",
            done.get(), total, failed.get(), (System.currentTimeMillis() - t0) / 60000.0));
        Files.writeString(work.resolve("phase.txt"), "complete\nexport finished\n" + System.currentTimeMillis() + "\n");
    }
}
