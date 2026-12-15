"""Actual payload instruction tests with mocked ROM I/O and SDHCI registers.
Not a hardware test. Explicitly exercise the sector-target guard and failures.
LED count loops are shortened (TIMING); only those literals differ from the card build.
The SD card is modelled as sectors behind a minimal SDHCI (CMD17/CMD24 by PIO).
"""
import json
import struct
import unittest
from unicorn import *
from unicorn.arm_const import *
import build_sapp_filelog as b
import build_sapp as R
from read_sapp_filelog import decode

REGS=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,
      UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,
      UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_R12,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_CPSR]
SEED=struct.pack('<I',0x31474c53)+bytes(492)+struct.pack('<4I',0xc7461e9a,0x40d258b3,0xb9a17562,0x8ec034df)
TIMING=dict(half=0x11,pause=3,code_half=0x22,slow=0x33)
ROM_STUBS=[0x588,0x600,0x6cc,0x15bc,0x15f4,0x82c,0x9bd8,0x9c04,0xe798]
LBA=2448
READ,WRITE=0x113a0010,0x183a0000


class Machine:
    def __init__(self,bad_token=False,sd_error=False,corrupt_stage=False,bad_readback=False,
                 card_init_error=False,mount_error=False,sdsc=False,card_differs=False,
                 resume=False,sd_dies_at=None,corrupt_second_copy=False,dead_ddr=(),ddr_timeouts=(),bad_sram=False):
        self.stage=b.build_stage2(resume,TIMING)
        self.stub=b.build_bootstrap(self.stage,TIMING,progress=not resume)
        self.symbols=dict(zip(['magic','locate','watch','pio','done','report','captured','callbacks',
                               'led_group','led_pulses','fail_code','finish'],struct.unpack('<12I',self.stage[-48:])))
        self.u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        self.u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        for start,size in [(0,0x20000),(0x7f000000,0x10000),(b.LOAD,0x20000),(0x7f800000,0x1000),(0x04282000,0x1000),(0x04008000,0x1000),(0x04264000,0x1000),
                           (0x2a100000,0x1000),(0x20020000,0x40000),(0x28000000,0x1000),(b.TRAMP,0x1000),(0x20016000,0x1000),(0x10000000,0x2000000),(0xcc400000,0x700000)]:
            self.u.mem_map(start,size)
        for i in range(32):
            if 0x80000000+(i<<26) not in (0xcc000000,):self.u.mem_map(0x80000000+(i<<26),0x1000)
        self.u.mem_map(0xcc000000,0x1000)
        for i in dead_ddr:
            self.u.hook_add(UC_HOOK_MEM_READ,lambda uc,a,addr,size,v,d:uc.mem_write(addr,bytes(4)),
                            begin=0x80000100+(i<<26),end=0x80000107+(i<<26))
        self.u.mem_write(b.LOAD,self.stub[:-16])
        self.u.mem_write(0x10020000,b.recovery.b.WN_PATH.read_bytes())
        self.u.mem_write(0x7f003850,struct.pack('<I',0x7f003900))
        self.u.mem_write(0x7f003900,struct.pack('<I',2048))
        self.u.mem_write(0x7f000000,struct.pack('<I',0x7f000010))
        self.u.mem_write(0x7f000010,struct.pack('<i',-1))
        self.u.reg_write(UC_ARM_REG_CPSR,0x1d3)
        seed=SEED if not bad_token else SEED[:-1]+b'X'
        stage=self.stage if not corrupt_stage else bytes([self.stage[0]^1])+self.stage[1:]
        self.files={'A:\\DIAGSTG.BIN':stage,'A:\\BOOTLOG.BIN':seed}
        self.card={LBA:seed if not card_differs else bytes([seed[0]^1])+seed[1:]}
        self.sdsc=sdsc
        self.handles={};self.reads=[];self.pending=None
        self.callback=0;self.fifo=bytearray();self.records=[];self.commands=[]
        self.status=0;self.sd_error=sd_error;self.readbuf=b'';self.readback=0;self.target=None
        self.bad_readback=bad_readback;self.card_init_error=card_init_error;self.mount_error=mount_error
        self.rom=[];self.led=[];self.end=None;self.slot_at_mount=None;self.resets=0
        self.sd_dies_at=sd_dies_at;self.sd_dead=False;self.corrupt_second_copy=corrupt_second_copy
        self.handover=[];self.entry=None;self.led_writes=[];self.prologue_writes=[];self.ddr_writes=[]
        self.ddr_timeouts=ddr_timeouts;self.parts=0;self.sram_dead=False;self.window_writes=[];self.mailbox={}
        self.u.hook_add(UC_HOOK_MEM_WRITE,lambda uc,a,addr,size,value,d:self.window_writes.append((addr,value)),
                        begin=0x20016000,end=0x20016fff)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.gpio_write,begin=0x04282028,end=0x0428202b)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.mailbox_write,begin=0x04008ff0,end=0x04008fff)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.go_write,begin=b.POST+524,end=b.POST+527)
        pulses=[b.LOAD+b.led_pulses_offset(self.stub),self.symbols['led_pulses']]
        if resume:
            self.post=b.build_post(TIMING)[0]
            if bad_sram:self.u.hook_add(UC_HOOK_MEM_READ,self.corrupt,begin=b.POST+0x400,end=b.POST+0x403)
            pulses.append(b.POST+b.led_pulses_offset(self.post))
            # 0xa838's tail write [0x20020000]=1 takes 0x7F1xxxxx away (camera r9): nothing may touch it after.
            self.u.hook_add(UC_HOOK_CODE,self.dead_sram,begin=b.LOAD,end=b.LOAD+0x1ffff)
            self.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,self.dead_sram_data,begin=b.LOAD,end=b.LOAD+0x1ffff)
        self.u.hook_add(UC_HOOK_CODE,self.code,begin=0,end=0x1ffff)
        self.u.hook_add(UC_HOOK_CODE,self.code,begin=b.LOAD,end=b.LOAD+511)
        self.u.hook_add(UC_HOOK_CODE,self.code,begin=self.symbols['done'],end=self.symbols['done'])
        for p in pulses:self.u.hook_add(UC_HOOK_CODE,self.pulses,begin=p,end=p)
        for p in (R.DDR_INIT,R.FW_ENTRY,0x100202b8,0x1002d700,0x100235d0,0x10023cc4):
            self.u.hook_add(UC_HOOK_CODE,self.firmware,begin=p,end=p)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.led_write,begin=0x04282020,end=0x04282023)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.ddr_write,begin=0x20020000,end=0x2005ffff)
        self.u.hook_add(UC_HOOK_MEM_WRITE,lambda uc,a,addr,size,value,d:self.prologue_writes.append((addr,value)),
                        begin=0x04264000,end=0x04264fff)
        self.u.hook_add(UC_HOOK_MEM_READ,self.mmio_read,begin=0x2a100000,end=0x2a100fff)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.mmio_write,begin=0x2a100000,end=0x2a100fff)
        self.u.hook_add(UC_HOOK_MEM_WRITE,self.mmio_write,begin=0x10000000,end=0x11ffffff)

    def r(self,i):return self.u.reg_read(REGS[i])
    def ret(self,value=0):
        self.u.reg_write(UC_ARM_REG_R0,value&0xffffffff)
        self.u.reg_write(UC_ARM_REG_PC,self.u.reg_read(UC_ARM_REG_LR))
    def cstr(self,p):return bytes(self.u.mem_read(p,80)).split(b'\0')[0].decode('ascii')
    def finish_read(self):
        fd,dst,n,br=self.r(0),self.r(1),self.r(2),self.r(3)
        name,pos=self.handles[fd]
        data=self.files[name][pos:pos+n]
        self.u.mem_write(dst,data)
        self.u.mem_write(br,struct.pack('<I',len(data)))
        self.handles[fd]=(name,pos+len(data))
        self.reads.append((name,n))
        self.ret()

    def pulses(self,uc,pc,size,data):
        count,half=self.r(0),self.r(1)
        if half==TIMING['half']:self.led.append(count);return
        self.end=('fail',count) if half==TIMING['code_half'] else 'finish'
        uc.emu_stop()

    def led_write(self,uc,access,addr,size,value,data):
        self.led_writes.append(value)

    def ddr_write(self,uc,access,addr,size,value,data):
        if addr in (0x20021004,0x20041004,0x20020000,0x20040000):self.ddr_writes.append((addr,value))
        if addr==0x20020000:self.sram_dead=True

    def gpio_write(self,uc,access,addr,size,value,data):
        if value==0x02000000:self.step('card_power_off')

    def mailbox_write(self,uc,access,addr,size,value,data):
        self.mailbox[addr]=value
        if value==0xbabebabe:self.step('core1_parked')

    def go_write(self,uc,access,addr,size,value,data):
        if value:self.entry=value;self.step('release_both',value&1)

    def dead_sram(self,uc,pc,size,data):
        if self.sram_dead:raise AssertionError(f'code at {pc:#x} after the tail writes')

    def dead_sram_data(self,uc,access,addr,size,value,data):
        if self.sram_dead:raise AssertionError(f'access to {addr:#x} after the tail writes')

    def corrupt(self,uc,access,addr,size,value,data):
        uc.mem_write(addr,struct.pack('<I',0xdeadbeef))

    def step(self,name,*extra):
        self.handover.append((name,)+extra)
        if name==self.sd_dies_at:self.sd_dead=True
        if name=='card_power_off' and self.corrupt_second_copy:
            self.u.hook_add(UC_HOOK_MEM_READ,self.corrupt,begin=R.CODE_COPY+0x1000,end=R.CODE_COPY+0x1003)

    def firmware(self,uc,pc,size,data):
        if pc==R.FW_ENTRY:
            self.end='firmware';self.step('jump');uc.emu_stop();return
        if pc==R.DDR_INIT:raise AssertionError('0x10020394 is run as its four calls')
        if pc in (0x100202b8,0x1002d700):
            self.step({0x100202b8:'wn_2b8',0x1002d700:'wn_d700'}[pc],uc.reg_read(UC_ARM_REG_SP));self.ret();return
        cpsr=uc.reg_read(UC_ARM_REG_CPSR);icache=bool(uc.cpr_read(15,0,1,0,0,0,False)&0x1000)
        args=(self.r(0),self.r(1)) if pc==0x100235d0 else (self.r(0),)
        self.step(f'fw_{pc:x}',*args,uc.reg_read(UC_ARM_REG_SP),bool(cpsr&0x80),bool(cpsr&0x40),icache)
        if pc==0x10023cc4:
            # The firmware re-initialises DDR: nothing written to DDR before may be relied on.
            uc.mem_write(R.CODE_COPY,bytes(R.CODE_SIZE))
        self.ret()

    def code(self,uc,pc,size,data):
        if self.sram_dead and pc<0x20000:raise AssertionError(f'loader ROM {pc:#x} after the tail writes')
        if pc==0xa17c:raise AssertionError('full loader deinit would power the card off before logging')
        if pc==0x854:uc.mem_write(0x28000000,bytes(4))
        if pc in (0x854,0x6ec,0x5bc):
            self.step({0x854:'undo_82c',0x6ec:'counter_stop',0x5bc:'gic_off'}[pc]);self.ret();return
        if pc==0xa838:raise AssertionError('0xa838 runs as its logged parts')
        if pc in (0xa7f0,0xa778):
            self.step('ddr_part',pc,self.r(0),uc.reg_read(UC_ARM_REG_SP),bool(uc.cpr_read(15,0,1,0,0,0,False)&0x1000),
                      struct.unpack('<I',uc.mem_read(0x28000000,4))[0])
            self.ret(-1 if self.parts in self.ddr_timeouts else 0);self.parts+=1;return
        if pc in ROM_STUBS:
            self.rom.append((pc,self.r(0),self.r(1)))
            if pc==0x82c:uc.mem_write(0x28000000,struct.pack('<I',7))
            if pc==0x9c04:self.slot_at_mount=struct.unpack('<i',uc.mem_read(0x7f000010,4))[0]
            if pc==0x15f4 and self.r(1)==0:self.step('card_power_off')
            fail=(pc==0x9bd8 and self.card_init_error) or (pc==0x9c04 and self.mount_error)
            self.ret(-1 if fail else 0x7f0022a0 if pc==0x15bc else 0)
            return
        if pc==0xe6e6:
            self.callback=struct.unpack('<I',uc.mem_read(self.r(2)+4,4))[0]
            self.ret();return
        if pc==0xd2f4:
            name=self.cstr(self.r(0))
            if name not in self.files:self.ret(-1);return
            assert self.r(1)==0,'attempt to use unsupported ROM write-open'
            fd=len(self.handles)+1;self.handles[fd]=(name,0);self.ret(fd);return
        if pc==0xd38e:
            name,pos=self.handles[self.r(0)]
            if name.endswith('BOOTLOG.BIN') and pos==0:
                self.pending=[uc.reg_read(x) for x in REGS]
                uc.reg_write(UC_ARM_REG_R0,0x7f003900)
                uc.reg_write(UC_ARM_REG_R1,LBA-2048)
                uc.reg_write(UC_ARM_REG_R2,1)
                uc.reg_write(UC_ARM_REG_R3,0x7f800000)
                uc.reg_write(UC_ARM_REG_LR,0x18001)
                uc.reg_write(UC_ARM_REG_PC,self.callback)
            else:self.finish_read()
            return
        if pc==0x9b58:
            uc.mem_write(self.r(3),self.files['A:\\BOOTLOG.BIN'])
            self.ret();return
        if pc==0x18000:
            for reg,value in zip(REGS,self.pending):uc.reg_write(reg,value)
            self.pending=None;self.finish_read();return
        if pc==0xd4e0:self.ret();return
        if pc==0xd3de:raise AssertionError('ROM write stub must never be called')
        if pc==self.symbols['done']:
            self.end='done';uc.emu_stop();return

    def sector(self,arg):
        if not self.sdsc:return arg
        return None if arg%512 else arg//512

    def mmio_read(self,uc,access,addr,size,value,data):
        if addr==0x2a100030:uc.mem_write(addr,struct.pack('<I',self.status))
        if addr==0x2a10002c:
            word=struct.unpack('<I',uc.mem_read(addr,4))[0]
            uc.mem_write(addr,struct.pack('<I',word&~0x07000000))
        if addr==0x2a100020:
            chunk=self.readbuf[self.readback:self.readback+4]
            if self.bad_readback and self.records:chunk=bytes([chunk[0]^1])+chunk[1:]
            uc.mem_write(addr,chunk)
            self.readback+=4
            if self.readback==512:self.status=2

    def mmio_write(self,uc,access,addr,size,value,data):
        if 0x10000000<=addr<0x12000000:raise AssertionError('NOR write')
        if addr==0x2a10002c and value&0x06000000:self.resets+=1
        if addr==0x2a100030:self.status &= ~value
        if addr==0x2a10000c:
            arg=struct.unpack('<I',uc.mem_read(0x2a100008,4))[0]
            assert value in (READ,WRITE),hex(value)
            self.commands.append((value,arg))
            lba=self.sector(arg)
            # [0x28000000] = 0 (0x854) takes the SD host away; the logger restores 7 per write.
            gate=struct.unpack('<I',uc.mem_read(0x28000000,4))[0]
            if lba is None or gate!=7 or self.sd_dead or (value==WRITE and self.sd_error):self.status=0x8001;return
            if value==WRITE:
                assert self.card.get(lba)==bytes(self.files['A:\\BOOTLOG.BIN']) or self.records,'write to unproven sector'
                self.target=lba;self.fifo=bytearray();self.status=0x11
            else:
                self.readbuf=self.card.get(lba,bytes(512));self.readback=0;self.status=0x21
        if addr==0x2a100020:
            self.fifo+=struct.pack('<I',value)
            assert len(self.fifo)<=512
            if len(self.fifo)==512:
                self.card[self.target]=bytes(self.fifo)
                self.records.append(bytes(self.fifo))
                self.status=2

    def run(self):
        self.u.emu_start(b.LOAD,0,count=80000000)
        return self


