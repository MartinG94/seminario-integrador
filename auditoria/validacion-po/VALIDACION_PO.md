# Paquete de Validación para el Product Owner (PO + Agente de IA) — SGD-AVEIT

> **Fecha de emisión:** 29/11/2026  
> **Destinatario:** Diego Gabriel Sánchez (Product Owner — SGD-AVEIT) y su agente de IA.  
> **Propósito:** Permitir que el PO valide en una sola pasada todas las decisiones funcionales, de alcance y documentales tomadas durante la regularización de la documentación y los 4 entregables formales, detectando cualquier desalineación respecto de su criterio para corregirla de forma trazable en el repositorio y en los entregables finales.

---

## Cómo usar este documento (Flujo en 3 pasos)

1. **Pegá el prompt de la Sección 1** a tu agente de IA dentro del repositorio (`regularidadDocs`).
2. **Tu agente te va a entrevistar** solo sobre los puntos de la Sección 2 (`VAL-01` a `VAL-16`), contrastando cada decisión contra `docs/gestion-proyecto/notasPO.md` y el código real.
3. **Al terminar, tu agente completa las casillas `[ ]` y la Sección 3 (Veredicto Consolidado)** y te devuelve este archivo (o el bloque de veredicto) para que el equipo aplique únicamente los ajustes que indiques en el repositorio y en los 4 entregables HTML.

---

## 1. Prompt listo para copiar y pegar al Agente del PO

```text
MODO: SOLO LECTURA, salvo auditoria/validacion-po/VALIDACION_PO.md.
Sos el asistente del Product Owner (Diego Sánchez) de SGD-AVEIT.

1. Leé primero:
   - auditoria/validacion-po/VALIDACION_PO.md (este archivo)
   - docs/gestion-proyecto/notasPO.md (criterio rector del PO)
   - auditoria/registro-canonico.md (estado real verificado en código)
   - auditoria/traspaso-sprint6.md (ítems pendientes para Sprint 6)

2. Contrastá las 16 decisiones (VAL-01 a VAL-16) contra notasPO.md y el código.
   Señalame primero si detectás alguna contradicción directa con mis notas o con el sistema.

3. Entrevistame en rondas cortas (3 a 5 puntos por ronda) para que yo valide cada VAL-xx:
   - Si estoy de acuerdo → marcá [x] Aprobado.
   - Si quiero cambiar algo → marcá [x] Corregir y escribí mi criterio exacto en "Ajuste requerido por el PO".

4. No modifiques código ni documentación del repo todavía. Al finalizar la entrevista,
   actualizá únicamente auditoria/validacion-po/VALIDACION_PO.md y generá la Sección 3
   (Veredicto Consolidado) lista para enviar al equipo de documentación.
```

---

## 2. Decisiones a Validar por el Product Owner (`VAL-01` a `VAL-16`)

### Bloque A — Producto, Roles, Reglas de Negocio y `notasPO.md` *(Prioridad Crítica)*

