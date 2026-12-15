// SPDX-License-Identifier: GPL-3.0-or-later
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.pcode.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.math.BigInteger;
import java.nio.file.*;
import java.util.*;

public class Z50Inspect extends GhidraScript {
    String expression(Varnode v, int depth, Set<Varnode> path) {
        if (v == null) return "null";
        if (v.isConstant()) return "0x" + Long.toHexString(v.getOffset());
        if (depth == 0 || !path.add(v) || v.getDef() == null) return v.toString();
        PcodeOp op = v.getDef();
        StringJoiner result = new StringJoiner(",", op.getMnemonic() + "(", ")");
        for (int i=0; i<op.getNumInputs(); i++) result.add(expression(op.getInput(i), depth-1, new HashSet<>(path)));
        return result.toString();
    }
    public void run() throws Exception {
        String[] args=getScriptArgs(); Path out=Paths.get(args[0]); Files.createDirectories(out);
        var mem=currentProgram.getMemory(); mem.getBlock(toAddr(0x10020000L)).setWrite(false);
        for (int offset: new int[]{0x14000,0x14010,0x14020}) {
            Address row=toAddr(0x10020000L+offset);
            long src=Integer.toUnsignedLong(mem.getInt(row)), dst=Integer.toUnsignedLong(mem.getInt(row.add(4)));
            int size=mem.getInt(row.add(8));
            if(mem.getInt(row.add(12))!=0x1002006c) throw new IOException("Unexpected scatter copy");
            byte[] bytes=new byte[size]; mem.getBytes(toAddr(src),bytes);
            mem.createInitializedBlock("scatter_"+Integer.toHexString(offset),toAddr(dst),new ByteArrayInputStream(bytes),size,monitor,false);
        }
        // BSS is undefined in static analysis: no invented runtime values.
        mem.createUninitializedBlock("main_bss",toAddr(0xc1901a00L),0x0108fb6c,false);
        mem.createUninitializedBlock("secondary_bss",toAddr(0xc9203178L),0x003c5e88,false);
        LinkedHashMap<Long,String> targets=new LinkedHashMap<>();
        for(String line:Files.readAllLines(Paths.get(args[2]))) {
            line=line.strip(); if(line.isEmpty() || line.startsWith("#")) continue;
            String[] fields=line.split("\\s+"); targets.put(Long.decode(fields[0]),fields.length>1?fields[1]:"inspect_"+fields[0]);
        }
        for(var t:targets.entrySet()) {
            long raw=t.getKey(); Address address=toAddr(raw & ~1L);
            // Target list uses bit 0 for Thumb, even addresses for ARM.
            currentProgram.getProgramContext().setValue(currentProgram.getLanguage().getRegister("TMode"),address,address,(raw&1)!=0?BigInteger.ONE:BigInteger.ZERO);
        }
        for(var t:targets.entrySet()) {
            Address address=toAddr(t.getKey() & ~1L); disassemble(address);
            Function f=getFunctionAt(address);
            if(f==null) f=createFunction(address,t.getValue());
            else f.setName(t.getValue(),SourceType.USER_DEFINED);
            if(f==null) throw new IOException("Could not create "+address);
        }
        // Earlier targets may have swallowed tail callees before their entries
        // were defined. Recompute after ALL boundaries exist. Otherwise valid
        // Thumb wrappers can drag unrelated ARM/data bytes into reconstructed C.
        for(var t:targets.entrySet()) {
            Function f=getFunctionAt(toAddr(t.getKey() & ~1L));
            CreateFunctionCmd.fixupFunctionBody(currentProgram,f,monitor);
        }
        DecompInterface dc=new DecompInterface(); dc.openProgram(currentProgram);
        try(PrintWriter graph=new PrintWriter(Files.newBufferedWriter(out.resolve("calls.tsv")))) {
            graph.println("function\tcallsite\tkind\ttarget_or_expression");
            for(var t:targets.entrySet()) {
                Function f=getFunctionAt(toAddr(t.getKey() & ~1L));
                String stem=f.getEntryPoint()+"_"+t.getValue();
                DecompileResults result=dc.decompileFunction(f,45,monitor);
                if(!result.decompileCompleted()) throw new IOException("Decompiler failed: "+f+" "+result.getErrorMessage());
                Files.writeString(out.resolve(stem+".c"),"/* Reconstructed C; annotations are research hypotheses. */\n"+result.getDecompiledFunction().getC());
                try(PrintWriter asm=new PrintWriter(Files.newBufferedWriter(out.resolve(stem+".txt")))) {
                    var instructions=currentProgram.getListing().getInstructions(f.getBody(),true);
                    while(instructions.hasNext()) {var ins=instructions.next(); asm.println(ins.getAddress()+": "+ins);}
                }
                var ops=result.getHighFunction().getPcodeOps();
                while(ops.hasNext()) {
                    PcodeOpAST op=ops.next(); int code=op.getOpcode();
                    if(code==PcodeOp.CALL || code==PcodeOp.CALLIND || code==PcodeOp.BRANCHIND)
                        graph.println(f.getEntryPoint()+"\t"+op.getSeqnum().getTarget()+"\t"+op.getMnemonic()+"\t"+expression(op.getInput(0),12,new HashSet<>()));
                }
            }
        } finally {dc.dispose();}
        Files.writeString(out.resolve("COMPLETE.txt"),args[1]);
    }
}
