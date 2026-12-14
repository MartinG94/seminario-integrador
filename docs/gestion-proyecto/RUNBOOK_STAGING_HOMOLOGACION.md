# Runbook de Staging y Homologación — SGD-AVEIT (MACRO-08 / SCRUM-127)

Guía operativa estándar para levantar, migrar, respaldar, reconciliar, verificar y revertir el entorno aislado de **Staging / Homologación** antes de su promoción a producción.

---

## 1. Arquitectura y Aislamiento del Entorno

El entorno de staging se define en [`docker-compose.staging.yml`](../../docker-compose.staging.yml) y opera completamente aislado del entorno de desarrollo y de producción:

| Recurso | Valor en Staging | Propósito |
|---|---|---|
| Red Docker | `sgd_aveit_staging_net` | Aislamiento de tráfico interno |
| Base de Datos | `sgd_aveit_mysql_staging` (puerto `3307`) | MySQL 8.0 con volumen `sgd_aveit_mysql_staging_data` |
| Backend API | `sgd_aveit_backend_staging` (puerto `8001`) | Django con `DJANGO_DEBUG=False` y `DJANGO_ENVIRONMENT=staging` |
| Frontend SPA | `sgd_aveit_frontend_staging` (puerto `4201`) | Angular SPA apuntando al backend de staging |

> **Seguridad:** Nunca utilizar credenciales reales de producción en `.env.staging`. Todo secreto de staging debe ser exclusivo de homologación.

---

## 2. Puesta en Marcha y Migraciones

1. Configurar `.env.staging` (opcional; el compose provee valores por defecto no productivos).
2. Construir e iniciar los servicios:
   ```powershell
   docker compose -f docker-compose.staging.yml up -d --build
   ```
3. Verificar salud de contenedores:
   ```powershell
   docker compose -f docker-compose.staging.yml ps
   ```
4. Ejecutar migraciones y validar consistencia de esquema:
   ```powershell
   docker compose -f docker-compose.staging.yml exec -T backend-staging python manage.py migrate --noinput
   docker compose -f docker-compose.staging.yml exec -T backend-staging python manage.py makemigrations --check --dry-run
   ```

---

## 3. Respaldo (Backup) y Restauración (Restore)

### 3.1 Respaldo Previo a Cambios o Reconciliación

Ejecutar siempre antes de aplicar migraciones de datos o reconciliación:

```powershell
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Force -Path backups | Out-Null
docker compose -f docker-compose.staging.yml exec -T db-staging `
  mysqldump -u aveit_staging -paveit_staging_nonprod_2026 `
  --single-transaction --routines --triggers --hex-blob `
  aveit_tribunal_staging > "backups\staging_$ts.sql"
```

### 3.2 Restauración ante Incidente Crítico

```powershell
docker compose -f docker-compose.staging.yml stop backend-staging
Get-Content "backups\staging_<timestamp>.sql" -Raw | `
  docker compose -f docker-compose.staging.yml exec -T db-staging `
  mysql -u aveit_staging -paveit_staging_nonprod_2026 aveit_tribunal_staging
docker compose -f docker-compose.staging.yml start backend-staging
```

---

## 4. Reconciliación de Datos Legados (SCRUM-126)

El comando `reconcile_legacy_data` opera en modo **solo inserción** sobre `tribunal_puntajeaplicado` (cero `UPDATE`, cero `DELETE`).

1. **Análisis previo (`--dry-run`, por defecto):**
   ```powershell
   docker compose -f docker-compose.staging.yml exec -T backend-staging `
     python manage.py reconcile_legacy_data --dry-run `
     --output-json /tmp/reconcile_dryrun.json `
     --output-md /tmp/reconcile_dryrun.md
   ```
   Revisar `discrepancy_count`, `missing_cache_count`, `duplicate_cache_count`, `duplicate_ledger_count` y el `sha256_hash`.

2. **Aplicación idempotente (`--apply`):**
   ```powershell
   docker compose -f docker-compose.staging.yml exec -T backend-staging `
     python manage.py reconcile_legacy_data --apply `
     --output-json /tmp/reconcile_apply.json `
     --output-md /tmp/reconcile_apply.md
   ```
   Registrar el `batch_id` (UUID) emitido en la salida y en el JSON de auditoría.

3. **Reversión inmutable por lote (`--rollback-batch <uuid>`):**
   Emite contra-asientos compensatorios (`-monto`) sin borrar filas del libro mayor:
   ```powershell
   docker compose -f docker-compose.staging.yml exec -T backend-staging `
     python manage.py reconcile_legacy_data --rollback-batch <UUID_DEL_LOTE>
   ```

---

## 5. Procedimiento de Rollback de Versión

1. **Si el incidente se limita a asientos de reconciliación:** ejecutar `--rollback-batch <UUID>` (Sección 4.3).
2. **Si el incidente requiere revertir código/migraciones:**
   - Detener `backend-staging` y `frontend-staging`.
   - Revertir migraciones de Django si aplica (`python manage.py migrate <app> <migracion_anterior>`).
   - Restaurar el respaldo SQL previo (Sección 3.2).
   - Desplegar el tag/commit anterior y reiniciar el stack.

---

## 6. Verificación Automatizada de Staging

Ejecutar el script de humo y endurecimiento:

```powershell
.\scripts\verify_staging.ps1
```

El script valida sintaxis del compose, estado de contenedores, `GET /api/health/`, respuesta del frontend, ausencia de migraciones pendientes y bloqueo `401` sin credenciales en endpoints protegidos. También ejecuta `reconcile_legacy_data --dry-run` por defecto.

Si staging todavía no recibió un padrón institucional autorizado, se puede verificar el resto del entorno omitiendo ese paso de forma explícita:

```powershell
.\scripts\verify_staging.ps1 -SkipLegacyReconciliation
```

La omisión se informa como pendiente y **no equivale** a validar la reconciliación ni a aprobar la homologación. Cuando Cómputos entregue un snapshot autorizado y sanitizado, cargarlo mediante el procedimiento acordado y ejecutar nuevamente el script sin `-SkipLegacyReconciliation`. El Compose de staging no inicializa datos de desarrollo ni ejecuta grants específicos del usuario de desarrollo.
