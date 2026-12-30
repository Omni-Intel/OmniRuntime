import io,json,hashlib,sys,stat,subprocess,zipfile,shutil,os,ssl,time,urllib.request,http.client
from pathlib import Path
from urllib.parse import urlsplit
def digest(b):return hashlib.sha256(b).hexdigest()
def validate(url):
 u=urlsplit(url)
 if u.scheme!='https' or u.netloc!='files.pythonhosted.org' or u.query or u.fragment or not u.path.startswith('/packages/'):raise ValueError('依赖来源异常')
 return u
def get(pin,label,progress):
 u=validate(pin['url'])
 size=pin['size']
 for attempt in range(3):
  if attempt:progress('网络中断，重新下载 '+label);time.sleep(attempt)
  try:
   if sys.platform=='darwin':
    p=subprocess.Popen(['/usr/bin/curl','-q','--proto','=https','-fsS','--max-time','105','--connect-timeout','12','--max-filesize',str(size),pin['url']],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env={'PATH':'/usr/bin:/bin'})
    try:
     data=stream(p.stdout,label,progress,size)
     if p.wait(timeout=5):raise OSError()
    finally:
     if p.poll() is None:p.kill();p.wait()
     p.stdout.close()
   else:
    h=http.client.HTTPSConnection(u.hostname,timeout=20,context=ssl.create_default_context())
    try:
     h.request('GET',u.path)
     with h.getresponse() as r:
      if r.status!=200:raise OSError()
      data=stream(r,label,progress,size)
    finally:h.close()
   if digest(data)!=pin['sha256']:raise ValueError('下载摘要不符，已停止')
   return data
  except (OSError,http.client.HTTPException):
   if attempt==2:raise ValueError('依赖下载中断，请检查网络后重试')
def stream(r,label,progress,size):
 data=bytearray();last=-1
 while True:
  b=r.read(min(131072,size+1-len(data)))
  if not b:break
  data.extend(b)
  if len(data)>size:raise ValueError('超出依赖大小')
  n=len(data)*10//size
  if n>last:
   last=n;progress('%s %d%% (%d/%d)'%(label,len(data)*100//size,len(data),size))
 if len(data)!=size:raise OSError('断流')
 return bytes(data)
def extract(name,data,root):
 if name.startswith('websockets-'):
  p=root/'vendor'/name;p.parent.mkdir(exist_ok=True);p.write_bytes(data);return
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  if sum(i.file_size for i in z.infolist())>160000000:raise ValueError('解压大小异常')
  for i in z.infolist():
   if i.is_dir():continue
   n=i.filename
   if '..' in Path(n).parts or '\\' in n or ':' in n or n.startswith('/') or stat.S_ISLNK(i.external_attr>>16):raise ValueError('依赖包路径异常')
   p=root/n;p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
   with p.open('xb') as f:f.write(z.read(i))
def fetch_all(spec,root,progress):
 for name,pin in sorted(spec.items()):
  extract(name,get(pin,name.split('-')[0],progress),root)
