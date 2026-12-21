# Legacy Python bridge launcher (development/reference only).
$ErrorActionPreference = "Stop"
$BridgeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $BridgeDir

if (-not (Test-Path ".\config.json")) {
    throw "Falta config.json. Copie config.example.json y cambie el token antes de arrancar."
}
if (Test-Path ".\.venv\Scripts\python.exe") {
    & ".\.venv\Scripts\python.exe" ".\bridge_server.py"
} else {
    py ".\bridge_server.py"
}
