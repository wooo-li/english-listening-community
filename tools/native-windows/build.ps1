param([string]$Version='5.0.0.dev1', [string]$Key='')
$ErrorActionPreference='Stop'
$dest = Join-Path (Get-Location) 'dist'
New-Item -Type Directory -Force "$dest\licenses" | Out-Null
Copy-Item LICENSE,COPYING,NOTICE,LICENSING.md,THIRD_PARTY_NOTICES.md "$dest\licenses"
$params = @('tools/build_native_service.py',$dest,'--version',$Version)
if ($Key) { $params += @('--public-key',$Key) }
python @params
if ($LASTEXITCODE) { throw 'Bundle failed' }
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /nologo /platform:x64 /target:exe /r:System.ServiceProcess.dll "/out:$dest\Service.exe" "$PSScriptRoot\Service.cs"
if ($LASTEXITCODE) { throw 'SCM adapter build failed' }
& $compiler /nologo /platform:x64 /target:winexe "/win32icon:$dest\CuckooCue.ico" /r:System.Windows.Forms.dll "/win32manifest:$PSScriptRoot\admin.manifest" "/out:$dest\Open.exe" "$PSScriptRoot\Open.cs"
if ($LASTEXITCODE) { throw 'Opener build failed' }
$fileVersion = ($Version -replace '(\.dev\d+|rc\d+)$','') + '.0'
$anchor = if ($Key) { (Get-FileHash $Key -Algorithm SHA256).Hash.ToLowerInvariant() } else { 'unsigned' }
Copy-Item "$PSScriptRoot\Setup.iss" $dest
$audio = @()
if (Test-Path "$dest\ffmpeg.exe") { $audio = @('/DAudioRuntime') }
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if ($env:CC_ISCC) {
    if (![IO.Path]::IsPathFullyQualified($env:CC_ISCC)) { throw 'Expected an absolute Inno Setup compiler path' }
    $iscc = $env:CC_ISCC
}
& $iscc @audio "/DServerVersion=$Version" "/DFileVersion=$fileVersion" "/DAnchor=$anchor" "$dest\Setup.iss"
if ($LASTEXITCODE) { throw 'Installer failed' }
