"""Build only, no install, no signing. Rebuild when payload changes."""
from pathlib import Path as P
import json,zipfile,hashlib,subprocess as sp,struct,re,os
os.chdir(P(__file__).parent.resolve())
out=P('build');out.mkdir(exist_ok=True)
dist=P('dist');dist.mkdir(exist_ok=True)
sha=lambda data:hashlib.sha256(data).hexdigest()
payload=P('../payload.sha256')
pin=payload.read_text().split()[0].lower()
assert re.fullmatch('[0-9a-f]{64}',pin)
def raw(h):return '{'+','.join(str(b) for b in bytes.fromhex(h))+'}'
assert sha(P('../payload.zip').read_bytes())==pin and pin!='0'*64
with zipfile.ZipFile('../payload.zip') as data:
 assert 'engine.json' not in data.namelist()
 assert not any(n.startswith('dist/engine/') for n in data.namelist())
launch=P('discover.ps1').read_text()+'\n'+P('launch.ps1').read_text()
assert len(launch)<14000 and '"' not in launch
(out/'pins.h').write_text('static const BYTE payloadhash[32]='+raw(pin)+';\nstatic const W script[]=L'+json.dumps(launch)+';\n')
lld=next(P('~/.rustup/toolchains').expanduser().rglob('rust-lld'))
libs=[]
for lib,syms in {
'kernel32':'GetModuleHandleW SetEnvironmentVariableW CreatePipe SetHandleInformation PeekNamedPipe MultiByteToWideChar GetModuleFileNameW GetSystemDirectoryW CreateDirectoryW RemoveDirectoryW CreateFileW GetFileSizeEx CloseHandle ReadFile WriteFile FlushFileBuffers DeleteFileW GetFileAttributesW FindFirstFileW FindNextFileW FindClose GetLastError GetTickCount64 CreateProcessW WaitForSingleObject GetExitCodeProcess CreateThread ExitProcess Sleep SetDefaultDllDirectories',
'user32':'MessageBoxW CreateWindowExW DefWindowProcW RegisterClassW PostMessageW PostQuitMessage GetMessageW TranslateMessage DispatchMessageW SetWindowTextW SendMessageW wsprintfW LoadCursorW',
'shell32':'SHGetKnownFolderPath',
'ole32':'CoTaskMemFree',
'bcrypt':'BCryptGenRandom BCryptOpenAlgorithmProvider BCryptCreateHash BCryptHashData BCryptFinishHash BCryptDestroyHash BCryptCloseAlgorithmProvider',
'wintrust':'WinVerifyTrust',
'comctl32':'InitCommonControlsEx'
}.items():
 (out/(lib+'.def')).write_text('LIBRARY '+lib+'.dll\nEXPORTS\n'+'\n'.join(syms.split())+'\n')
 obj=str(out/(lib+'.lib'))
 sp.run([lld,'-flavor','link','/lib','/machine:x64','/def:'+str(out/(lib+'.def')),'/out:'+obj],check=True)
 libs.append(obj)
sp.run(['clang','--target=x86_64-pc-windows-msvc','-Os','-Wall','-Werror','-ffreestanding','-fno-stack-protector','-c','setup.c','-o','build/setup.obj'],check=True)
exe=dist/'OmniRuntime-Setup.exe' if pin!='0'*64 else out/'unsigned-probe.exe'
sp.run([lld,'-flavor','link','/subsystem:windows','/entry:start','/nodefaultlib','/machine:x64','/dynamicbase','/nxcompat','/highentropyva','/timestamp:0','/out:'+str(exe),'build/setup.obj']+libs,check=True)
print(exe,sha(exe.read_bytes()),'payload',pin)
