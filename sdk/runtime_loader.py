"""Only accepts approved immutable archives. Offline local review, no network fallback."""
import os,sys,hashlib,json,platform,tempfile,zipfile,shutil
from pathlib import Path
from functools import lru_cache
HERE=Path(__file__).resolve().parent
LOCK=json.loads((HERE/'runtime-lock.json').read_bytes())
VERSION=LOCK['version']
def target():
    if sys.platform=='darwin' and platform.machine()=='arm64':
        return Path.home()/'Library/Application Support/OmniRuntime',LOCK['platforms']['Mac']
    if os.name=='nt' and platform.machine().lower() in ('amd64','x86_64'):
        return Path(os.environ['LOCALAPPDATA'])/'OmniRuntime',LOCK['platforms']['Windows']
    raise RuntimeError('当前预览仅适配 Apple Silicon 和 Windows x64')
def sha(data):return hashlib.sha256(data).hexdigest()
def check(path,pin):
    if path.is_symlink():raise ValueError('拒绝链接目录')
    manifest=path/'runtime.json'
    if manifest.is_symlink() or not manifest.is_file():raise ValueError('安装不完整')
    raw=manifest.read_bytes()
    if sha(raw)!=pin['manifest']:raise ValueError('版本清单不符，保留原有安装')
    doc=json.loads(raw)
    if (doc['version'],doc['protocol'])!=(VERSION,LOCK['protocol']):raise ValueError('接口不兼容')
    files=doc['files'].copy()
    for p in path.rglob('*'):
        if p.is_symlink():raise ValueError('拒绝链接')
        if p==manifest or p.is_dir():continue
        if not p.is_file() or files.pop(p.relative_to(path).as_posix(),None)!=sha(p.read_bytes()):raise ValueError('运行库文件不符')
    if files:raise ValueError('缺少文件')
    return path
def ensure(package=None,install=False):
    root,pin=target();dest=root/VERSION
    if root.is_symlink() or dest.is_symlink():raise ValueError('拒绝链接')
    if dest.exists():return check(dest,pin),'reused'
    if root.exists() and any(p.is_dir() and (p.name[:1].isdigit() or (p/'runtime.json').exists()) for p in root.iterdir()):
        raise RuntimeError('发现其他版本，需明确确认升级或迁移，未改动原安装')
    if not install:raise FileNotFoundError('缺少 OmniRuntime '+VERSION+'，请确认安装 '+pin['name'])
    source=package or os.environ.get('OMNI_RUNTIME_PACKAGE')
    if not source:raise FileNotFoundError('未提供已核验安装包 '+pin['name']+'，本次评审未开放远端下载')
    archive=Path(source)
    if archive.is_dir():archive=archive/pin['name']
    if archive.stat().st_size!=pin['size']:raise ValueError('安装包大小不符')
    import io
    data=archive.read_bytes()
    if sha(data)!=pin['sha256']:raise ValueError('安装包摘要不符')
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.stage-',dir=root) as tmp:
        payload=Path(tmp)/'runtime'
        with zipfile.ZipFile(io.BytesIO(data)) as z:z.extractall(payload)
        check(payload,pin)
        if os.name=='posix':
            for f in ('bin/python3.12','brain','omni-ble-address'):(payload/f).chmod(0o700)
        try:payload.rename(dest)
        except OSError:
            if not dest.exists():raise
            return check(dest,pin),'reused'
    return check(dest,pin),'installed'
@lru_cache(maxsize=1)
def activate():
    try:path,_=ensure(install=bool(os.environ.get('OMNI_RUNTIME_PACKAGE')))
    except (ValueError,RuntimeError,OSError) as exc:raise SystemExit(str(exc)) from None
    sys.dont_write_bytecode=True
    if str(path) not in sys.path:sys.path.append(str(path))
    return path
def forward(ns):
    source=activate()/Path(ns['__file__']).name
    ns['__file__']=str(source)
    exec(compile(source.read_bytes(),str(source),'exec'),ns)
def cli(argv):
    import argparse
    a=argparse.ArgumentParser(prog='brain runtime setup')
    a.add_argument('--package',type=Path)
    a.add_argument('--confirm',action='store_true')
    args=a.parse_args(argv)
    try:path,state=ensure(args.package,args.confirm)
    except (ValueError,RuntimeError,OSError) as exc:a.error(str(exc))
    print(json.dumps(dict(version=VERSION,protocol=LOCK['protocol'],state=state)))
