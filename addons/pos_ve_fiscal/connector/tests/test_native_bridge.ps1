# Integration tests for the native Windows bridge (PosVeFiscalBridge.exe).
# Runs fully in simulation mode: no COM port, no printer, no Python.
$ErrorActionPreference = "Stop"

$ConnectorDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Exe = Join-Path $ConnectorDir "PosVeFiscalBridge.exe"
if (-not (Test-Path $Exe)) {
    throw "No existe $Exe. Ejecute windows\build_bridge.ps1 primero."
}

$script:Passed = 0
$script:Failed = 0

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if ($Condition) {
        $script:Passed++
        Write-Host "ok   $Message"
    } else {
        $script:Failed++
        Write-Host "FAIL $Message"
    }
}

function Get-FreePort {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    return $port
}

function Write-JsonFile {
    param([string]$Path, [hashtable]$Value)
    $json = $Value | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText($Path, $json, (New-Object System.Text.UTF8Encoding($false)))
}

function Invoke-Bridge {
    param(
        [string]$Method,
        [string]$Url,
        [string]$Token = $null,
        [string]$Body = $null,
        [hashtable]$Headers = @{},
        [string]$HostHeader = $null
    )
    $request = [System.Net.HttpWebRequest]::Create($Url)
    $request.Method = $Method
    $request.Timeout = 15000
    $request.ReadWriteTimeout = 15000
    $request.KeepAlive = $false
    if ($Token) {
        $request.Headers["Authorization"] = "Bearer $Token"
    }
    foreach ($key in $Headers.Keys) {
        $request.Headers[$key] = $Headers[$key]
    }
    if ($HostHeader) {
        $request.Host = $HostHeader
    }
    if ($Body) {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Body)
        $request.ContentType = "application/json"
        $request.ContentLength = $bytes.Length
        $stream = $request.GetRequestStream()
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Close()
    }
    $response = $null
    try {
        $response = $request.GetResponse()
    } catch [System.Net.WebException] {
        $response = $_.Exception.Response
    }
    if ($response -eq $null) {
        throw "Sin respuesta HTTP para $Method $Url"
    }
    $status = [int]$response.StatusCode
    $reader = New-Object System.IO.StreamReader($response.GetResponseStream(), [System.Text.Encoding]::UTF8)
    $text = $reader.ReadToEnd()
    $reader.Close()
    $response.Close()
    $json = $null
    if ($text) { $json = $text | ConvertFrom-Json }
    return @{ Status = $status; Json = $json; Raw = $text }
}

function ConvertTo-JsonBody {
    param($Value)
    return ($Value | ConvertTo-Json -Depth 10 -Compress)
}

