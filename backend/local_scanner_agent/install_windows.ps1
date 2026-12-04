$ErrorActionPreference = "Stop"

$agentDirectory = $PSScriptRoot
$venvPython = Join-Path $agentDirectory ".venv\Scripts\python.exe"

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python 3.10 or newer is required. Install Python from python.org, then rerun this script."
}

& py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.10 or newer is required."
}

if (-not (Test-Path $venvPython)) {
    & py -3 -m venv (Join-Path $agentDirectory ".venv")
}

& $venvPython -m pip install -r (Join-Path $agentDirectory "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    throw "Local scanner dependencies could not be installed."
}

Write-Host "Local scanner installed for the current Windows user."
Write-Host "Start it with: .\start_windows.ps1"
