from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core_trials import *
from sdk_build import NAME,KIT
import zipfile
def unpack(home):
    with zipfile.ZipFile(D/'sdk'/NAME) as z:z.extractall(home)
    kit=home/KIT
    for line in (kit/'SHA256SUMS').read_text().splitlines():
        h,n=line.split('  ')
        assert b.digest(kit/n)==h
    return kit
def test(home):
    kit=unpack(home)
    env=env_for(home)
    def example(abi,mode='verify',data='',allowed=True):
        exe=P(sys.executable).resolve() if abi=='312' else b.CP313
        wd=kit if abi=='312' else kit/'cp313'
        res=sp.run([exe,'-ISB',wd/'example.pyc',mode],input=data.encode(),env=env,cwd=wd,capture_output=True,timeout=90)
        print(abi,mode,'exit',res.returncode,res.stdout.decode().strip(),res.stderr.decode()[:320],flush=True)
        assert (res.returncode==0)==allowed
        return res
    for abi in ['312','313']:example(abi)
    assert b'ENGINE_MISSING' in example('312','status',allowed=False).stderr
    core=stage(home,'Mac312')
    record=core.parent/'service/shared-v1.json'
    try:
        example('312','status')
        result=example('312','play','virtual\nallow\n')
        assert b'omni.control.v1' in result.stdout
        with (kit/'runtime_link.pyc').open('ab') as f:f.write(b'x')
        assert b'KIT_MISMATCH' in example('312',allowed=False).stderr
    finally:
        t=time.monotonic()
        while record.exists() and time.monotonic()-t<14:time.sleep(.1)
        assert not record.exists()
        time.sleep(.35)
if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=D/'temp') as t:test(P(t))
