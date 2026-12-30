import sys
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
from ipc_trials import *
from sdk_trials import unpack
reader_test="""
import sys, time,json
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import omni
with omni.reader() as api:
    assert api.info['version']=='2026.12.29.6'
    assert not api.available_devices()
    print('EMPTY',flush=True)
    chosen=input()
    options=api.available_devices()
    assert len(options)==1 and options[0]['id']==chosen and options[0]['connected'],options
    assert not api.info['devices']
    sub=api.follow(chosen)
    count=0
    until=time.monotonic()+18
    while count<2 and time.monotonic()<until:
        try:data=sub.next()
        except omni.RuntimeFault as e:
            if e.code in ('CALIBRATING','NO_NEW_EVENT'):
                time.sleep(.07);continue
            raise
        assert data['schema']=='omni.metrics.v1' and data['source']=='virtual'
        assert not {'raw','rows','samples'} & data.keys() and data['remaining_ms']>0
        count+=1
    assert count==2
    print('READ',flush=True)
    assert input()=='released'
    assert api.available_devices()==[]
    try:sub.next()
    except omni.RuntimeFault as e:assert e.code in ('DISCONNECTED','REVOKED')
    else:raise AssertionError('stale')
    print('RELEASED',flush=True)
"""
def test(home):
    kit=unpack(home);root=stage(home,'Mac312')
    record=root.parent/'service/shared-v1.json'
    try:
        with link(home,root,'skill') as c:
            with sp.Popen([P(sys.executable).resolve(),'-ISB','-c',reader_test],env=env_for(home),cwd=kit,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE) as p:
                def expect(s):
                    m=p.stdout.readline().decode().strip()
                    if m!=s:
                        print(p.stderr.read().decode()[-1000:]);raise AssertionError((m,s))
                    print('PASS',s,'owner',c.info['pid'],'SDK reader',p.pid,flush=True)
                try:
                    expect('EMPTY')
                    assert c.connect('virtual')['connected']
                    p.stdin.write(b'virtual\n');p.stdin.flush()
                    expect('READ')
                    c.release()
                    p.stdin.write(b'released\n');p.stdin.flush()
                    expect('RELEASED')
                    assert p.wait(10)==0
                finally:p.stdin.close()
    finally:
        t=time.monotonic()
        while record.exists() and time.monotonic()-t<14:time.sleep(.1)
        assert not record.exists()
        time.sleep(.35)
if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=D/'temp') as t:test(P(t))
