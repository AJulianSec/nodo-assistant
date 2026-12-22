# Arranca PacketMentor en local: LM Studio (modelo), backend (FastAPI :8000) e interfaz (Next.js :3000).
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 [-ConOpenJarvis]
#   -ConOpenJarvis  arranca tambien OpenJarvis (:8001 y :5173). Ojo: expone herramientas como
#                   shell_exec y no tiene las defensas del backend; enciendelo solo cuando lo uses.
param(
    [switch]$ConOpenJarvis
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$frontendDirectory = Join-Path $projectRoot "app\frontend"
$backendDirectory = Join-Path $projectRoot "app\backend"
$openJarvisRoot = Join-Path $env:LOCALAPPDATA "OpenJarvis\src"
$openJarvisFrontend = Join-Path $openJarvisRoot "frontend"
$logDirectory = Join-Path $env:LOCALAPPDATA "ADRIA-AI\logs"
$node = Join-Path $env:ProgramFiles "nodejs\node.exe"
$lmStudioCli = Join-Path $env:USERPROFILE ".lmstudio\bin\lms.exe"
$backendPython = Join-Path $backendDirectory ".venv\Scripts\python.exe"
$openJarvisPython = Join-Path $openJarvisRoot ".venv\Scripts\python.exe"
$nextCli = Join-Path $frontendDirectory "node_modules\next\dist\bin\next"
$viteCli = Join-Path $openJarvisFrontend "node_modules\vite\bin\vite.js"
$startupLog = Join-Path $logDirectory "startup.log"

$env:ADRIA_LLM_PROVIDER = "lmstudio"
$env:LMSTUDIO_URL = "http://127.0.0.1:1234"
$env:ADRIA_MODEL = "qwen3.5-9b"

New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null

function Write-StartupLog {
    param([string]$Message)

    Add-Content -Path $startupLog -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message"
}

function Test-Endpoint {
    param([string]$Uri)

    try {
        $response = Invoke-WebRequest -Uri $Uri -TimeoutSec 2 -UseBasicParsing
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 400
    } catch {
        return $false
    }
}

function Wait-ForEndpoint {
    param(
        [string]$Name,
        [string]$Uri,
        [int]$TimeoutSeconds = 60
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastError = ""
    do {
        try {
            $response = Invoke-WebRequest -Uri $Uri -TimeoutSec 3 -UseBasicParsing
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                Write-StartupLog "$Name is ready at $Uri"
                return
            }
            $lastError = "HTTP $($response.StatusCode)"
        } catch {
            $lastError = $_.Exception.Message
        }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $deadline)

    throw "$Name did not become ready at $Uri. $lastError"
}

function Test-LMStudioModelLoaded {
    try {
        $models = Invoke-RestMethod `
            -Uri "http://127.0.0.1:1234/v1/models" `
            -TimeoutSec 3
        return @($models.data | Where-Object { $_.id -eq "qwen3.5-9b" }).Count -gt 0
    } catch {
        return $false
    }
}

function Start-LocalService {
    param(
        [string]$Name,
        [string]$Uri,
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory,
        [int]$TimeoutSeconds = 60
    )

    if (Test-Endpoint -Uri $Uri) {
        Write-StartupLog "$Name is already running at $Uri"
        return
    }
    if (-not (Test-Path $FilePath -PathType Leaf)) {
        throw "$Name executable was not found: $FilePath"
    }
    if (-not (Test-Path $WorkingDirectory -PathType Container)) {
        throw "$Name working directory was not found: $WorkingDirectory"
    }

    $safeName = $Name.ToLowerInvariant() -replace "[^a-z0-9]+", "-"
    $stdout = Join-Path $logDirectory "$safeName.log"
    $stderr = Join-Path $logDirectory "$safeName-error.log"
    $process = Start-Process `
        -FilePath $FilePath `
        -ArgumentList $ArgumentList `
        -WorkingDirectory $WorkingDirectory `
        -RedirectStandardOutput $stdout `
        -RedirectStandardError $stderr `
        -WindowStyle Hidden `
        -PassThru
    Write-StartupLog "Started $Name with PID $($process.Id)"

    try {
        Wait-ForEndpoint -Name $Name -Uri $Uri -TimeoutSeconds $TimeoutSeconds
    } catch {
        if (Test-Path $stderr) {
            $details = (Get-Content $stderr -Tail 20 -ErrorAction SilentlyContinue) -join "`n"
            if ($details) {
                Write-StartupLog "$Name startup output: $details"
            }
        }
        throw
    }
}

