param(
    [int]$Port = 8501,
    [switch]$NoStart
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $projectRoot "logs"
$localUrl = "http://127.0.0.1:$Port"
$tunnelLog = Join-Path $logDir "cloudflared-$Port.log"

function Resolve-Cloudflared {
    $candidates = @()
    if ($env:CLOUDFLARED_PATH) {
        $candidates += $env:CLOUDFLARED_PATH
    }
    $candidates += Join-Path $projectRoot "tools\cloudflared.exe"

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return (Resolve-Path $candidate).Path
        }
    }

    $wingetPackages = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
    if (Test-Path $wingetPackages) {
        $wingetMatch = Get-ChildItem `
            -Path $wingetPackages `
            -Filter "cloudflared.exe" `
            -Recurse `
            -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($wingetMatch) {
            return $wingetMatch.FullName
        }
    }

    $command = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    return $null
}

function Test-LocalStreamlit {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $localUrl -TimeoutSec 3
        return ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500)
    }
    catch {
        return $false
    }
}

function Show-CloudflaredInstallHelp {
    Write-Host ""
    Write-Host "cloudflared was not found." -ForegroundColor Yellow
    Write-Host "Install it with one of these options, then run this script again:"
    Write-Host ""
    Write-Host "  winget install --id Cloudflare.cloudflared"
    Write-Host ""
    Write-Host "or download cloudflared-windows-amd64.exe from:"
    Write-Host "  https://github.com/cloudflare/cloudflared/releases/latest"
    Write-Host ""
    Write-Host "Place it at:"
    Write-Host "  $projectRoot\tools\cloudflared.exe"
    Write-Host ""
}

$cloudflared = Resolve-Cloudflared
if (-not $cloudflared) {
    Show-CloudflaredInstallHelp
    exit 1
}

New-Item -ItemType Directory -Force $logDir | Out-Null

Write-Host ""
Write-Host "Public demo tunnel for Document Node Extraction Assistant" -ForegroundColor Cyan
Write-Host "Local app: $localUrl"
Write-Host "Tunnel client: $cloudflared"
Write-Host ""
Write-Host "Security note:" -ForegroundColor Yellow
Write-Host "  The generated HTTPS URL is reachable from the public internet while this window is open."
Write-Host "  Use a strong ADMIN_PASSWORD in .env before sharing the URL."
Write-Host "  Do not upload confidential documents to a public demo tunnel unless this is approved."
Write-Host ""

if (-not (Test-LocalStreamlit)) {
    if ($NoStart) {
        Write-Host "Streamlit is not responding at $localUrl." -ForegroundColor Red
        Write-Host "Start the app first, or rerun this script without -NoStart."
        exit 1
    }

    $stdout = Join-Path $logDir "streamlit-public-$Port.out.log"
    $worker = Join-Path $PSScriptRoot "run_streamlit_public.cmd"
    Write-Host "Starting Streamlit on 127.0.0.1:$Port ..."

    $process = Start-Process `
        -FilePath "cmd.exe" `
        -ArgumentList @("/d", "/k", "`"$worker`" `"$projectRoot`" $Port `"$stdout`"") `
        -WorkingDirectory $projectRoot `
        -WindowStyle Minimized `
        -PassThru

    Write-Host "Streamlit PID: $($process.Id)"
    Write-Host "Streamlit log: $stdout"

    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        if (Test-LocalStreamlit) {
            $ready = $true
            break
        }
    }

    if (-not $ready) {
        Write-Host "Streamlit did not become ready within 30 seconds." -ForegroundColor Red
        Write-Host "Check the log: $stdout"
        exit 1
    }
}
else {
    Write-Host "Streamlit is already responding at $localUrl."
}

Write-Host ""
Write-Host "Starting Cloudflare Tunnel..." -ForegroundColor Cyan
Write-Host "Copy the https://*.trycloudflare.com URL from the output below and share it with testers."
Write-Host "Tunnel log: $tunnelLog"
Write-Host "Keep this window open. Closing it stops the public URL."
Write-Host ""

& $cloudflared tunnel --protocol http2 --url $localUrl 2>&1 | Tee-Object -FilePath $tunnelLog
