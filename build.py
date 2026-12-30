"""Offline assembly from locked platform dependencies. Never read a user's installation."""
import sys,pathlib,hashlib,json,zipfile,os,tempfile,shutil
P=pathlib.Path
HERE=P(__file__).resolve().parent
VERSION='2026.12.28.8'
PROTOCOL='omni.device-hub/2'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inventory(root):
 files={}
 for p in sorted(root.rglob('*')):
    if p.is_symlink():raise ValueError(p.name)
    if not p.is_file():continue
    if p.suffix in ('.pem','.key','.sqlite','.pyc') or (p.name.startswith('.') and p.name!='.empty'):raise ValueError(p.name)
    files[p.relative_to(root).as_posix()]=sha(p)
 return files
def build(deps,out):
 out.mkdir(exist_ok=True)
 lock=dict(version=VERSION,protocol=PROTOCOL,platforms={})
 for platform in ('Mac','Windows'):
    dep=deps/platform
    if inventory(dep)!=json.loads((HERE/(platform+'.lock.json')).read_bytes()):raise ValueError('Dependency mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        root=P(tmp)
        shutil.copytree(dep,root,dirs_exist_ok=True)
        shutil.copytree(HERE/'runtime',root,dirs_exist_ok=True)
        if platform=='Windows':(root/'omni-ble-address').unlink()
        m=root/'runtime.json'
        files=inventory(root)
        m.write_text(json.dumps(dict(version=VERSION,protocol=PROTOCOL,files=files),sort_keys=True))
        dst=out/('OmniRuntime-'+platform+'-'+VERSION+'.zip')
        with zipfile.ZipFile(dst,'w') as z:
            for name in [*files,'runtime.json']:
                f=root/name;i=zipfile.ZipInfo(name)
                i.external_attr=(0o100755 if name in ('omni-ble-address','brain','bin/python3.12') else 0o100644)<<16
                z.writestr(i,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
        lock['platforms'][platform]=dict(name=dst.name,sha256=sha(dst),manifest=sha(m),size=dst.stat().st_size)
        print(platform,sha(dst),sha(m),len(files),flush=True)
 (out/'runtime-lock.json').write_text(json.dumps(lock,indent=2)+'\n')
if __name__=='__main__':build(P(sys.argv[1]),P(sys.argv[2]))
