# Two isolated interactive logon tokens on a disposable Windows runner.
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
    $cred = [PSCredential]::new("$env:COMPUTERNAME\$name", $secret)
    $probe = @'
$ErrorActionPreference = 'Stop'
$who = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 10 }
try {
    $null = [IO.File]::ReadAllText("$env:ProgramData\CuckooCue Preview\open.url")
    exit 11
} catch [UnauthorizedAccessException] {}
$address = & "$env:ProgramFiles\CuckooCue Preview\server.exe" --open-url
if ($LASTEXITCODE -or $address -notmatch '^http://127\.0\.0\.1:\d+/$') { exit 12 }
exit 0
'@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($probe))
    foreach ($n in 1..2) {
        $proc = Start-Process "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -WorkingDirectory $env:SystemRoot -Credential $cred -LoadUserProfile -Wait -PassThru -ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand',$encoded
        if ($proc.ExitCode -ne 0) { throw "User reopen failed ($($proc.ExitCode))" }
    }
    Write-Host 'Verified two standard-user sessions without private setup access'
} finally {
    Remove-LocalUser -SID $user.SID
}
