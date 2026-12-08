# Find only Music Assistant advertisements on the Windows host network.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Devices.Enumeration.DeviceInformation,Windows.Devices.Enumeration,ContentType=WindowsRuntime]
$kind = [Windows.Devices.Enumeration.DeviceInformationKind,Windows.Devices.Enumeration,ContentType=WindowsRuntime]::AssociationEndpointService
$filter = 'System.Devices.AepService.ProtocolId:="{4526e8c1-8aac-4153-9b16-55e86ada0e54}" AND System.Devices.Dnssd.ServiceName:="_mass._tcp" AND System.Devices.Dnssd.Domain:="local"'
$properties = [string[]]@('System.Devices.Dnssd.HostName','System.Devices.Dnssd.PortNumber')
$query = [Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($filter,$properties,$kind)
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
$type = [Windows.Devices.Enumeration.DeviceInformationCollection,Windows.Devices.Enumeration,ContentType=WindowsRuntime]
$task = $asTask.MakeGenericMethod($type).Invoke($null,@($query))
if ($task.Wait(45000)) {
    foreach ($device in $task.Result) {
        # Windows PowerShell 5.1 enumerates WinRT properties as key/value pairs.
        $target = ($device.Properties | Where-Object Key -eq $properties[0]).Value
        $port = ($device.Properties | Where-Object Key -eq $properties[1]).Value
        if (-not $target -or -not $port) { continue }
        try {
            foreach ($ip in [Net.Dns]::GetHostAddresses($target)) {
                if ($ip.AddressFamily -eq 'InterNetwork') { "http://${ip}:$port" }
            }
        } catch { continue }
    }
}
