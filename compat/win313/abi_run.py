from pathlib import Path as P
import io,os,sys,subprocess as sp,json,hashlib,zipfile,tempfile,sysconfig,importlib.util,marshal,struct
assert sys.version_info[:2] in [(3,12),(3,13)]
r=P('review').absolute()
sub='cp313/' if sys.version_info.minor==13 else ''
label='cp313' if sub else 'cp312'
zpath=r/'runtime/installer/payload.zip'
base=r/'skill/skills/omni-eeg/scripts'
with tempfile.TemporaryDirectory() as t:
 d=P(t)
 env=dict(HOME=t,USERPROFILE=t,APPDATA=t,LOCALAPPDATA=t,TMP=t,TEMP=t,TMPDIR=t,PATH='/bin:/usr/bin')
 cmd=[sys.executable,'-ISB','-X','pycache_prefix='+str(d/'cache')]
 # A bad usage exit proves the installer loaded its matching entry without installing anything.
 p=sp.run([*cmd,zpath/sub],env=env,cwd=t,capture_output=True,timeout=15)
 assert p.returncode==2 and '需要指定版本'.encode() in p.stderr,p.stderr[:300]
 print('PASS',label,'real Python selector and wrong-argument refusal')
 with zipfile.ZipFile(zpath) as z:
  count=0
  for n in z.namelist():
   if not n.startswith(sub+'dist/'):continue
   b=z.read(n)
   if n.endswith('.pyc'):
    assert b[:4]==importlib.util.MAGIC_NUMBER
    marshal.loads(b[16:]);count+=1
   path=d/n[len(sub+'dist/'):]
   path.parent.mkdir(exist_ok=True,parents=True);path.write_bytes(b)
  assert count==42
  dep=json.loads(z.read(sub+'Windows.json'))
  wheel=next(k for k in dep['wheels'] if k.startswith('websockets-'))
  src=P(os.environ['BASE'])/'OmniRuntime/runtime/vendor'/wheel
  assert hashlib.sha256(src.read_bytes()).hexdigest()==dep['wheels'][wheel]['sha256']
  assert hashlib.sha256(src.read_bytes()).hexdigest()==dep['files']['vendor/'+wheel]
  (d/'vendor').mkdir(exist_ok=True)
  (d/'vendor'/wheel).write_bytes(src.read_bytes())
 print('PASS',label,'all 42 runtime modules loaded as compatible code objects')
 link=base/('runtime_link313.pyc' if sub else 'runtime_link.pyc')
 assert link.read_bytes()[:4]==importlib.util.MAGIC_NUMBER
 lines=b'["health",""]\n["status",""]\n["event",""]\n["list",""]\n["capabilities",""]\n["health",""]\n'
 p=sp.run([*cmd,d/'broker.pyc',d/'state'],env=env,cwd=t,input=lines,capture_output=True,timeout=15)
 assert not p.returncode,(p.returncode,p.stderr[-450:])
 a,s,evt,l,registry,b=[json.loads(i)['result'] for i in p.stdout.splitlines()]
 assert a==b and a['protocol']=='omni.device-hub/2' and a['devices']==0 and not s['ready'] and not s['connected'] and evt is None
 assert l==['virtual','virtual2',*sorted(x['device_id'] for x in registry['profiles'] if x['category']=='synthetic' and x['device_id'].startswith('sim-')),'musmet']
 print('PASS',label,'real service pid',a['pid'],'no device or grant; list',l)
 # Compile all creator scripts on the selected Python to catch minor-specific grammar errors.
 for p in base.glob('*.py'):compile(p.read_bytes(),p.name,'exec')
 with zipfile.ZipFile(P((r/'wave-results/packaged').read_text())/'OmniWave-Windows.zip') as z:
  desktop=z.read('portable/desktop.py')
  compile(desktop,'desktop.py','exec')
  assert hashlib.sha256(desktop).digest() in z.read('portable/Wave.exe')
 print('PASS',label,'Skill syntax, Wave source and PE pin. No Windows OS result.')
 import time
 def service_trial(source):
  key='lab.wave.local/1.0.0/'+'ab'*32
  with sp.Popen([*cmd,d/'broker.pyc',d/'trial'],env=env,cwd=t,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE) as p:
   def rpc(op,ident=''):
    p.stdin.write(json.dumps([op,ident]).encode()+b'\n');p.stdin.flush()
    return json.loads(p.stdout.readline())['result']
   try:
    assert not rpc('status')['connected']
    assert rpc('connect',source)['connected']
    health=rpc('health')
    assert health['devices']==1 and health['pid']==p.pid
    assert rpc('app',key) is True
    assert rpc('event',key) is None
    start=time.monotonic()
    if source=='musmet':
     status=rpc('status')
     assert status['connected'] and not status['ready'] and status['device_id']==source and '未核实 O1、O2' in status['reason']
     assert rpc('allow',key) is False and rpc('event',key) is None
     assert rpc('disconnect') and rpc('library') and rpc('disconnect') and rpc('health')['devices']==0
     print('PASS',label,'MUSMET connected for quality only, O1/O2 unverified, play and event refused')
     return
    while not rpc('status')['ready'] and time.monotonic()-start<12: time.sleep(.2)
    status=rpc('status')
    assert status['ready'] and status['device_id']==source and status['hz']>=250,status.get('reason')
    assert rpc('allow',key) is True
    event=rpc('event',key)
    assert event and 'raw' not in event and 'samples' not in event
    assert rpc('revoke',key) is True and rpc('event',key) is None
    assert rpc('allow',key) is True and rpc('event',key[:-1]+'f') is None
    assert rpc('event',key) is None
    assert rpc('library') is True
    assert rpc('app',key) and rpc('event',key) is None
    assert rpc('disconnect') is True
    assert rpc('library') is True and rpc('disconnect') is True and rpc('health')['devices']==0
    print('PASS',label,source,'ready',status['hz'],'Hz; consent, event, revoke, mismatched ID, re-entry and disconnect',round(time.monotonic()-start,2),'s')
   finally:
    p.stdin.close()
    try:p.wait(timeout=5)
    except sp.TimeoutExpired:p.kill();p.wait()
    if p.returncode:print('service stopped',p.returncode,p.stderr.read()[-200:])
 for src in ('virtual','musmet'):service_trial(src)
