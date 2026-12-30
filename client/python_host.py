"""Discover the registered, signed Windows x64 interpreter without PATH fallback."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys

_PROBE=r"""$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules')
$env:PATH=[Environment]::SystemDirectory
$env:SystemRoot=[IO.Directory]::GetParent([Environment]::SystemDirectory).FullName
function Confirm-Protected($item) {
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'link'}
    $acl=$item.GetAccessControl()
    $owners=@('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    if ($owners -notcontains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value) {throw 'owner'}
    foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow' -and ($rule.FileSystemRights -band 0xD0156) -and
            !($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
            $owners -notcontains $rule.IdentityReference.Value) {throw 'writable'}
    }
}
function Confirm-Library($dir) {
    Confirm-Protected $dir
    foreach ($item in $dir.EnumerateFileSystemInfos()) {
        if ($item.Name -in @('site-packages','__pycache__')) {continue}
        if ($item -is [IO.DirectoryInfo]) {Confirm-Library $item}
        else {Confirm-Protected $item}
    }
}
function Find-OmniPython {
    $found=20
    $programs=[Environment]::GetFolderPath('ProgramFiles')
    if (![Environment]::Is64BitProcess -or !$programs) {exit 21}
    foreach ($hive in @('LocalMachine','CurrentUser')) {
        try {
            $registry=[Microsoft.Win32.RegistryKey]::OpenBaseKey($hive,'Registry64')
            $core=$registry.OpenSubKey('SOFTWARE\Python\PythonCore')
            if (!$core) {continue}
            foreach ($tag in $core.GetSubKeyNames()) {
                if ($tag -notin @('3.12','3.12-64')) {
                    if ($found -eq 20 -and $tag -match '^3[.]([0-9]+)' ) {
                        if ([int]$Matches[1] -lt 12) {$found=22} else {$found=21}
                    }
                    continue
                }
                $found=23
                try {
                    $k=$core.OpenSubKey($tag+'\InstallPath')
                    $dir=([string]$k.GetValue('')).TrimEnd('\')
                    $exe=$dir+'\python.exe'
                    if ($dir -ine ($programs+'\Python312') -or $k.GetValue('ExecutablePath',$exe) -ine $exe) {continue}
                    Confirm-Protected ([IO.DirectoryInfo]$dir)
                    foreach ($entry in ([IO.DirectoryInfo]$dir).EnumerateFiles()) {
                        if ($entry.Name -match '[.]_pth$|^pyvenv[.]cfg$|[.]zip$|[.]pyc?$|[.]pyd$') {throw 'override'}
                        Confirm-Protected $entry
                    }
                    if ([IO.File]::Exists($programs+'\pyvenv.cfg')) {continue}
                    foreach ($part in @('python.exe','python312.dll','python3.dll')) {
                        $path=$dir+'\'+$part
                        $sig=Get-AuthenticodeSignature -LiteralPath $path
                        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'Python Software Foundation') {throw 'signer'}
                        $reader=New-Object IO.BinaryReader([IO.File]::OpenRead($path))
                        try {
                            $reader.BaseStream.Position=60
                            $reader.BaseStream.Position=$reader.ReadUInt32()
                            if ($reader.ReadUInt32() -ne 17744 -or $reader.ReadUInt16() -ne 34404) {throw 'architecture'}
                        } finally {$reader.Dispose()}
                    }
                    Confirm-Library ([IO.DirectoryInfo]($dir+'\DLLs'))
                    Confirm-Library ([IO.DirectoryInfo]($dir+'\Lib'))
                    $cache=New-Item -ItemType Directory -Path ([IO.Path]::Combine([IO.Path]::GetTempPath(),[guid]::NewGuid().ToString()))
                    try {
                        $probe='import sys,ssl,struct,json,ctypes,hashlib,zipfile;sys.exit(0 if sys.implementation.name==''cpython'' and sys.version_info[:2]==(3,12) and sys.maxsize>2**32 and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.pycache_prefix and sys.prefix==sys.base_prefix else 1)'
                        & $exe -ISB -X ('pycache_prefix='+$cache.FullName) -c $probe
                        if ($LASTEXITCODE -eq 0) {return $exe}
                    } finally {[IO.Directory]::Delete($cache.FullName)}
                } catch {continue}
            }
        } catch {$found=23}
    }
    exit $found
}

[Console]::WriteLine((Find-OmniPython))
"""
_ERRORS={
    20:'未找到已登记的 Python。此版需官方 Windows x64 Python 3.12，未安装任何 Python。',
    21:'现有 Python 版本或架构与设备组件不兼容。此版仅支持 Windows x64 Python 3.12。',
    22:'本机 Python 版本较低。请升级到兼容的 Windows x64 Python 3.12。',
    23:'无法验证 Python 安装位置、权限或签名。请检查受保护的全机安装，已保留现有环境。'
}
def _system_directory():
    if sys.platform!='win32':raise RuntimeError(_ERRORS[21])
    path=ctypes.create_unicode_buffer(32768)
    if not 0<ctypes.windll.kernel32.GetSystemDirectoryW(path,len(path))<len(path):
        raise RuntimeError(_ERRORS[23])
    return Path(path.value)

def discover_python():
    system=_system_directory()
    ps=system/'WindowsPowerShell/v1.0/powershell.exe'
    env={k:os.environ[k] for k in ('LOCALAPPDATA','USERPROFILE','TEMP','TMP') if k in os.environ}
    env.update(SystemRoot=str(system.parent),PATH=str(system))
    try:
        p=subprocess.run([str(ps),'-NoLogo','-NoProfile','-NonInteractive','-Command',_PROBE],
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),cwd=system,env=env,
            capture_output=True,timeout=90)
        if p.returncode:raise RuntimeError(_ERRORS.get(p.returncode,_ERRORS[23]))
        items=p.stdout.decode('utf-8-sig').splitlines()
        if len(items)!=1:raise RuntimeError(_ERRORS[23])
        exe=Path(items[0])
        if not exe.is_absolute() or exe.name.lower()!='python.exe' or exe.parent.name.lower()!='python312' or not exe.is_file():
            raise RuntimeError(_ERRORS[23])
        return exe
    except (OSError,subprocess.SubprocessError,UnicodeError) as exc:
        raise RuntimeError('无法完成系统 Python 验证，请检查访问权限或稍后重试。') from exc

def isolated_args(exe,cache):
    exe,cache=Path(exe),Path(cache)
    if (not exe.is_absolute() or not cache.is_absolute() or cache.is_symlink() or
        getattr(cache.lstat(),'st_file_attributes',0)&0x400 or not cache.is_dir() or any(cache.iterdir())):
        raise ValueError('需要空白的安全缓存目录。')
    return [str(exe),'-ISB','-X','pycache_prefix='+str(cache)]
