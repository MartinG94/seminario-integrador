# Conflictos y Pendientes de Resolución — SGD-AVEIT

> **Regla:** Todo conflicto que no se resuelva automáticamente con el orden de autoridad (`código y tests > auditoria/registro-canonico.md > resto de la documentación`) se registra aquí sin elegir unilateralmente.

---

## 2026-11-27 — Desfasajes detectados en el chequeo contra Jira (`SCRUM`)

1. **`SCRUM-62` (Alertas umbral `-10` / `-7`):**
   - **Conflicto:** En Jira figura `Finalizado` (`05/11/2026`), pero en el código (`backend/ranking/domain/threshold_alerts.py`) el motor no está invocado desde `LedgerService` ni desde la emisión de resoluciones.
   - **Estado actual por orden de autoridad:** Se mantiene en [`traspaso-sprint6.md`](traspaso-sprint6.md) como parcial / trasladada al Sprint 6.
   - **Pendiente:** Confirmar con el equipo/PO si se reabre `SCRUM-62` o se crea un ticket de integración para Sprint 6.

2. **División del rol `FISCALIZADORA` en `AUTORIDAD_SC` y `REVISORES` + vista `403` (`SCRUM-92` / `SCRUM-121` / `SCRUM-122`):**
   - **Conflicto:** En Jira (`SCRUM-121` y `SCRUM-122`, `Por hacer` bajo `SCRUM-92` en `Testing-Calidad`) se especifica reemplazar `Role.FISCALIZADORA` por `AUTORIDAD_SC` y `REVISORES` (con migración en `backend/socios/models.py`) y agregar una página dedicada de error `403` en Angular; en el código del repositorio sigue vigente `Role.FISCALIZADORA` (`backend/socios/models.py` y `auth.service.ts`), mientras que el Manual de Usuario muestra `REVISORES` y `Seguimiento §2.5.2` menciona el renombre.
   - **Resolución (`2026-11-27`, D-02):** Se mantiene `FISCALIZADORA` como rol vigente en la versión actual del sistema/documentación y se traslada formalmente la partición en `AUTORIDAD_SC` + `REVISORES` (y vista `403`) al Sprint 6 en [`traspaso-sprint6.md`](traspaso-sprint6.md).

3. **Ítems de `Seguimiento S4` eliminados de Jira sin reemplazo explícito:**
   - **Conflicto:** Al reestructurar el tablero en `MACRO-01`–`MACRO-08` el `05/11/2026`, desaparecieron de Jira los tickets `SCRUM-61` (alerta preventiva por acumulación de apercibimientos 3:1) y las pruebas de carga (`50 usuarios`, `p95 ≤ 500 ms / 1.5 s`, antes en `SCRUM-65`), sin quedar cubiertos en las subtareas `SCRUM-99`–`SCRUM-129`.
   - **Pendiente:** Confirmar si ambos ítems pasan formalmente al Sprint 6 con nuevos tickets o si se descartan de común acuerdo con el PO.

4. **Tickets antiguos eliminados y consolidados bajo `MACRO-08` (`SCRUM-97`):**
   - **Referencia:** `SCRUM-63` (parte PDF), `SCRUM-64`, `SCRUM-66`, `SCRUM-67` y `SCRUM-68` fueron eliminados de Jira y consolidados en `SCRUM-124` (Balance PDF), `SCRUM-125` (Jurisprudencia), `SCRUM-126` (Migración/Reconciliación) y `SCRUM-127` (Staging/Homologación), todos en estado `Por hacer`.
   - **Pendiente:** Sincronizar los IDs de Jira en la documentación de Seguimiento cuando se actualice el cierre de Sprint 5 / apertura de Sprint 6.

5. **Desincronización administrativa de estados en Jira respecto al código ya integrado:**
   - `SCRUM-129` (Manual de Usuario) figura `Por hacer` en Jira, aunque ya fue entregado en `docs/manual-usuario/` (commit `6a60167` del `23/11/2026`).
   - `SCRUM-89` (`MACRO-01`), `SCRUM-59` (`MACRO-02`) y `SCRUM-91` (`MACRO-03`) figuran `Finalizado`, pero sus subtareas (`SCRUM-99` a `SCRUM-109`) permanecen `Por hacer`.
   - `SCRUM-86` (`MACRO-04`, rediseño Eventos) figura `En curso` con `SCRUM-110` a `SCRUM-113` en `Por hacer`, y `SCRUM-93` (`MACRO-05`) figura `En curso` con `SCRUM-116` y `SCRUM-117` en `Testing-Calidad`, aunque ambos ya están implementados e integrados en `main`.
   - **Pendiente:** Actualizar los estados administrativos del tablero Jira para alinearlos con el estado real del repositorio.

---

## 2026-11-27 — Pendientes de la ejecución de edición controlada (D-03)

