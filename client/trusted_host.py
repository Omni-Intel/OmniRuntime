"""Read-only engine and PSF trust checks shared with the verified Skill host."""
import hashlib, json, os, platform, sys
from pathlib import Path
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
def safe(p):
    if p.is_symlink() or (p.exists() and getattr(p.lstat(),'st_file_attributes',0)&0x400):
        raise ValueError('设备组件路径含链接，请检查后重试')
    if os.name=='posix' and p.exists() and (p.stat().st_uid!=os.getuid() or p.stat().st_mode & 0o022):
        raise ValueError('组件目录不属于当前用户或允许他人写入')
def check(path,pin):
    safe(path)
    safe(path/'runtime.json')
    if path.is_symlink():raise ValueError('拒绝链接目录')
    manifest=path/'runtime.json'
    if manifest.is_symlink() or not manifest.is_file():raise ValueError('安装不完整')
    raw=manifest.read_bytes()
    if sha(raw)!=pin['manifest']:raise ValueError('版本清单不符，保留原有安装')
    doc=json.loads(raw)
    if (doc['version'],doc['protocol'])!=(path.name,LOCK['protocol']):raise ValueError('接口不兼容')
    files=doc['files'].copy()
    for p in path.rglob('*'):
        safe(p)
        if p.is_symlink():raise ValueError('拒绝链接')
        if p==manifest or p.is_dir():continue
        if not p.is_file() or files.pop(p.relative_to(path).as_posix(),None)!=sha(p.read_bytes()):raise ValueError('运行库文件不符')
    if files:raise ValueError('缺少文件')
    return path

import subprocess as sp
def system(cmd):
    try:p=sp.run(cmd,timeout=50,capture_output=True)
    except (OSError,sp.TimeoutExpired):raise RuntimeError('系统签名检查失败，请稍后重试')
    if p.returncode:raise RuntimeError('安装文件未通过系统签名或公证验证，已停止。')
    return p.stdout+p.stderr

def mac_signature(obj,issuer,identity):
    system(['/usr/bin/codesign','--verify','--strict','--all-architectures','-R=anchor apple generic and certificate leaf[subject.OU] = "'+issuer+'" and identifier "'+identity+'" and notarized',obj])

def framework_hash(root):
    def walk(base):
        for f in base.iterdir():
            n=f.relative_to(root).as_posix()
            if f.is_symlink():
                if n=='share/doc/python3.12/html' and os.readlink(f)=='../../../Resources/English.lproj/Documentation':continue
                yield n,'link:'+os.readlink(f)
            elif f.is_dir():
                if n=='Resources/English.lproj/Documentation' or n=='lib/python3.12/site-packages' or f.name=='__pycache__':continue
                yield from walk(f)
            elif f.is_file():
                if n in ('bin/pip3','bin/pip3.12'):continue
                yield n,hashlib.sha256(f.read_bytes()).hexdigest()
            else:raise ValueError('不支持的 Python 文件类型')
    return hashlib.sha256(b''.join((n+'\0'+h+'\0').encode() for n,h in sorted(walk(root)))).hexdigest()


MAC_PATHS=('/usr/local/bin/python3','/opt/homebrew/bin/python3','/usr/bin/python3','/usr/local/bin/python3.12','/opt/homebrew/bin/python3.12','/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12')
def mac_host(paths=MAC_PATHS):
    seen=set()
    problem=None
    for path in paths:
        exe=Path(path).resolve()
        if exe in seen or exe.name!='python3.12' or exe.parent.name!='bin' or not exe.is_file():continue
        seen.add(exe)
        framework=exe.parent.parent
        try:
            if framework_hash(framework)!='1e463683d9e3fb168ec15a1d33a4643462bcb9942097fd5b779dec391ffd49e1':
                mac_signature(framework/'Python','BMM5U3QVKW','org.python.python')
            app=framework/'Resources/Python.app'
            for f,identifier in [(exe,'python3'),(app,'org.python.python')]:
                if f.resolve()!=f:raise ValueError('系统环境路径异常')
                mac_signature(f,'BMM5U3QVKW',identifier)
            report=system(['/usr/sbin/spctl','--assess','--type','execute','-vv',app])
            if b'source=Notarized Developer ID' not in report or b'Python Software Foundation (BMM5U3QVKW)' not in report:raise RuntimeError('Python 签名或公证未验证')
            if system([exe,'-ISB','-X','pycache_prefix=/dev/null','-c','import sys, platform;print(sys.implementation.name,sys.version_info[:2]==(3,12),platform.machine())']).strip()!=b'cpython True arm64':raise RuntimeError('需要 Apple 芯片版 Python 3.12')
            return exe
        except (OSError,ValueError,RuntimeError) as e:problem=e
    if problem is not None:raise RuntimeError('系统 Python 来源或完整性未通过检查，请核实现有环境。') from problem
    raise RuntimeError('当前设备组件需要 Apple 芯片版 Python 3.12。请升级现有 Python 后重新检查，不会自动下载安装。')

def verify_host(path=None):
    if os.name=='nt':
        from importlib.machinery import SourcelessFileLoader
        path=HERE/'python_host.pyc'
        module=SourcelessFileLoader('python_host',str(path))
        ns={'__file__':str(path),'__name__':'python_host'}
        exec(module.get_code('python_host'),ns)
        return ns['discover_python']()
    if sys.platform=='darwin':return mac_host()
    raise RuntimeError('需要 Apple 芯片 Mac 或 Windows x64')

def standalone(base,exe):
    host=base/'host-cpython-3.12.16-macos-arm64-608715a98474'
    expected=host/'bin/python3.12'
    if Path(exe)!=expected:return None
    safe(host)
    records=[]
    for p in host.rglob('*'):
        name=p.relative_to(host).as_posix()
        if p.is_symlink():
            target=os.readlink(p)
            if '/' in target or target in ('.','..'):raise ValueError('invalid local link')
            item='link:'+target
        else:
            safe(p)
            if p.is_dir():item='dir'
            elif p.is_file() and p.stat().st_nlink==1:item=sha(p.read_bytes())
            else:raise ValueError('invalid host file')
        records.append((name+'\0'+item+'\0').encode())
    if len(records)!=1917 or sha(b''.join(sorted(records)))!='81975b910198f3522323da2e238bc9885028147d327d66f416528d01978378d5':
        raise ValueError('host inventory mismatch')
    system(['/usr/bin/codesign','--verify','--strict','--all-architectures',str(expected)])
    return expected
