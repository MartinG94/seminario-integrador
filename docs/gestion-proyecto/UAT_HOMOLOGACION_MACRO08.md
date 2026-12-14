# Acta y Checklist UAT de Homologación — MACRO-08 (SCRUM-127)

Documento de validación funcional, técnica y de seguridad previo al pase a producción de los entregables de **MACRO-08 (SCRUM-97)**.

- **Ambiente:** Staging (`docker-compose.staging.yml`)
- **Fecha de Homologación:** ____ / ____ / 2026
- **Commit / Tag evaluado:** `________________________`

---

## 1. Checklist de Validación Funcional y Técnica

### 1.1 Categoría Social (Estatuto 2026) — SCRUM-124 / SCRUM-129
- [ ] Años sociales **1.º y 2.º** se clasifican como **Pasivo / Junior** en backend, APIs, ranking y UI.
- [ ] Años sociales **3.º a 6.º** se clasifican como **Activo / Senior** en backend, APIs, ranking y UI.
- [ ] La firma colegiada del Tribunal de Disciplina conserva la exigencia de **4.º, 5.º y 6.º año** sin regresión.

### 1.2 Reportes Reales (Sin Datos Simulados)
- [ ] Los endpoints de reportes consultan exclusivamente modelos reales de base de datos (`Expediente`, `EventoInstitucional`, `AsistenciaEvento`, `SolicitudT01`, `Resolucion`, `PuntajeAplicado`, `Socio`, `Subcomision`).
- [ ] Ante ausencia de registros, los indicadores retornan `0` o listas vacías sin valores hardcodeados.

### 1.3 Balance Cuatrimestral Art. 137 — SCRUM-124
- [ ] `GET /api/v1/expedientes/reportes/balance-cuatrimestral/` valida cuatrimestre (`1` o `2`), agrega desde libro mayor y retorna KPIs, desglose por subcomisión/grupo, nómina sin datos médicos y `sha256_hash` determinista.
- [ ] `GET /api/v1/expedientes/reportes/balance-cuatrimestral/pdf/` genera PDF A4 con cabecera institucional, timestamp, pie con SHA-256 y cabeceras `X-Report-SHA256`, `X-Content-Type-Options: nosniff` y `Cache-Control: no-store`.
- [ ] `GET /api/v1/expedientes/reportes/balance-cuatrimestral/csv/` exporta CSV con BOM UTF-8 y montos a 2 decimales.
- [ ] RBAC: un socio ordinario recibe `403 Forbidden`; TD/CD/Revisores/Cómputos reciben `200 OK`.

### 1.4 Jurisprudencia Histórica — SCRUM-125
- [ ] `GET /api/v1/expedientes/jurisprudencia/` lista únicamente resoluciones en estado `ISSUED`, paginadas del lado servidor y filtrables.
- [ ] Toda publicación sanitaria/sensible se encuentra censurada mediante `censurar_datos_salud` (cero exposición de diagnósticos o certificados médicos ni adjuntos de descargos).
- [ ] `GET /api/v1/expedientes/jurisprudencia/<id>/` y `/pdf/` registran traza en `AuditoriaConsultaExpediente` y devuelven cabeceras seguras (`nosniff`, `no-store`).
- [ ] RBAC: socio ordinario autenticado recibe `200 OK` con `puede_ver_expediente=false`.

### 1.5 Reconciliación de Datos Legados — SCRUM-126
- [ ] `reconcile_legacy_data --dry-run` detecta discrepancias, filas faltantes en caché y duplicados, emitiendo `sha256_hash` determinista sin mutar la BD.
- [ ] `reconcile_legacy_data --apply` inserta ajustes exclusivamente vía `PuntajeAplicado.registrar_movimiento` (cero `UPDATE`/`DELETE`) y es idempotente.
- [ ] `reconcile_legacy_data --rollback-batch <uuid>` revierte el lote mediante contra-asientos compensatorios inmutables.

### 1.6 Hardening, E2E y Staging — SCRUM-127
- [ ] Suite E2E (`test_macro08_e2e_hardening.py`) ejecutada en verde cubriendo flujo completo T01 → descargo → resolución → firma colegiada → emisión → libro mayor → balance PDF/CSV → jurisprudencia.
- [ ] `scripts/verify_staging.ps1` ejecutado sin errores sobre `docker-compose.staging.yml`.
- [ ] Ninguna respuesta HTTP ni log expone `SECRET_KEY`, contraseñas de BD ni trazas internas.

---

## 2. Firmas de Aprobación (Sign-Off)

| Rol Institucional | Responsable | Estado | Fecha | Firma / Observaciones |
|---|---|---|---|---|
| **Product Owner (PO)** | | [ ] Aprobado / [ ] Observado | ____/____/2026 | |
| **Tribunal de Disciplina (TD)** | | [ ] Aprobado / [ ] Observado | ____/____/2026 | |
| **Administración de Cómputos** | | [ ] Aprobado / [ ] Observado | ____/____/2026 | |
