# Two isolated, non-interactive standard-user logons on a disposable Windows runner.
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:GITHUB_ACTIONS -ne 'true') {
    throw 'Hosted Windows guest only'
}
$name = 'Listener' + [guid]::NewGuid().ToString('N').Substring(0,8)
$secret = ConvertTo-SecureString ('Aa9!' + [guid]::NewGuid().ToString('N')) -AsPlainText -Force
$user = New-LocalUser -Name $name -Password $secret
try {
    $group = Get-LocalGroup -SID 'S-1-5-32-545'
    if (!(Get-LocalGroupMember -Group $group | Where-Object { $_.SID -eq $user.SID })) {
        Add-LocalGroupMember -Group $group -Member $user
    }
    $probe = @'
$ErrorActionPreference = 'Stop';
$who = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent());
if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 10 };
try {
    $null = [IO.File]::ReadAllText((Join-Path $env:ProgramData 'CuckooCue Preview\open.url'));
    exit 11
} catch [UnauthorizedAccessException] {};
$address = & (Join-Path $env:ProgramFiles 'CuckooCue Preview\server.exe') --open-url;
if ($LASTEXITCODE -or $address -notmatch '^http://127\.0\.0\.1:\d+/$') { exit 12 };
exit 0
'@
    # Use a plain child with a fresh profile, no scheduled task or desktop interaction.
    $start = [System.Diagnostics.ProcessStartInfo]::new()
    $start.FileName = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $start.WorkingDirectory = $env:SystemRoot
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.LoadUserProfile = $true
    $start.UserName = $name
    $start.Domain = $env:COMPUTERNAME
    $start.Password = $secret
    $start.Arguments = '-NoProfile -NonInteractive -Command "' + ($probe -replace '\r?\n',' ') + '"'
    foreach ($n in 1..2) {
        $process = [System.Diagnostics.Process]::Start($start)
        try {
            if (!$process.WaitForExit(90000)) { throw 'Timed out waiting for standard user' }
            if ($process.ExitCode -ne 0) {
                throw "User session $n failed with exit code $($process.ExitCode)"
            }
        } finally {
            $process.Dispose()
        }
    }
    Write-Host 'Verified two standard-user sessions without private setup access'
} finally {
    Remove-LocalUser -SID $user.SID
}
