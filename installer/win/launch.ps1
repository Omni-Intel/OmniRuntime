$exe=Find-OmniPython
if ($script:SelectedAbi -eq '313') {$env:OMNI_PAYLOAD+='\cp313'}
$cache=New-Item -ItemType Directory -Path ([IO.Path]::Combine([IO.Path]::GetTempPath(),[guid]::NewGuid().ToString()))
try {
    $q=[char]34
    $info=New-Object Diagnostics.ProcessStartInfo
    $info.FileName=$exe
    $info.Arguments='-ISB -X utf8 -X '+$q+'pycache_prefix='+$cache.FullName+$q+' '+$q+$env:OMNI_PAYLOAD+$q+' --engine '+$q+$exe+$q
    $info.UseShellExecute=$false
    $info.CreateNoWindow=$true
    $info.RedirectStandardError=$true
    $info.StandardErrorEncoding=[Text.Encoding]::UTF8
    $child=[Diagnostics.Process]::Start($info)
    while ($null -ne ($line=$child.StandardError.ReadLine())) {[Console]::Error.WriteLine($line)}
    $child.WaitForExit()
    exit $child.ExitCode
} finally {[IO.Directory]::Delete($cache.FullName)}