function Start-BridgeProcess {
    param([string]$ConfigPath, [string]$LogPath)
    $arguments = @("--config", "`"$ConfigPath`"")
    return Start-Process -FilePath $Exe -ArgumentList $arguments -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $LogPath -RedirectStandardError "$LogPath.err"
}

function Stop-BridgeProcess {
    param($Process)
    if ($Process -ne $null -and -not $Process.HasExited) {
        try { $Process.Kill() } catch {}
        try { $Process.WaitForExit(5000) | Out-Null } catch {}
    }
}

$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("native-bridge-test-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempDir | Out-Null

$Process = $null
$Token = "test-token-" + ("x" * 32)
$Device = @{
    model = "hka80"
    serial_port = "COM1"
    baudrate = 9600
    data_bits = 8
    parity = "even"
    stop_bits = 1
    flag_50_state = "00"
}
$ThermalDevice = @{
    model = "hka80"
    thermal_printer_name = "Xprinter"
}

try {
    $Port = Get-FreePort
    $ConfigPath = Join-Path $TempDir "config.json"
    $LogPath = Join-Path $TempDir "bridge.out.log"
    Write-JsonFile $ConfigPath @{
        host = "127.0.0.1"
        port = $Port
        token = $Token
        database = "bridge_jobs.sqlite3"
        simulation_mode = $true
        allow_fiscal_operations = $false
        allow_thermal_printing = $false
        allowed_com_ports = @("COM1")
        allowed_windows_printers = @("Xprinter")
        allowed_clients = @()
    }
    Write-JsonFile (Join-Path $TempDir "bridge_jobs.json") @{
        version = 1
        jobs = @{
            "seed-unknown-invoice" = @{
                job_id = "seed-unknown-invoice"
                payload_hash = "fixture"
                operation = "invoice"
                state = "unknown"
                result = @{ operation = "invoice"; before = @{ invoice_number = "" } }
                error = "Ambiguous fixture"
                safe_to_retry = $false
                created_at = "2026-12-17T00:00:00.000000+00:00"
                updated_at = "2026-12-17T00:00:00.000000+00:00"
            }
        }
    }
    $Process = Start-BridgeProcess $ConfigPath $LogPath
    $Base = "http://127.0.0.1:$Port"

    $health = $null
    for ($i = 0; $i -lt 50; $i++) {
        if ($Process.HasExited) { break }
        try {
            $probe = Invoke-Bridge -Method "GET" -Url "$Base/v1/health" -Token $Token
            if ($probe.Status -eq 200) { $health = $probe; break }
        } catch {}
        Start-Sleep -Milliseconds 150
    }
    Assert-True ($health -ne $null -and $health.Status -eq 200) "GET /v1/health responds 200"
    if ($health -ne $null) {
        Assert-True ($health.Json.ok -eq $true) "health ok=true"
        Assert-True ($health.Json.simulation_mode -eq $true) "health simulation_mode=true"
        Assert-True ($health.Json.allow_fiscal_operations -eq $false) "health fiscal disabled"
    }

    $manualBody = @{
        fiscal_number = "00000002"
        note = "Physical receipt verified by fiscal manager."
        device_serial = "Z7C7049780"
        reconciled_by = "Fiscal Manager"
    }
    $manual = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs/seed-unknown-invoice/manual-reconcile" `
        -Token $Token -Body (ConvertTo-JsonBody $manualBody)
    Assert-True ($manual.Status -eq 200 -and $manual.Json.state -eq "confirmed") "manual receipt reconciliation confirms seeded unknown job"
    Assert-True ($manual.Json.fiscal_number -eq "00000002" -and $manual.Json.safe_to_retry -eq $false) "manual reconciliation records number and disables replay"

    $badToken = Invoke-Bridge -Method "GET" -Url "$Base/v1/health" -Token "wrong-token"
    Assert-True ($badToken.Status -eq 403) "wrong token is 403"

    $origin = Invoke-Bridge -Method "GET" -Url "$Base/v1/health" -Token $Token -Headers @{ Origin = "http://192.168.0.244:8069" }
    Assert-True ($origin.Status -eq 403) "browser Origin header is 403"

    $badHost = Invoke-Bridge -Method "GET" -Url "$Base/v1/health" -Token $Token -HostHeader "evil.example:$Port"
    Assert-True ($badHost.Status -eq 403) "non-loopback Host header is 403"

    $reportX = @{ job_id = "native-report-x"; operation = "report_x"; device = $Device; payload = @{ commands = @("I0X") } }
    $first = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $reportX)
    Assert-True ($first.Status -eq 200 -and $first.Json.state -eq "failed") "report_x simulation returns failed state"
    Assert-True ($first.Json.result.simulation -eq $true) "report_x simulation flag true"
    Assert-True ($first.Json.safe_to_retry -eq $true) "report_x simulation safe_to_retry true"
    Assert-True ($first.Raw -like "*no se abri*") "report_x simulation message decoded from UTF-8"

    $second = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $reportX)
    Assert-True ($second.Status -eq 200 -and $second.Json.job_id -eq $first.Json.job_id) "duplicate job_id returns same job"
    Assert-True ($second.Json.state -eq "failed") "duplicate simulation keeps failed state"

    $status = Invoke-Bridge -Method "GET" -Url "$Base/v1/jobs/native-report-x" -Token $Token
    Assert-True ($status.Status -eq 200 -and $status.Json.job_id -eq "native-report-x") "GET /v1/jobs/<id> returns job"

    $missing = Invoke-Bridge -Method "GET" -Url "$Base/v1/jobs/does-not-exist" -Token $Token
    Assert-True ($missing.Status -eq 200 -and $missing.Json.state -eq "not_found" -and $missing.Json.safe_to_retry -eq $false) "unknown job is not_found and not safe to replay"

    $reconcileMissing = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs/does-not-exist/reconcile" -Token $Token -Body (ConvertTo-JsonBody @{ device = $Device })
    Assert-True ($reconcileMissing.Status -eq 200 -and $reconcileMissing.Json.state -eq "not_found" -and $reconcileMissing.Json.safe_to_retry -eq $false) "reconcile missing job is not safe to retry"
    $manualMissing = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs/does-not-exist/manual-reconcile" -Token $Token -Body (ConvertTo-JsonBody @{ fiscal_number = "00000002"; note = "Physical receipt verified by manager." })
    Assert-True ($manualMissing.Status -eq 200 -and $manualMissing.Json.state -eq "not_found" -and $manualMissing.Json.safe_to_retry -eq $false) "manual reconciliation route safely reports missing queue record"

    $badReport = @{ job_id = "bad-report"; operation = "report_z"; device = $Device; payload = @{ commands = @("PJ5001") } }
    $badReportResponse = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $badReport)
    Assert-True ($badReportResponse.Status -eq 400) "report_z with PJ5001 is 400"

    $hka112 = $Device.Clone()
    $hka112.model = "hka112"
    $foreignPayment = @{
        job_id = "bad-payment"
        operation = "invoice"
        device = $hka112
        payload = @{ commands = @("iR*J-123456789", "iS*Cliente", "!000000100000010000SKUProducto", "122") }
    }
    $foreignResponse = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $foreignPayment)
    Assert-True ($foreignResponse.Status -eq 400) "HKA-112 foreign payment is 400"

    $deviceStatus = Invoke-Bridge -Method "POST" -Url "$Base/v1/status" -Token $Token -Body (ConvertTo-JsonBody @{ device = $Device })
    Assert-True ($deviceStatus.Status -eq 200 -and $deviceStatus.Json.ok -eq $false -and $deviceStatus.Json.simulation -eq $true) "POST /v1/status simulates without COM"

    $thermalBad = @{ job_id = "bad-width"; operation = "thermal"; device = $ThermalDevice; payload = @{ paper_width_mm = 70; lines = @() } }
    $thermalBadResponse = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $thermalBad)
    Assert-True ($thermalBadResponse.Status -eq 400) "thermal with 70mm paper is 400"

    $thermalOk = @{
        job_id = "thermal-sim"
        operation = "thermal"
        device = $ThermalDevice
        payload = @{
            paper_width_mm = 80
            company = @{ name = "Tienda"; vat = "J-123" }
            lines = @()
            payments = @()
            total_usd = "1.00"
            total_ves = "50.00"
            footer = @("DOCUMENTO NO FISCAL")
        }
    }
    $thermalResponse = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body (ConvertTo-JsonBody $thermalOk)
    Assert-True ($thermalResponse.Status -eq 200 -and $thermalResponse.Json.result.simulation -eq $true) "thermal simulation does not print"

    $invalidJson = Invoke-Bridge -Method "POST" -Url "$Base/v1/jobs" -Token $Token -Body "{bad json"
    Assert-True ($invalidJson.Status -eq 400) "invalid JSON is 400"

    $queueFile = Join-Path $TempDir "bridge_jobs.json"
    Assert-True (Test-Path $queueFile) "queue stored as JSON next to config (sqlite3 name remapped)"
    Assert-True (-not (Test-Path (Join-Path $TempDir "bridge_jobs.sqlite3"))) "no legacy sqlite file created"

    Stop-BridgeProcess $Process
    $Process = $null

    # Second scenario: allowed_clients must reject loopback when only the Odoo server IP is listed.
    $Port2 = Get-FreePort
    $ConfigPath2 = Join-Path $TempDir "config-lan.json"
    $LogPath2 = Join-Path $TempDir "bridge-lan.out.log"
    Write-JsonFile $ConfigPath2 @{
        host = "0.0.0.0"
        port = $Port2
        token = $Token
        database = "bridge_jobs.sqlite3"
        simulation_mode = $true
        allow_fiscal_operations = $false
        allow_thermal_printing = $false
        allowed_com_ports = @("COM1")
        allowed_windows_printers = @("Xprinter")
        allowed_clients = @("192.168.0.244")
    }
    $Process = Start-BridgeProcess $ConfigPath2 $LogPath2
    Start-Sleep -Milliseconds 700
    $blocked = Invoke-Bridge -Method "GET" -Url "http://127.0.0.1:$Port2/v1/health" -Token $Token
    Assert-True ($blocked.Status -eq 403) "allowed_clients=[192.168.0.244] rejects 127.0.0.1 with 403"

    Stop-BridgeProcess $Process
    $Process = $null

    # Third scenario: config validation fails closed.
    $BadConfig = Join-Path $TempDir "config-bad.json"
    Write-JsonFile $BadConfig @{
        host = "0.0.0.0"
        port = Get-FreePort
        token = $Token
        database = "bridge_jobs.sqlite3"
        simulation_mode = $true
    }
    $badExit = Start-Process -FilePath $Exe -ArgumentList @("--config", $BadConfig) -Wait -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $TempDir "bad.out.log") -RedirectStandardError (Join-Path $TempDir "bad.err.log")
    Assert-True ($badExit.ExitCode -ne 0) "0.0.0.0 without allowed_clients refuses to start"

    $PlaceholderConfig = Join-Path $TempDir "config-placeholder.json"
    Write-JsonFile $PlaceholderConfig @{
        host = "127.0.0.1"
        port = Get-FreePort
        token = "REPLACE_WITH_A_LONG_RANDOM_SECRET"
        database = "bridge_jobs.sqlite3"
        simulation_mode = $true
    }
    $placeholderExit = Start-Process -FilePath $Exe -ArgumentList @("--config", $PlaceholderConfig) -Wait -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $TempDir "placeholder.out.log") -RedirectStandardError (Join-Path $TempDir "placeholder.err.log")
    Assert-True ($placeholderExit.ExitCode -ne 0) "placeholder token refuses to start"
} finally {
    Stop-BridgeProcess $Process
    if (Test-Path $TempDir) {
        Remove-Item -LiteralPath $TempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host ""
Write-Host ("NATIVE BRIDGE TESTS: {0} ok, {1} failed" -f $script:Passed, $script:Failed)
if ($script:Failed -gt 0) { exit 1 }
exit 0
