$ErrorActionPreference = "Stop"
$BridgeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $BridgeDir

$Exe = Join-Path $BridgeDir "PosVeFiscalBridge.exe"
$ConfigPath = Join-Path $BridgeDir "config.json"
if (-not (Test-Path $Exe)) {
    throw "Falta PosVeFiscalBridge.exe en $BridgeDir."
}
if (-not (Test-Path $ConfigPath)) {
    throw "Falta config.json. Copie config.example.json y configure token, COM, cola Xprinter y modo."
}
& $Exe --config $ConfigPath
