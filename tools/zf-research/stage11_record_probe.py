"""Z50 RAM snapshots around an explicitly requested five-second recording.
No arbitrary memory writes or MMIO reads. No video-setting changes.
--record requires the owner's authorization; --manual only observes RAM.
"""
from pathlib import Path
import sys,json,struct,time,datetime,subprocess
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'emulator/tools/z50_usb'))
if not any(x in sys.argv for x in ('--record','--manual')): raise SystemExit('Choose --record or --manual')
if '--worker' not in sys.argv:
 out=R/('stage11-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
 p=subprocess.Popen([sys.executable,__file__,*sys.argv[1:],'--worker',str(out)],creationflags=subprocess.CREATE_NO_WINDOW)
 try: code=p.wait(timeout=55)
 except subprocess.TimeoutExpired:
  p.kill();p.wait();print('USB deadline; camera state unknown. Stop recording manually if still running.',flush=True);code=2
 print(str(out),flush=True);raise SystemExit(code)
from z50_ptp import WpdCamera
from z50_debug import DebugClient
from z50_probe import decode_events
OUT=Path(sys.argv[-1]);report={'memory_writes':False,'mmio_reads':False,'atomic':False,'snapshots':[],'steps':[]}
def save(): OUT.write_text(json.dumps(report,indent=2),encoding='utf-8')
def step(name,result):
 report['steps'].append(dict(name=name,result=result,utc=datetime.datetime.now(datetime.timezone.utc).isoformat()));save();print(name,result,flush=True)
def block(c,a,n):
 if not (0xc1800000<=a<a+n<=0xc3000000 and a%4==0 and 0<n<=0x400): raise ValueError('RAM pointer outside bounded region')
 return b''.join(c.words(a+i) for i in range(0,n,16))[:n]
def snapshot(c,name):
 snap={'phase':name,'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'blocks':[]};report['snapshots'].append(snap);save()
 def take(label,a,n):
  data=block(c,a,n);snap['blocks'].append(dict(name=label,address=hex(a),data=data.hex()));save();return data
 snap['properties']={hex(p):c.property(p) for p in (0xd1a6,0xd1a2,0xd0a0)}
 alloc=take('allocator',0xc1d87900,0x40)
 mask=struct.unpack_from('<H',alloc)[0]
 for slot in range(10):
  if not mask&(1<<slot):continue
  ctx=take(f'context_{slot}',0xc1d87720+slot*48,48)
  ptr=struct.unpack_from('<I',ctx,44)[0]
  if not 0xc1800000<=ptr<0xc3000000:continue
  desc=take(f'list_{slot}',ptr,16);ptr=struct.unpack_from('<I',desc)[0];count=desc[4]
  if not 0<count<=32:raise ValueError('Unexpected node count')
  nodes=take(f'nodes_{slot}',ptr,count*16)
  for off in range(0,len(nodes),16):
   if nodes[off]==0:
    state=struct.unpack_from('<I',nodes,off+12)[0]
    take(f'state_{slot}_{off//16}_ch{nodes[off+1]}',state,64)
 take('encoder_ring_indices',0xc1d774b0,32)
 take('encoder_ring',0xc1d77264,0x100)
 snap['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();save()
with WpdCamera(require_vid='vid_04b0&pid_0444') as cam:
 c=DebugClient(cam)
 app_original=None;app_changed=False;lv_started=False
 try:
  info=cam.device_info();step('camera',dict(model=info['model'],version=info['version']))
  if info['model']!='Z 50':raise ValueError('Wrong camera')
  step('debugger',c.probe());c.require_video()
  lv_original=c.property(0xd1a2)
  if lv_original!=0 and '--manual' not in sys.argv:raise ValueError('USB LiveView already active; avoid interfering with existing session')
  snapshot(c,'before')
  if '--record' in sys.argv:
   if '--remote' in sys.argv:
    app_original=c.property(0xd1f0);step('application_mode_before',app_original)
    if app_original!=1:
     resp=cam.write(0x1016,(0xd1f0,),b'\x01');step('application_mode_set',resp)
     if resp[0]!=0x2001:raise RuntimeError('Remote mode refused')
     app_changed=True
    if lv_original==0:
     resp=cam.send(0x9201);step('start_liveview',resp)
     if resp[0]!=0x2001:raise RuntimeError('LiveView refused')
     lv_started=True;time.sleep(.5)
   started=False
   try:
    resp=cam.send(0x920a);step('start',resp)
    if resp[0]!=0x2001:raise RuntimeError('Start refused; no settings changed')
    started=True;t=time.monotonic()
    time.sleep(1);snapshot(c,'during')
    time.sleep(max(0,5-(time.monotonic()-t)))
   finally:
    if started:step('stop',cam.send(0x920b))
   time.sleep(2);snapshot(c,'after')
  else:
   for i in range(12):
    time.sleep(2);snapshot(c,f'manual_{i}')
  data,resp=cam.read(0x90c7);step('events',dict(response=resp,events=decode_events(data)))
  report['outcome']='completed'
 except Exception as e:
  report['outcome']='error';report['error']=repr(e);print(repr(e),flush=True)
 finally:
  try:
   if lv_started:step('end_liveview',cam.send(0x9202))
   if app_changed:
    step('application_mode_restore',cam.write(0x1016,(0xd1f0,),bytes([app_original])))
    step('application_mode_after',c.property(0xd1f0))
  except Exception as e:report['restore_error']=repr(e)
  report['audit']=c.audit;save()
raise SystemExit(0 if report.get('outcome')=='completed' and 'restore_error' not in report else 1)
