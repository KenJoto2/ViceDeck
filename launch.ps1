param(
    [int]$Port = 18420,
    [switch]$Headless
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

$Py = $null
foreach ($candidate in @("python", "python3", "py")) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) { $Py = $cmd.Source; break }
}
if (-not $Py) {
    Write-Error "Python 3.11+ was not found on PATH."
    exit 1
}

if ($Headless) {
    $alreadyUp = $false
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
        $alreadyUp = $true
    } catch {}
    if (-not $alreadyUp) {
        Start-Process -FilePath $Py -ArgumentList @((Join-Path $Root "server.py"), "--port", "$Port") -WorkingDirectory $Root -WindowStyle Hidden
    }
} else {
    Start-Process -FilePath $Py -ArgumentList @((Join-Path $Root "vicedeck_window.py"), "--port", "$Port") -WorkingDirectory $Root -WindowStyle Hidden
}
