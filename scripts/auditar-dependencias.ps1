# Audita las dependencias de ADRIA en busca de vulnerabilidades conocidas (CVE).
# Uso: powershell -ExecutionPolicy Bypass -File scripts\auditar-dependencias.ps1
#
# - Python: pip-audit consulta la base de datos de PyPI/OSV con los paquetes del venv del backend.
# - Frontend: npm audit consulta el registro de npm (solo dependencias de produccion).
# Envia nombres y versiones de paquetes a esos servicios; nada de tus datos.
# Riesgo: ninguno, solo lee. pip-audit se instala en un venv aparte, no en el de ADRIA.

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $projectRoot "app\backend"
$frontend = Join-Path $projectRoot "app\frontend"
$auditVenv = Join-Path $env:LOCALAPPDATA "ADRIA-AI\audit-venv"
$auditPython = Join-Path $auditVenv "Scripts\python.exe"

if (-not (Test-Path $auditPython)) {
    Write-Host "Creando entorno para pip-audit en $auditVenv ..."
    python -m venv $auditVenv
    # truststore: usa el almacen de certificados de Windows (el antivirus intercepta TLS
    # y su certificado raiz solo esta ahi). Asi no hace falta desactivar la verificacion.
    & $auditPython -m pip install -q pip-audit truststore
}

Write-Host "`n===== Python (backend) ====="
$sitePackages = Join-Path $backend ".venv\Lib\site-packages"
& $auditPython -c "import truststore,sys; truststore.inject_into_ssl(); sys.argv=['pip-audit','--path',sys.argv[1],'--desc','on']; from pip_audit._cli import audit; audit()" $sitePackages
$pythonResult = $LASTEXITCODE

Write-Host "`n===== npm (frontend) ====="
Push-Location $frontend
try {
    npm audit --omit=dev
    $npmResult = $LASTEXITCODE
} finally {
    Pop-Location
}

if ($pythonResult -ne 0 -or $npmResult -ne 0) {
    Write-Host "`nHay vulnerabilidades: actualiza el paquete, pasa los tests y regenera requirements.lock." -ForegroundColor Yellow
    exit 1
}
Write-Host "`nSin vulnerabilidades conocidas." -ForegroundColor Green
