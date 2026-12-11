# Lanza el autoentrenamiento de laboratorios CCNA (por ejemplo, antes de dormir).
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\autoentrenar.ps1 [-Rondas 60]
# Necesita LM Studio con el modelo cargado y el backend de ADRIA encendido (start-local.ps1).
param([int]$Rondas = 60)

$ErrorActionPreference = "Stop"
$api = "http://127.0.0.1:8000"

try {
    Invoke-RestMethod "$api/api/health" -TimeoutSec 3 | Out-Null
} catch {
    Write-Host "El backend de ADRIA no responde en $api. Arráncalo primero con scripts\start-local.ps1." -ForegroundColor Red
    exit 1
}

$body = @{ rounds = $Rondas; include_large = $true } | ConvertTo-Json
$result = Invoke-RestMethod "$api/api/labs/selftrain/start" -Method Post -Body $body -ContentType "application/json"
Write-Host "Autoentrenamiento lanzado: $Rondas laboratorios." -ForegroundColor Green
$result | ConvertTo-Json -Depth 4

Write-Host "`nProgreso (Ctrl+C para dejar de mirar; el entrenamiento sigue en el backend):"
while ($true) {
    Start-Sleep -Seconds 30
    $t = (Invoke-RestMethod "$api/api/labs/selftrain").training
    Write-Host ("{0}/{1} hechos · {2} guardados como ejemplo · {3} fallidos · {4}" -f $t.done, $t.total, $t.accepted, $t.failed, $t.last)
    if (-not $t.running) { break }
}
Write-Host "Terminado. Para pararlo antes: Invoke-RestMethod $api/api/labs/selftrain/stop -Method Post"
