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

$alreadyUp = $false
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
    $alreadyUp = $true
} catch {}

if (-not $alreadyUp) {
    $ServerPy = Join-Path $Root "server.py"
    Start-Process -FilePath $Py -ArgumentList @($ServerPy, "--port", "$Port") -WorkingDirectory $Root -WindowStyle Hidden
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 250
        try {
            $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 1
            break
        } catch {}
    }
}

if (-not $Headless) {
    $Url = "http://127.0.0.1:$Port"
    $Edge = @(
        "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    $UserData = Join-Path $Root ".edge-profile"
    if ($Edge) {
        Start-Process -FilePath $Edge -ArgumentList @(
            "--app=$Url",
            "--window-size=1280,820",
            "--user-data-dir=$UserData",
            "--no-first-run"
        )
    } else {
        Start-Process $Url
    }
}