6. **Entregables binarios en Word (`docs/formales/Estudio_Inicial.docx` y `docs/formales/Plan_de_Proyecto.docx`):**
   - **Resolución (`2026-11-27`, D-04):** Unificados en `docs/formales/` tomando como base las versiones presentadas de `Documentación Actual Humana` (`v1.5.0` y `v2.0.0`), corregidos vía `python-docx`/XML preservando carátulas, estilos e imágenes, y versionados como `v1.6.0` y `v2.1.0` (`27/11/2026`) sin alterar fechas históricas.

7. **Documentos no aprobados (`[ ]`) en `auditoria/propuesta-destinos.md` (sin modificar por respeto al alcance aprobado):**
   - `docs/manual-usuario/*` (10 archivos; `docs/manual-usuario/README.md` conserva rutas locales `G:\My Drive\...` y el manual menciona `REVISORES` en lugar de `FISCALIZADORA`).
   - `.github/ISSUE_TEMPLATE/tarea_sprint.md`.
   - `specs/010-optimizacion-rendimiento/memory_audit_report.md`.
   - Los 15 archivos `specs/*/tasks.md` del bloque 7B.
   - **Pendiente:** Definir en una próxima pasada si se aprueban sus destinos en `propuesta-destinos.md`.

8. **Cuarentena de archivos 6B (`auditoria/archivados/cuarentena/`):**
   - Los 11 archivos del bloque 6B fueron movidos a cuarentena (sin borrado, conforme a la Regla 9 de `AGENTS.md`).
   - **Pendiente:** Evaluar su disposición definitiva tras un sprint completo sin reclamos.

---

## 2026-12-10 — Conflictos detectados en las pruebas de regresión de Lucas Gastiaburu

9. **`SCRUM-36` CA1 — Ingreso sin contraseña por legajo o N.º de socio:**
   - **Conflicto:** El criterio exige que las credenciales inválidas devuelvan 401, pero `backend/accounts/serializers.py` (`LoginSerializer.validate`) permite autenticarse sólo con el identificador cuando la contraseña llega vacía (habilitado en `5c3fd3c` para el selector de roles demo del login). Con cualquier legajo o N.º de socio válido se obtiene un token sin conocer la contraseña.
   - **Estado actual por orden de autoridad:** Rige el código y sus tests (`test_login_with_legajo_without_password_succeeds`); no se modifica en la regresión porque la SPA no tiene campo de contraseña y el flujo de demostración depende de este comportamiento.
   - **Pendiente:** Que el PO decida si el ingreso sin contraseña se restringe a un entorno de demostración (por ejemplo, con una variable de entorno desactivada en producción) antes de la homologación.

10. **`SCRUM-52` CA2 — Fundamento al rechazar la causal T02:**
    - **Conflicto:** El criterio exige fundamento al rechazar o apartarse de la regla sugerida. Desde `89075af` (`causal_resolution_service.py`), cuando el Tribunal informa un puntaje final la regla original no se evalúa y el fundamento sólo es obligatorio si ese puntaje desfavorece al socio: un rechazo que confirma el puntaje pedido queda sin fundamento.
    - **Estado actual por orden de autoridad:** Rige el código y sus tests (`TestFundamentoSegunPuntajeFinal`). La regresión verifica la regla original sólo en el flujo sin puntaje final.
    - **Pendiente:** Confirmar con el PO cuál de las dos reglas es la vigente y actualizar el criterio de `SCRUM-52` o el servicio.

11. **`SCRUM-40` CA2 — Saltos de estado fuera de `ExpedienteWorkflowService`:**
    - **Conflicto:** El servicio de flujo rechaza todo salto del Art. 12, pero `ResolucionExpedienteView` (`backend/expedientes/resolution_views.py`, `post` y `patch`) pasa un expediente de `revision_resolucion` directamente a `pendiente_correos`, salteando `espera_resolucion`. La exclusión total (`exclusion_service.py`, decisión PO 12/11/2026) y la enmienda (`enmienda_service.py`) también asignan el estado directamente, aunque son excepciones documentadas.
    - **Estado actual por orden de autoridad:** Rige el código; el salto queda registrado en `CambioEstadoExpediente` con actor y motivo. No se modifica porque pertenece al circuito resolutivo (`SCRUM-56` / `SCRUM-89`).
    - **Pendiente:** Confirmar si el salto desde `revision_resolucion` es una excepción aprobada o si debe pasar por `espera_resolucion`.

12. **Regla 3 de `AGENTS.md` — `UPDATE`/`DELETE` en comandos de carga:**
    - **Conflicto:** Los comandos `import_socios_y_puntos` y `seed_production_data` ejecutan `DELETE`/`UPDATE` directos sobre `tribunal_puntajeaplicado`. El código de ejecución no lo hace (guarda estática en `backend/tests/test_regresion_macro02_macro03.py`).
    - **Pendiente:** Confirmar que esos comandos sólo se usan para la carga inicial del padrón legado y documentarlo en el runbook de staging.
