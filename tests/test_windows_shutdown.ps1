# Exercise the actual .NET Framework callback without registering a service or rebooting.
$ErrorActionPreference = 'Stop'
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$source = Get-Content -Raw -LiteralPath "$PSScriptRoot\..\tools\native-windows\Service.cs"
$common = 'Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData)'
if (-not $source.Contains($common)) { throw 'Cannot isolate the service data directory' }
$temp = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
try {
    $adapter = Join-Path $temp 'Service.cs'
    $probe = Join-Path $temp 'Probe.cs'
    $exe = Join-Path $temp 'server.exe'
    $source.Replace($common, 'AppDomain.CurrentDomain.BaseDirectory') | Set-Content -Encoding UTF8 $adapter
    @'
using System;
using System.IO;
using System.Reflection;
using System.Threading;

class Probe {
    static int Main(string[] args) {
        try { Run(args); return 0; }
        catch (Exception error) {
            Console.Error.WriteLine(error.GetBaseException());
            return 1;
        }
    }
    static void Run(string[] args) {
        // The adapter starts this same executable as a disposable child.
        string dir = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "CuckooCue Preview");
        string done = Path.Combine(dir, "saved");
        if (args.Length > 0) {
            if (args.Length != 2 || args[0] != "--installed-service" || args[1] != dir)
                throw new Exception("Unexpected child arguments");
            for (int i = 0; i < 200; i++) {
                if (File.Exists(Path.Combine(dir, "stop.request"))) {
                    Thread.Sleep(200);
                    File.WriteAllText(done, "ok");
                    return;
                }
                Thread.Sleep(50);
            }
            throw new TimeoutException("No stop request");
        }
        Directory.CreateDirectory(dir);
        using (var service = new Preview()) {
            if (!service.CanShutdown) throw new Exception("Shutdown handler disabled");
            const BindingFlags flags = BindingFlags.Instance | BindingFlags.NonPublic;
            typeof(Preview).GetMethod("OnStart", flags).Invoke(service, new object[] { new string[0] });
            // SCM shutdown, unlike a manual stop, does not set STOP_PENDING.
            typeof(Preview).GetMethod("OnShutdown", flags).Invoke(service, null);
            if (!File.Exists(done)) throw new Exception("Returned before child completed");
        }
    }
}
'@ | Set-Content -Encoding UTF8 $probe
    & $compiler /nologo /platform:x64 /target:exe /r:System.ServiceProcess.dll /main:Probe "/out:$exe" $adapter $probe
    if ($LASTEXITCODE) { throw 'Shutdown probe compilation failed' }
    & $exe
    if ($LASTEXITCODE) { Start-Sleep -Seconds 1; throw 'Shutdown callback failed' }
    Write-Output 'PASS shutdown waited for child completion without a pending service stop'
} finally {
    Remove-Item -LiteralPath $temp.FullName -Recurse -Force
}
