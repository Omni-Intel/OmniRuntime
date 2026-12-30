"""Generate the embedding module from the reviewed setup path. No host installation."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from builder import *
def makehost(out):
    table=json.loads((out/'release.json').read_bytes())
    s=frozen(upgrade/'wave_runtime_setup.py','fabed10898feba6a780d424b75bab86dba680c38d3d5146168e7d3ef9f5e0022').decode()
    s=one(s,'In-process Windows Runtime','In-process macOS and Windows Runtime')
    s=one(s,'2026.12.29.3',V)
    s=one(s,'PAYLOAD_SIZE = 1784228','PAYLOAD_SIZE = '+str(table['payload']['size']))
    s=one(s,'b0c078bee491ce06369ad1181df51856e6bc81e09d36b588d429f27715b061f2',table['payload']['sha256'])
    s=one(s,'16eccb55cca65fe5bc1f88125a3f1040c1640fd25eef133f020b0866f0dba1ec',table['links']['313'])
    s=one(s,'2e38f12c701bb32ba089dc968b4fbaf51e36fe8f1d7cd9966312d8ef7ccf5f03',table['links']['312'])
    meta=table['metadata']
    s=s[:s.index('MANIFEST =')]+'MANIFEST = '+repr({k.replace('Windows',''):v['manifest'] for k,v in meta.items()})+'\nFILE_COUNTS = '+repr({k.replace('Windows',''):v['files'] for k,v in meta.items()})+'\n'+s[s.index('_LIMIT ='):]
    s=one(s,'len(entries) == 982','len(entries) == FILE_COUNTS[abi]')
    s=one(s,"'musmet/manifest.json'} <= entries.keys()", "'musmet/manifest.json', 'models/全域智能/relative-alpha-v1.json', 'devices/全域智能/OmniBCI-8CH.v1.json'} <= entries.keys()")
    s=one(s,"deps = json.loads(z.read(prefix + 'Windows.json'))","deps = json.loads(z.read('Mac.json' if abi == 'Mac312' else prefix + 'Windows.json'))")
    s=one(s,"    _require(os.name == 'nt' and sys.platform", """    if sys.platform == 'darwin':
        import platform
        _require(os.name == 'posix' and platform.machine() == 'arm64'
                 and sys.implementation.name == 'cpython' and sys.version_info[:2] == (3, 12)
                 and sys.maxsize > 2**32 and sys.flags.isolated and sys.flags.no_site
                 and sys.dont_write_bytecode and sys.prefix == sys.base_prefix, 'ABI')
        _require(base == Path.home()/'Library/Application Support/OmniRuntime', 'LOCATION')
        _directory(base.parent, 'LOCATION')
        return 'Mac312'
    _require(os.name == 'nt' and sys.platform""")
    s=one(s,'设备组件需要受支持的 Windows x64 运行环境，请重新打开 Wave。','请从已核验的 Mac 或 Windows 应用重新打开设备组件。')
    s=one(s,'请用当前 Windows 账户重新打开 Wave。','请使用当前账户重新打开应用。')
    s=one(s,"    name = base/'install.lock'", "    name = base/('.wave-setup.lock' if os.name != 'nt' else 'install.lock')")
    s=one(s,"        path = base/'install.lock'", "        path = base/('.wave-setup.lock' if os.name != 'nt' else 'install.lock')")
    s=one(s,"                    # Portable contract tests only. The public API requires Windows.\n","")
    s=one(s,"    info = path.lstat()\n    _require(", """    info = path.lstat()
    if os.name == 'posix':
        _require(info.st_uid in (0, os.getuid()) and
                 (not info.st_mode & 0o022 or info.st_uid == 0 and directory
                  and bool(info.st_mode & stat.S_ISVTX)), code)
    _require(""")
    s=one(s,"    _safe(base, True, 'LOCATION')\n    dest", """    info = _safe(base, True, 'LOCATION')
    if os.name == 'posix':
        _require(info.st_uid == os.getuid(), 'LOCATION')
    dest""")
    s=one(s,"        _safe(root, True, code)","""        info = _safe(root, True, code)
        if os.name == 'posix':
            _require(info.st_uid == os.getuid(), code)""")
    s=one(s,"        os.rename(stage, dest)", """        if os.name == 'nt':
            os.rename(stage, dest)
        else:
            import ctypes
            # Darwin RENAME_EXCL, including the empty-directory race.
            _require(sys.platform == 'darwin' and
                     ctypes.CDLL(None).renamex_np(os.fsencode(stage), os.fsencode(dest), 4)==0, 'CONFLICT')""")
    # Use the locked TLS downloader only within a caller-owned private staging directory.
    fetch=frozen(W/'boot/fetch.py','64412ca66fc2c3e958c844b79c6c1bfe8fd98deb4e32da05bc94399359eb139d').decode()
    fetch=fetch.replace('def dependencies(wheels,root,cancel,notify):','def _dependencies(wheels,root,cancel,notify):').replace('请重新下载 Wave。','请重新打开应用。')
    fetch=one(fetch,'            ctx=ssl.create_default_context()',"""            ctx=ssl.create_default_context()
            if sys.platform == 'darwin' and os.path.isfile('/etc/ssl/cert.pem'):
                ctx.load_verify_locations('/etc/ssl/cert.pem')""")
    s+='\nOFFICIAL_WHEELS = '+repr({n:p for v in meta.values() for n,p in sorted(v['wheels'].items())})+'\n'+fetch+"""

def download(wheels, root, cancel, notify):
    if not wheels:
        return
    _require(any(hashlib.sha256(json.dumps(wheels, sort_keys=True).encode()).hexdigest() == h
                 for h in LOCKED_SETS), 'DEPENDENCY')
    root = Path(root)
    _directory(root, 'DEPENDENCY')
    _require(not any(root.iterdir()), 'DEPENDENCY')
    _dependencies(wheels, root, cancel if cancel is not None else threading.Event(), notify)
"""
    s+='\nLOCKED_SETS = '+repr(tuple(sha(json.dumps(v['wheels'],sort_keys=True).encode()) for v in meta.values()))+'\n'
    compile(s,'runtime_setup.py','exec',dont_inherit=True)
    bind(out/'host/runtime_setup.py',s)
if __name__=='__main__':makehost(D/sys.argv[1])
