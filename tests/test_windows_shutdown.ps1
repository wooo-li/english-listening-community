# Exercise the SCM control handler and a real child without registering a service or rebooting.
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
using System.Collections.Generic;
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
            if (File.Exists(Path.Combine(dir, "exit-now"))) return;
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
        foreach (int control in new int[] { 15, 1 }) {
            File.Delete(done);
            var service = new Preview();
            var states = new List<int>();
            service.RunChild((state, accepted, wait) => {
                states.Add(state);
                if (state == 4) {
                    if (accepted != 0x101) throw new Exception("Missing STOP or PRESHUTDOWN");
                    if (service.Control(4, 0, IntPtr.Zero, IntPtr.Zero) != 0 ||
                        service.Control(128, 0, IntPtr.Zero, IntPtr.Zero) != 120)
                        throw new Exception("Unexpected control response");
                    service.Control(control, 0, IntPtr.Zero, IntPtr.Zero);
                    service.Control(control == 1 ? 15 : 1, 0, IntPtr.Zero, IntPtr.Zero);
                } else if (state != 3 || accepted != 0 || wait != (control == 15 ? 10000 : 45000)) {
                    throw new Exception("Incorrect stop state or deadline");
                }
            });
            if (states.Count != 2 || states[0] != 4 || states[1] != 3 || !File.Exists(done))
                throw new Exception("Expected running, stop pending, and a completed save");
        }
        File.WriteAllText(Path.Combine(dir, "exit-now"), "1");
        try {
            new Preview().RunChild((state, accepted, wait) => {});
            throw new Exception("Unexpected child exit reported as a successful stop");
        } catch (InvalidOperationException error) {
            if (error.Message != "Unexpected server exit") throw;
        }
    }
}
'@ | Set-Content -Encoding UTF8 $probe
    & $compiler /nologo /platform:x64 /target:exe /r:System.ServiceProcess.dll /main:Probe "/out:$exe" $adapter $probe
    if ($LASTEXITCODE) { throw 'Shutdown probe compilation failed' }
    & $exe
    if ($LASTEXITCODE) { Start-Sleep -Seconds 1; throw 'Shutdown callback failed' }
    Write-Output 'PASS pre-shutdown and manual stop both waited for the child to save'
} finally {
    Remove-Item -LiteralPath $temp.FullName -Recurse -Force
}
