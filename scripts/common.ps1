# Shared helpers. The Python venv lives OUTSIDE the OneDrive folder (OneDrive file
# locking breaks installs). Override with $env:MERABETA_VENV.
$Root = Split-Path -Parent $PSScriptRoot
$VenvDir = if ($env:MERABETA_VENV) { $env:MERABETA_VENV } else { Join-Path $HOME ".venvs\merabeta" }
$Py = Join-Path $VenvDir "Scripts\python.exe"

function Ensure-Venv {
    if (-not (Test-Path $Py)) {
        Write-Host "Creating venv at $VenvDir ..."
        python -m venv $VenvDir
        & $Py -m pip install -q -r (Join-Path $Root "backend\requirements-dev.txt")
    }
}
