"""Runtime-owned authenticated discovery. The caller verifies the tree before execution."""
import hashlib, json, os, platform, re, stat, subprocess, sys, tempfile
from pathlib import Path

_PUBLIC = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEA5gsn9cuz8o8n40THemcQ
ETlpKKykojy0OhC6v+NxvjIQHejNjx8hZ1NKp/WN2MWFq3dQ5GY//SErk7mytSOc
Sz/7al7Qm+0gPO1sYpAnfADJ+Gs01KZqp/i7i+sWXsbUt52ZxaKIWL+fkkLWTHsT
MfSJhDXcrVZOBb/miTFlGVLtLScIA619DlkZZ+WTsEeY77ZnCupqtk/ppwP2bWL2
+Cra3c5Z9C4/zUG1ykh/pnsDS+mQAkq6dk2NS9OagHPgr13aH3h/V6ZM85ruPAxp
s/FACoMjfw1XUxweORly7RID4Dz/UkhmmuXCJl2fQ53l32FFg8t2EPI7uWAJSUhB
sAlS6An+8vLiY5Xqqh+finyf9Wa7JaCKNj0mae3DbDYDPQrgO/OA88bd8paTB2n0
/5ETs6GNuRxNp84rsUEFMMqxgewf00uS3NVWrbjTtuHCLOmwQOQ9FIOaPwGlT2kS
hulXpNLngQjpd9HewpadF13frGNIee57KMiTkq0Kbm7/AgMBAAE=
-----END PUBLIC KEY-----
"""
_MODULUS = bytes.fromhex("E60B27F5CBB3F28F27E344C77A671011396928ACA4A23CB43A10BABFE371BE32101DE8CD8F1F2167534AA7F58DD8C585AB7750E4663FFD212B93B9B2B5239C4B3FFB6A5ED09BED203CED6C6290277C00C9F86B34D4A66AA7F8BB8BEB165EC6D4B79D99C5A28858BF9F9242D64C7B1331F4898435DCAD564E05BFE68931651952ED2D270803AD7D0E591967E593B04798EFB6670AEA6AB64FE9A703F66D62F6F82ADADDCE59F42E3FCD41B5CA487FA67B034BE990024ABA764D8D4BD39A8073E0AF5DDA1F787F57A64CF39AEE3C0C69B3F1400A83237F0D57531C1E391972ED1203E03CFF5248669AE5C2265D9F439DE5DF614583CB7610F23BB96009494841B00952E809FEF2F2E26395EAAA1F9F8A7C9FF566BB25A08A363D2669EDC36C36033D0AE03BF380F3C6DDF296930769F4FF9113B3A18DB91C4DA7CE2BB1410530CAB181EC1FD34B92DCD556ADB8D3B6E1C22CE9B040E43D14839A3F01A54F691286E957A4D2E78108E977D1DEC2969D175DDFAC634879EE7B28C89392AD0A6E6EFF")

def _binding_check(ok):
    if not ok:
        raise ValueError("Runtime binding invalid")

def _binding_bytes(path, limit):
    st=path.lstat()
    _binding_check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and
                   not getattr(st,'st_file_attributes',0)&1024 and 0<st.st_size<=limit)
    if os.name!='nt':
        _binding_check(st.st_uid==os.getuid() and not st.st_mode&0o022)
    with path.open('rb') as f:
        _binding_check(os.path.samestat(st,os.fstat(f.fileno())))
        data=f.read(limit+1)
    _binding_check(len(data)==st.st_size)
    return data

def _binding_verify(data,sig):
    _binding_check(len(sig)==384)
    if sys.platform=='darwin':
        with tempfile.TemporaryDirectory() as tmp:
            key=Path(tmp)/'pub'; signature=Path(tmp)/'sig'
            key.write_bytes(_PUBLIC); signature.write_bytes(sig)
            result=subprocess.run(['/usr/bin/openssl','dgst','-sha256','-verify',str(key),'-signature',str(signature)],
                                  input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  env={'PATH':'/usr/bin:/bin','OPENSSL_CONF':'/dev/null'},timeout=5)
            _binding_check(result.returncode==0)
    elif sys.platform=='win32':
        import ctypes as c, struct
        lib=c.WinDLL('bcrypt.dll',winmode=0x800)
        alg=c.c_void_p(); key=c.c_void_p()
        blob=struct.pack('<6I',0x31415352,3072,3,384,0,0)+b'\x01\x00\x01'+_MODULUS
        _binding_check(lib.BCryptOpenAlgorithmProvider(c.byref(alg),'RSA',None,0)==0)
        try:
            _binding_check(lib.BCryptImportKeyPair(alg,None,'RSAPUBLICBLOB',c.byref(key),blob,len(blob),0)==0)
            pad=c.c_wchar_p('SHA256')
            _binding_check(lib.BCryptVerifySignature(key,c.byref(pad),hashlib.sha256(data).digest(),32,sig,len(sig),2)==0)
        finally:
            if key.value:lib.BCryptDestroyKey(key)
            lib.BCryptCloseAlgorithmProvider(alg,0)
    else:
        raise ValueError('Unsupported Runtime platform')

def discover(root):
    root=Path(root)
    def folder(p):
        st=p.lstat()
        _binding_check(stat.S_ISDIR(st.st_mode) and not getattr(st,'st_file_attributes',0)&1024)
        if os.name!='nt':_binding_check(st.st_uid==os.getuid() and not st.st_mode&0o022)
    try:folder(root)
    except FileNotFoundError:return None
    try:data=_binding_bytes(root/'api-1.json',4096)
    except FileNotFoundError:
        try:(root/'api-1.sig').lstat()
        except FileNotFoundError:return None
        raise ValueError('Incomplete Runtime binding')
    _binding_verify(data,_binding_bytes(root/'api-1.sig',384))
    rec=json.loads(data)
    _binding_check(type(rec) is dict and set(rec)==set('schema api platform abi version manifest inventory relay'.split()))
    _binding_check(rec['schema']=='omni.runtime.binding/1' and rec['api']=='1.0' and
                   ((sys.platform=='darwin' and platform.machine()=='arm64' and rec['platform']=='Mac' and rec['abi']=='312')
                    or (sys.platform=='win32' and rec['platform']=='Windows' and rec['abi'] in ('312','313'))) and
                   re.fullmatch(r'[0-9]{1,8}(?:\.[0-9]{1,8}){3}',rec['version']) and
                   type(rec['inventory']) is int and 0<rec['inventory']<=100000 and
                   all(re.fullmatch('[0-9a-f]{64}',rec[k]) for k in ['manifest','relay']))
    engine=root/rec['version']; relay=root/'clients'/rec['relay']
    for p in (engine,relay.parent,relay):folder(p)
    for p,k in ((engine/'runtime.json','manifest'),(relay/'runtime_link.pyc','relay')):
        _binding_check(hashlib.sha256(_binding_bytes(p,8388608)).hexdigest()==rec[k])
    return rec
