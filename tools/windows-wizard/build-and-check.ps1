param([Parameter(Mandatory=$true)][string]$Digest, [switch]$WithImageSizes)
$ErrorActionPreference = 'Stop'
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$compiler = & $vswhere -latest -products '*' -requires Microsoft.Component.MSBuild -find 'MSBuild\Current\Bin\Roslyn\csc.exe' | Select-Object -First 1
$references = Join-Path ${env:ProgramFiles(x86)} 'Reference Assemblies\Microsoft\Framework\.NETFramework\v4.8'
if (-not $compiler) { throw 'Visual Studio Roslyn compiler missing' }
$sizeFlags = @()
if ($WithImageSizes) { $sizeFlags += '--with-image-sizes' }
python -m pip install PyInstaller==6.16.0
if ($LASTEXITCODE -ne 0) { throw 'Worker build prerequisite failed' }
python tools/windows-wizard/build.py dist $Digest --compiler $compiler --framework-refs $references @sizeFlags
if ($LASTEXITCODE -ne 0) { throw 'Windows installer build failed' }

$version = python -c 'from listening import __version__; print(__version__)'
$exe = Get-Item "dist/CuckooCue-Setup-$version-Windows-preview.exe"
$assembly = [Reflection.Assembly]::LoadFile($exe.FullName)
if ($assembly.GetName().Version.ToString() -ne "$version.0") { throw 'Incorrect EXE version' }
if (-not $assembly.GetManifestResourceInfo('CuckooCueUpdate.exe')) { throw 'Missing Windows update worker' }
foreach ($name in 'compose.yaml', 'version.txt', 'wizard.py', 'NOTICE.txt', 'discover.ps1', 'music-base.yaml', 'image-sizes.json') {
    $stream = $assembly.GetManifestResourceStream($name)
    if (-not $stream -or -not $stream.Length) { throw "Missing resource $name" }
    $reader = [IO.StreamReader]::new($stream)
    try { $value = $reader.ReadToEnd() } finally { $reader.Dispose() }
    if ($name -eq 'version.txt' -and $value.Trim() -ne $version) { throw 'Incorrect embedded version' }
    if ($name -eq 'compose.yaml' -and ($value -split '\r?\n').Trim() -cnotcontains "image: `${EL_IMAGE:-ghcr.io/wooo-li/cuckoocue:${version}@$Digest}") {
        throw 'The embedded image does not match the release'
    }
}
Get-FileHash $exe.FullName -Algorithm SHA256

python tools/build_receiver_installer.py windows-x86_64 --output dist --compiler $compiler --framework-refs $references
if ($LASTEXITCODE -ne 0) { throw 'Windows speaker installer build failed' }
$speaker = Get-Item "dist/CuckooCue-Speaker-Setup-$version-Windows-x64.exe"
$speakerAssembly = [Reflection.Assembly]::LoadFile($speaker.FullName)
if ($speakerAssembly.GetName().Version.ToString() -ne "$version.0") { throw 'Incorrect speaker EXE version' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stage = Join-Path ([IO.Path]::GetTempPath()) ("cc-speaker-" + [Guid]::NewGuid().ToString())
$payload = $speakerAssembly.GetManifestResourceStream('speaker.zip')
$archive = [IO.Compression.ZipArchive]::new($payload)
try {
    [IO.Compression.ZipFileExtensions]::ExtractToDirectory($archive, $stage)
    & "$stage/runtime/python.exe" -c "import desktop_receiver_installer; from desktop_receiver import install_binary; from pathlib import Path; import sys; root=Path(sys.base_prefix).parent; install_binary(root/'app', root, 'windows-x86_64')"
    if ($LASTEXITCODE -ne 0) { throw 'Offline speaker payload failed its startup check' }
    # Use the packaged runtime. Hosted Windows runners can have no audio service
    # or render endpoint, but must still load the COM bindings and the power API.
    $probe = @'
import receiver_process as receiver
assert receiver.set_execution_state(receiver.ES_CONTINUOUS)
try:
    assert isinstance(receiver.display_output(), bool)
except OSError as error:
    print('No usable default audio endpoint on build host', error)
'@
    & "$stage/runtime/python.exe" -c $probe
    if ($LASTEXITCODE -ne 0) { throw 'Windows speaker display API check failed' }
} finally {
    $archive.Dispose()
    $payload.Dispose()
    if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
}
Get-FileHash $speaker.FullName -Algorithm SHA256
