import sys
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
from core_trials import *
import contextlib, concurrent.futures,threading
sys.path.insert(0,str(D/'src/client'))
from omni import Client,RuntimeFault
@contextlib.contextmanager
def link(home, root,role):
    cmd=[P(sys.executable).resolve(),'-ISB','-X','pycache_prefix=/dev/null', D/'out/runtime_link.pyc',root,role]
    with sp.Popen(cmd,env=env_for(home),cwd=root,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE) as p:
        try:
            with Client(p.stdout,p.stdin) as c:
                assert c.info['version']==b.V and c.info['api_version']=='1.0'
                yield c
        finally:
            if not p.stdin.closed:p.stdin.close()
            p.wait(10)
            if p.returncode: print(p.stderr.read().decode()[-600:])
def read(sub):
    for _ in range(160):
        try: data=sub.next(500)
        except RuntimeFault as e:
            if e.code in ('NO_NEW_EVENT','STALE','CALIBRATING'):
                time.sleep(.1);continue
            raise
        assert not {'samples','raw'}&data.keys()
        return data
    raise RuntimeError('no signal')
def blocked(f):
    try:f()
    except RuntimeFault as e:return str(e)
    raise AssertionError('unexpected access')
def check(home):
    root=stage(home,'Mac312')
    record=root.parent/'service/shared-v1.json'
    try:
        with link(home,root,'wave') as w,link(home,root,'skill') as s,link(home,root,'reader') as r:
            pid=w.info['pid']
            assert pid==s.info['pid'] and w.info['instance']==s.info['instance'] and w.info['session']!=s.info['session']
            print('Mac OS peer & two clients',pid,w.info['client_pid'],s.info['client_pid'],flush=True)
            assert not r.sources() and r.available_devices()==[]
            blocked(lambda:r.follow('virtual'))
            assert not w.status()['connected'] and not s.status()['connected']
            assert w.connect('virtual')['connected'] and s.connect('virtual')['connected']
            assert w.call('runtime.health')['active_sources']==1
            print('reader after explicit choice',r.sources(),flush=True)
            t=time.monotonic()
            while not w.status()['ready'] and time.monotonic()-t<12:time.sleep(.2)
            assert w.status()['ready'] and s.status()['ready']
            for app,c in [('wave',w),('skill',s)]:
                c.open('lab.'+app+'.local/1.0.0/'+'ab'*32)
                blocked(c.subscribe)
                c.authorize(consent=True,seconds=60)
            a=w.subscribe();d=s.subscribe();e=r.follow('virtual')
            stop=threading.Event()
            def pump(sub):
                n=0
                while not stop.is_set():
                    read(sub)
                    n+=1
                    time.sleep(.045)
                return n
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                left=pool.submit(pump,a);right=pool.submit(pump,d)
                try:
                    for _ in range(3):read(e)
                finally:stop.set()
                n,m=left.result(),right.result()
            print('PASS 3 readers, one service and shared input, overlap counts',n,m,3,flush=True)
            assert n>3 and m>3
            w.revoke();blocked(a.next);w.release(); read(d);read(e)
            s.revoke();blocked(d.next);s.release()
            print('PASS independent revoke and final refusal',blocked(e.next),flush=True)
            assert r.available_devices()==[]
    finally:
        t=time.monotonic()
        while record.exists() and time.monotonic()-t<13:time.sleep(.1)
        assert not record.exists()
        time.sleep(.4)
if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=D/'temp') as t:check(P(t))
