"""Offline structure and negative cases. No PowerShell or Windows execution."""
import os,sys,unittest,tempfile,json,zipfile,struct,hashlib,subprocess
from pathlib import Path as P
from unittest.mock import patch
base=P(__file__).resolve().parent
sys.path.insert(0,str(base))
import python_host as host
os.chdir(base)
sha=lambda b:hashlib.sha256(b).hexdigest()
exe=P('dist/OmniRuntime-Setup.exe').read_bytes()
payload=P('../payload.zip').read_bytes()
s=P('setup.c').read_text()
ps=P('discover.ps1').read_text()
skill=P('setup-windows.ps1').read_text()
wave=P('../wave/win/windows_host.py').read_text()
class Verify(unittest.TestCase):
 def test_x64_gui_unsigned(self):
    pe=struct.unpack_from('<I',exe,60)[0]
    self.assertEqual(exe[pe:pe+6],b'PE\0\0\x64\x86')
    self.assertEqual(struct.unpack_from('<H',exe,pe+24+68),(2,))
    self.assertEqual(struct.unpack_from('<II',exe,pe+24+112+32),(0,0))
    self.assertIn(b'WinVerifyTrust',exe)
    self.assertLess(s.index('if(!ownImageOK(self))return'),s.index('if(!install(tool,cwd))'))
 def test_no_engine(self):
    for name in ['winhttp','python.org','embed-amd64','executionpolicy','bypass']:
        self.assertNotIn(name.encode(),exe.lower())
        self.assertNotIn(name.encode('utf-16le'),exe.lower())
        self.assertNotIn(name,skill.lower())
    with zipfile.ZipFile('../payload.zip') as z:
        self.assertNotIn('engine.json',z.namelist())
        self.assertFalse(any(f.startswith('dist/engine/') for f in z.namelist()))
 def test_lock(self):
    pin=json.loads(P('../client/runtime-lock.json').read_bytes())['platforms']['Windows']
    data=P('../review',pin['name']).read_bytes()
    self.assertEqual((len(data),sha(data)),(pin['size'],pin['sha256']))
    with zipfile.ZipFile(P('../review',pin['name'])) as z:
        self.assertEqual(z.read('OmniRuntime-Setup.exe'),exe)
        self.assertEqual(z.read('payload.zip'),payload)
    self.assertIn(bytes.fromhex(sha(payload)),exe)
    for key in ['manifest','size','sha256']:
        for code in (skill,wave):self.assertIn(str(pin[key]),code)
 def test_identical_discovery(self):
    self.assertIn(ps.encode('utf-16le'),exe)
    self.assertIn(ps,host._PROBE)
    self.assertIn(ps,wave)
    self.assertIn(ps.split('    exit $found')[0],skill)
    for key in ['Get-AuthenticodeSignature','Python Software Foundation','Registry64','GetAccessRules','-ISB','pycache_prefix=','34404']:
        self.assertIn(key,ps)
 def test_failures(self):
    with patch.object(host,'_system_directory',return_value=P('/System')):
        for reason in (20,21,22,23):
            with patch.object(host.subprocess,'run',return_value=subprocess.CompletedProcess([],reason)):
                with self.assertRaisesRegex(RuntimeError,host._ERRORS[reason]):host.discover_python()
        for data in [b'',b'python.exe',b'/tmp/python.exe\n/tmp/python.exe',b'/tmp/python312/python.exe']:
            with patch.object(host.subprocess,'run',return_value=subprocess.CompletedProcess([],0,data)):
                with self.assertRaises(RuntimeError):host.discover_python()
 def test_real_isolation_flags_on_mac_interpreter(self):
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        p=P(tmp)
        cmd=host.isolated_args(sys.executable,p)
        subprocess.run([*cmd,'-c','import sys;assert sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.pycache_prefix==sys.argv[1]',str(p)],check=True)
        (p/'existing.pyc').touch()
        with self.assertRaises(ValueError):host.isolated_args(sys.executable,p)
if __name__=='__main__':unittest.main(verbosity=2)
