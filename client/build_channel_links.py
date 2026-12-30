"""Offline source-only build of the two .7 host relays, with explicit ABI checks."""
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path

def build(out):
    here=Path(__file__).parent
    lock=json.loads((here/'runtime-lock.json').read_bytes())
    assert lock['version']=='2026.12.29.7'
    win=lock['platforms']['Windows']
    code=(here/'runtime_link.py').read_text()
    assert code.count(win['manifest'])==1
    out.mkdir(exist_ok=False)
    for abi,exe,name in [('312',sys.executable,'runtime_link.pyc'),
                         ('313',os.environ['PY313'],'runtime_link313.pyc')]:
        text=code
        if abi=='313':
            text=code.replace(win['manifest'],win['manifest313']).replace(
                "sys.platform in ('darwin', 'win32') and sys.version_info[:2] == (3,12)",
                "sys.platform == 'win32' and sys.version_info[:2] == (3,13)")
            assert "sys.version_info[:2] == (3,13)" in text
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'runtime_link.py'
            src.write_text(text)
            subprocess.run([exe,'-ISB','-c',"""
import sys,py_compile
assert sys.version_info[:3]=={'312':(3,12,10),'313':(3,13,18)}[sys.argv[3]]
py_compile.compile(sys.argv[1],sys.argv[2],dfile='omni/runtime_link.py',doraise=True,
                   optimize=0,invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
""",str(src),str(out/name),abi],check=True)
        lock['links'][abi]=hashlib.sha256((out/name).read_bytes()).hexdigest()
    (out/'runtime-lock.json').write_text(json.dumps(lock,sort_keys=True,indent=2)+'\n')
    print(lock['links'])

if __name__=='__main__':
    build(Path(sys.argv[1]))
