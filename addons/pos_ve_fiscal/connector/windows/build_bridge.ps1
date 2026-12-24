param(
    [string]$Output = ""
)
$ErrorActionPreference = "Stop"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConnectorDir = Split-Path -Parent $SourceDir
if (-not $Output) {
    $Output = Join-Path $ConnectorDir "PosVeFiscalBridge.exe"
}

$Candidates = @(
    (Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
    (Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe")
)
$Csc = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Csc) {
    throw "No se encontro csc.exe de .NET Framework 4.x. Instale .NET Framework 4.8 en la PC de desarrollo."
}

$Sources = Get-ChildItem -LiteralPath (Join-Path $SourceDir "src") -Filter "*.cs" | Sort-Object Name | ForEach-Object { $_.FullName }
if (-not $Sources) {
    throw "No hay archivos .cs en $SourceDir\src"
}

$TempExe = "$Output.tmp"
if (Test-Path $TempExe) { Remove-Item -LiteralPath $TempExe -Force }

$Arguments = @(
    "/nologo",
    "/target:exe",
    "/platform:anycpu",
    "/optimize+",
    "/debug-",
    "/codepage:65001",
    "/utf8output",
    "/r:System.dll",
    "/r:System.Core.dll",
    "/r:System.Drawing.dll",
    "/r:System.ServiceProcess.dll",
    "/out:$TempExe"
) + $Sources

& $Csc @Arguments
if ($LASTEXITCODE -ne 0) {
    throw "La compilacion fallo con codigo $LASTEXITCODE"
}
Move-Item -LiteralPath $TempExe -Destination $Output -Force
$Info = Get-Item -LiteralPath $Output
Write-Host ("Compilado: {0} ({1:N0} bytes)" -f $Info.FullName, $Info.Length)
Write-Host "Verificacion: .\PosVeFiscalBridge.exe --self-test"
