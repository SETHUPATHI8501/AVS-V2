$ErrorActionPreference = "Stop"

$agentDirectory = $PSScriptRoot
$backendDirectory = Split-Path -Parent $agentDirectory
$venvPython = Join-Path $agentDirectory ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    throw "Run .\install_windows.ps1 before starting the local scanner."
}

Set-Location $backendDirectory
& $venvPython -m local_scanner_agent.main