class FileLogTest(unittest.TestCase):
    def test_actual_rom_write_is_unsupported(self):
        u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        u.mem_map(0,0x40000)
        u.mem_write(0,b.BOOT.read_bytes())
        u.reg_write(UC_ARM_REG_LR,0x18001)
        u.emu_start(0xd3df,0x18000,count=2)
        self.assertEqual(u.reg_read(UC_ARM_REG_R0),0x80002010)
    def test_loader_facts(self):
        rom=b.BOOT.read_bytes()
        # 0xa17c -> 0x5bc -> 0x454: GIC distributor and CPU interface control words set to 0.
        self.assertEqual(struct.unpack_from('<I',rom,0xa1e0)[0]&0xff000000,0xeb000000)
        self.assertEqual(rom[0x454:0x46c],bytes.fromhex('1c019fe50020a0e3041090e5002081e5001090e5002081e5'))
        self.assertEqual(struct.unpack_from('<I',rom,0xa44c)[0],0x714)
        # The driver writes transfer mode + command as one word (0x2998-0x299c), host 0x2a100000.
        self.assertEqual(rom[0x2998:0x29a0],bytes.fromhex('000881e10c0082e5'))
        self.assertEqual(struct.unpack_from('<I',rom,0x6c44)[0],0x2a100000)
        # Normal EG start 0xa1ec: bl 0xa17c ... bl 0x154 (sp 0x04008E00), bl 0xa838, b 0x12a5c(0x10020000).
        self.assertEqual(rom[0xa208:0xa20c]+rom[0xa228:0xa22c]+rom[0xa22c:0xa230]+rom[0xa238:0xa23c],
                         bytes.fromhex('dbffffeb'+'c9d7ffeb'+'810100eb'+'072200ea'))
        self.assertEqual(struct.unpack_from('<2I',rom,0x154),(0xe51fd004,0x04008e00))
        self.assertEqual(struct.unpack_from('<2I',rom,0xa8d4),(0x2002e000,0x2004e000))
    def test_reinit_order_matches_loader(self):
        m=Machine().run()
        calls=[pc for pc,_,_ in m.rom]
        self.assertEqual(calls[:8],[0x588,0x600,0x6cc,0x15bc,0x15f4,0x82c,0x9bd8,0x9c04])
        self.assertEqual(m.rom[0][1],0)
        self.assertEqual(m.rom[1][1:],(0x1d,0x714))
        self.assertEqual(m.rom[3][1],0xa9)
        self.assertEqual(m.rom[4][1:],(0x7f0022a0,1))
        self.assertEqual(m.rom[7][1],0)
        self.assertEqual(m.slot_at_mount,0)
    def test_full_diagnostic_sdhc(self):
        m=Machine().run()
        self.assertEqual([struct.unpack_from('<I',d,4)[0] for d in m.records],[2,0x12,3,4,5,6])
        self.assertEqual(m.commands,[(READ,LBA)]+[(WRITE,LBA),(READ,LBA)]*6)
        self.assertTrue(all(sum(struct.unpack('<16I',d[:64]))&0xffffffff==0 for d in m.records))
        self.assertTrue(all(n<=128 for _,n in m.reads))
        self.assertLess(len(m.stub),512)
        self.assertTrue(all(d[-16:]==SEED[-16:] for d in m.records))
        self.assertEqual(decode(m.records[-1])['stage'],6)
        self.assertEqual(decode(SEED)['stage'],0)
        damaged=bytearray(m.records[-1]);damaged[8]^=1
        with self.assertRaises(ValueError):decode(damaged)
        wm=b.recovery.b.WM_PATH.read_bytes()
        for off,n in b.recovery.b.HOOK_SITES:
            self.assertEqual(m.u.mem_read(0xcc420000+off,n),wm[off:off+n])
        self.assertEqual((m.led,m.end),([1,2,3,4,5],'finish'))
    def test_sdsc_byte_addressing(self):
        m=Machine(sdsc=True).run()
        self.assertEqual(m.commands[:3],[(READ,LBA),(READ,LBA*512),(WRITE,LBA*512)])
        self.assertEqual(m.resets,1)
        self.assertEqual(decode(m.card[LBA])['stage'],6)
        self.assertEqual((m.led,m.end),([1,2,3,4,5],'finish'))
    def test_card_init_error(self):
        m=Machine(card_init_error=True).run()
        self.assertEqual((m.led,m.end,m.commands),([1],('fail',1),[]))
    def test_mount_error(self):
        m=Machine(mount_error=True).run()
        self.assertEqual((m.led,m.end,m.commands),([1,2],('fail',2),[]))
    def test_corrupt_second_stage_never_runs(self):
        m=Machine(corrupt_stage=True).run()
        self.assertEqual((m.commands,m.led,m.end),([],[1,2,3],('fail',3)))
    def test_wrong_token_never_touches_card(self):
        m=Machine(bad_token=True).run()
        self.assertEqual((m.commands,m.led,m.end),([],[1,2,3,4],('fail',5)))
    def test_sector_with_other_data_is_never_written(self):
        m=Machine(card_differs=True).run()
        self.assertEqual(m.commands,[(READ,LBA),(READ,LBA*512)])
        self.assertEqual((m.records,m.led,m.end),([],[1,2,3,4],('fail',6)))
    def test_sd_error_stops_before_data(self):
        m=Machine(sd_error=True).run()
        self.assertEqual(m.commands,[(READ,LBA),(WRITE,LBA)])
        self.assertEqual((m.records,m.resets),([],1))
        self.assertEqual((m.led,m.end),([1,2,3,4,5],('fail',7)))
    def test_bad_readback_stops_before_next_stage(self):
        m=Machine(bad_readback=True).run()
        self.assertEqual(len(m.records),1)
        self.assertEqual(m.commands,[(READ,LBA),(WRITE,LBA),(READ,LBA)])
        self.assertEqual((m.led,m.end),([1,2,3,4,5],('fail',7)))
    def test_diagnostic_build_is_the_camera_proven_r3(self):
        stage=b.build_stage2(False)
        self.assertEqual(b.hashlib.sha256(stage).hexdigest(),'2a8215911d25afecbe9f3b5484e91be6aa16f862819be940b2327536f03aae48')
        self.assertEqual(b.hashlib.sha256(b.build_bootstrap(stage)).hexdigest(),
                         '66f89d0decda2d31e33f380cb441821e85790200306166dc65be97c5bc58eb48')
    def test_resume_follows_loader_path_into_repaired_copy(self):
        m=Machine(resume=True).run()
        self.assertEqual(m.end,'firmware')
        self.assertEqual([struct.unpack_from('<I',d,4)[0] for d in m.records],
                         [2,0x12,3,7,8,0x10]+[0x50+i for i in range(12) if i not in b.A838_SKIP]+
                         [0x11,0x5c,0x5d,0x5e,9,0xa,0xb,0xc,0xd,0xe,0x13]+list(range(0x20,0x40))+[0x40])
        self.assertTrue(all(sum(struct.unpack('<16I',d[:64]))&0xffffffff==0 for d in m.records))
        self.assertEqual(struct.unpack_from('<5I',m.records[-1],40),(0xffffffff,0,0,0,0))
        self.assertEqual(m.led,[])
        sp=R.DDR_INIT_SP
        # The loader's EG start order: 0x854 before 0xa838; 0xa838's parts on its stack, I-cache on, [0x28000000]=0.
        self.assertEqual(m.handover,[('counter_stop',),('gic_off',),('undo_82c',)]+
                                    [('ddr_part',fn,base,0x04008E00-16,True,0) for i,(base,fn) in enumerate(b.A838_PARTS)
                                     if i not in b.A838_SKIP]+
                                    [('core1_parked',),('wn_2b8',sp),('wn_d700',sp),
                                     ('fw_100235d0',0,1,sp,True,True,True),('fw_10023cc4',1,sp,True,True,True),
                                     ('fw_100235d0',0,2,sp,True,True,True),('fw_10023cc4',2,sp,True,True,True),
                                     ('card_power_off',),('release_both',1),('jump',)])
        self.assertEqual(m.ddr_writes,[(0x20021004,0),(0x20041004,0),(0x20020000,1),(0x20040000,1)])
        self.assertEqual(struct.unpack('<I',m.u.mem_read(0x28000000,4))[0],0)
        self.assertEqual(m.prologue_writes,[(0x04264000,0x21),(0x04264020,0x153b0803)])
        self.assertEqual(m.led_writes,[0x02000000])
        self.assertEqual([pc for pc,_,_ in m.rom].count(0x15f4),1)
        self.assertEqual(m.entry,b.TRAMP|1)
        self.assertEqual(m.window_writes,b.WINDOW_WRITES)
        self.assertEqual(bytes(m.u.mem_read(b.POST,len(m.post)))[528:],m.post[528:])
        u=m.u
        self.assertTrue(u.cpr_read(15,0,1,0,0,0,False)&1)
        self.assertEqual(u.cpr_read(15,0,2,0,0,0,False),R.PT_RAM)
        wn=R.WN_PATH.read_bytes();wm=R.WM_PATH.read_bytes()
        expected=bytearray(wn[:R.CODE_SIZE-R.FW_OFF])
        for off,data in b.resume_patches():expected[off:off+len(data)]=data
        # The copy's reset path jumps over 0x10020394 and the window writes to 0x1002be44 (bl 0x1002c300).
        self.assertEqual(expected[0xbdc0:0xbdc4].hex(),'1f0000ea')
        self.assertEqual(u.mem_read(R.CODE_COPY+R.FW_OFF,len(expected)),expected)
        # r13: WN runs as it is: hooks, flash re-read and map-back keep WN's bytes; the ring section is cacheable.
        for off,n in R.HOOK_SITES:self.assertEqual(u.mem_read(R.CODE_COPY+R.FW_OFF+off,n),wn[off:off+n])
        for off,was,new in R.CODE_EDITS:
            if off!=0xbdc0:self.assertEqual(u.mem_read(R.CODE_COPY+R.FW_OFF+off,len(was)),was)
        self.assertEqual(struct.unpack('<I',u.mem_read(R.PT_RAM+0xd03*4,4))[0],0xd0314426)
        for va,pa in [(b.TRAMP,b.TRAMP),(R.FW_ENTRY,R.CODE_COPY+R.FW_OFF),(0x101AAAC6,0xCC5AAAC6)]:
            desc=struct.unpack('<I',u.mem_read(R.PT_RAM+(va>>20)*4,4))[0]
            self.assertEqual((desc&3,desc&16),(2,0))
            self.assertEqual((desc&0xfff00000)+(va&0xfffff),pa)
        # Core 1, sent by the loader's mailbox to core1_wait in boot SRAM (MMU off, own registers),
        # follows core1_go into the same entry; without the go word it keeps waiting.
        park=m.mailbox[0x04008ff0]
        self.assertTrue(b.POST<park<b.POST_LIMIT and park&1)
        def core1(go):
            v=Uc(UC_ARCH_ARM,UC_MODE_ARM);v.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
            for start,size in [(R.NOR_BASE,0x2000000),(R.CODE_COPY,R.CODE_SIZE),(b.TRAMP,0x1000),(0x04008000,0x1000)]:
                v.mem_map(start,size);v.mem_write(start,bytes(u.mem_read(start,size)))
            v.mem_write(b.POST+524,struct.pack('<I',go))
            v.reg_write(UC_ARM_REG_CPSR,0x1d3)
            seen=[]
            v.hook_add(UC_HOOK_CODE,lambda uc,pc,size,data:(seen.append(pc),uc.emu_stop()),begin=R.FW_ENTRY,end=R.FW_ENTRY)
            # Unicorn rejects WFE (the first instruction of core1_wait); on the A7 it is a hint: skip it.
            v.hook_add(UC_HOOK_CODE,lambda uc,pc,size,data:uc.reg_write(UC_ARM_REG_PC,(pc+2)|1),begin=park&~1,end=park&~1)
            v.emu_start(park,0,count=1000)
            return v,seen
        self.assertEqual(core1(0)[1],[])
        v,seen=core1(m.entry)
        self.assertEqual(seen,[R.FW_ENTRY])
        self.assertEqual(v.cpr_read(15,0,2,0,0,0,False),R.PT_RAM)
        self.assertTrue(v.cpr_read(15,0,1,0,0,0,False)&1)
    def test_a838_parts_match_rom(self):
        rom=b.BOOT.read_bytes()
        targets=[]
        for i in range(12):
            at=0xa840+8*i
            imm=struct.unpack_from('<I',rom,at)[0]&0xffffff
            targets.append(at+8+((imm-(1<<24) if imm&0x800000 else imm)<<2))
        self.assertEqual(list(zip(struct.unpack_from('<12I',rom,0xa8d4),targets)),b.A838_PARTS)
        self.assertEqual(rom[0xa89c:0xa8c8].hex(),
            '60109fe50000a0e3040081e5021881e2040081e5211a41e20100a0e3000081e5801881e0000081e51080bde8')
        self.assertEqual(struct.unpack_from('<I',rom,0xa904)[0],0x20021000)
        # 0x854 = [0x28000000]=0, [0x2B000004]=0; start-up 0x82c writes 7 there.
        self.assertEqual(rom[0x82c:0x86c].hex(),
            '0a13a0e30700a0e3000081e52b14a0e30000a0e3040081e51eff2fe1b61f8fe24620a0e384feffea'
            '0a13a0e30000a0e3000081e52b14a0e3040081e51eff2fe1')
    def test_a838_part_timeouts_are_logged(self):
        # Calls 1 and 7 are parts 1 and 8: part 6 (0x2002c800) is skipped and never called.
        m=Machine(resume=True,ddr_timeouts=(1,7)).run()
        rec={struct.unpack_from('<I',d,4)[0]:d for d in m.records}
        self.assertEqual(struct.unpack_from('<I',rec[0x50],56)[0],0)
        self.assertEqual(struct.unpack_from('<I',rec[0x5a],56)[0],(1<<1)|(1<<8))
        self.assertNotIn(0x56,rec);self.assertNotIn(0x5b,rec)
        self.assertNotIn(0x2002c800,[s[2] for s in m.handover if s[0]=='ddr_part'])
        self.assertEqual(m.end,'firmware')
    def test_resume_stops_with_code_1_when_the_log_dies(self):
        m=Machine(resume=True,sd_dies_at='gic_off').run()
        self.assertEqual(m.end,('fail',1))
        self.assertEqual([struct.unpack_from('<I',d,4)[0] for d in m.records],[2,0x12,3,7])
        self.assertEqual(m.handover,[('counter_stop',),('gic_off',)])
        self.assertEqual(m.led,[])
    def test_ddr_scan_reports_dead_points(self):
        m=Machine(resume=True,dead_ddr=(17,30)).run()
        rec=[d for d in m.records if struct.unpack_from('<I',d,4)[0]==0x40][0]
        good,bad,first,value=struct.unpack_from('<4I',rec,40)
        self.assertEqual((bad,good),((1<<17)|(1<<30),0xffffffff&~((1<<17)|(1<<30))))
        self.assertEqual((first,value),(0x80000100+(17<<26),0))
        self.assertEqual(m.end,'firmware')
    def test_ddr_init_is_four_calls(self):
        wn=R.WN_PATH.read_bytes()
        self.assertEqual(wn[0x394:0x3c8].hex(),
            '10402de90040a0e30110a0e30400a0e1890c00eb0100a0e3440e00eb0210a0e30400a0e1840c00eb1040bde80200a0e33e0e00ea')
    def test_wn_prologue_facts(self):
        wn=R.WN_PATH.read_bytes()
        w=lambda va:struct.unpack_from('<I',wn,va-R.FW_ENTRY)[0]
        # 0x1002bd9c-0x1002bdc0: [0x04264000]=0x21, [+0x20]=lit, sp=0x04008F00, bl 0x100202b8, bl 0x1002d700, bl 0x10020394
        self.assertEqual((w(0x1002bfe4),w(0x1002bfe8),w(0x1002bfec)),(0x04264000,0x153b0803,R.DDR_INIT_SP))
        self.assertEqual([w(a) for a in (0x1002bda0,0x1002bda4,0x1002bdac,0x1002bdb8,0x1002bdbc,0x1002bdc0)],
                         [0xe3a01021,0xe5801000,0xe5801020,0xebffd13e,0xeb00064f,0xebffd173])
    def test_resume_never_starts_a_bad_second_copy(self):
        m=Machine(resume=True,corrupt_second_copy=True).run()
        self.assertEqual((m.end,m.handover[-1]),(('fail',8),('card_power_off',)))
    def test_bad_boot_sram_is_logged_not_run(self):
        m=Machine(resume=True,bad_sram=True).run()
        self.assertEqual(m.end,('fail',9))
        self.assertEqual(struct.unpack_from('<I',m.records[-1],4)[0],0x1f)
        self.assertNotIn(('release_both',1),m.handover)
    def test_window_writes_are_wn_reset_path(self):
        # Run WN's own 0x1002bdc4-0x1002be44 and record its stores.
        wn=R.WN_PATH.read_bytes()
        u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        u.mem_map(0x10020000,0x20000);u.mem_write(0x10020000,wn[:0x20000]);u.mem_map(0x20016000,0x1000)
        seen=[]
        u.hook_add(UC_HOOK_MEM_WRITE,lambda uc,a,addr,size,value,d:seen.append((addr,value)),begin=0x20016000,end=0x20016fff)
        u.emu_start(0x1002bdc4,b.WINDOWS_END)
        self.assertEqual(seen,b.WINDOW_WRITES)
        self.assertEqual(struct.unpack_from('<I',wn,b.WINDOWS_END-R.FW_ENTRY)[0]>>24,0xeb)
    def test_post_fits_boot_sram_below_the_stacks(self):
        post,entry=b.build_post()
        self.assertLessEqual(b.POST+len(post),b.POST_LIMIT)
        self.assertLess(b.POST_LIMIT,0x04008E00-0x100)
        self.assertEqual(entry,b.POST+528)
        # WN's table: boot SRAM is XN, the trampoline section is identity and executable.
        wn=R.WN_PATH.read_bytes()
        desc=lambda va:struct.unpack_from('<I',wn,R.STATIC_PT_OFF+(va>>20)*4)[0]
        self.assertTrue(desc(b.POST)&16)
        self.assertEqual((desc(b.TRAMP)>>20,desc(b.TRAMP)&3,desc(b.TRAMP)&16),(b.TRAMP>>20,2,0))
        self.assertGreaterEqual(b.TRAMP,R.CODE_COPY+R.CODE_SIZE)
    def test_card_build_fits_one_sector(self):
        stage=b.build_stage2(False)
        stub=b.build_bootstrap(stage)
        self.assertLess(len(stub),512)
        self.assertEqual(stub[-16:-8],b'SAPP'+struct.pack('<I',b.LOAD))


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FileLogTest))
    b.OUT.mkdir(exist_ok=True)
    stage=b.build_stage2(True)
    (b.OUT/'tests.json').write_text(json.dumps(dict(passed=result.wasSuccessful(),tests=result.testsRun,mode='resume',
        stage2_sha256=b.hashlib.sha256(stage).hexdigest(),
        sapp_sha256=b.hashlib.sha256(b.build_bootstrap(stage,progress=False)).hexdigest(),
        scope='Unicorn instructions; ROM read/mount and SDHCI/card mocked; LED loops shortened. '
              'Not camera verification.'),indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
