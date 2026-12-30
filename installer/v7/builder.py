"""Deterministic private component build. Never install, fetch or publish."""
import hashlib, json, os, subprocess, sys, zipfile, tempfile, shutil, tarfile, py_compile, re, io, ast
from pathlib import Path as P
D=P(__file__).resolve().parent
suite=D.parents[2]
W=suite/'Wave一次安装-20261229'
upgrade=W/'engine-upgrade'
J=suite/'双角色内测-20261229/win-diagnosis/business/joint'
cache=D.parents[1]/'final-wave/release/out/payload.zip'
commit='6bdfea1135204f8f3e097bf06f72973e3ddc5df6'
V='2026.12.29.7'
PROTO='omni.device-hub/2'
CP313=P(os.environ.get('PY313',str(P.home()/'.local/share/uv/python/cpython-3.13.18-macos-aarch64-none/bin/python3.13')))
assert not sys.flags.optimize and sys.implementation.name=='cpython'
os.umask(0o077)
sha=lambda b:hashlib.sha256(b).hexdigest()
def digest(p):return sha(p.read_bytes())
def frozen(p,h):
    assert digest(p)==h,p
    return p.read_bytes()
def one(text,old,new):
    assert text.count(old)==1,(old,text.count(old))
    return text.replace(old,new)
def bind(p,src):
    p.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    with p.open('xb') as f:f.write(src.encode('utf8') if isinstance(src,str) else src)
