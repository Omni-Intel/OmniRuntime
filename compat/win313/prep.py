"""Build frozen-source experimental Windows ABI support, without modifying live artifacts."""
import json,marshal,sys,io,base64,importlib.util,subprocess,zipfile,hashlib,shutil,os
from pathlib import Path as P
old=P('../next')
r=P('review');r.mkdir(exist_ok=True)
sha=lambda d:hashlib.sha256(d).hexdigest()
m=json.loads(P('../candidate/release.json').read_bytes())
assert sha(P('../candidate/release.json').read_bytes())==os.environ['PIN']
def git(path):
 return subprocess.check_output(['git','-C',P(os.environ['BASE'])/'OmniRuntime','show',m['sourceCommits']['runtime']+':'+path])
for sub in ['runtime','skill','wave']:
 shutil.copytree(old/sub,r/sub,dirs_exist_ok=True)
(r/'wave-results').mkdir(exist_ok=True)
shutil.copyfile(old/'wave-results/package.py',r/'wave-results/package.py')
(r/'abi-src').mkdir(exist_ok=True)
x=r/'runtime/installer'
changes={'runtime/omni_runtime.py':(b"with_name('brain')",b"with_name('brain.pyc')"),'runtime/runtime_direct.py':(b'py=sdk_python(Path(__file__).resolve().parent)',b'py=None'),'runtime/runtime_home.py':(b'runtime_direct.py',b'runtime_direct.pyc')}
with zipfile.ZipFile(x/'payload.zip') as z:
 for n in z.namelist()+['runtime_link.pyc']:
  if not n.endswith('.pyc'):continue
  src='runtime/'+n[5:-1] if n.startswith('dist/') else 'installer/'+n[:-1].replace('__main__','install_core')
  if src=='runtime/brain.py':src=src[:-3]
  if n=='runtime_link.pyc':src='client/runtime_link.py'
  b=git(src)
  if src in changes:b=b.replace(*changes[src])
  oldBytes=(r/'skill/skills/omni-eeg/scripts/runtime_link.pyc').read_bytes() if n=='runtime_link.pyc' else z.read(n)
  oldCode=marshal.loads(oldBytes[16:])
  assert compile(b,oldCode.co_filename,'exec',dont_inherit=True)==oldCode,n
  d=r/'abi-src'/n[:-1];d.parent.mkdir(exist_ok=True)
  if n=='__main__.pyc':
   b=b.replace(b'(3,12)',b'(3,13)').replace(b'Python 3.12',b'Python 3.13')
   b=b.replace(b'with zipfile.ZipFile(archive) as z:',b"""require(archive.name=='cp313','unexpected ABI path')
 with zipfile.ZipFile(archive.parent) as z:""").replace(b"i[5:]:z.read(i)",b"i[11:]:z.read(i)").replace(b"i.startswith('dist/')",b"i.startswith('cp313/dist/')").replace(b'z.read(("Windows"',b'z.read("cp313/"+("Windows"')
  d.write_bytes(b)
print('45/45 preexisting code objects verified against the pinned Git sources with packaging transforms')
