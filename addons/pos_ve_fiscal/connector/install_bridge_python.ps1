# Legacy Python bridge installer (development/reference only).
# Stations should use install_bridge.ps1 with the native PosVeFiscalBridge.exe.
$ErrorActionPreference = "Stop"
$BridgeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $BridgeDir

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python Launcher (py) no esta instalado. Instale Python y vuelva a ejecutar."
}
if (-not (Test-Path ".\config.json")) {
    Copy-Item ".\config.example.json" ".\config.json"
    Write-Host "Se creo config.json. Edite token, COM, cola Xprinter y modo antes de iniciar."
}
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    py -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
Write-Host "Dependencias instaladas. El puente sigue en modo simulacion hasta editar config.json."
Write-Host "Para iniciar: .\run_bridge_python.ps1"
