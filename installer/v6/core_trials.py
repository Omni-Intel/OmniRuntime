import os,runpy,sys,subprocess as sp,time,json,tempfile
from pathlib import Path as P
D=P(__file__).resolve().parent
stage=runpy.run_path(str(D/'local-test.py'))['stage']
import builder as b
def env_for(home):
 return dict(PATH='/usr/bin:/bin',HOME=str(home),USERPROFILE=str(home),TMPDIR=str(home),TMP=str(home),TEMP=str(home))
def broker(home,abi):
 label=abi
 d=stage(home,abi)
 env=env_for(home); t=home
 cmd=[sys.executable if abi!='313' else b.CP313,'-ISB','-X','pycache_prefix=/dev/null']
 if abi=='Mac312':
  sp.run([*cmd,'-c','import sys;sys.path.insert(0,sys.argv[1]);from omni_device import board_api; print("Mac SDK import",board_api().__name__)',d],env=env,cwd=home,check=True)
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
if __name__=='__main__':
 for abi in sys.argv[1:] or ('Mac312','312','313'):
  with tempfile.TemporaryDirectory(dir=D/'temp') as t: broker(P(t),abi)