#### `VAL-01` — Vigencia del rol `FISCALIZADORA` en Sprint 5 y partición en Sprint 6
- **Decisión reflejada:** En toda la documentación y entregables actuales se mantiene **`FISCALIZADORA`** como rol vigente (coincidente con `backend/socios/models.py` y `auth.service.ts`), y la partición en `AUTORIDAD_SC` + `REVISORES` + vista `403` dedicada (`SCRUM-121`/`SCRUM-122`) se encuadra dentro del **Sprint 6 de refinamiento y cierre**.
- **Fuente de respaldo:** Código actual + decisión `D-02` (`27/11/2026`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-02` — Eliminación definitiva de la votación nominal y acreditación por 3 firmas colegiadas
- **Decisión reflejada:** Se purgó la votación nominal de los 4 entregables y del repo, reemplazándola por **editor unificado de resolución + firma electrónica colegiada de 3 integrantes activos (4.º, 5.º y 6.º año)** en `Resolucion.firmantes`, sin validez legal PKI/Ley 25.506.
- **Fuente de respaldo:** Directiva PO del `07/10/2026` + observaciones docentes `#23`, `#24`, `#31`, `#33`.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-03` — Categorías de socios (`Junior/Senior` estatutario vs `Pasivo/Activo` en código)
- **Decisión reflejada:** En **Estudio Inicial** se conserva la redacción estatutaria (`Juniors 1.º–2.º` / `Seniors 3.º–6.º`) con una nota única de equivalencia operativa hacia el sistema implementado (`Pasivo 1.º–3.º` / `Activo 4.º–6.º`, `PASSIVE`/`ACTIVE` en código). En **Plan, Seguimiento y Definición del Producto** se utiliza `Pasivo` (1.º–3.º) / `Activo` (4.º–6.º).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-04` — Encuadre institucional de la Circular 001/2026 y Reglamento Procesal 2026
- **Decisión reflejada:** En **Estudio Inicial** se aclara que la Circular 001/2026 y el flujo procesal 2026 rigen operativamente por disposición del TD y validación del PO (Diego Sánchez) al amparo de los Arts. 94–96 del Estatuto, quedando su ratificación formal en Asamblea General fuera del alcance del software (respuesta a obs. docente `#3`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-05` — Aclaraciones puntuales agregadas a `docs/gestion-proyecto/notasPO.md`
- **Decisión reflejada:** En el commit `1a761ec` se agregaron notas aclaratorias acotadas en `notasPO.md` únicamente donde el texto contradecía el código vigente o el alcance de Sprint 6 (`FISCALIZADORA` vigente, alertas `-7`/`-10` y PDF/RBAC reportes y alerta 3:1 en Sprint 6, distinción `ApelacionT01` vs `EnmiendaResolucion`, y nota de Dev 4 sobre votación). **Regla 5 de `AGENTS.md`:** el PO es el único dueño de `notasPO.md` — confirmá si esas aclaraciones se conservan o si preferís revertir `notasPO.md` al original inalterado.
- **Veredicto PO:** `[ ] Aprobado (conservar notas aclaratorias)` · `[ ] Corregir (revertir o ajustar)`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-06` — 6 estados canónicos y resultados de Valoración T03
- **Decisión reflejada:** Se fijaron los 6 estados del código (`creado`, `justificando`, `revision_resolucion`, `espera_resolucion`, `pendiente_correos` [alias UI `pendiente_firma`], `emitido`) y los 2 resultados reales de Valoración T03 (`ACCEPTED` / `REJECTED`), eliminando estados viejos (`SUSTANCIANDO`, `EN_REVISION`, `ADMITIDO_TOTAL/PARCIAL/DESESTIMADO`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

---

### Bloque B — Alcance de Sprints, Cierre de Sprint 5 y Sprint 6 de Refinamiento

#### `VAL-07` — Sprint 6 encuadrado como Sprint de refinamiento y cierre (10 ítems)
- **Decisión reflejada:** Se quitó el enfoque de *"traspaso no planificado"* en los entregables HTML y SVGs: el **Sprint 6** se presenta como el sprint planificado de **refinamiento, cierre técnico, pruebas integrales, homologación y despliegue**, manteniendo transparencia sobre los 10 ítems aún no cerrados:
  1. Conexión productiva de alertas `-10`/`-7` (`SCRUM-62`).
  2. Aviso preventivo 3:1 al llegar a 2 llamados (`SCRUM-61`).
  3. Exportación **PDF** de Balance Art. 137 + blindaje RBAC en 6 vistas de `reportes_views.py` (`SCRUM-63`/`124`).
  4. Reconciliación bidireccional `PuntajeAplicado` vs `PuntajeGeneral` (`SCRUM-64`).
  5. Hardening RBAC, verificación de 10 disparadores de email y pruebas de carga 50 usuarios (`SCRUM-65`/`92`).
  6. Partición `FISCALIZADORA` → `AUTORIDAD_SC` + `REVISORES` + vista 403 (`SCRUM-121`/`122`).
  7. Repositorio dedicado de jurisprudencia (`SCRUM-68`/`125`).
  8. Promoción de Casos Internos a T01 (`PB-01`/`SCRUM-128`).
  9. Despliegue en Staging con réplica MySQL legada (`SCRUM-66`/`126`).
  10. Homologación institucional con CD, TD y Cómputos (`SCRUM-67`/`127`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-08` — Fechas reales de cierre Sprint 4 (`03/11`) y Sprint 5 (`18/11` + integración `23/11`)
- **Decisión reflejada:**
  - **Sprint 4 (corte `03/11/2026`):** se explicita que al `03/11` estaban en `main` `SCRUM-70`, `SCRUM-51`, `SCRUM-54` y ABM Reglamentos; `SCRUM-56` se integró el `05/11` y `SCRUM-53` el `12/11`; `SCRUM-63` (`04/11`) y `SCRUM-62` (`05/11`) quedaron parciales (obs. docente `#28`/`#29`).
  - **Sprint 5:** cierre y retrospectiva el **`18/11/2026`** (técnica *Barco de Vela / Start-Stop-Continue*), con integración administrativa de PRs finales hasta el **`23/11/2026`** (PRs `#74`–`#79` + Manual `6a60167`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-09` — Unificación de Story Points y Calendario (S3/S4/S5)
- **Decisión reflejada:**
  - Calendario único: Sprint 3 (`07/10–20/10`, aclarando hito PO `07/10` vs Jira `08/10`), Sprint 4 (`21/10–03/11`, cierre admin S3 `22/10`), Sprint 5 (`04/11–23/11/2026`).
  - Story Points: prevalece **Seguimiento S4** en los 5 ítems con conflicto (`SCRUM-59`: 5, `SCRUM-61`: 2, `SCRUM-64`: 3, `SCRUM-66`: 5, `SCRUM-67`: 5); se conserva `116 SP` en Sprint 0 explicando `111/116`; los macros S5 reorganizados en Jira (`SCRUM-86/87/89/91/93/129`) se trazan por historia y PR sin inventar SP.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-10` — Estimación de dedicación horaria en Seguimiento (S1–S5)
- **Decisión reflejada:** Al no existir registro histórico exacto de horas reales por integrante, se incluyó una **estimación proporcional transparente** basada en la capacidad de Sprint 0 (`~115,5 hs efectivas/sprint` para los 7 integrantes; `~577,5 hs` acumuladas en S1–S5; `~82,5 hs` estimadas por integrante), y se documentó que métricas `Burndown`/`CFD`/`Lead-Cycle Time` de Jira pasan a mejora del Sprint 6.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

---

### Bloque C — Estructura de los 4 Entregables Formales (HTML en `Entregables/`)

#### `VAL-11` — Carátula unificada y fechas de versión
- **Decisión reflejada:** En los 4 entregables HTML: `Grupo 13`, Curso `3K2`, `N.º de Entrega: Regularidad`, `Fecha de Entrega: 28/11/2026`, sin campo *Fecha de examen*, nómina docente (`Mac William`, `Arenas`, tutor `Sanabria`) e integrantes rotulados como `Legajo UTN`. Todas las fechas históricas ya presentadas se mantuvieron intactas.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-12` — Estudio Inicial (`01_Estudio_Inicial_SGD_AVEIT.html`, `v1.6.0`)
- **Decisión reflejada:** Cuerpo principal 100% AS-IS + Problemas/Oportunidades; expectativas tecnológicas reubicadas al cierre (Sección 6, obs. `#1`/`#4`); reconstrucción de §3.5.3 (`T01`/`Anexo`/`T02`/`T03`); relevamiento redactado por roles y hitos reales (`agosto`, `27/09`, `07/10`) sin nombres propios salvo el PO; sin menciones a Sprint 5/6 ni rutas del repo; 3 diagramas SVG vectoriales insertados.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-13` — Plan de Proyecto (`02_Plan_de_Proyecto_SGD_AVEIT.html`, `v2.1.0`)
- **Decisión reflejada:** Catálogo ampliado a **`RF-01` a `RF-26`** (incorporando Ranking, Calendario, Eventos 3:1, Apelación T01, Apartamiento/Suplencias, Visor, Exclusión/Enmienda, Censura médica, Reglamentos, Panel Admin y Outbox) con MoSCoW repriorizado y corte **MVP en Sprint 2** (obs. `#18`); eliminación de §4.1 (TGS vacía) y §12 (Casos de Uso/BCE, no exigidos para Ágiles); sin menciones a ejecución del Sprint 5/6; 3 diagramas SVG insertados.
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-14` — Definición del Producto (`04_Definicion_del_Producto_SGD_AVEIT.html`, `v2.0.0`)
- **Decisión reflejada:** Consolidado en un único documento maestro (Sprints 1–5) agrupando las US en **9 Épicas/Módulos** (sin sección de Casos de Uso); DER físico de ~35 tablas extraído de los modelos Django; respuestas técnicas explícitas a obs. `#32`, `#33`, `#34`; **5 diagramas SVG** + **10 capturas reales en vivo** de `http://localhost:4200`; evidencia viva dirigida de `pytest` del `28/11/2026` (**76/76 aprobados** en RBAC, Libro Mayor, Suplencias y Vencimientos) + 1.667 casos recolectados en 114 suites backend y 55 suites frontend (obs. `#27`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

---

### Bloque D — Higiene del Repositorio y Pendientes de Sincronización

#### `VAL-15` — Archivo y cuarentena de 29 documentos redundantes/obsoletos (`auditoria/archivados/`)
- **Decisión reflejada:** Se movieron (0 borrados) 18 documentos redundantes/I+D a `auditoria/archivados/` y 11 reportes UAT/refinamiento a `auditoria/archivados/cuarentena/`, registrados en `auditoria/archivados/LEEME.md` (commit `4d0d3a2`).
- **Veredicto PO:** `[ ] Aprobado` · `[ ] Corregir`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

#### `VAL-16` — Sincronización pendiente en el repositorio (post-validación del PO)
- **Situación actual:** Tras aprobar tus respuestas, quedarían por sincronizar en el repo:
  1. Reflejar cualquier ajuste final de los 4 HTML (`Entregables/`, fecha `28/11/2026`, reencuadre de Sprint 6 y eliminación de `RF`/TGS/CU) en `docs/formales/*.docx`, `docs/gestion-proyecto/Seguimiento de Proyecto.md` y el entregable consolidado de Definición del Producto.
  2. Retirar los 2 métodos residuales de votación (`+tieneQuorumVotacion()`, `+calcularMayoriaVotacion()`) en `docs/especificaciones/MODELO_DOMINIO_SGD_AVEIT.md`.
  3. Decidir si se alinea `docs/manual-usuario/` (actualmente menciona `REVISORES` en lugar de `FISCALIZADORA` y rutas `G:\My Drive` en su `README.md`).
- **Veredicto PO:** `[ ] Aprobado sincronizar los 3 puntos al repo` · `[ ] Corregir (indicar cuáles sí/no)`
- **Ajuste requerido por el PO:** *(completar solo si requiere cambio)*

---

## 3. Veredicto Consolidado del Product Owner *(Completar al cierre de la entrevista)*

> **Fecha de validación del PO:** `DD/MM/2026`  
> **Firmante:** Diego Gabriel Sánchez (Product Owner — SGD-AVEIT)

- **Decisiones aprobadas sin cambios:** *(ej. `VAL-01, VAL-02, ...`)*
- **Decisiones con corrección solicitada:**

| ID (`VAL-xx`) | Cambio exacto solicitado por el PO | Aplica a (Repo / Entregables HTML / Ambos) |
| :---: | :--- | :---: |
| — | *(sin cambios / completar por el agente del PO)* | — |
