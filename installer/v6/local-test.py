import sys, os, tempfile, json, hashlib, subprocess, shutil, contextlib
from pathlib import Path as P
from unittest.mock import patch
D=P(__file__).resolve().parent
sys.path.insert(0,str(D))
import builder as b
out=D/'out'
sys.path.insert(0,str(out/'host'))
import runtime_setup as setup
assert not sys.flags.optimize and P(tempfile.gettempdir())==D/'temp'
def find(name,pin):
    for root in [b.W/'boot/checked',b.suite/'统一联测-e78332be/首页下载/sdk']:
        p=root/name
        if p.is_file() and p.stat().st_size==pin['size'] and b.digest(p)==pin['sha256']:return p
    raise ValueError(name)
def stage(home,abi):
    base=home/'Library/Application Support/OmniRuntime'
    base.parent.mkdir(parents=True,exist_ok=True)
    wheels=home/'wheels';wheels.mkdir()
    (base/'2026.12.29.5').mkdir(parents=True)
    sentinel=base/'2026.12.29.5/keep'; sentinel.write_bytes(b'DO NOT MODIFY')
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ,HOME=str(home)))
        if abi!='Mac312':stack.enter_context(patch.object(setup,'_host',return_value=abi))
        payload=out/'payload.zip'
        spec=setup.required(base,payload)
        assert len(spec)==4 and all(setup.OFFICIAL_WHEELS[k]==v for k,v in spec.items())
        for n,pin in spec.items():shutil.copyfile(find(n,pin),wheels/n)
        root=setup.prepare(base,payload,wheels,None,lambda msg:None)
        manifest=root/'runtime.json'
        assert b.digest(manifest)==setup.MANIFEST[abi] and root.name==b.V
        stamp=manifest.stat()
        assert setup.required(base,None)=={}
        assert setup.prepare(base,None,None,None,lambda msg:None)==root
        assert stamp.st_ino==manifest.stat().st_ino and stamp.st_mtime_ns==manifest.stat().st_mtime_ns
        assert sentinel.read_bytes()==b'DO NOT MODIFY'
        print('PASS',abi,'real wheel bytes',len(spec),'files',sum(p.is_file() for p in root.rglob('*')),b.digest(manifest),'warm unchanged',flush=True)
    return root
if __name__=='__main__':
    for abi in ['Mac312','312','313']:
        with tempfile.TemporaryDirectory(dir=D/'temp') as t:stage(P(t),abi)
