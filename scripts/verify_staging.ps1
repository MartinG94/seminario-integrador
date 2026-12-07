<#
.SYNOPSIS
    Verifica el estado de salud, migraciones, reconciliación (dry-run) y endpoints en Staging (SCRUM-127).
.EXAMPLE
    .\scripts\verify_staging.ps1
    .\scripts\verify_staging.ps1 -BaseUrl "http://localhost:8001"
#>
param(
    [string]$ComposeFile = "docker-compose.staging.yml",
    [string]$BaseUrl = "http://localhost:8001"
)

$ErrorActionPreference = "Stop"

Write-Host "==> 1. Validando sintaxis de $ComposeFile..." -ForegroundColor Cyan
docker compose -f $ComposeFile config --quiet

Write-Host "==> 2. Verificando contenedores en ejecución..." -ForegroundColor Cyan
docker compose -f $ComposeFile ps

Write-Host "==> 3. Verificando endpoint de salud ($BaseUrl/api/health/)..." -ForegroundColor Cyan
$health = Invoke-RestMethod -Uri "$BaseUrl/api/health/" -Method Get -TimeoutSec 10
Write-Host ("    Health OK: " + ($health | ConvertTo-Json -Compress)) -ForegroundColor Green

Write-Host "==> 4. Verificando migraciones pendientes en backend-staging..." -ForegroundColor Cyan
docker compose -f $ComposeFile exec -T backend-staging python manage.py makemigrations --check --dry-run

Write-Host "==> 5. Ejecutando análisis de reconciliación legado (--dry-run)..." -ForegroundColor Cyan
docker compose -f $ComposeFile exec -T backend-staging python manage.py reconcile_legacy_data --dry-run

Write-Host "==> 6. Verificando protección RBAC sin credenciales (esperado 401)..." -ForegroundColor Cyan
$protectedEndpoints = @(
    "$BaseUrl/api/v1/expedientes/reportes/balance-cuatrimestral/",
    "$BaseUrl/api/v1/expedientes/jurisprudencia/"
)
foreach ($url in $protectedEndpoints) {
    try {
        Invoke-WebRequest -Uri $url -Method Get -TimeoutSec 10 | Out-Null
        throw "ERROR: $url respondió 200 sin autenticación."
    } catch {
        $statusCode = $_.Exception.Response.StatusCode.value__
        if ($statusCode -ne 401) {
            throw "ERROR: $url devolvió HTTP $statusCode en lugar de 401."
        }
        Write-Host "    $url -> HTTP 401 (OK)" -ForegroundColor Green
    }
}

Write-Host "==> Verificación de Staging completada con éxito." -ForegroundColor Green
