# Instala lo necesario para los laboratorios CCNA, pasa los tests, reinicia ADRIA
# con el codigo nuevo y genera un laboratorio de prueba con el modelo local.
# Resultado completo en logs\probar-laboratorios.log

$ErrorActionPreference = "Continue"
$projectRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $projectRoot "app\backend"
$frontend = Join-Path $projectRoot "app\frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$node = Join-Path $env:ProgramFiles "nodejs\node.exe"
$nextCli = Join-Path $frontend "node_modules\next\dist\bin\next"
$lms = Join-Path $env:USERPROFILE ".lmstudio\bin\lms.exe"
$logDir = Join-Path $projectRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "probar-laboratorios.log"
Start-Transcript -Path $log -Force | Out-Null

function Step($text) { Write-Host "`n===== $text =====" -ForegroundColor Cyan }

Step "1. Instalar netmiko"
& $python -m pip install --disable-pip-version-check netmiko 2>&1 | Select-Object -Last 3

Step "2. Tests del backend"
Push-Location $backend
& $python -m unittest discover -s tests 2>&1 | Select-Object -Last 15
Pop-Location

Step "3. Parar backend (8000) y frontend (3000)"
foreach ($port in 8000, 3000) {
    $pids = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($id in $pids) {
        Write-Host "Parando PID $id (puerto $port)"
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    }
}
Start-Sleep -Seconds 2

Step "4. Compilar el frontend (pagina /labs nueva)"
Push-Location $frontend
& $node $nextCli build 2>&1 | Select-Object -Last 15
Pop-Location

Step "5. Modelo en LM Studio con 16k de contexto"
if (Test-Path $lms) {
    & $lms ps 2>&1
    & $lms unload --all 2>&1
    & $lms load "qwen3.5-9b" --context-length 16384 --yes 2>&1 | Select-Object -Last 5
    & $lms ps 2>&1
} else {
    Write-Host "No se encontro lms.exe en $lms"
}

Step "6. Arrancar servicios de ADRIA"
& (Join-Path $PSScriptRoot "start-local.ps1") 2>&1 | Select-Object -Last 5
try {
    Invoke-RestMethod "http://127.0.0.1:8000/api/labs/topics" -TimeoutSec 10 | Out-Null
    Write-Host "Backend con laboratorios: OK"
} catch {
    Write-Host "El backend no responde en /api/labs: $($_.Exception.Message)"
}

Step "7. Generar laboratorio de prueba (puede tardar varios minutos)"
$body = @{ topic_ids = @("2.1"); difficulty = "basico"; platform = "packet_tracer"; troubleshooting = $false } |
    ConvertTo-Json
$watch = [Diagnostics.Stopwatch]::StartNew()
try {
    $lab = Invoke-RestMethod "http://127.0.0.1:8000/api/labs/generate" -Method Post -Body $body `
        -ContentType "application/json; charset=utf-8" -TimeoutSec 1800
    $watch.Stop()
    $lab | ConvertTo-Json -Depth 20 | Out-File (Join-Path $logDir "laboratorio-prueba.json") -Encoding utf8
    $errors = @($lab.issues | Where-Object { $_.level -eq "error" }).Count
    $warnings = @($lab.issues | Where-Object { $_.level -eq "warning" }).Count
    Write-Host "Generado en $([int]$watch.Elapsed.TotalSeconds) s: $($lab.lab.title)"
    Write-Host "Rondas de correccion: $($lab.repair_rounds)  Errores: $errors  Avisos: $warnings"
    $lab.issues | ForEach-Object { Write-Host " - [$($_.level)] $($_.where): $($_.message)" }
} catch {
    $watch.Stop()
    Write-Host "Fallo tras $([int]$watch.Elapsed.TotalSeconds) s: $($_.Exception.Message)"
    if ($_.ErrorDetails.Message) { Write-Host $_.ErrorDetails.Message }
}

Step "FIN"
Stop-Transcript | Out-Null
Write-Host "`nLog en $log. Ya puedes cerrar esta ventana."
Read-Host "Pulsa Enter para cerrar"
