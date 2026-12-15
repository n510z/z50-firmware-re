"""Bounded live Z50 RAM acquisition; no MMIO, writes, mode changes or capture commands."""
from pathlib import Path
import sys,json,struct,subprocess,datetime
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'emulator/tools/z50_usb'))
PROFILE='active' if '--active' in sys.argv else 'identity' if '--identity' in sys.argv else 'ram'
OUT=R/f'stage10-live-{PROFILE}-20261113.json'
if '--worker' not in sys.argv:
 if OUT.exists(): raise SystemExit('Refusing overwrite')
 p=subprocess.Popen([sys.executable,__file__,'--worker']+(['--'+PROFILE] if PROFILE!='ram' else []),creationflags=subprocess.CREATE_NO_WINDOW)
 try: raise SystemExit(p.wait(timeout=25))
 except subprocess.TimeoutExpired:
  p.kill();p.wait();print('Host deadline reached; no automatic retry');raise SystemExit(2)
from z50_ptp import WpdCamera
from z50_debug import DebugClient
report={'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'memory_writes':False,'mmio_reads':False,'atomic':False,'blocks':[]}
def save(): OUT.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
save()
try:
 with WpdCamera(require_vid='vid_04b0&pid_0444') as cam:
  c=DebugClient(cam)
  ident=cam.device_info()
  report['camera']={k:v for k,v in ident.items() if k!='serial_number'}
  report['debugger']=c.probe();c.require_video();save()
  blocks=([('s138_meta',0x11d89370,0x20),('s138_init',0x1067d8b0,0x10),('s138_loader',0x11e17784,0x40),('pipeline_contexts',0xc1d87720,0x180)] if PROFILE=='identity' else [('mode8_nodes',0xc18b29e0,0x170),('recording_state',0xc18b2720,0x40),('allocator',0xc1d87900,0x40),('research_mode',0xd0395ec0,0x30),('format_code',0x10127e50,0x60)])
  if PROFILE=='active': blocks=[('active_contexts',0xc1d878a0,0x60)]
  for name,a,n in blocks:
   row={'name':name,'address':hex(a),'data':''};report['blocks'].append(row)
   for off in range(0,n,16):
    row['data']+=c.words(a+off).hex();save()
   row['complete']=True
   data=bytes.fromhex(row['data'])
   if name=='active_contexts':
    for off in range(0,n,48):
     ptr=struct.unpack_from('<I',data,off+44)[0]
     if 0xc1800000<=ptr<0xc3000000 and ptr%4==0:
      blocks.append((f'list_{off//48+8}',ptr,16))
   elif name.startswith('list_'):
    ptr,count=struct.unpack_from('<I',data)[0],data[4]
    if 0xc1800000<=ptr<0xc3000000 and ptr%4==0 and 0<count<=32:
     blocks.append(('nodes_'+name,ptr,count*16))
   elif name.startswith('nodes_'):
    for off in range(0,n,16):
     ptr=struct.unpack_from('<I',data,off+12)[0]
     if data[off]==0 and 0xc1800000<=ptr<0xc3000000 and ptr%4==0:
      blocks.append((f'state_{name}_{off//16}',ptr,64))
  report['mode_after']=c.property(0xd1a6);report['outcome']='captured';report['transactions']=c.audit;save()
except Exception as e:
 report['outcome']='error';report['error']=repr(e);save();raise
print(json.dumps(report,indent=2))
