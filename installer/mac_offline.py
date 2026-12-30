"""Reproducible, private Mac arm64 / CPython 3.12 assembly, never a publisher.
Usage: python3 -ISB installer/mac_offline.py VERIFIED_OLD_KIT NEW_DIRECTORY
Use --bind only while preparing a new reviewed source freeze. Normal builds
verify the source and lock against the re-derived manifest and connector.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import py_compile
import re
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
CLIENT=ROOT/'client'
CORE=ROOT/'runtime'
VERSION='2026.12.30.1'
NAME='OmniRuntime-'+VERSION+'.zip'
PROTO='omni.device-hub/2'
ORIGINAL='cd368576800726be5208459d0ad1fadb6e92fa6f447b0c7e9847ecbcf146a382'
SDK='OmniRuntime-API-1.0/'
SHA=lambda b:hashlib.sha256(b).hexdigest()


def require(ok,reason):
    if not ok:raise ValueError(reason)


def pin(data):
    return dict(sha256=SHA(data),size=len(data))


def pretty(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()


def archive(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for name,body in sorted(files.items()):
            require(not Path(name).is_absolute() and '..' not in Path(name).parts and
                    not any(v in body for v in (b'/Users/',b'/private/tmp/',b'BEGIN PRIVATE KEY',b'ghp_')),name)
            item=zipfile.ZipInfo(name,(2026,12,30,0,0,0))
            item.create_system=3
            item.external_attr=0o100644<<16
            z.writestr(item,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return buf.getvalue()


def one(text,old,new):
    require(text.count(old)==1,old)
    return text.replace(old,new)


def compile_module(tmp,name,source):
    path=tmp/name
    path.write_bytes(source)
    out=path.with_suffix('.pyc')
    py_compile.compile(str(path),str(out),dfile='omni/'+name,doraise=True,optimize=0,
                       invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    return out.read_bytes()


def prepare_setup(original,asset,count,link):
    # This candidate has no remote download transport or non-Mac ABI.
    text=original.decode().split('\nOFFICIAL_WHEELS = ',1)[0]
    text=one(text,'macOS and Windows Runtime provisioning','offline macOS Runtime provisioning')
    text=one(text,'Mac 或 Windows 应用','Apple 芯片 Mac 应用')
    text=text[:text.index('    _require(os.name == \'nt\' and sys.platform')]+"""    raise PreparationError('ABI')