try {
    Start-LocalService `
        -Name "LM Studio" `
        -Uri "http://127.0.0.1:1234/v1/models" `
        -FilePath $lmStudioCli `
        -ArgumentList @("server", "start", "--port", "1234") `
        -WorkingDirectory (Split-Path -Parent $lmStudioCli)

    Write-StartupLog "Loading qwen3.5-9b with a 16K context"
    & $lmStudioCli unload --all
    & $lmStudioCli load "qwen3.5-9b" --context-length 16384 --gpu 1 --yes
    if ($LASTEXITCODE -ne 0) {
        throw "LM Studio could not load qwen3.5-9b (exit code $LASTEXITCODE)."
    }
    Wait-ForEndpoint `
        -Name "LM Studio Qwen model" `
        -Uri "http://127.0.0.1:1234/v1/models" `
        -TimeoutSeconds 300
    if (-not (Test-LMStudioModelLoaded)) {
        throw "LM Studio server is ready but qwen3.5-9b is not available."
    }

    Start-LocalService `
        -Name "ADRIA backend" `
        -Uri "http://127.0.0.1:8000/api/health" `
        -FilePath $backendPython `
        -ArgumentList @("-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000") `
        -WorkingDirectory $backendDirectory

    Start-LocalService `
        -Name "ADRIA frontend" `
        -Uri "http://127.0.0.1:3000/" `
        -FilePath $node `
        -ArgumentList @($nextCli, "start", "--hostname", "127.0.0.1", "--port", "3000") `
        -WorkingDirectory $frontendDirectory

    if (-not $ConOpenJarvis) {
        Write-StartupLog "All local services are available (OpenJarvis not started; use -ConOpenJarvis)."
        return
    }

    Start-LocalService `
        -Name "OpenJarvis API" `
        -Uri "http://127.0.0.1:8001/openapi.json" `
        -FilePath $openJarvisPython `
        -ArgumentList @("-m", "openjarvis.cli", "serve", "--host", "127.0.0.1", "--port", "8001") `
        -WorkingDirectory $openJarvisRoot

    $proxyWasSet = Test-Path Env:\OPENJARVIS_VITE_PROXY_TARGET
    $previousProxy = $env:OPENJARVIS_VITE_PROXY_TARGET
    $env:OPENJARVIS_VITE_PROXY_TARGET = "http://127.0.0.1:8001"
    try {
        Start-LocalService `
            -Name "OpenJarvis frontend" `
            -Uri "http://127.0.0.1:5173/" `
            -FilePath $node `
            -ArgumentList @($viteCli, "--host", "127.0.0.1", "--port", "5173", "--strictPort") `
            -WorkingDirectory $openJarvisFrontend
    } finally {
        if ($proxyWasSet) {
            $env:OPENJARVIS_VITE_PROXY_TARGET = $previousProxy
        } else {
            Remove-Item Env:\OPENJARVIS_VITE_PROXY_TARGET -ErrorAction SilentlyContinue
        }
    }

    Wait-ForEndpoint `
        -Name "OpenJarvis API proxy" `
        -Uri "http://127.0.0.1:5173/v1/speech/health"
    Write-StartupLog "All local services are available."
} catch {
    Write-StartupLog "Startup failed: $($_.Exception.Message)"
    throw
}
