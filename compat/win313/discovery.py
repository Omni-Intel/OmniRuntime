from pathlib import Path as P
import json,subprocess as sp,sys
r=P('review');x=r/'runtime/installer';w=x/'win';spec=json.loads((r/'abi.json').read_text())
old=P('../next/runtime/installer/win/discover.ps1').read_text()
ps=old.split('function Find-OmniPython')[0].replace("    if ($owners -notcontains","    if ($permitUser) {$owners+=$userSid}\n    if ($owners -notcontains")
ps+=r"""function Find-OmniPython {
    if (![Environment]::Is64BitProcess) {exit 21}
    $found=20
    $programs=[Environment]::GetFolderPath('ProgramFiles')
    $local=[Environment]::GetFolderPath('LocalApplicationData')
    $me=[Security.Principal.WindowsIdentity]::GetCurrent()
    $userSid=$me.User.Value
    $principal=New-Object Security.Principal.WindowsPrincipal($me)
    $elevated=$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $order=@('312','313')
    $installed=Join-Path $local 'OmniRuntime\2026.12.29.3\runtime.json'
    if ([IO.File]::Exists($installed)) {
        if ((Get-Item -LiteralPath $installed).Attributes -band [IO.FileAttributes]::ReparsePoint) {exit 28}
        switch ((Get-FileHash -LiteralPath $installed -Algorithm SHA256).Hash) {
            'PIN312' {$order=@('312')}
            'PIN313' {$order=@('313')}
            default {exit 28}
        }
    }
    foreach ($abi in $order) {
        $minor=$abi.Substring(1)
        foreach ($hive in @('LocalMachine','CurrentUser')) {
            $registry=$null
            $core=$null
            try {
                $registry=[Microsoft.Win32.RegistryKey]::OpenBaseKey($hive,'Registry64')
                $core=$registry.OpenSubKey('SOFTWARE\Python\PythonCore')
                if (!$core) {continue}
                $keys=$core.GetSubKeyNames()
                foreach ($tag in $keys) {
                    if ($tag -notin @(('3.'+$minor),('3.'+$minor+'-64'))) {
                        if ($found -eq 20 -and $tag -match '^3[.]([0-9]+)') {
                            if ([int]$Matches[1] -lt 12) {$found=22} else {$found=21}
                        }
                        continue
                    }
                    $k=$null
                    $failCode=25
                    try {
                        $k=$core.OpenSubKey($tag+'\InstallPath')
                        if (!$k) {throw 'missing'}
                        $dir=([string]$k.GetValue('')).TrimEnd('\')
                        $exe=$dir+'\python.exe'
                        if ($k.GetValue('ExecutablePath',$exe) -ine $exe -or ![IO.File]::Exists($exe)) {throw 'missing'}
                        $permitUser=$hive -eq 'CurrentUser'
                        if ($permitUser) {
                            if (!$local -or $elevated) {throw 'privilege'}
                            $parent=$local+'\Programs\Python'
                        } else {
                            if (!$programs) {throw 'system'}
                            $parent=$programs
                        }
                        if ($dir -notin @(($parent+'\Python'+$abi),($parent+'\Python'+$abi+'-64'))) {throw 'path'}
                        $failCode=26
                        if ($permitUser) {
                            foreach ($ancestor in @($local,($local+'\Programs'),$parent)) {Confirm-Protected ([IO.DirectoryInfo]$ancestor)}
                        }
                        Confirm-Protected ([IO.DirectoryInfo]$dir)
                        foreach ($item in ([IO.DirectoryInfo]$dir).EnumerateFiles()) {
                            if ($item.Name -match '[.]_pth$|^pyvenv[.]cfg$|[.]zip$|[.]pyc?$|[.]pyd$') {throw 'override'}
                            Confirm-Protected $item
                        }
                        if ([IO.File]::Exists($parent+'\pyvenv.cfg')) {throw 'venv'}
                        $failCode=27
                        foreach ($part in @('python.exe',('python'+$abi+'.dll'),'python3.dll')) {
                            $path=$dir+'\'+$part
                            $sig=Get-AuthenticodeSignature -LiteralPath $path
                            if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'Python Software Foundation') {throw 'signer'}
                            $reader=New-Object IO.BinaryReader([IO.File]::OpenRead($path))
                            try {
                                $reader.BaseStream.Position=60
                                $reader.BaseStream.Position=$reader.ReadUInt32()
                                if ($reader.ReadUInt32() -ne 17744 -or $reader.ReadUInt16() -ne 34404) {$failCode=21;throw 'architecture'}
                            } finally {$reader.Dispose()}
                        }
                        $failCode=26
                        Confirm-Library ([IO.DirectoryInfo]($dir+'\DLLs'))
                        Confirm-Library ([IO.DirectoryInfo]($dir+'\Lib'))
                        $failCode=29
                        $cache=New-Item -ItemType Directory -Path ([IO.Path]::Combine([IO.Path]::GetTempPath(),[guid]::NewGuid().ToString()))
                        try {
                            $probe='import sys,ssl,struct,json,ctypes,hashlib,zipfile,sysconfig;sys.exit(0 if sys.implementation.name==''cpython'' and sys.version_info[:2]==(3,'+$minor+') and sys.maxsize>2**32 and not sysconfig.get_config_var(''Py_GIL_DISABLED'') and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.pycache_prefix and sys.prefix==sys.base_prefix else 1)'
                            & $exe -ISB -X ('pycache_prefix='+$cache.FullName) -c $probe
                            if ($LASTEXITCODE -ne 0) {throw 'probe'}
                            $script:SelectedAbi=$abi
                            return $exe
                        } finally {[IO.Directory]::Delete($cache.FullName)}
                    } catch {if ($found -le 23) {$found=$failCode}}
                    finally {if ($k) {$k.Close()}}
                }
            } catch {if ($found -le 22) {$found=23}}
            finally {if ($core) {$core.Close()}; if ($registry) {$registry.Close()}}
        }
    }
    exit $found
}
"""
ps=ps.replace('PIN312',spec['cp312']).replace('PIN313',spec['cp313'])
assert '"' not in ps and len(ps)<12400
(w/'discover.ps1').write_text(ps)
launch=P('../next/runtime/installer/win/launch.ps1').read_text().replace('$exe=Find-OmniPython',"""$exe=Find-OmniPython
if ($script:SelectedAbi -eq '313') {$env:OMNI_PAYLOAD+='\\cp313'}""")
(w/'launch.ps1').write_text(launch)
errors={20:'没有找到已登记的 Python。需要 64 位 Python 3.12 或 3.13。不会另装 Python。',21:'Python 版本或架构不兼容。此版支持 Windows x64 的 Python 3.12 和 3.13。',22:'已有 Python 版本较低，请将它升级至 64 位 3.12 或 3.13。',23:'无法读取 Python 安装信息。请从普通用户账户重试。',25:'未找到匹配的 Python 程序。请确认使用当前账户，且安装路径未变更。',26:'Python 目录权限或文件布局异常，已保留现有安装。',27:'无法确认 Python 官方发行者或文件完整性。请检查现有安装。',28:'已安装的设备组件版本不匹配或已损坏。已保留原有文件。',29:'Python 自检失败。请检查现有安装能否加载标准库。'}
for p,token in [(w/'setup.c','reason'),(r/'wave/pilot/client/Windows.c','rc')]:
 s=(P('../next')/p.relative_to(r)).read_text()
 new=''.join(('  if(reason==%d)return L"%s";\n' if token=='reason' else ' if(rc==%d)fail(L"%s",rc);\n')%(k,msg) for k,msg in errors.items())
 a=s.index('  if(reason==20)' if token=='reason' else ' if(rc==20)')
 b=s.index('\n',s.index('if('+token+'==23)',a))+1
 p.write_text((s[:a]+new+s[b:]).replace('本机已有的 Python 3.12，','本机已有的 Python 3.12 或 3.13，'))
(w/'errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2))
print('Windows controller',len(ps),'characters')
sp.run([sys.executable,'-IB',w/'build.py'],check=True)
