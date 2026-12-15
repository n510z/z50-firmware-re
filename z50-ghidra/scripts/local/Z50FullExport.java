// SPDX-License-Identifier: GPL-3.0-or-later
// Z50FullExport.java — параллельная декомпиляция ВСЕХ функций EG.
// ЛОКАЛЬНАЯ КОПИЯ (scripts/local) — оригинал был на отвалившемся E:.
// Восстановлена 2026-11-07 по формату, который читает scripts/import_ghidra.py:
//   <outdir>/functions.jsonl  {entry,name,size,ok,callees[],callers[],signature}
//   <outdir>/c/NNNN/AAAAAAAA_<name>.c
// Аргументы: <outdir> <threads>
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;

public class Z50FullExport extends GhidraScript {

    static final class Out {
        final String text; final long entry; final String name; final long size;
        final boolean ok; final long[] callees; final long[] callers; final String sig;
        Out(String t, long e, String n, long s, boolean ok, long[] ca, long[] cl, String sig) {
            text = t; entry = e; name = n; size = s; this.ok = ok; callees = ca; callers = cl; this.sig = sig;
        }
    }

    static String sanitize(String n) {
        return n.replaceAll("[^A-Za-z0-9_]", "_");
    }

    Out decompileOne(Function f, DecompInterface di, ghidra.util.task.ConsoleTaskMonitor mon) {
        try {
            DecompileResults res = di.decompileFunction(f, 60, mon);
            String c;
            if (res != null && res.decompileCompleted()) {
                c = res.getDecompiledFunction().getC();
            } else {
                c = "/* DECOMPILE FAILED */\n";
            }
            long[] ca = f.getCalledFunctions(monitor).stream()
                .mapToLong(x -> x.getEntryPoint().getOffset()).toArray();
            long[] cl = f.getCallingFunctions(monitor).stream()
                .mapToLong(x -> x.getEntryPoint().getOffset()).toArray();
            String sig;
            try { sig = f.getSignature(false).toString(); }
            catch (Exception ex) { sig = "undefined " + f.getName() + "(void)"; }
            long size = f.getBody().getNumAddresses();
            return new Out(c, f.getEntryPoint().getOffset(), f.getName(), size,
                res != null && res.decompileCompleted(), ca, cl, sig);
        } catch (Exception ex) {
            return new Out("/* DECOMPILE FAILED: " + ex + " */\n",
                f.getEntryPoint().getOffset(), f.getName(), 0, false,
                new long[0], new long[0], "undefined " + f.getName() + "(void)");
        }
    }

    public void run() throws Exception {
        String[] args = getScriptArgs();
        Path outdir = Paths.get(args[0]);
        int threads = args.length > 1 ? Integer.parseInt(args[1]) : 8;
        Files.createDirectories(outdir);
        Path cdir = outdir.resolve("c");
        Files.createDirectories(cdir);

        List<Function> funcs = new ArrayList<>();
        for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
            funcs.add(f);
        }
        println("functions to decompile: " + funcs.size() + " threads=" + threads);

        DecompInterface shared = new DecompInterface();
        DecompileOptions opts = new DecompileOptions();
        opts.setMaxInstructions(200000);
        shared.setOptions(opts);
        shared.openProgram(currentProgram);

        BlockingQueue<Function> queue = new LinkedBlockingQueue<>(funcs);
        ConcurrentLinkedQueue<Out> results = new ConcurrentLinkedQueue<>();
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch done = new CountDownLatch(threads);
        for (int i = 0; i < threads; i++) {
            pool.submit(() -> {
                DecompInterface di = new DecompInterface();
                di.setOptions(opts);
                di.openProgram(currentProgram);
                ghidra.util.task.ConsoleTaskMonitor mon =
                    new ghidra.util.task.ConsoleTaskMonitor();
                try {
                    while (true) {
                        Function f = queue.poll();
                        if (f == null) break;
                        results.add(decompileOne(f, di, mon));
                    }
                } finally {
                    di.dispose();
                    done.countDown();
                }
            });
        }
        done.await();
        pool.shutdown();
        shared.dispose();

        // запись
        int n = 0;
        try (BufferedWriter w = Files.newBufferedWriter(outdir.resolve("functions.jsonl"))) {
            for (Out o : results) {
                String a8 = String.format("%08x", o.entry);
                Path sub = cdir.resolve(a8.substring(0, 4));
                Files.createDirectories(sub);
                Path file = sub.resolve(a8 + "_" + sanitize(o.name) + ".c");
                Files.write(file, o.text.getBytes("UTF-8"));
                StringBuilder sb = new StringBuilder();
                sb.append("{\"entry\":").append(o.entry)
                  .append(",\"name\":\"").append(o.name)
                  .append("\",\"size\":").append(o.size)
                  .append(",\"ok\":").append(o.ok)
                  .append(",\"callees\":[").append(join(o.callees))
                  .append("],\"callers\":[").append(join(o.callers))
                  .append("],\"signature\":\"").append(jsonEsc(o.sig)).append("\"}\n");
                w.write(sb.toString());
                n++;
                if (n % 5000 == 0) println("exported " + n);
            }
        }
        println("export done: " + n + " -> " + outdir);
    }

    static String join(long[] a) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < a.length; i++) {
            if (i > 0) sb.append(',');
            sb.append(a[i]);
        }
        return sb.toString();
    }

    static String jsonEsc(String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"")
                .replace("\n", "\\n").replace("\r", "").replace("\t", "\\t");
    }
}
