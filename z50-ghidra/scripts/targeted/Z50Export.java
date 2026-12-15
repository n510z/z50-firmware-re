// SPDX-License-Identifier: GPL-3.0-or-later
// Targeted Z50 C2.60 analysis: annotated C, callers/callees and raw disassembly.
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.data.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.lang.Register;
import java.io.*;
import java.math.BigInteger;
import java.nio.file.*;
import java.util.Arrays;

public class Z50Export extends GhidraScript {
    long[] entries = {0x1014cdb6L,0x1014ce4eL,0x10255532L,0x1026cb6eL,
        0x1026ee52L,0x1026ee8eL,0x10275b0cL,0x10275bdcL,0x10275cb4L,
        0x10276b42L,0x10276becL,0x10276caaL,0x10277d18L,0x10292d32L,
        0x103542dcL,0x103543c4L,0x100c487cL,0x10291e92L,0x10292a12L,0x10172fb4L};
    String[] names = {"quality_property_callback","quality_disabled_callback","recorder_config",
        "record_start_gate","files_per_recording","recordable_time_ms",
        "movie_capacity_rate_a","movie_capacity_rate_b","mode_capacity_rate",
        "encoder_buffer_layout","encoder_parameters","encoder_setup",
        "mux_setup","encoder_service_submit","mode_row_index","mode_row_copy","property_get",
        "service_request_dispatch","service_worker","memcpy_arm"};

