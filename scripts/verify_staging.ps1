<#
.SYNOPSIS
    Verifica el estado de salud, migraciones, reconciliación (dry-run) y endpoints en Staging (SCRUM-127).
.EXAMPLE
    .\scripts\verify_staging.ps1
    .\scripts\verify_staging.ps1 -BaseUrl "http://localhost:8001"
    .\scripts\verify_staging.ps1 -SkipLegacyReconciliation
#>
param(
    [string]$ComposeFile = "docker-compose.staging.yml",
    [string]$BaseUrl = "http://localhost:8001",
    [string]$FrontendUrl = "http://localhost:4201",
    [switch]$SkipLegacyReconciliation
)

$ErrorActionPreference = "Stop"

function Invoke-DockerCompose {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    & docker compose -f $ComposeFile @Arguments
    $dockerExitCode = $LASTEXITCODE
    if ($dockerExitCode -ne 0) {
        $command = "docker compose -f $ComposeFile $($Arguments -join ' ')"
        throw "Falló '$command' con código de salida $dockerExitCode."
    }
}

Write-Host "==> 1. Validando sintaxis de $ComposeFile..." -ForegroundColor Cyan
Invoke-DockerCompose -Arguments @("config", "--quiet")

Write-Host "==> 2. Verificando contenedores en ejecución..." -ForegroundColor Cyan
Invoke-DockerCompose -Arguments @("ps")

Write-Host "==> 3. Verificando endpoint de salud ($BaseUrl/api/health/)..." -ForegroundColor Cyan
$health = Invoke-RestMethod -Uri "$BaseUrl/api/health/" -Method Get -TimeoutSec 10
Write-Host ("    Health OK: " + ($health | ConvertTo-Json -Compress)) -ForegroundColor Green

Write-Host "==> 4. Verificando frontend ($FrontendUrl/)..." -ForegroundColor Cyan
$frontend = Invoke-WebRequest -Uri "$FrontendUrl/" -Method Get -TimeoutSec 30 -UseBasicParsing
if ($frontend.StatusCode -ne 200) {
    throw "El frontend respondió HTTP $($frontend.StatusCode) en lugar de HTTP 200."
}
Write-Host "    Frontend HTTP 200 (OK)" -ForegroundColor Green

Write-Host "==> 5. Verificando migraciones pendientes en backend-staging..." -ForegroundColor Cyan
Invoke-DockerCompose -Arguments @(
    "exec", "-T", "backend-staging", "python", "manage.py",
    "makemigrations", "--check", "--dry-run"
)

if ($SkipLegacyReconciliation) {
    Write-Host "==> 6. Reconciliación legado omitida explícitamente: falta el padrón aprobado para staging." -ForegroundColor Yellow
} else {
    Write-Host "==> 6. Ejecutando análisis de reconciliación legado (--dry-run)..." -ForegroundColor Cyan
    Invoke-DockerCompose -Arguments @(
        "exec", "-T", "backend-staging", "python", "manage.py",
        "reconcile_legacy_data", "--dry-run"
    )
}

Write-Host "==> 7. Verificando protección RBAC sin credenciales (esperado 401)..." -ForegroundColor Cyan
$protectedEndpoints = @(
    "$BaseUrl/api/v1/expedientes/reportes/balance-cuatrimestral/",
    "$BaseUrl/api/v1/expedientes/jurisprudencia/"
)
foreach ($url in $protectedEndpoints) {
    try {
        Invoke-WebRequest -Uri $url -Method Get -TimeoutSec 10 -UseBasicParsing | Out-Null
        throw "ERROR: $url respondió 200 sin autenticación."
    } catch {
        $statusCode = if ($_.Exception.Response) { $_.Exception.Response.StatusCode.value__ } else { $null }
        if ($null -eq $statusCode) {
            throw "ERROR: No se obtuvo respuesta HTTP al consultar ${url}: $($_.Exception.Message)"
        }
        if ($statusCode -ne 401) {
            throw "ERROR: $url devolvió HTTP $statusCode en lugar de 401."
        }
        Write-Host "    $url -> HTTP 401 (OK)" -ForegroundColor Green
    }
}

if ($SkipLegacyReconciliation) {
    Write-Host "==> Verificación de Staging completada con reconciliación legado omitida (pendiente de padrón institucional)." -ForegroundColor Yellow
} else {
    Write-Host "==> Verificación de Staging completada con éxito." -ForegroundColor Green
}
