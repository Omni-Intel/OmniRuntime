import sys,io,marshal,hashlib,zipfile,json,importlib.util,subprocess,tempfile
from pathlib import Path as P
assert sys.version_info[:2]==(3,13)
r=P('review');x=r/'runtime/installer';src=r/'abi-src'
sha=lambda d:hashlib.sha256(d).hexdigest()
def put(z,n,b):
 assert n not in z.namelist()
 z.writestr(zipfile.ZipInfo(n,(2026,12,29,0,0,0)),b,compress_type=zipfile.ZIP_DEFLATED)
def bytecode(b,name):return importlib.util.MAGIC_NUMBER+bytes(12)+marshal.dumps(compile(b,name,'exec',dont_inherit=True))
pin=json.loads(P('cp313-pin.json').read_text())
name,=pin; raw=P(name).read_bytes()
assert sha(raw)==pin[name]['sha256']=='b0544343a702fa80c95ad5d3d608ea3599dd54d4632df855e4c8d24eb6ecfa1c'
dep=json.loads((x/'Windows.json').read_bytes())
prev=json.loads((x/'manifests.json').read_bytes())['Windows']
# Extract the new NumPy archive using the release's standard verifier without loading any binaries.
sys.path.insert(0,str(x));import dependency
dep['wheels']={k:v for k,v in dep['wheels'].items() if not k.startswith('numpy-')}|pin
files={k:v for k,v in dep['files'].items() if not k.startswith(('numpy/','numpy.libs/','numpy-'))}
with tempfile.TemporaryDirectory() as d:
 root=P(d)
 dependency.extract(name,raw,root)
 for p in root.rglob('*'):
  if p.is_file():
   k=p.relative_to(root).as_posix();assert k not in files and 'cp312-' not in k
   files[k]=sha(p.read_bytes())
dep['files']=files
old=P('../next/runtime/installer/payload.zip')
assert sha(old.read_bytes())==P('../next/runtime/installer/payload.sha256').read_text().split()[0]
with zipfile.ZipFile(old) as o,zipfile.ZipFile(x/'payload.zip','w') as out:
 for k in o.namelist():put(out,k,o.read(k))
 for k in o.namelist():
  if k=='Mac.json':continue
  original=o.read(k)
  if k=='Windows.json':
   data=json.dumps(dep,sort_keys=True).encode()
  elif k.endswith('.pyc'):
   data=bytecode((src/k[:-1]).read_bytes(),k[:-1])
  else:data=original
  put(out,'cp313/'+k,data)
def verify(prefix):
 with zipfile.ZipFile(x/'payload.zip') as z:
  scope=prefix+'dist/'
  hashes={k[len(scope):]:sha(z.read(k)) for k in z.namelist() if k.startswith(scope)}
  deps=json.loads(z.read(prefix+'Windows.json'))
  assert hashes.keys().isdisjoint(deps['files'])
  hashes.update(deps['files'])
  return sha(json.dumps(dict(version='2026.12.29.3',protocol='omni.device-hub/2',files=hashes,scope='device-adapters'),sort_keys=True).encode())
assert verify('')==prev
manifest=verify('cp313/')
assert manifest!=prev
link=(src/'runtime_link.py').read_text()
assert link.count(prev)==1
link=link.replace(prev,manifest).replace("sys.platform in ('darwin', 'win32') and sys.version_info[:2] == (3,12)","sys.platform == 'win32' and sys.version_info[:2] == (3,13)")
data=bytecode(link,'runtime_link.py')
(r/'link313.pyc').write_bytes(data)
(x/'payload.sha256').write_text(sha((x/'payload.zip').read_bytes())+'  payload.zip\n')
(r/'abi.json').write_text(json.dumps(dict(cp312=prev,cp313=manifest,link313=sha(data),payload=sha((x/'payload.zip').read_bytes())),indent=2)+'\n')
print((r/'abi.json').read_text())
print('Verified both frozen content indexes. Windows modules',len(dep['files']))