    void dataLabel(long address, String name, String comment) throws Exception {
        createLabel(toAddr(address), name, true);
        setPlateComment(toAddr(address), comment);
    }
    StructureDataType configType() {
        StructureDataType t = new StructureDataType("Z50RecorderConfig", 0);
        t.add(DWordDataType.dataType,"valid",null);
        t.add(ByteDataType.dataType,"resolution", "0=4K, 1=1080p, 2=720p");
        t.add(ByteDataType.dataType,"fps_id", "0=60,1=50,2=30,3=25,4=24,5=120,6=100");
        t.add(ByteDataType.dataType,"output_fps_id",null);
        t.add(ByteDataType.dataType,"reserved7",null);
        t.add(DWordDataType.dataType,"slow_motion",null);
        t.add(ByteDataType.dataType,"quality", "0=HIGH,1=NORMAL (inverse of property 0x151c)");
        t.add(new ArrayDataType(ByteDataType.dataType,3,1),"other_flags",null);
        t.add(DWordDataType.dataType,"special",null);
        t.add(DWordDataType.dataType,"reserved20",null);
        return t;
    }
    public void run() throws Exception {
        Path output = Paths.get(getScriptArgs()[0]);
        Files.createDirectories(output);
        var mem = currentProgram.getMemory();
        mem.getBlock(toAddr(0x10020000L)).setWrite(false);
        if(mem.getInt(toAddr(0x103543c4L))==0xf000f8df) {
            long target=Integer.toUnsignedLong(mem.getInt(toAddr(0x103543c8L))) & ~1L;
            if(target<0x10020000L || !mem.contains(toAddr(target))) throw new IOException("Hook target outside image");
            entries=Arrays.copyOf(entries,entries.length+1);
            names=Arrays.copyOf(names,names.length+1);
            entries[entries.length-1]=target;
            names[names.length-1]="appended_mode_row_hook";
            createData(toAddr(0x103543c8L),new PointerDataType(VoidDataType.dataType));
        }
        // Initialized RAM from the actual image scatter table; no guessed values.
        for (int off : new int[]{0x14000,0x14010,0x14020}) {
            Address row=toAddr(0x10020000L+off);
            long source=Integer.toUnsignedLong(mem.getInt(row));
            long destination=Integer.toUnsignedLong(mem.getInt(row.add(4)));
            int size=mem.getInt(row.add(8));
            if(mem.getInt(row.add(12))!=0x1002006c) throw new IOException("Unexpected scatter table");
            byte[] bytes=new byte[size]; mem.getBytes(toAddr(source),bytes);
            mem.createInitializedBlock("scatter_"+Integer.toHexString(off),toAddr(destination),
                new ByteArrayInputStream(bytes),size,monitor,false);
        }
        mem.createUninitializedBlock("recording_bss",toAddr(0xc1f00000L),0x100000,false);
        mem.createUninitializedBlock("property_bss",toAddr(0xc2400000L),0x500000,false);
        dataLabel(0x11382fb4L,"movie_duration_ms_table","42 uint32 words: [resolution][fps_id][quality], milliseconds.");
        dataLabel(0x11383104L,"movie_file_count_table","42 uint32 words; must change together with duration table.");
        dataLabel(0x1026cea8L,"record_start_bound_minus_999_ms","Unsigned check: (recordable_ms - 1000) < this bound.");
        dataLabel(0x106459ccL,"movie_mode_rows","30 rows, 28 bytes; +20 maximum bits/sec; +24 average bits/sec.");
        dataLabel(0xc24df40cL,"movie_quality_property_151c","1=HIGH,0=NORMAL. Event delivery must be checked separately.");
        dataLabel(0xc1f76ec0L,"record_start_state","+0x5c recordable milliseconds, +0x66 resolution, +0x67 fps, +0x68 quality. Other flags not fully identified.");
        createData(toAddr(0xc288fe10L),new ArrayDataType(ByteDataType.dataType,0x54,1));
        dataLabel(0xc288fe10L,"movie_config_source","Input configuration uses menu IDs; see recorder_config mapping.");
        DataType cfg=currentProgram.getDataTypeManager().addDataType(configType(),DataTypeConflictHandler.DEFAULT_HANDLER);
        StructureDataType st=new StructureDataType("Z50StartState",0x70);
        st.replaceAtOffset(0,DWordDataType.dataType,4,"stream_count",null);
        st.replaceAtOffset(0x58,ByteDataType.dataType,1,"duration_kind",null);
        st.replaceAtOffset(0x5c,DWordDataType.dataType,4,"recordable_ms",null);
        st.replaceAtOffset(0x60,DWordDataType.dataType,4,"special_duration",null);
        for(int off=0x64;off<=0x6c;off++) st.replaceAtOffset(off,ByteDataType.dataType,1,
            off==0x66?"resolution":off==0x67?"fps_id":off==0x68?"quality":"unknown_"+Integer.toHexString(off),null);
        DataType startType=currentProgram.getDataTypeManager().addDataType(st,DataTypeConflictHandler.DEFAULT_HANDLER);
        createData(toAddr(0xc1f76ec0L),startType);
        createData(toAddr(0x1026ce9cL),new PointerDataType(startType));
        createData(toAddr(0x1026cea8L),DWordDataType.dataType);
        Register thumb=currentProgram.getLanguage().getRegister("TMode");
        for(long entry:entries) {
            Address a=toAddr(entry);
            currentProgram.getProgramContext().setValue(thumb,a,a,entry==0x10172fb4L?BigInteger.ZERO:BigInteger.ONE);
        }
        for(int i=0;i<entries.length;i++) {
            Address a=toAddr(entries[i]);
            disassemble(a);
            Function f=getFunctionAt(a);
            if(f==null) f=createFunction(a,"z50_"+names[i]);
            else f.setName("z50_"+names[i],SourceType.USER_DEFINED);
            if(f==null) continue;
            if(entries[i]==0x10255532L) {
                f.setReturnType(VoidDataType.dataType,SourceType.USER_DEFINED);
                f.replaceParameters(Function.FunctionUpdateType.DYNAMIC_STORAGE_ALL_PARAMS,true,SourceType.USER_DEFINED,
                    new ParameterImpl("path",DWordDataType.dataType,currentProgram),
                    new ParameterImpl("out",new PointerDataType(cfg),currentProgram));
            }
            if(entries[i]==0x103543c4L || names[i].equals("appended_mode_row_hook")) {
                f.setReturnType(new PointerDataType(VoidDataType.dataType),SourceType.USER_DEFINED);
                f.replaceParameters(Function.FunctionUpdateType.DYNAMIC_STORAGE_ALL_PARAMS,true,SourceType.USER_DEFINED,
                    new ParameterImpl("native_mode",new PointerDataType(ByteDataType.dataType),currentProgram),
                    new ParameterImpl("row_out",new PointerDataType(VoidDataType.dataType),currentProgram));
            }
            if(entries[i]==0x10172fb4L) {
                f.setReturnType(new PointerDataType(VoidDataType.dataType),SourceType.USER_DEFINED);
                f.replaceParameters(Function.FunctionUpdateType.DYNAMIC_STORAGE_ALL_PARAMS,true,SourceType.USER_DEFINED,
                    new ParameterImpl("destination",new PointerDataType(VoidDataType.dataType),currentProgram),
                    new ParameterImpl("source",new PointerDataType(VoidDataType.dataType),currentProgram),
                    new ParameterImpl("size",DWordDataType.dataType,currentProgram));
            }
        }
        DecompInterface decompiler=new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (PrintWriter index=new PrintWriter(Files.newBufferedWriter(output.resolve("INDEX.md")))) {
            index.println("# Z50 C2.60 — Ghidra decompilation\n\nReconstructed C, not original source. Unknown functions/fields remain unnamed. Binary SHA-256 is recorded by the launcher.\n");
            for(int i=0;i<entries.length;i++) {
                monitor.checkCancelled();
                Function f=getFunctionAt(toAddr(entries[i]));
                if(f==null) { index.println(names[i]+": function creation FAILED"); continue; }
                String filename=String.format("%08x_%s",entries[i],names[i]);
                DecompileResults r=decompiler.decompileFunction(f,45,monitor);
                try(PrintWriter out=new PrintWriter(Files.newBufferedWriter(output.resolve(filename+".c")))) {
                    out.println("/* Reconstructed by Ghidra; hardware behavior is not inferred from this output. */");
                    if(r.decompileCompleted()) out.println(r.getDecompiledFunction().getC());
                    else out.println("/* DECOMPILATION FAILED: "+r.getErrorMessage()+" */");
                }
                try(PrintWriter out=new PrintWriter(Files.newBufferedWriter(output.resolve(filename+".txt")))) {
                    out.println("Callers:");
                    for(Function caller:f.getCallingFunctions(monitor)) out.println(caller.getEntryPoint()+" "+caller.getName());
                    out.println("Callees:");
                    for(Function callee:f.getCalledFunctions(monitor)) out.println(callee.getEntryPoint()+" "+callee.getName());
                    out.println("Instructions:");
                    var ins=currentProgram.getListing().getInstructions(f.getBody(),true);
                    while(ins.hasNext()) { var x=ins.next(); out.println(x.getAddress()+": "+x); }
                }
                index.println("- ["+filename+"]("+filename+".c) — "+(r.decompileCompleted()?"decompiled":"FAILED"));
            }
        } finally { decompiler.dispose(); }
        Files.writeString(output.resolve("COMPLETE.txt"),getScriptArgs()[1]);
    }
}