"""+text[text.index('def _valid_path'):]
    text=text[:text.index("        link = ('ba78b")]+f"        link = '{link}'\n"+text[text.index('        return (isinstance(data, dict)'):]
    start=text.index("VERSION = '")
    end=text.index('_LIMIT = ')
    text=text[:start]+(
        f"VERSION = {VERSION!r}\nPROTOCOL = {PROTO!r}\nPAYLOAD_SIZE = {asset['size']}\n"
        f"PAYLOAD_SHA = {asset['sha256']!r}\nMANIFEST = {{'Mac312': {asset['manifest']!r}}}\n"
        f"FILE_COUNTS = {{'Mac312': {count}}}\n")+text[end:]
    text=one(text,"        prefix = 'cp313/' if abi == '313' else ''\n        dist = prefix + 'dist/'",
             "        _require(abi == 'Mac312', 'ABI')\n        dist = 'dist/'")
    text=one(text,"z.read('Mac.json' if abi == 'Mac312' else prefix + 'Windows.json')","z.read('Mac.json')")
    compile(text,'runtime_setup.py','exec')
    return text.encode()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--bind',action='store_true')
    args=parser.parse_args()
    require(sys.platform=='darwin' and os.uname().machine=='arm64' and
            sys.implementation.name=='cpython' and sys.version_info[:3]==(3,12,10) and
            sys.flags.isolated and sys.flags.no_site and not sys.flags.optimize,'need Mac arm64 CPython 3.12.10 -ISB')
    os.umask(0o077)
    base=args.original.resolve(strict=True)
    out=args.out.absolute()
    require(not out.exists() and not out.is_symlink() and out.parent.is_dir(),'choose a new directory')
    receipt=(base.parent/'offline-kit-manifest.json').read_bytes()
    require(SHA(receipt)==ORIGINAL,'unknown build dependency')
    inputs=json.loads(receipt)
    old={}
    for name,expected in inputs['files'].items():
        path=base/name
        require(path.resolve(strict=True)==path and path.is_file(),name)
        raw=path.read_bytes()
        require(pin(raw)==expected,name)
        old[name]=raw
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        temp=Path(work)
        artifacts={k:v for k,v in old.items() if k.startswith('wheels/') or k=='cpython.tar.gz'}
        with zipfile.ZipFile(io.BytesIO(old['OmniRuntime-2026.12.29.7.zip'])) as z:
            metadata=z.read('Mac.json')
            deps=json.loads(metadata)
            require(len(deps['wheels'])==4 and len(deps['files'])==910,'unexpected Mac dependencies')
            for wheel,entry in deps['wheels'].items():
                require(pin(old['wheels/'+wheel])=={k:entry[k] for k in ('size','sha256')},wheel)
            modules=sorted(Path(n).name for n in z.namelist() if re.fullmatch('dist/[a-z0-9_]+[.]pyc',n))
            require(len(modules)==35,'unexpected engine')
            body={n:compile_module(temp,n[:-1],(CORE/n[:-1]).read_bytes()) for n in modules}
            for rel in ('musmet/manifest.json','musmet/eeg.csv'):
                body[rel]=z.read('dist/'+rel)
        for p in sorted(CORE.rglob('*')):
            if p.is_file() and (p.suffix=='.json' or p.name.endswith('-LICENSE.txt')):
                require(p.resolve()==p,p.name)
                body[p.relative_to(CORE).as_posix()]=p.read_bytes()
        clip=json.loads(body['musmet/manifest.json'])
        declared=json.loads(body['devices/虚拟公司/MUSMET.v1.json'])
        require(SHA(body['musmet/eeg.csv'])==declared['clip_sha256']==clip['sha256'] and
                declared['license']==clip['license'] and declared['doi'] in clip['credit'],'replay attribution')
        require(("VERSION='"+VERSION+"'") in (CORE/'broker.py').read_text() and
                (CORE/'device_adapter.py').read_text().count(VERSION)==2,'engine version')
        require(not set(body).intersection(deps['files']),'overlap')
        files={name:SHA(data) for name,data in body.items()}|deps['files']
        manifest=json.dumps(dict(version=VERSION,protocol=PROTO,files=files,scope='device-adapters'),
                            sort_keys=True).encode()
        artifacts[NAME]=archive({'Mac.json':metadata}|{'dist/'+k:v for k,v in body.items()})
        asset=dict(name=NAME,arch='arm64',abi=['312'],manifest=SHA(manifest),**pin(artifacts[NAME]))
        source=(CLIENT/'runtime_link.py').read_text()
        require(("V = '"+VERSION+"'") in source and "os.uname().machine == 'arm64'" in source,'relay version')
        source,n=re.subn(r"^MANIFEST = '(?:[a-f0-9]{64}|UNBOUND_MAC312)'$",
                         "MANIFEST = '"+SHA(manifest)+"'",source,flags=re.M)
        require(n==1,'relay manifest anchor')
        connector=compile_module(temp,'runtime_link.py',source.encode())
        artifacts['runtime_link.pyc']=connector
        lock=pretty(dict(version=VERSION,api='1.0',protocol=PROTO,links={'312':SHA(connector)},platforms=dict(Mac=asset)))
        artifacts['runtime-lock.json']=lock
        artifacts['runtime_setup.py']=prepare_setup(old['runtime_setup.py'],asset,len(files),SHA(connector))
        with zipfile.ZipFile(io.BytesIO(old['channel-sdk-312.zip'])) as z:
            kit={name:z.read(SDK+name) for name in ('python_host.pyc','trusted_host.pyc')}
        for name in ('trusted_host','runtime_binding'):
            kit[name+'.pyc']=compile_module(temp,name+'.py',(CLIENT/(name+'.py')).read_bytes())
        kit.update({'runtime-lock.json':lock,'runtime_link.pyc':connector,
                    'api-1.schema.json':(CLIENT/'api-1.schema.json').read_bytes()})
        pins={k:SHA(v) for k,v in sorted(kit.items())}
        wrapper=one((CLIENT/'omni.py').read_text(),'_KIT = None','_KIT = '+repr(pins))
        kit['omni.pyc']=compile_module(temp,'omni.py',wrapper.encode())
        example=one((CLIENT/'example.py').read_text(),'SDK_HASH_TO_BIND',SHA(kit['omni.pyc']))
        kit['example.pyc']=compile_module(temp,'example.py',example.encode())
        kit['GUIDE.md']=(CLIENT/'GUIDE.md').read_bytes()
        kit['SHA256SUMS']=''.join(SHA(v)+'  '+k+'\n' for k,v in sorted(kit.items())).encode()
        artifacts['channel-sdk-312.zip']=archive({SDK+k:v for k,v in kit.items()})
        artifacts['shared-runtime-installation.json']=pretty(dict(
            status='LOCAL_MAC_ARM64_312_CANDIDATE_ONLY',noPublish=True,
            engineVersion=VERSION,api='1.0',protocol=PROTO,inventory=len(files),
            manifest=SHA(manifest),engineAndManifestUnchanged=False,supportedCandidateABI=dict(Mac=['312']),
            blockedABI=dict(Windows='Windows not built for this local Mac candidate'),
            baselineKitReceipt=ORIGINAL,standaloneHost=inputs['standaloneHost'],
            files={k:pin(v) for k,v in sorted(artifacts.items())},
            proofs=dict(A1='BLOCKED',Q09='NOT_RUN',Windows='NOT_RUN',hardware='NOT_RUN')))
        for f,expected in [('runtime_link.py',source.encode()),('runtime-lock.json',lock)]:
            if args.bind:(CLIENT/f).write_bytes(expected)
            require((CLIENT/f).read_bytes()==expected,'rebind before freeze: '+f)
        stage=temp/'kit'
        for name,value in artifacts.items():
            p=stage/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(value)
        require(not out.exists() and not out.is_symlink(),'output appeared')
        stage.rename(out)
        print(pretty(dict(version=VERSION,manifest=SHA(manifest),inventory=len(files),modules=len(modules),
                          artifactCount=len(artifacts),files={k:pin(v) for k,v in sorted(artifacts.items())})).decode())


if __name__=='__main__':main()
