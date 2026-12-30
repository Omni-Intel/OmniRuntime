import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from builder import *
NAME='OmniRuntime-API-1.0-preview.4.zip'
KIT='OmniRuntime-API-1.0/'
def assemble(dest, out=D/'out'):
    assert not dest.exists() and dest.parent==D
    dest.mkdir(mode=0o700)
    files={}
    lock=json.loads((out/'runtime-lock.json').read_bytes())
    with tempfile.TemporaryDirectory(dir=D/'temp') as work:
        tmp=P(work)
        sources(tmp)
        client=tmp/'client'
        windows=lock['platforms']['Windows']
        host=frozen(J/'review/runtime/installer/win/python_host.py','741bf7b7e1d245380e2f084cebdf388d97f5d6b5aff82e92a10f1827e1fe055a').decode()
        host=one(host,'2026.12.29.3',V)
        host=one(host,'18f282b5b01c2a52fa0655a694e30eeb8c3d59763829535155abe69486530845',windows['manifest'])
        host=one(host,'203fade36186ba0a9c42e3d3e5f0b954a874bf9c7b2a660138149f1a735a2f81',windows['manifest313'])
        host=one(host,'env=windows_environment(system)','env=windows_environment(system,sys.executable)')
        for abi,prefix,link in [('312','','runtime_link.pyc'),('313','cp313/','runtime_link313.pyc')]:
            src=tmp/('sdk-'+abi)
            bind(src/'python_host.py',host)
            verifier=(client/'trusted_host.py').read_text()
            verifier=one(verifier,"        return Path(os.environ['LOCALAPPDATA'])/'OmniRuntime',LOCK['platforms']['Windows']", """        import ctypes
        local=ctypes.create_unicode_buffer(32768)
        if (ctypes.windll.shell32.SHGetFolderPathW(None,0x1c,None,0,local)!=0 or not local.value
                or Path(local.value)!=Path(os.environ.get('LOCALAPPDATA',''))):
            raise RuntimeError('请确认当前用户的本地运行目录。')
        pin=LOCK['platforms']['Windows'].copy()
        if sys.version_info[:2]==(3,13):
            pin['manifest']=pin['manifest313']
        return Path(local.value)/'OmniRuntime',pin""")
            verifier=one(verifier,"    if sys.platform=='darwin' and platform.machine()=='arm64':","    if sys.platform=='darwin' and platform.machine()=='arm64' and sys.version_info[:2]==(3,12):")
            bind(src/'trusted_host.py',verifier)
            build_modules(src,src,abi)
            kit={n+'.pyc':(src/(n+'.pyc')).read_bytes() for n in ['trusted_host','python_host']}
            kit['runtime_link.pyc']=frozen(out/link,lock['links'][abi])
            for n in ['runtime-lock.json','api-1.schema.json']:kit[n]=(out/n).read_bytes()
            pins={n:sha(data) for n,data in sorted(kit.items())}
            api=one((client/'omni.py').read_text(),'_KIT = None','_KIT = '+repr(pins))
            bind(src/'omni.py',api)
            build_modules(src,src,abi)
            kit['omni.pyc']=(src/'omni.pyc').read_bytes()
            bind(src/'example.py',one((client/'example.py').read_text(),'SDK_HASH_TO_BIND',sha(kit['omni.pyc'])))
            build_modules(src,src,abi)
            kit['example.pyc']=(src/'example.pyc').read_bytes()
            assert all((src/n).read_bytes()==kit[n] for n in ['omni.pyc','python_host.pyc','trusted_host.pyc'])
            for name,data in kit.items():
                assert not any(term in data for term in [b'2026.12.29.3',b'2026.12.29.5',b'2026.12.29.6',b'__PUBLIC_KEY__',b'SDK_HASH_TO_BIND',b'/private/var/folders/'])
                files[prefix+name]=data
    files['GUIDE.md']=(D/'api-guide.md').read_bytes()
    files['SHA256SUMS']=''.join(sha(blob)+'  '+n+'\n' for n,blob in sorted(files.items())).encode()
    archive(dest/NAME,{KIT+n:blob for n,blob in files.items()})
    bind(dest/'inventory.json',js(dict(name=NAME,size=(dest/NAME).stat().st_size,sha256=digest(dest/NAME),version=V,api=lock['api'],entries={n:sha(data) for n,data in files.items()})))
    print(NAME,digest(dest/NAME),(dest/NAME).stat().st_size,'bytes',len(files),'files')
if __name__=='__main__':assemble(D/sys.argv[1], D/(sys.argv[2] if len(sys.argv)>2 else 'out'))
