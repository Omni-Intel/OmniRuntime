"""Build a private candidate from both new pinned relays and the .7 verified host modules."""
import hashlib, json, os, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT=Path(__file__).parent
BASE='c836c1bae69bb28c80d204745a8161d90de70743dad6e7b01638c04f0216452c'
PREFIX='OmniRuntime-API-1.0/'
def sha(b):
    return hashlib.sha256(b).hexdigest()

def build(base,links,out):
    if sha(base.read_bytes())!=BASE:
        raise ValueError('expected pinned preview.4 SDK')
    lock=(ROOT/'runtime-lock.json').read_bytes()
    result={'GUIDE.md':(ROOT/'GUIDE.md').read_bytes()}
    with zipfile.ZipFile(base) as z:
        for abi,prefix,exe,name in [('312','',sys.executable,'runtime_link.pyc'),
                                     ('313','cp313/',os.environ['PY313'],'runtime_link313.pyc')]:
            kit={n:z.read(PREFIX+prefix+n) for n in ('python_host.pyc','trusted_host.pyc')}
            kit['runtime_link.pyc']=(links/name).read_bytes()
            if sha(kit['runtime_link.pyc'])!=json.loads(lock)['links'][abi]:
                raise ValueError('relay mismatch')
            kit['runtime-lock.json']=lock
            kit['api-1.schema.json']=(ROOT/'api-1.schema.json').read_bytes()
            pins={n:sha(b) for n,b in sorted(kit.items())}
            with tempfile.TemporaryDirectory() as tmp:
                for stem in ('trusted_host','runtime_binding','omni','example'):
                    if stem=='omni':pins={n:sha(b) for n,b in kit.items()}
                    src=Path(tmp)/(stem+'.py')
                    text=(ROOT/src.name).read_text()
                    text=(text.replace('_KIT = None','_KIT = '+repr(pins)) if stem=='omni'
                          else text.replace('SDK_HASH_TO_BIND',sha(kit['omni.pyc'])))
                    src.write_text(text)
                    obj=src.with_suffix('.pyc')
                    subprocess.run([exe,'-ISB','-c',"""
import sys,py_compile
assert sys.version_info[:3]=={'312':(3,12,10),'313':(3,13,18)}[sys.argv[4]]
py_compile.compile(sys.argv[1],sys.argv[2],dfile=sys.argv[3],doraise=True,
                   invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
""",str(src),str(obj),'omni/'+src.name,abi],check=True)
                    kit[obj.name]=obj.read_bytes()
            result.update({prefix+n:b for n,b in kit.items()})
    result['SHA256SUMS']=''.join(sha(b)+'  '+n+'\n' for n,b in sorted(result.items())).encode()
    with zipfile.ZipFile(out,'x') as archive:
        for n,b in sorted(result.items()):
            info=zipfile.ZipInfo(PREFIX+n)
            info.create_system=3
            info.external_attr=0o100644<<16
            archive.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED)
    print(out,sha(out.read_bytes()))

if __name__=='__main__':
    build(*map(Path,sys.argv[1:]))
