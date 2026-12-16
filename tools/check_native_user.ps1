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
    $principal = New-ScheduledTaskPrincipal -UserId $user.SID.Value -LogonType S4U -RunLevel Limited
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
    $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument ('-NoProfile -NonInteractive -Command "' + ($probe -replace '\r?\n',' ') + '"') -WorkingDirectory $env:SystemRoot
    foreach ($n in 1..2) {
        $task = "$name-$n"
        $null = Register-ScheduledTask -TaskName $task -Principal $principal -Action $action
        try {
            Start-ScheduledTask -TaskName $task
            for ($tryNumber=0; $tryNumber -lt 90; $tryNumber++) {
                Start-Sleep 1
                $info = Get-ScheduledTaskInfo -TaskName $task
                if ($info.LastRunTime.Year -gt 2000 -and (Get-ScheduledTask -TaskName $task).State -eq 'Ready') {
                    break
                }
            }
            if ($tryNumber -ge 90 -or $info.LastTaskResult -ne 0) {
                throw "Standard user reopen failed (session $n, code $($info.LastTaskResult))"
            }
        } finally {
            Unregister-ScheduledTask -TaskName $task -Confirm:$false
        }
    }
    Write-Host 'Verified two standard-user sessions without private setup access'
} finally {
    Remove-LocalUser -SID $user.SID
}
