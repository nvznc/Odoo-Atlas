param(
    [string]$ServerIp = "",
    [int]$Port = 8765,
    [switch]$Uninstall,
    [switch]$NoService,
    [switch]$NewToken
)
# Native Windows bridge installer (no Python required on the station).
# Registers PosVeFiscalBridge.exe as an auto-start Windows service and
# optionally opens the firewall only for the Odoo server IP.

$ErrorActionPreference = "Stop"
$BridgeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Exe = Join-Path $BridgeDir "PosVeFiscalBridge.exe"
$ConfigPath = Join-Path $BridgeDir "config.json"
$ExamplePath = Join-Path $BridgeDir "config.example.json"
$ServiceName = "OdooVeFiscalBridge"
$FirewallName = "Odoo fiscal bridge"
$DisplayName = "Odoo POS Puente Fiscal Venezuela"
$Placeholder = "REPLACE_WITH_A_LONG_RANDOM_SECRET"

function Test-IsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    [System.IO.File]::WriteAllText($Path, $Content, (New-Object System.Text.UTF8Encoding($false)))
}

if ($Uninstall) {
    if (-not (Test-IsAdmin)) {
        throw "Se requieren permisos de administrador para desinstalar el servicio."
    }
    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($service) {
        if ($service.Status -ne "Stopped") {
            Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
        }
        & sc.exe delete $ServiceName | Out-Null
        Write-Host "Servicio $ServiceName eliminado."
    } else {
        Write-Host "El servicio $ServiceName no estaba instalado."
    }
    $rules = Get-NetFirewallRule -DisplayName $FirewallName -ErrorAction SilentlyContinue
    if ($rules) {
        $rules | Remove-NetFirewallRule
        Write-Host "Regla de firewall '$FirewallName' eliminada."
    }
    Write-Host "Se conservaron config.json, bridge.log y la cola de trabajos."
    exit 0
}

if (-not (Test-Path $Exe)) {
    throw "Falta $Exe. Copie el connector completo o compile con windows\build_bridge.ps1."
}
if (-not (Test-Path $ConfigPath)) {
    Copy-Item -LiteralPath $ExamplePath -Destination $ConfigPath
    Write-Host "Se creo config.json a partir de config.example.json."
}

if ($ServerIp) {
    $address = $null
    if (-not [System.Net.IPAddress]::TryParse($ServerIp, [ref]$address) -or
        $address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
        $ServerIp -eq "0.0.0.0") {
        throw "ServerIp debe ser una IPv4 valida del servidor Odoo, por ejemplo 192.168.0.244."
    }
    $config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
    $config.host = "0.0.0.0"
    $config.port = $Port
    $config.allowed_clients = @($ServerIp)
    $json = $config | ConvertTo-Json -Depth 6
    Write-Utf8NoBom -Path $ConfigPath -Content $json
    Write-Host "config.json actualizado: host=0.0.0.0, port=$Port, allowed_clients=[$ServerIp]."
}

$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if ($NewToken) {
    $randomBytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($randomBytes)
    $generated = [Convert]::ToBase64String($randomBytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
    $config.token = $generated
    $json = $config | ConvertTo-Json -Depth 6
    Write-Utf8NoBom -Path $ConfigPath -Content $json
    Write-Host "Token generado y guardado en config.json:"
    Write-Host $generated
    Write-Host "Copie ese mismo token en Odoo: Punto de Venta -> Fiscal Venezuela -> Impresoras -> Token del puente."
}
$token = [string]$config.token
if (-not $token -or $token -eq $Placeholder) {
    Write-Host "AVISO: config.json aun tiene el token de ejemplo. El puente no arrancara hasta cambiarlo."
}

if ($NoService) {
    Write-Host "Modo -NoService: no se registro servicio ni regla de firewall."
    exit 0
}

if (-not (Test-IsAdmin)) {
    throw "Se requieren permisos de administrador. Abra PowerShell como administrador y vuelva a ejecutar."
}

$hostValue = [string]$config.host
$portValue = [int]$config.port
$remoteAddresses = @()
if ($config.allowed_clients) {
    $remoteAddresses = @($config.allowed_clients | ForEach-Object { [string]$_ })
}
if ($hostValue -ne "127.0.0.1" -and $hostValue -ne "localhost" -and $remoteAddresses.Count -gt 0) {
    $existingRules = Get-NetFirewallRule -DisplayName $FirewallName -ErrorAction SilentlyContinue
    if ($existingRules) {
        $existingRules | Remove-NetFirewallRule
    }
    New-NetFirewallRule -DisplayName $FirewallName -Direction Inbound -Protocol TCP `
        -LocalPort $portValue -RemoteAddress $remoteAddresses -Action Allow | Out-Null
    Write-Host ("Regla de firewall creada: TCP {0} solo desde {1}." -f $portValue, ($remoteAddresses -join ", "))
} elseif ($hostValue -ne "127.0.0.1" -and $hostValue -ne "localhost") {
    Write-Host "AVISO: el puente escucha en $hostValue pero allowed_clients esta vacio; revise config.json."
}

$binPath = '"' + $Exe + '" --service --config "' + $ConfigPath + '"'
$service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($service) {
    if ($service.Status -ne "Stopped") {
        Stop-Service -Name $ServiceName -Force
        Start-Sleep -Seconds 1
    }
    & sc.exe delete $ServiceName | Out-Null
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 300
        if (-not (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue)) { break }
    }
    if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
        throw "No se pudo reemplazar el servicio existente $ServiceName. Reintente o reinicie Windows."
    }
}
New-Service -Name $ServiceName -BinaryPathName $binPath -DisplayName $DisplayName -StartupType Automatic | Out-Null
& sc.exe description $ServiceName "Puente HTTP local para impresora fiscal TFHKA y cola termica Xprinter del POS." | Out-Null
& sc.exe failure $ServiceName "reset=" "86400" "actions=" "restart/5000/restart/10000/restart/30000" | Out-Null
Write-Host "Servicio $ServiceName registrado con inicio automatico."

if (-not $token -or $token -eq $Placeholder) {
    Write-Host "Servicio registrado pero NO iniciado."
    Write-Host "1) Edite config.json y ponga un token real (este archivo es local de la estacion)."
    Write-Host "2) Ejecute: Start-Service $ServiceName"
    Write-Host "3) Revise bridge.log junto a config.json si algo falla."
    exit 0
}

Start-Service -Name $ServiceName
Start-Sleep -Seconds 2
$service = Get-Service -Name $ServiceName
Write-Host ("Estado del servicio {0}: {1}" -f $ServiceName, $service.Status)

if ($service.Status -eq "Running") {
    $localAllowed = ($hostValue -eq "127.0.0.1" -or $hostValue -eq "localhost" -or $remoteAddresses.Count -eq 0 -or ($remoteAddresses -contains "127.0.0.1"))
    if ($localAllowed) {
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$portValue/v1/health" `
                -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 5
            Write-Host ("Prueba local /v1/health: ok={0}, simulation_mode={1}" -f $health.ok, $health.simulation_mode)
        } catch {
            Write-Host "AVISO: el servicio corre pero /v1/health local fallo: $($_.Exception.Message)"
        }
    } else {
        Write-Host "Prueba local omitida: allowed_clients solo permite la IP del servidor Odoo."
    }
    Write-Host "Siguiente paso: desde el servidor Odoo pruebe Test-NetConnection <IP_ESTACION> -Port $portValue"
} else {
    Write-Host "El servicio no quedo en ejecucion. Revise bridge.log y el Visor de eventos de Windows."
}
