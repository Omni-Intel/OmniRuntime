"""The signed platform bootstrap authenticates this file and Python before launch."""
import hashlib,sys,os,shutil,time,subprocess as sp,tempfile,stat,json,zipfile,platform
from pathlib import Path as P
V='2026.12.29.3'
PROTO='omni.device-hub/2'
WIN=os.name=='nt'
def require(ok,msg):
 if not ok:raise ValueError(msg)
def progress(msg):print(msg,file=sys.stderr,flush=True)
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(p):
 st=p.lstat()
 require(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400,'不允许链接或重定向目录')
 require(stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode),'文件类型不支持')
 if not WIN:require(st.st_uid==os.getuid() and not st.st_mode&0o022,'请检查设备组件访问权限')
def inventory(p):
 safe(p);out={}
 for d,dirs,files in os.walk(p,onerror=lambda e:(_ for _ in ()).throw(e)):
  for n in dirs+files:safe(P(d)/n)
  for n in files:
   f=P(d)/n;out[f.relative_to(p).as_posix()]=sha(f.read_bytes())
 return out
def health(root,exe):
 with tempfile.TemporaryDirectory() as d:
  env=dict(HOME=d,USERPROFILE=d,APPDATA=d,LOCALAPPDATA=d,TEMP=d,TMP=d,TMPDIR=d,PATH='/usr/bin:/bin')
  if WIN:env.update(SystemRoot=os.environ['SystemRoot'],PATH=str(P(os.environ['SystemRoot'])/'System32'))
  cache=P(d)/'empty-cache'
  cache.mkdir(mode=0o700)
  with sp.Popen([exe,'-ISB','-X','pycache_prefix='+str(cache),root/'broker.pyc',P(d)/'probe'],stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.PIPE,env=env,cwd=d,creationflags=sp.CREATE_NO_WINDOW if WIN else 0) as p:
   try:out,_=p.communicate(b'["health",""]\n["status",""]\n["event",""]\n["list",""]\n["capabilities",""]\n["health",""]\n',timeout=20)
   except BaseException:p.kill();p.wait();raise
   require(not p.returncode,'组件未能启动，请检查平台环境')
   h,r,e,l,registry,h2=[json.loads(line)['result'] for line in out.splitlines()]
   require(h==h2==dict(pid=p.pid,protocol=PROTO,version=V,devices=0) and r['ready'] is False and r['connected'] is False and not r['history'] and e is None and l==['virtual','virtual2',*sorted(x['device_id'] for x in registry['profiles'] if x['category']=='synthetic' and x['device_id'].startswith('sim-')),'musmet'],'组件状态或权限检查未通过')
def acquire(f):
 for i in range(150):
  try:
   if WIN:
    import msvcrt
    f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
   else:
    import fcntl
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   return
  except OSError:
   if not i:progress('正在等待其他应用完成安装…')
   time.sleep(.2)
 raise ValueError('其他应用仍在安装，请稍后再试')
def setup(archive,base,engine):
 dest=base/V
 with zipfile.ZipFile(archive) as z:
  files={i[5:]:z.read(i) for i in z.namelist() if i.startswith('dist/')}
  require(all(not P(n).is_absolute() and '..' not in P(n).parts and ':' not in n and '\\' not in n for n in files),'安装文件路径异常')
  deps=json.loads(z.read(("Windows" if WIN else "Mac")+".json"))
 hashes={k:sha(v) for k,v in files.items()}
 hashes.update(deps['files'])
 files['runtime.json']=json.dumps(dict(version=V,protocol=PROTO,files=hashes,scope='device-adapters'),sort_keys=True).encode()
 hashes['runtime.json']=sha(files['runtime.json'])
 base.mkdir(parents=True,exist_ok=True,mode=0o700);safe(base)
 lock=base/('install.lock' if WIN else '.wave-setup.lock')
 if os.path.lexists(lock):safe(lock)
 with os.fdopen(os.open(lock,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600),'r+b') as f:
  acquire(f)
  def verify(p):
   require(inventory(p)==hashes,'已有文件与此版本不符，未覆盖。请恢复该版本后重试')
   progress('正在检查服务版本和设备权限…')
   health(p,engine)
  if os.path.lexists(dest):
   verify(dest);return 'reused'
  for q in base.iterdir():
   if q.name[:1].isdigit() or (q/'runtime.json').exists():raise ValueError('已有其他版本，已保留原有服务。请先确认兼容升级')
  progress('正在准备本机共享组件…')
  with tempfile.TemporaryDirectory(prefix='.install-',dir=base) as td:
   stage=P(td)/'payload';stage.mkdir(mode=0o700)
   for name,b in files.items():
    t=stage/name;t.parent.mkdir(exist_ok=True,parents=True);t.write_bytes(b)
   import dependency
   dependency.fetch_all(deps["wheels"],stage,progress)
   verify(stage)
   if WIN:stage.rename(dest)
   else:
    import ctypes
    require(ctypes.CDLL(None).renamex_np(os.fsencode(stage),os.fsencode(dest),4)==0,'安装目录已变化，请重试')
  return 'installed'
def main():
 try:
  require(sys.version_info[:2]==(3,12) and len(sys.argv)==3 and sys.argv[1]=='--engine','需要指定版本的官方运行环境')
  engine=P(sys.argv[2])
  require(sys.implementation.name=='cpython' and sys.maxsize>2**32 and engine.is_absolute() and engine.samefile(sys.executable) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.pycache_prefix,'需要通过安装助手使用兼容的系统 Python 3.12')
  if WIN:
   require(platform.machine().lower() in ('amd64','x86_64') and engine.name.lower()=='python.exe','需要 Windows x64 官方运行环境')
   base=P(os.environ['LOCALAPPDATA'])/'OmniRuntime'
  else:
   require(sys.platform=='darwin' and platform.machine()=='arm64' and engine.name=='python3.12' and engine==engine.resolve(),'需要受信的 Apple 芯片 Mac 官方运行环境')
   base=P.home()/'Library/Application Support/OmniRuntime'
  result=setup(P(sys.argv[0]),base,engine)
  progress('设备组件已就绪 · 请选择设备' if result=='installed' else '设备组件已就绪 · 已复用')
 except ValueError as e:progress(str(e));sys.exit(2)
 except Exception:progress('设备组件准备失败，请检查权限、磁盘空间和系统要求后重试');sys.exit(3)
if __name__=='__main__':main()