def js(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
def archive(path,entries):
    with zipfile.ZipFile(path,'x') as z:
        for name,blob in sorted(entries.items()):
            assert not P(name).is_absolute() and '..' not in P(name).parts
            assert not any(b in blob for b in (b'/Users/',b'/private/tmp/',b'BEGIN PRIVATE KEY',b'AIzaSy',b'ghp_')),name
            info=zipfile.ZipInfo(name,(2026,12,29,0,0,0));info.create_system=3
            info.external_attr=0o100644<<16
            z.writestr(info,blob,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
def compile_tree(src,out,abi):
    assert sys.version_info[:2]==(3,int(abi[1:]))
    assert sys.version_info[:3] in ((3,12,10),(3,13,18)),sys.version
    for p in sorted(src.glob('*.py')):
        q=out/(p.stem+'.pyc')
        py_compile.compile(str(p),cfile=str(q),dfile='omni/'+p.name,doraise=True,optimize=0,
                           invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
def build_modules(src,out,abi):
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    exe=sys.executable if abi=='312' else str(CP313)
    subprocess.run([exe,'-ISB',__file__,'compile',str(src),str(out),abi],check=True)
def sources(tmp):
    repo=suite.parent/'OmniRuntime'
    data=subprocess.check_output(['git','-C',repo,'archive',commit,'--','runtime','client'])
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for x in t:
            assert x.isfile() or x.isdir()
        t.extractall(tmp,filter='data')
    p=tmp/'runtime'
    # Follow the upstream headless build, excluding the unused QA CLI and its UI-only imports.
    excluded={'runtime_view','runtime_home','runtime_gui','runtime_panel','runtime_app',
              'runtime_play','runtime_direct','omni_runtime','runtime_check'}
    for f in sorted(p.glob('*.py')):
        if f.stem in excluded:continue
        code=f.read_text()
        if f.stem=='broker':code=one(code,"VERSION='2026.12.29.3'","VERSION='"+V+"'")
        if f.stem=='emotion_studio':
            code=one(code,"            from runtime_view import open_view\n            return open_view('virtual',recording=Recording(a.folder))","            cli.error('请在宿主应用选择公开回放。')")
        bind(tmp/'core'/f.name,code)

    # Require the exact private ancestor, not a checkout, installed copy or public branch.
    assert sha(data)=='9ee72c18a376c9850a9c4ade7ea553f949ced26b05171ff8e2f292dee8d3ef50'
    base=D.parents[1]/'final-wave/source/runtime'
    assert {x.name for x in (tmp/'core').glob('*.py')}=={x.name for x in (base/'core').glob('*.py')}
    for f in sorted((tmp/'core').glob('*.py'))+[
           tmp/'client'/x for x in ('runtime_link.py','omni.py','trusted_host.py','example.py','api-1.schema.json')]:
        rel=f.relative_to(tmp)
        expected=(base/rel).read_bytes()
        if f.name=='broker.py':
            expected=expected.replace(b"VERSION='2026.12.29.6'",b"VERSION='2026.12.29.7'")
        assert f.read_bytes()==expected,rel
    change=json.loads((D/'build-input.json').read_bytes())['overlay']
    for rel,h in change.items():
        b=frozen(D/'overlay'/rel,h)
        if rel=='core/broker.py':
            if b"VERSION='2026.12.29.6'" in b:b=b.replace(b"VERSION='2026.12.29.6'",b"VERSION='2026.12.29.7'")
            assert b.count(b"VERSION='2026.12.29.7'")==1
        if rel=='client/runtime_link.py' and b"V = '2026.12.29.6'" in b:
            b=b.replace(b"V = '2026.12.29.6'",b"V = '2026.12.29.3'")
            b=b.replace(b'050b52f1e951701bd09421a08e01b384de9c1b1a0478db7b5cb892744bfb58c6',b'18f282b5b01c2a52fa0655a694e30eeb8c3d59763829535155abe69486530845')
            b=b.replace(b'a5ab4fbc8680b80548b2969ff7f58c91b4555f116abe2b4c6ad21b9e7ad1e855',b'70dd9aa56e89252dd0560f813b3f55a0fc9dd83b317c8d043b4ea91e314efa0d')
        (tmp/rel).write_bytes(b)
    assets={}
    for path in sorted(p.rglob('*')):
        if path.is_file() and (path.suffix=='.json' or path.name.endswith('-LICENSE.txt')):
            assets[path.relative_to(p).as_posix()]=path.read_bytes()
    assert len(assets)==9,assets.keys()
    assert not any(b'webbrowser' in x.read_bytes() for x in (tmp/'core').glob('*.py'))
    with zipfile.ZipFile(cache) as z:
        # Only the previously distributed, attributed replay cut and dependency metadata.
        for name,expected in [('musmet/eeg.csv','622bfb51440cb7d836718860772b2d8129d7ba7beba88ef61365c9a395c18270'),
                              ('musmet/manifest.json','19c2f3812da65fa9fcec5bebabf1b3e654593790bc012fb3272fdd728c9f71ab')]:
            b=z.read('dist/'+name);assert sha(b)==expected
            assets[name]=b
    profile=json.loads(assets['devices/虚拟公司/MUSMET.v1.json'])
    clip=json.loads(assets['musmet/manifest.json'])
    assert profile['clip_sha256']==clip['sha256']==sha(assets['musmet/eeg.csv'])
    assert profile['license']==clip['license'] and profile['doi'] in clip['credit']
    return assets,sha(data)
def dependency_files():
    assert digest(D.parents[1]/'final-wave/candidate/release.json')=='f120aff39b6b9e6334c52b54365006840258865dbdcbaaca73dc701041df083b'
    assert digest(cache)=='cae3c2c2cc62fbb172b8a22b336dad93303aeeaf75b225ee3808e1049c079ce7'
    with zipfile.ZipFile(cache) as z:
        deps={name:z.read(name) for name in ('Mac.json','Windows.json','cp313/Windows.json')}
    assert [sha(b) for b in deps.values()]==['1d30ec24260383722e10f2f897e6e2d0c9ab46e5fda5535e0950910ea0c5090a','4ea3f9dd1202fde853c602a4d63ecf5d44cf43c052fe808c09f89cf3026bf21c','ea908e36fa05b538508f48305f7be0fcc862bf7c06bf4c8abc294bc38a2924a0']
    return deps
def main(out):
    assert sys.version_info[:3]==(3,12,10)
    out.mkdir(mode=0o700)
    deps=dependency_files()
    files=dict(deps)
    deps_by_abi={};links={};counts={}
    with tempfile.TemporaryDirectory(dir=D/'temp') as work:
        tmp=P(work)
        data,tree_sha=sources(tmp)
        for file in (tmp/'core').glob('*.py'):
            bind(D/'effective/core'/file.name,file.read_bytes())
        for abi,prefix in [('312',''),('313','cp313/')]:
            build_modules(tmp/'core',tmp/abi,abi)
            body={p.name:p.read_bytes() for p in (tmp/abi).glob('*.pyc')}
            assert 'broker.pyc' in body and 'acquisition.pyc' in body
            counts[abi]=len(body)
            assert not set(body)&set(data)
            body.update(data)
            files.update({prefix+'dist/'+n:b for n,b in body.items()})
            for platform in (('Mac','Windows') if not prefix else ('Windows',)):
                key=platform+abi
                dep=json.loads(deps[prefix+platform+'.json'])
                assert len(dep['wheels'])==4 and not dep['files'].keys() & body.keys()
                assert all(v['url'].startswith('https://files.pythonhosted.org/packages/') and v['url'].endswith('/'+n)
                           and re.fullmatch('[a-f0-9]{64}',v['sha256']) for n,v in dep['wheels'].items())
                entries={k:sha(v) for k,v in body.items()}|dep['files']
                manifest=json.dumps(dict(version=V,protocol=PROTO,files=entries,scope='device-adapters'),sort_keys=True).encode()
                bind(out/'manifests'/key/'runtime.json',manifest)
                deps_by_abi[key]=dict(manifest=sha(manifest),files=len(entries),wheels=dep['wheels'],lock=sha(deps[prefix+platform+'.json']))
        archive(out/'payload.zip',files)
        for abi,name in [('312','runtime_link.pyc'),('313','runtime_link313.pyc')]:
            code=(tmp/'client/runtime_link.py').read_text()
            code=one(code,"V = '2026.12.29.3'","V = '"+V+"'")
            code=one(code,'18f282b5b01c2a52fa0655a694e30eeb8c3d59763829535155abe69486530845',deps_by_abi['Windows'+abi]['manifest'])
            code=one(code,'70dd9aa56e89252dd0560f813b3f55a0fc9dd83b317c8d043b4ea91e314efa0d',deps_by_abi['Mac312']['manifest'])
            if abi=='313':
                code=one(code,"sys.platform in ('darwin', 'win32') and sys.version_info[:2] == (3,12)","sys.platform == 'win32' and sys.version_info[:2] == (3,13)")
            assert "STATE = BASE/'service'" in code and 'internal-2026' not in code
            source=tmp/('relay-'+abi)
            bind(D/'effective/client'/abi/'runtime_link.py',code)
            bind(source/'runtime_link.py',code)
            build_modules(source,source,abi)
            b=(source/'runtime_link.pyc').read_bytes()
            bind(out/name,b)
            links[abi]=sha(b)
        payload=out/'payload.zip'
        asset=dict(name='OmniRuntime-'+V+'.zip',tag='v'+V,url='https://github.com/Omni-Intel/OmniRuntime/releases/download/v'+V+'/OmniRuntime-'+V+'.zip',sha256=digest(payload),size=payload.stat().st_size)
        lock=dict(version=V,protocol=PROTO,api='1.0',links=links,platforms=dict(
          Mac=dict(asset,manifest=deps_by_abi['Mac312']['manifest'],arch='arm64',abi=['312']),
          Windows=dict(asset,manifest=deps_by_abi['Windows312']['manifest'],manifest313=deps_by_abi['Windows313']['manifest'],arch='x64',abi=['312','313'])))
        bind(out/'runtime-lock.json',js(lock))
        bind(out/'api-1.schema.json',(tmp/'client/api-1.schema.json').read_bytes())
        bind(out/'wheels.json',js(deps_by_abi['Windows312']['wheels']|deps_by_abi['Windows313']['wheels']))
        bind(out/'Mac-wheels.json',js(deps_by_abi['Mac312']['wheels']))
        release=dict(version=V,protocol=PROTO,api='1.0',source=commit,sourceArchive=tree_sha,sourceMeaning='upstream prior to overlay',buildInput=digest(D/'build-input.json'),sourceOverlay=json.loads((D/'build-input.json').read_bytes())['overlay'],metadata=deps_by_abi,
             payload=asset,links=links,moduleCounts=counts,state='OmniRuntime/service',legacy='~/.quanyu-eeg/runtime',
             delivery='PRIVATE_CANDIDATE',hardware='NOT_RUN',windowsOS='NOT_RUN',Q09='NOT_RUN',published=False)
        bind(out/'release.json',js(release))
        print(js(dict(payload=asset,version=V,links=links,manifests={k:[v['files'],v['manifest']] for k,v in deps_by_abi.items()},modules=counts)).decode())
if __name__=='__main__':
    if sys.argv[1]=='compile':compile_tree(P(sys.argv[2]),P(sys.argv[3]),sys.argv[4])
    else:
        dest=D/sys.argv[1]
        assert dest.parent==D and not dest.exists()
        main(dest)
