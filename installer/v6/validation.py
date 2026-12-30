import hashlib,sys,tempfile,runpy,shutil,threading,json,io,ssl,os,re,stat,fcntl,subprocess as sp,contextlib,zipfile
from email.message import Message
from pathlib import Path as P
from unittest.mock import patch
D=P(__file__).resolve().parent;sys.path.insert(0,str(D))
kit=runpy.run_path(str(D/'local-test.py'))
s=kit['setup']
from sdk_build import NAME,KIT
from builder import digest,V
from core_trials import env_for
payload=D/'out/payload.zip'
seen=[]
def ok(name):
    seen.append(name)
    print('PASS',name,flush=True)
def fail(name,expect,call):
    try:call()
    except s.PreparationError as e:assert e.code==expect,(name,e.code)
    except s.FetchError as e:assert expect in str(e)
    else:raise AssertionError('unexpected '+name)
    ok(name)
@contextlib.contextmanager
def hold(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(b'lock')
    script="""import fcntl,sys
with open(sys.argv[1],'r+b') as f:
    fcntl.flock(f,fcntl.LOCK_EX);print('locked',flush=True);sys.stdin.readline()"""
    with sp.Popen([sys.executable,'-ISB','-c',script,path],stdin=sp.PIPE,stdout=sp.PIPE) as child:
        assert child.stdout.readline()==b'locked\n'
        try:yield
        finally:
            child.stdin.close()
            assert child.wait(5)==0 and path.read_bytes()==b'lock'
def check(home):
    base=home/'Library/Application Support/OmniRuntime';base.mkdir(parents=True)
    dst=base/V
    wheels=home/'wheels';wheels.mkdir()
    old=base/'2026.12.29.3';old.mkdir()
    keep=old/'data';keep.write_bytes(b'untouched')
    require=lambda:s.required(base,payload)
    prep=lambda:s.prepare(base,payload,wheels,None,lambda msg:None)
    with patch.dict(os.environ,env_for(home)):
        for path in [base/'service',base/'internal-2026.12.29.5/service',old/'service',home/'.quanyu-eeg/runtime']:
            with hold(path/'owner.lock'):
                fail(str(path.relative_to(home))+' busy','ACTIVE',require)
        newer=base/'2026.12.29.9';newer.mkdir()
        fail('future version no downgrade','CONFLICT',require)
        newer.rename(home/'placeholder')
        damaged=home/'damaged.zip';damaged.write_bytes(b'!'+payload.read_bytes()[1:])
        fail('wrong SHA same size','PAYLOAD',lambda:s.required(base,damaged))
        symbolic=home/'symbolic.zip';symbolic.symlink_to(payload)
        fail('redirected local asset','PAYLOAD',lambda:s.required(base,symbolic))
        spec=require();assert len(spec)==4
        fail('no external wheel injection','DEPENDENCY',lambda:s.download(dict(spec,extra={}),wheels,None,print))
        token=threading.Event();token.set()
        fail('cancel before preparation','CANCELLED',lambda:s.prepare(base,payload,wheels,token,print))
        token.clear()
        def cancel(msg):
            if '依赖' in msg:token.set()
        fail('cancel while staging','CANCELLED',lambda:s.prepare(base,payload,wheels,token,cancel))
        assert not dst.exists() and not list(base.glob('.wave-stage-*'))
        token.clear()
        for name,pin in spec.items():shutil.copyfile(kit['find'](name,pin),wheels/name)
        path=wheels/next(iter(spec))
        initial=path.read_bytes()
        path.write_bytes(b'!'+initial[1:])
        fail('wheel SHA','DEPENDENCY',prep)
        assert not dst.exists() and not list(base.glob('.wave-stage-*'))
        path.write_bytes(initial)
        logs=[]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as pool:
            future=[pool.submit(s.prepare,base,payload,wheels,None,logs.append) for _ in range(2)]
            assert [f.result(15) for f in future]==[dst,dst]
        assert sum('已复用' in m for m in logs)==1,logs
        assert keep.read_bytes()==b'untouched' and digest(dst/'runtime.json')==s.MANIFEST['Mac312']
        ok('simultaneous .3 -> .6 install, one commit + one reuse, preserve old')
        with hold(base/'internal-2026.12.29.5/service/owner.lock'):
            fail('active internal .5 even when .6 installed','ACTIVE',require)
        (base/'misc').write_bytes(b'unrelated')
        assert s.required(base,None)=={} and s.prepare(base,None,None,None,logs.append)==dst
        ok('warm independent of downloads and unrelated files')
        patchfile=dst/'broker.pyc';blob=patchfile.read_bytes();patchfile.write_bytes(b'z'+blob[1:])
        fail('damaged installed engine','EXISTING',require)
        assert patchfile.read_bytes()!=blob and keep.read_bytes()==b'untouched'
        patchfile.write_bytes(blob)
        assert require()=={}
        ok('restore exact bytes')
        name=next(n for n in spec if n.startswith('websockets'))
        pin=spec[name]
        class Response(io.BytesIO):
            status=200
            @property
            def headers(self):
                m=Message();m.add_header('Content-Length',str(pin['size']));return m
            def getheader(self,key,default=None):return self.headers.get(key,default)
        class TLS:
            def __init__(self,host,port,context,timeout):
                assert host=='files.pythonhosted.org' and port==443 and context.check_hostname
                assert context.verify_mode==ssl.CERT_REQUIRED and context.minimum_version>=ssl.TLSVersion.TLSv1_2
            def request(self,method,path,headers):assert method=='GET' and pin['url'].endswith(path)
            def getresponse(self):return Response(raw)
            def close(self):pass
        raw=(wheels/name).read_bytes()[:12]
        history=[]
        download=lambda:s.download_one(name,pin,token,history.append,transport=TLS)
        fail('injected transport short read','下载中断',download)
        raw=(wheels/name).read_bytes()
        expected=raw;raw=b'!'+raw[1:]
        fail('injected transport tampered same size','完整性',download)
        raw=expected;history.clear()
        assert download()==expected and 0<history[0]<history[-1]==pin['size']
        ok('injected transport retry actual bytes progress '+str(history))
        fail('untrusted origin','版本不一致',lambda:s.download_one(name,dict(pin,url='https://invalid.local/a'),token,print,transport=TLS))
def contents(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and len({p.filename.casefold() for p in z.infolist()})==len(z.infolist())
        for info in z.infolist():
            n=info.filename
            assert not n.startswith('/') and not '..' in n.split('/') and not '\\' in n
            assert stat.S_ISREG(info.external_attr>>16)
            data=z.read(info)
            assert not re.search(rb'/Users/|/private/(?:tmp|var/folders)/|[A-Za-z]:\\Users\\|BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|github_pat_[A-Za-z0-9_]+|@(?:gmail|qq|icloud)\.com',data),n
            if n.endswith('.csv'):
                assert n in {'dist/musmet/eeg.csv','cp313/dist/musmet/eeg.csv'} and hashlib.sha256(data).hexdigest()=='622bfb51440cb7d836718860772b2d8129d7ba7beba88ef61365c9a395c18270'
            else:assert n.endswith(('.json','.pyc','-LICENSE.txt','GUIDE.md','SHA256SUMS')),n
        ok(path.name+' '+str(len(z.infolist()))+' entries private indicators, path, type, archive CRC, approved CSV')
if __name__=='__main__':
    contents(payload);contents(D/'sdk'/NAME)
    with tempfile.TemporaryDirectory(dir=D/'temp') as t:check(P(t))
    print(len(seen),'checks')
