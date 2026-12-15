// SeedPre.java — before analysis: disassemble and create functions at every Thumb
// prologue (push {..,lr}) of a raw Cortex-M image and at the vector table handlers.
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.Memory;

public class SeedPre extends GhidraScript {
    public void run() throws Exception {
        Memory mem = currentProgram.getMemory();
        long base = 0x08000000L, end = base + mem.getSize();
        int seeds = 0;
        for (long a = base; a + 4 <= end; a += 2) {
            Address addr = toAddr(a);
            int h = mem.getShort(addr) & 0xffff;
            boolean pro = (h & 0xff00) == 0xb500;
            if (!pro && h == 0x2de9) {
                pro = (mem.getShort(addr.add(2)) & 0x0100) != 0;
            }
            if (!pro) continue;
            if (getInstructionAt(addr) == null) disassemble(addr);
            if (getInstructionAt(addr) == null) continue;
            if (getFunctionAt(addr) == null) {
                Function f = createFunction(addr, null);
                if (f != null) seeds++;
            }
        }
        for (int i = 0; i < 8; i++) {
            long v = mem.getInt(toAddr(base + 4L * i)) & 0xffffffffL & ~1L;
            if (v < base || v >= end) continue;
            Address addr = toAddr(v);
            disassemble(addr);
            if (getFunctionAt(addr) == null) createFunction(addr, "vector_" + i);
            addEntryPoint(addr);
        }
        println("SeedPre: created " + seeds + " functions");
    }
}
