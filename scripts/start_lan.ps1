$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

$port = 8501
$addresses = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
    Where-Object {
        $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
        $_.IPAddressToString -notlike "127.*" -and
        $_.IPAddressToString -notlike "169.254.*"
    } |
    ForEach-Object { $_.IPAddressToString } |
    Select-Object -Unique

Write-Host ""
Write-Host "Starting Document Node Extraction Assistant..." -ForegroundColor Cyan
Write-Host "Local:   http://localhost:$port"
foreach ($address in $addresses) {
    Write-Host "LAN:     http://$address`:$port"
}
Write-Host ""
Write-Host "If another host cannot open the LAN URL, allow Python/port $port through Windows Firewall." -ForegroundColor Yellow
Write-Host ""

python -m streamlit run app.py --server.address 0.0.0.0 --server.port $port
