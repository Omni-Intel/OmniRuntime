"""Reproduce audited v6 toolchain, overlay approved private edits, build v7 only.
Run with python3.12 -ISB. No external access, host installation or device I/O.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
os.umask(0o077)
assert not sys.flags.optimize and sys.version_info[:3]==(3,12,10) and sys.flags.isolated
D=Path(__file__).resolve().parent
F=D.parent/'final-wave'
BASE=F/'release/out'
PATCH=D.parent/'ble-fix'
V='2026.12.29.7'
PAYLOAD='OmniRuntime-'+V+'.zip'
SDK='OmniRuntime-API-1.0-preview.4.zip'
TOOLS={'builder.py':'b1e4cf0d1dfb47ee960c111fedfe1cc307af52354bc9906ec13a16ac8c2913ab',
       'makehost.py':'c5ca83ddec38d05b36e0f4ae9815d2627adcc859254808c06d61c1796da9f444',
       'sdk_build.py':'ece6285e63f34ac52742b8656ede81d8c5c658dc7d91df0c86029dfbdf734a25',
       'api-guide.md':'938616c4b18965e05d0d0a9f20e977efc33fe96a3aad2d83f0fba1a51119f6bf'}
OLD_PAYLOAD='cae3c2c2cc62fbb172b8a22b336dad93303aeeaf75b225ee3808e1049c079ce7'
OLD_RELEASE='f120aff39b6b9e6334c52b54365006840258865dbdcbaaca73dc701041df083b'
OLD_TREE='9ee72c18a376c9850a9c4ade7ea553f949ced26b05171ff8e2f292dee8d3ef50'
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(f):return sha(f.read_bytes())
def js(obj):return json.dumps(obj,indent=2,sort_keys=True,ensure_ascii=False)+'\n'
def one(s,a,b):
    assert s.count(a)==1,(a,s.count(a))
    return s.replace(a,b)
def overlay():
    changes={}
    assert not PATCH.is_symlink()
    for folder in ('core','client'):
        root=PATCH/folder
        assert root.is_dir() and not root.is_symlink()
        for f in sorted(root.iterdir()):
            if f.name in ('__pycache__','.DS_Store'): continue
            assert f.is_file() and not f.is_symlink() and f.stat().st_size<1_000_000,f
            if folder=='core':
                assert re.fullmatch('[a-z][a-z0-9_]*[.]py',f.name) and f.stem not in ('omni_runtime','runtime_view','runtime_gui','runtime_panel','runtime_app','runtime_play','runtime_direct','runtime_check','runtime_home'),f
            else:
                assert f.name in ('runtime_link.py','omni.py','api-1.schema.json','example.py','trusted_host.py'),f
            b=f.read_bytes()
            if f.suffix=='.py':compile(b,f.name,'exec',dont_inherit=True)
            else:json.loads(b)
            changes[folder+'/'+f.name]=b
    return changes

ADAPT=r"""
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
"""
def tools(work):
    for name in TOOLS:
        f=F/'source/commit-runtime/installer/v6'/name
        assert digest(f)==TOOLS[name]
        s=f.read_text()
        if name=='builder.py':
            s=one(s,'suite=D.parents[1]','suite=D.parents[2]')
            s=one(s,"cache=J/'review/runtime/installer/payload.zip'","cache=D.parents[1]/'final-wave/release/out/payload.zip'")
            s=one(s,"digest(J/'candidate/release.json')=='d18f10888c20116c7d906183fadcd3b32acf208858f0d41918124b996dc1c69c'",
                  "digest(D.parents[1]/'final-wave/candidate/release.json')=='"+OLD_RELEASE+"'")
            s=one(s,'b0c078bee491ce06369ad1181df51856e6bc81e09d36b588d429f27715b061f2',OLD_PAYLOAD)
            s=one(s,"V='2026.12.29.6'","V='"+V+"'")
            s=one(s,'    assets={}',ADAPT+'    assets={}')
            s=one(s,"        for abi,prefix in [", """        for file in (tmp/'core').glob('*.py'):
            bind(D/'effective/core'/file.name,file.read_bytes())
        for abi,prefix in [""")
            s=one(s,"            bind(source/'runtime_link.py',code)","""            bind(D/'effective/client'/abi/'runtime_link.py',code)
            bind(source/'runtime_link.py',code)""")
            s=one(s,'source=commit,sourceArchive=tree_sha,metadata=',"source=commit,sourceArchive=tree_sha,sourceMeaning='upstream prior to overlay',buildInput=digest(D/'build-input.json'),sourceOverlay=json.loads((D/'build-input.json').read_bytes())['overlay'],metadata=")
        elif name=='sdk_build.py':
            s=one(s,'OmniRuntime-API-1.0-preview.3.zip',SDK)
            s=one(s,"b'2026.12.29.5',","b'2026.12.29.5',b'2026.12.29.6',")
        elif name=='api-guide.md':
            s=one(one(s,'2026.12.29.6',V),'preview.3','preview.4')
        (work/name).write_text(s)

def verify(work,patch):
    o=work/'out'
    rel=json.loads((o/'release.json').read_bytes())
    lock=json.loads((o/'runtime-lock.json').read_bytes())
    old=json.loads((BASE/'release.json').read_bytes())
    assert lock['version']==rel['version']==V and rel['sourceArchive']==OLD_TREE
    assert lock['protocol']==rel['protocol']==old['protocol']=='omni.device-hub/2'
    assert lock['api']==rel['api']==old['api']=='1.0'
    assert rel['published']==False and rel['hardware']==rel['Q09']==rel['windowsOS']=='NOT_RUN'
    assert rel['payload']['sha256']==digest(o/'payload.zip')!=OLD_PAYLOAD
    assert rel['payload']['size']==(o/'payload.zip').stat().st_size
    assert rel['payload']['url']=='https://github.com/Omni-Intel/OmniRuntime/releases/download/v'+V+'/'+PAYLOAD
    assert rel['sourceOverlay']=={n:sha(b) for n,b in patch.items()}
    assert rel['buildInput']==digest(work/'build-input.json')
    allowed={'broker.pyc'}|{Path(k).stem+'.pyc' for k in patch if k.startswith('core/')}
    with zipfile.ZipFile(BASE/'payload.zip') as a, zipfile.ZipFile(o/'payload.zip') as z:
        assert not z.testzip() and len(set(z.namelist()))==len(z.namelist())
        assert set(a.namelist())<=set(z.namelist())
        changed={n for n in z.namelist() if n not in a.namelist() or a.read(n)!=z.read(n)}
        assert changed<={p+'dist/'+f for p in ('','cp313/') for f in allowed},changed
        changes={s:sorted(n[len(s+'dist/'):] for n in changed if n.startswith(s+'dist/')) for s in ('','cp313/')}
        assert changes['']==changes['cp313/'] and 'broker.pyc' in changes['']
        assert all(not n.endswith('.py') for n in z.namelist())
        if patch:
            assert all('头环'.encode() not in z.read(n) for n in z.namelist())
            assert 'core/device_adapter.py' in patch and 'client/runtime_link.py' in patch
            assert 'device_adapter.pyc' in changes['']
            assert all(rel['links'][k]!=old['links'][k] for k in ('312','313'))
        for plat,abi in [('Mac','312'),('Windows','312'),('Windows','313')]:
            key=plat+abi
            prefix='' if abi=='312' else 'cp313/'
            dep=json.loads(z.read(prefix+plat+'.json'))
            m=o/'manifests'/key/'runtime.json'
            files={n[len(prefix+'dist/'):]:sha(z.read(n)) for n in z.namelist() if n.startswith(prefix+'dist/')}
            assert json.loads(m.read_bytes())==dict(version=V,protocol=lock['protocol'],files=files|dep['files'],scope='device-adapters')
            pin=lock['platforms'][plat]
            assert all(pin[k]==v for k,v in rel['payload'].items())
            assert digest(m)==pin['manifest' if abi=='312' else 'manifest313']==rel['metadata'][key]['manifest']
            assert rel['metadata'][key]['lock']==old['metadata'][key]['lock']
            assert dep['wheels']==rel['metadata'][key]['wheels']==old['metadata'][key]['wheels']
    install=(o/'host/runtime_setup.py').read_text()
    assert V in install and '2026.12.29.6' not in install and rel['payload']['sha256'] in install
    for k,v in rel['metadata'].items():assert v['manifest'] in install
    with zipfile.ZipFile(work/'sdk'/SDK) as s:
        base='OmniRuntime-API-1.0/'
        assert len(s.namelist())==16 and not s.testzip()
        if patch:assert all('头环'.encode() not in s.read(n) for n in s.namelist())
        sums=s.read(base+'SHA256SUMS').decode().splitlines()
        assert len(sums)==15
        for row in sums:
            d,fn=row.split('  ')
            assert sha(s.read(base+fn))==d
        for abi,name,prefix in [('312','runtime_link.pyc',''),('313','runtime_link313.pyc','cp313/')]:
            link=(o/name).read_bytes()
            assert s.read(base+prefix+'runtime_link.pyc')==link
            assert sha(link)==rel['links'][abi]==lock['links'][abi] and sha(link) in install
            assert s.read(base+prefix+'runtime-lock.json')==(o/'runtime-lock.json').read_bytes()
            assert s.read(base+prefix+'api-1.schema.json')==(o/'api-1.schema.json').read_bytes()
            assert V.encode() in link and lock['platforms']['Windows']['manifest' if abi=='312' else 'manifest313'].encode() in link
    return changes['']

def build():
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='v7')
    p.add_argument('--probe',action='store_true',help='Local version-only dry build, never a BLE release.')
    args=p.parse_args()
    assert re.fullmatch(r'probe7[-_a-z0-9]*' if args.probe else r'v7[-_a-z0-9]*',args.out)
    dst=D/args.out
    if dst.exists() or dst.is_symlink():sys.exit('Refusing to overwrite '+str(dst))
    assert digest(BASE/'payload.zip')==OLD_PAYLOAD and digest(F/'candidate/release.json')==OLD_RELEASE
    patch={} if args.probe else overlay()
    if not args.probe and not any(n.startswith('core/') for n in patch):
        sys.exit('Waiting for reviewed ble-fix/core overlay. No output created.')
    work=Path(tempfile.mkdtemp(dir=D,prefix='.build-'))
    try:
        (work/'temp').mkdir()
        (work/'overlay').mkdir()
        for name,b in patch.items():
            target=work/'overlay'/name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(b)
        tools(work)
        config=dict(version=V,baseline=OLD_RELEASE,upstreamTree=OLD_TREE,payloadBase=OLD_PAYLOAD,
          upstreamTools=TOOLS,buildScript=digest(Path(__file__)),overlay={n:sha(v) for n,v in patch.items()},
          localProbe=args.probe,generatedTools={n:digest(work/n) for n in TOOLS})
        (work/'build-input.json').write_text(js(config))
        env=dict(os.environ,TMPDIR=str(work/'temp'))
        env.pop('PY313',None)
        for cmd in [['builder.py','out'],['makehost.py','out'],['sdk_build.py','sdk','out']]:
            subprocess.run([sys.executable,'-ISB',*cmd],env=env,cwd=work,check=True)
        delta=verify(work,patch)
        if not args.probe:
            assert any(n!='broker.pyc' for n in delta) or 'core/broker.py' in patch
            assert patch==overlay(),'Overlay changed during build'
        dist=work/'dist'
        dist.mkdir()
        shutil.copyfile(work/'out/payload.zip',dist/PAYLOAD)
        shutil.copyfile(work/'sdk'/SDK,dist/SDK)
        (dist/'SHA256SUMS').write_text(''.join(digest(dist/name)+'  '+name+'\n' for name in (PAYLOAD,SDK)))
        records={f.relative_to(work).as_posix():dict(size=f.stat().st_size,sha256=digest(f)) for folder in ('dist','out','sdk') for f in sorted((work/folder).rglob('*')) if f.is_file()}
        (work/'build-report.json').write_text(js(dict(config=config,changedModulesBothABIs=delta,artifacts=records,published=False,GUI='NOT_RUN',BLE='NOT_RUN')))
        if dst.exists() or dst.is_symlink():sys.exit('Refusing to overwrite '+str(dst))
        work.rename(dst)
        print('PROBE ONLY' if args.probe else 'PRIVATE LOCAL BUILD',dst.name,delta)
        print((dst/'dist/SHA256SUMS').read_text())
    finally:
        if work.exists():shutil.rmtree(work)
if __name__=='__main__':build()
