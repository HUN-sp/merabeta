# One command: backend tests (pytest) + frontend type-check/build. Never calls live APIs.
. (Join-Path $PSScriptRoot "common.ps1")
Ensure-Venv
$env:LIVE_APIS = "false"
Push-Location (Join-Path $Root "backend")
& $Py -m pytest -q
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { exit $code }
Push-Location (Join-Path $Root "frontend")
if (-not (Test-Path "node_modules")) { npm install }
npm run build
$code = $LASTEXITCODE
Pop-Location
exit $code
