$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $projectRoot "logs"
$port = 8501
$stdout = Join-Path $logDir "streamlit-8501.out.log"

New-Item -ItemType Directory -Force $logDir | Out-Null

$addresses = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
    Where-Object {
        $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
        $_.IPAddressToString -notlike "127.*" -and
        $_.IPAddressToString -notlike "169.254.*"
    } |
    ForEach-Object { $_.IPAddressToString } |
    Select-Object -Unique

$worker = Join-Path $PSScriptRoot "run_streamlit_lan.cmd"

$process = Start-Process `
    -FilePath "cmd.exe" `
    -ArgumentList @("/d", "/k", "`"$worker`" `"$projectRoot`" $port `"$stdout`"") `
    -WorkingDirectory $projectRoot `
    -WindowStyle Minimized `
    -PassThru

Write-Host ""
Write-Host "Started Document Node Extraction Assistant in a minimized server window." -ForegroundColor Cyan
Write-Host "PID:     $($process.Id)"
Write-Host "Local:   http://localhost:$port"
foreach ($address in $addresses) {
    Write-Host "LAN:     http://$address`:$port"
}
Write-Host "Log:     $stdout"
Write-Host ""
Write-Host "If another host cannot open the LAN URL, allow Python/port $port through Windows Firewall." -ForegroundColor Yellow
