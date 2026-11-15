# One command: starts backend (http://127.0.0.1:8000) and frontend (http://localhost:5173).
# Usage: powershell -File scripts/dev.ps1      (Ctrl+C stops both)
#        powershell -File scripts/dev.ps1 -Offline   offline demo: no network calls at all, speech from the audio cache
#        powershell -File scripts/dev.ps1 -Lan       let a real phone on the same Wi-Fi reach the backend (port 8000)
param([switch]$Offline, [switch]$Lan)
if ($Offline) { $env:OFFLINE_DEMO = "true" }
. (Join-Path $PSScriptRoot "common.ps1")
Ensure-Venv
if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
    Push-Location (Join-Path $Root "frontend"); npm install; Pop-Location
}

$bindHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
if ($Lan) { Write-Host "LAN mode: the backend is reachable from your Wi-Fi. Use it on a home network only." }
$backend = Start-Process -FilePath $Py -WorkingDirectory (Join-Path $Root "backend") `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", $bindHost, "--port", "8000", "--reload" `
    -NoNewWindow -PassThru
try {
    Push-Location (Join-Path $Root "frontend")
    npm run dev -- --host 127.0.0.1
} finally {
    Pop-Location
    # /T kills the whole tree (uvicorn --reload runs a worker child process)
    if ($backend) { taskkill /PID $backend.Id /T /F | Out-Null }
}
