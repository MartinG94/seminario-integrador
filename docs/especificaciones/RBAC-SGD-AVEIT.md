# Especificación Normativa de Control de Acceso Basado en Roles (RBAC) — SGD-AVEIT

> **Código de Documento:** `SPEC-RBAC-001`  
> **Versión Normativa:** `2.1.0` (Alineación con Documentación de Regularidad, `notasPO.md` y Código Vigente)  
> **Fecha de Actualización:** 07/12/2026 *(Versión previa `2.0.0`: 11/11/2026 — sin alteración de fechas históricas)*  
> **Autor Institucional:** Equipo Seminario Integrador — En acuerdo vinculante con Diego Sánchez (Product Owner)  
> **Fuentes Rectoras (por orden de precedencia acordado):**
> 1. Documentación de Regularidad: [`02_Plan_de_Proyecto_SGD_AVEIT.html`](../formales/entregables/02_Plan_de_Proyecto_SGD_AVEIT.html) (§6), [`04_Definicion_del_Producto_SGD_AVEIT.html`](../formales/entregables/04_Definicion_del_Producto_SGD_AVEIT.html) (§5) y [`03_Seguimiento_de_Proyecto_S0_S5_SGD_AVEIT.html`](../formales/entregables/03_Seguimiento_de_Proyecto_S0_S5_SGD_AVEIT.html).
> 2. Notas del Product Owner: [`docs/gestion-proyecto/notasPO.md`](../gestion-proyecto/notasPO.md).
> 3. Código vigente del repositorio (`backend/` y `frontend/`), con brechas explícitas registradas en §7 para el Sprint 6.
> 4. Normativa institucional: Estatuto AVEIT y Reglamento del Proceso Disciplinario (RPD 2026, Arts. 12–26, 93, 95).

---

## 1. Principios Rectores de Seguridad y Autorización

1. **La autorización vinculante reside estrictamente en el Servidor (Backend DRF):**  
   El ocultamiento de botones, pestañas o redirecciones en la Single Page Application (SPA Angular) constituye una mejora de experiencia de usuario (UX). Toda validación de acceso procesal se ejecuta en el backend en cada petición HTTP. Cualquier invocación manual o directa a un endpoint protegido sin credenciales ni privilegios responderá con códigos de error estándar HTTP.
2. **Relectura en Base de Datos en cada Request:**  
   Los permisos del usuario se evalúan releyendo en tiempo de ejecución los campos `Socio.role` y `Socio.is_enabled` directamente desde la base de datos MySQL, descartando la confianza ciega en los claims del token JWT emitido. De este modo, una cesantía, baja o cambio de rol surte efecto inmediato.
3. **El Cargo Estatutario No Confiere Permisos Técnicos Automáticos:**  
   Conforme a la regla del sistema legado, el cargo estatutario (`tipoSocio`) y la categoría (`ACTIVO` / `PASIVO`) son atributos institucionales del padrón. El control de acceso al software es gobernado exclusivamente por el rol RBAC asignado (`Socio.role`).
4. **Principio de Menor Privilegio por Defecto:**  
   Django REST Framework exige autenticación por defecto (`IsAuthenticated`). Las únicas excepciones públicas (`AllowAny`) son los endpoints de autenticación (`/api/v1/auth/login/`, `/api/v1/auth/refresh/`), healthchecks (`/api/health/`, `/api/v1/padron/health/`) y la tabla general del Ranking (`/api/v1/ranking/`).
5. **Diferenciación Semántica de Respuestas ante Falla de Seguridad:**
   * **`401 Unauthorized`:** Petición carente de credenciales JWT, token malformado, vencido o asociado a una cuenta deshabilitada (`is_enabled=False`).
   * **`403 Forbidden`:** Usuario debidamente autenticado pero cuyo rol RBAC no cuenta con atribuciones para el recurso, o que habiendo sido apartado automáticamente por conflicto de un expediente específico intenta ejecutar una acción mutativa vedada (`IsNotInvolvedInExpediente`).

---

## 2. Gobernanza de Roles Institucionales (6 Roles Vigentes)

En cumplimiento de los acuerdos del PO del 07/10/2026 y de la implementación `MACRO-07` (`SCRUM-121` / `SCRUM-122`), el antiguo rol `FISCALIZADORA` se particiona en dos roles independientes según su naturaleza estatutaria:

```
[ Antiguo Rol Legado ]
   FISCALIZADORA  ──────┬──►  REVISORES      (Revisores de Cuentas - Control y Balances)
                        └──►  AUTORIDAD_SC   (Presidentes/Vices Subcomisión y Líderes de Equipo)
```

| Rol RBAC | Actor Institucional | Atribuciones Funcionales dentro de SGD-AVEIT |
| :--- | :--- | :--- |
| **`SOCIO`** | **Socio Ordinario** (ACT-01) | Acceso de solo lectura a su propio legajo (`/socios/{id}/legajo/`), saldo y causas propias (`/mis-expedientes`), reglamentos vigentes, calendario, resoluciones publicadas con censura médica, **Ranking general de socios** (`/ranking-socios`) y **resumen de expedientes por socio** (`/expedientes/por-socio/`). Sin acceso al legajo integral ni padrón de terceros. Facultad operativa acotada a presentar, editar o retirar descargos (T02/T03) e interponer apelaciones T01 sobre sus propios expedientes dentro de los plazos reglamentarios. |
| **`AUTORIDAD_SC`** | **Autoridad de Subcomisión / Líder de Equipo** (ACT-04) | Autoridades ejecutivas de cada una de las 7 subcomisiones. Facultados para iniciar solicitudes disciplinarias T01 exclusivamente sobre integrantes de su propia subcomisión o equipo (Arts. 25 y 26 RPD), consultar sus solicitudes promovidas y gestionar integralmente los Eventos y Asistencias de su área. Sin acceso a `/gestionar-expedientes` ni a `/reportes`. |
| **`REVISORES`** | **Revisores de Cuentas** (STK-06) | Órgano estatutario de fiscalización y control. Facultados para promover de oficio solicitudes disciplinarias T01 de carácter institucional general (Arts. 22 y 23 RPD) y ejercer lectura/auditoría sobre **Reportes y Balances** (`/reportes`, métricas y exportación CSV). Sin acceso a `/gestionar-expedientes` ni a Eventos y Asistencias. |
| **`CD`** | **Comisión Directiva** (ACT-03) | Órgano de conducción y gobierno ejecutivo de AVEIT. Facultados para iniciar solicitudes T01 de carácter general (Art. 21 RPD), administrar artículos de Reglamentos, configurar feriados del Calendario Institucional, gestionar Eventos y Asistencias, consultar Padrón/Legajo integral y Ranking, y acceder a Reportes y Balances (`/reportes`). **Sin atribuciones de gestión, sustanciación ni resolución en `/gestionar-expedientes`** (conforme a `02_Plan_de_Proyecto` §6 y `04_Definicion_del_Producto` §5; ver brecha de código en §7). |
| **`TD`** | **Miembro del Tribunal de Disciplina** (ACT-02) | Autoridad jurisdiccional colegiada exclusiva de AVEIT. Acceso exclusivo al tablero y gestión de expedientes (`/gestionar-expedientes`, 6 estados procesales), visor oficial, sustanciación y calificación de descargos T02/T03, composición/suplencias, adecuación T01, exclusión fundada, redacción, firma electrónica colegiada (3 Socios Activos de 4.º, 5.º y 6.º año), emisión y enmienda de Resoluciones. Además inicia T01 de oficio, administra Reglamentos, Calendario, Eventos y accede a Reportes y Padrón/Legajo integral. |
| **`ADMIN`** | **Administrador de Cómputos** (ACT-05) | Administrador técnico neutral dentro de la aplicación. Acceso exclusivo al **Panel de Administración** (`/admin/parametros`: parámetros del sistema auditados y gestión de altas/bajas de miembros del TD), configuración de feriados del Calendario y plazo de apelación, y consulta de Padrón/Legajo integral y módulos de lectura general (`Mis Expedientes` propios, `Reglamentos`, `Ranking`). **Estrictamente neutral:** excluido (`403 Forbidden`) de Gestión de Expedientes, Creación T01, Eventos y Reportes. |

> [!NOTE]
> **Tareas de infraestructura fuera del alcance del software:** Las actividades operativas de la Subcomisión de Cómputos sobre infraestructura —copias de seguridad de MySQL, administración de variables de entorno del servidor y monitoreo de logs del sistema operativo/aplicación (`backend/accounts/audit.py`)— se realizan **por fuera de la aplicación SGD-AVEIT** y no constituyen permisos ni pantallas dentro del sistema.

---

## 3. Mapeo de Cargos Estatutarios Legados (`socio_tipoSocio`)

El padrón histórico de AVEIT clasifica a los miembros bajo 15 identificadores estatutarios (`backend/accounts/legacy_rbac.py`). La siguiente tabla establece la correspondencia formal para la migración de cuentas y asignación de roles RBAC:

| ID | Cargo Estatutario Legado | Rol RBAC Normativo | Justificación Institucional y Normativa |
| :---: | :--- | :---: | :--- |
| **1** | Presidente de Subcomisión | `AUTORIDAD_SC` | Conducción ejecutiva de subcomisión estatutaria (Art. 25 RPD). |
| **2** | Vicepresidente de Subcomisión | `AUTORIDAD_SC` | Autoridad ejecutiva adjunta de subcomisión (Art. 25 RPD). |
| **3** | Presidente de AVEIT | `CD` | Miembro titular del órgano directivo de AVEIT (Art. 21 RPD). |
| **4** | Vicepresidente de AVEIT | `CD` | Miembro titular del órgano directivo de AVEIT (Art. 21 RPD). |
| **5** | Tesorero | `CD` | Responsable económico-financiero de CD (Art. 21 RPD). |
| **6** | Protesorero | `CD` | Miembro directivo adjunto de Tesorería (Art. 21 RPD). |
| **7** | Secretario de Actas | `CD` | Custodio de libros de actas y gobierno formal (Art. 21 RPD). |
| **8** | Secretario General | `CD` | Máxima coordinación institucional de CD (Art. 21 RPD). |
| **9** | Prosecretario | `CD` | Coordinación adjunta de Secretaría (Art. 21 RPD). |
| **10** | Titular del Tribunal de Disciplina | `TD` | Magistrado titular con voz, voto y firma de resoluciones (Art. 12 RPD). |
| **11** | Suplente del Tribunal de Disciplina | `TD` | Magistrado suplente con facultades ante integración por apartamiento. |
| **12** | Socio Ordinario | `SOCIO` | Miembro sin cargos de conducción; sujeto al régimen ordinario. |
| **13** | Secretario | `CD` *(Con salvedad)* | **Asignado a CD según acuerdo de PO.** *Salvedad de auditoría:* en caso de detectarse durante la depuración del padrón histórico que el cargo corresponde a una secretaría de subcomisión específica, se ajustará caso por caso a `AUTORIDAD_SC`. |
| **14** | Revisor de Cuentas Titular | `REVISORES` | Titular del órgano de fiscalización y control (Arts. 22 y 23 RPD). |
| **15** | Revisor de Cuentas Suplente | `REVISORES` | Suplente del órgano de fiscalización y control (Arts. 22 y 23 RPD). |

---

## 4. Matriz Normativa de Acceso (Pantalla x Acción x Endpoint x Uso Frontend x Respuestas)

### Referencia de Columnas y Códigos:
* **Uso FE:** Indica si la SPA Angular consume actualmente el endpoint (`Sí`) o si existe únicamente en la API/backend (`Solo API`).
* **`401`:** Sin token válido, vencido o cuenta deshabilitada (`is_enabled=False`).
* **`403`:** Autenticado sin rol suficiente o inhibido por apartamiento automático por conflicto (`has_object_permission`).

---

### 4.1. Módulo: Autenticación, Sesión y Perfil Propio

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Login** (`/login`) | Autenticarse por N.º de Socio | Todos (`AllowAny`) | Cuentas `is_enabled=False` | `POST /api/v1/auth/login/` | Sí | `401` | N/A |
| **Sesión JWT** | Refrescar Token JWT | Todos (con refresh token válido) | Cuentas `is_enabled=False` | `POST /api/v1/auth/refresh/` | Solo API | `401` | `401` |
| **Perfil Propio** | Consultar identidad y rol desde BD | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/auth/me/` | Solo API | `401` | `403` |

---

### 4.2. Módulo: Mis Expedientes y Descargos (`/mis-expedientes`)

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Mis Expedientes** | Ver causas propias | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/mis-expedientes/` | Sí | `401` | `403` |
| **Mi Saldo** | Consultar saldo propio consolidado | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/mis-expedientes/saldo/` | Sí | `401` | `403` |
| **Mis Solicitudes T01** | Ver T01 promovidos | `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | `SOCIO`, `ADMIN` | `GET /api/v1/expedientes/mis-solicitudes/` | Sí | `401` | `403` |
| **Presentar / Editar Descargo** | Cargar o corregir T02/T03 | Solo **Socio Imputado** (en plazo) | Terceros ajenos al expediente | `POST /api/v1/expedientes/{id}/descargo/` | Sí | `401` | `403` |
| **Retirar Descargo** | Retiro lógico de descargo (en plazo) | Solo **Socio Imputado** (en plazo) | Terceros ajenos al expediente | `DELETE /api/v1/expedientes/{id}/descargo/` | Sí | `401` | `403` |
| **Historial de Versiones** | Ver historial del descargo | Socio Imputado y `TD` | Terceros | `GET /api/v1/expedientes/{id}/descargo/versiones/` | Sí | `401` | `403` |
| **Apelación de T01** | Interponer recurso (en plazo) | Solo **Socio Imputado** sobre T01 | Terceros | `POST /api/v1/expedientes/{id}/apelacion/` | Sí | `401` | `403` |
| **Resolución Publicada** | Consultar fallo publicado (con censura médica) | Socio Imputado y `TD` *(ver brecha §7)* | Terceros ajenos al expediente | `GET /api/v1/expedientes/{id}/resolucion/publicada/` | Sí | `401` | `403` |
| **PDF Resolución Publicada** | Descargar PDF publicado | Socio Imputado y `TD` *(ver brecha §7)* | Terceros ajenos al expediente | `GET /api/v1/expedientes/{id}/resolucion/publicada/pdf/` | Sí | `401` | `403` |

---

### 4.3. Módulo: Reglamentos Institucionales (`/reglamentos`)

> [!IMPORTANT]
> **Regla Vigente (Código Actual):** Todos los roles autenticados pueden consultar el articulado vigente. La creación, modificación y baja queda restringida con exclusividad a `TD` y `CD`. `ADMIN`, `REVISORES`, `AUTORIDAD_SC` y `SOCIO` tienen solo lectura (`403 Forbidden` en mutaciones).

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Reglamentos** | Listar reglamentos vigentes | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/reglamentos/` | Sí | `401` | `403` |
| **Artículos** | Buscar / Filtrar artículos | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/reglamentos/articulos/` | Sí | `401` | `403` |
| **Gestión Artículos** | Crear nuevo artículo | `TD`, `CD` | `ADMIN`, `REVISORES`, `AUTORIDAD_SC`, `SOCIO` | `POST /api/v1/expedientes/reglamentos/articulos/` | Sí | `401` | `403` |
| **Gestión Artículos** | Modificar artículo | `TD`, `CD` | `ADMIN`, `REVISORES`, `AUTORIDAD_SC`, `SOCIO` | `PATCH /api/v1/expedientes/reglamentos/articulos/{id}/` *(API también acepta `PUT`)* | Sí | `401` | `403` |
| **Gestión Artículos** | Eliminar / Desactivar artículo | `TD`, `CD` | `ADMIN`, `REVISORES`, `AUTORIDAD_SC`, `SOCIO` | `DELETE /api/v1/expedientes/reglamentos/articulos/{id}/` | Sí | `401` | `403` |

---

### 4.4. Módulo: Apertura de Causas / Formulario T01 (`/solicitar-puntos`)

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Formulario T01** | Acceder a la pantalla | `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | `SOCIO`, `ADMIN` | Guard Angular (`TribunalGuard`) | Sí | N/A | Redirige a `/403` |
| **Búsqueda Select2** | Buscar socios del padrón | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` *(API `IsAuthenticated`; UI T01 restringida a autoridades)* | Anónimos | `GET /api/v1/padron/socios/?search=...` | Sí | `401` | N/A |
| **Crear / Editar Borrador T01** | Guardar borrador T01 | `AUTORIDAD_SC` *(su área)*, `REVISORES` *(inst.)*, `CD`, `TD` | `SOCIO`, `ADMIN` | `POST /api/v1/expedientes/` · `PATCH /api/v1/expedientes/{uuid}/` | Sí | `401` | `403` |
| **Emitir Solicitud T01** | Apertura formal procesal | `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | `SOCIO`, `ADMIN` | `POST /api/v1/expedientes/{uuid}/emitir/` | Sí | `401` | `403` |
| **Notificar Apertura** | Despachar cédula inicial | `TD` *(Exclusivo normativo — ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `POST /api/v1/expedientes/{id}/despachar-notificacion/` | Sí | `401` | `403` |

---

### 4.5. Módulo: Gestión, Tablero y Sala del Tribunal (`/gestionar-expedientes`)

> [!IMPORTANT]
> **Criterio de Regularidad (`02_Plan_de_Proyecto` §6 y `04_Definicion_del_Producto` §5):** La gestión, tablero, visor oficial, sustanciación y resolución de expedientes en `/gestionar-expedientes` es **exclusiva del Tribunal de Disciplina (`TD`)**, salvo el acceso del **Socio Imputado** sobre su propia causa (detalle, visor y adjunto/descarga de evidencia propia). En el código actual persiste una brecha donde `CD` (y `ADMIN` en `IsImputadoOrTribunal`) aún tienen acceso parcial a algunas vistas de este módulo; dicha brecha queda registrada en §7 para cierre en Sprint 6.

| Pantalla / Módulo SPA | Acción | Roles Autorizados (Normativo) | Roles Denegados (Normativo) | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Gestión Expedientes** | Acceder a la pantalla | `TD` *(ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | Guard Angular (`TribunalGuard`) | Sí | N/A | Redirige a `/403` |
| **Tablero 6 Estados** | Ver Kanban de causas | `TD` *(ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `GET /api/v1/expedientes/board/` | Sí | `401` | `403` |
| **Listado General** | Ver nómina de expedientes | `TD` *(ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `GET /api/v1/expedientes/gestion/` | Sí | `401` | `403` |
| **Detalle Oficial** | Ver expediente completo | `TD` (todos) · Socio Imputado (propio) *(ver brecha §7)* | Terceros ajenos al expediente | `GET /api/v1/expedientes/{id}/` | Sí | `401` | `403` |
| **Visor Autorizado** | Ver piezas y evidencias | `TD` (todos) · Socio Imputado (propio) *(ver brecha §7)* | Terceros ajenos al expediente | `GET /api/v1/expedientes/{id}/visor/` | Sí | `401` | `403` |
| **Adjuntar Evidencias** | Subir documentos probatorios | `TD` o **Socio Imputado** | Terceros ajenos al expediente | `POST /api/v1/expedientes/{id}/evidencia/` | Sí | `401` | `403` |
| **Descargar Evidencia** | Descargar archivo protegido | Integrantes con permiso de Visor | Terceros ajenos | `GET /api/v1/expedientes/{id}/evidencia/{uuid}/` | Sí | `401` | `403` |
| **Transición de Estado** | Cambiar estado procesal | `TD` *(Exclusivo, no apartado)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `POST /api/v1/expedientes/{id}/transicionar/` *(y `PATCH`)* | Sí | `401` | `403` |
| **Clasificación / Concepto** | Actualizar clasificación o concepto | `TD` *(ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `PATCH /api/v1/expedientes/{id}/clasificacion/` · `PATCH /api/v1/expedientes/{id}/` | Sí | `401` | `403` |
| **Evaluar Causal T02** | Calificar justificativo T02 | `TD` *(Exclusivo, no apartado)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/descargos/{d_id}/decisiones/` | Sí | `401` | `403` |
| **Valoración T03 y Antecedentes** | Valorar T03 y consultar precedentes | `TD` *(Exclusivo, no apartado)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/descargos/{d_id}/valoraciones-t03/` · `GET /api/v1/expedientes/antecedentes/` | Sí | `401` | `403` |
| **Adecuación T01** | Dictaminar adecuación tras apelación | `TD` *(Exclusivo, no apartado)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/adecuaciones/` | Sí | `401` | `403` |
| **Composición TD** | Consultar integración / apartamientos | `TD` *(ver brecha §7)* | `CD`, `AUTORIDAD_SC`, `REVISORES`, `ADMIN`, `SOCIO` | `GET /api/v1/expedientes/{id}/composicion/` | Sí | `401` | `403` |
| **Exclusión de Involucrado** | Excluir socio fundadamente | `TD` *(Exclusivo)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/involucrados/{socio_id}/excluir/` | Sí | `401` | `403` |
| **Resolución (Borrador y Preview)** | Redactar dictamen y previsualizar PDF | `TD` *(Exclusivo, no apartado)* | Todos los demás roles | `POST / PATCH /api/v1/expedientes/{id}/resolucion/` · `GET /api/v1/expedientes/{id}/resolucion/preview/` | Sí | `401` | `403` |
| **Firma de Resolución** | Suscribir formalmente (4.º/5.º/6.º) | Miembros Activos intervinientes del `TD` | Quien no integra la sala o fue apartado | `POST /api/v1/expedientes/{id}/resolucion/firmar/` | Sí | `401` | `403` |
| **Emitir Resolución** | Publicar y acreditar puntos | `TD` *(Exclusivo con quorum)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/resolucion/emitir/` | Sí | `401` | `403` |
| **Enmienda de Resolución** | Rectificar fallo emitido con contra-asiento | `TD` *(Exclusivo)* | Todos los demás roles | `POST /api/v1/expedientes/{id}/enmendar/` | Sí | `401` | `403` |

---

### 4.6. Módulo: Eventos y Asistencia (`/eventos-asistencia` y `/eventos`)

> [!IMPORTANT]
> **Regla Vigente (Código Actual):** Acceso habilitado exclusivamente a `CD`, `TD` y `AUTORIDAD_SC`. Quedan excluidos `ADMIN`, `REVISORES` y `SOCIO` (`403 Forbidden`). El frontend consume los endpoints bajo `/api/v1/expedientes/eventos/` (el backend también expone el alias `/api/v1/eventos/`).

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Eventos & Asistencia** | Acceder a la pantalla | `CD`, `TD`, `AUTORIDAD_SC` | `ADMIN`, `REVISORES`, `SOCIO` | Guard Angular (`TribunalGuard`) | Sí | N/A | Redirige a `/403` |
| **Nómina de Eventos** | Listar eventos | `CD`, `TD`, `AUTORIDAD_SC` | `ADMIN`, `REVISORES`, `SOCIO` | `GET /api/v1/expedientes/eventos/` *(alias `/api/v1/eventos/`)* | Sí | `401` | `403` |
| **Detalle de Evento** | Ver asistentes y estado | `CD`, `TD`, `AUTORIDAD_SC` | `ADMIN`, `REVISORES`, `SOCIO` | `GET /api/v1/expedientes/eventos/{id}/` | Sí | `401` | `403` |
| **Crear Evento** | Programar actividad/reunión | `CD`, `TD`, `AUTORIDAD_SC` *(área)* | `ADMIN`, `REVISORES`, `SOCIO` | `POST /api/v1/expedientes/eventos/` | Sí | `401` | `403` |
| **Notificar / Fijar Fin / Anular** | Acciones de ciclo del evento | `CD`, `TD`, `AUTORIDAD_SC` *(área)* | `ADMIN`, `REVISORES`, `SOCIO` | `POST .../eventos/{id}/notificar/` · `fijar-hora-fin/` · `anular/` | Sí | `401` | `403` |
| **Consultar Asistencias** | Ver lista de asistencia | `CD`, `TD`, `AUTORIDAD_SC` *(área)* | `ADMIN`, `REVISORES`, `SOCIO` | `GET /api/v1/expedientes/eventos/{id}/asistencias/` | Sí | `401` | `403` |
| **Reportar Asistencia** | Registrar presentes/ausentes y procesar 3:1 | `CD`, `TD`, `AUTORIDAD_SC` *(área)* | `ADMIN`, `REVISORES`, `SOCIO` | `POST /api/v1/expedientes/eventos/{id}/reportar-asistencia/` | Sí | `401` | `403` |
| **Editar / Eliminar Evento (REST)** | Actualizar o borrar evento | `CD`, `TD`, `AUTORIDAD_SC` *(área)* | `ADMIN`, `REVISORES`, `SOCIO` | `PUT /api/v1/eventos/{id}/` · `DELETE /api/v1/eventos/{id}/` | Solo API | `401` | `403` |
| **Procesar Asistencias (Batch)** | Ejecutar procesamiento por lote | `CD`, `TD`, `AUTORIDAD_SC` | `ADMIN`, `REVISORES`, `SOCIO` | `POST /api/v1/eventos/{id}/procesar-asistencias/` | Solo API | `401` | `403` |

---

### 4.7. Módulo: Ranking de Socios, Padrón y Legajo (`/ranking-socios`)

> [!NOTE]
> **Criterio Acordado (`notasPO.md` + Código Actual):** Todo socio autenticado (incluido `SOCIO`) puede ver el Ranking general de socios y abrir el modal con el **resumen de expedientes por socio** (`/expedientes/por-socio/`). Sin embargo, el **padrón completo** (`/api/v1/socios/`) y el **legajo integral de terceros** (`/api/v1/socios/{id}/legajo/`) están restringidos a `TD`, `CD`, `ADMIN` (o al propio socio para su legajo). Las alertas de umbral `-7` y `-10` (`SCRUM-62`) se evalúan y despachan automáticamente vía `EmailOutbox` desde `LedgerService` al registrar movimientos de puntos.

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Ranking General** | Ver tabla y ordenar columnas | Todos (`AllowAny` en API) | Ninguno | `GET /api/v1/ranking/` | Sí | N/A | N/A |
| **Resumen Expedientes por Socio** | Ver causas vinculadas a un socio desde el Ranking | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/por-socio/?numero_socio=...` | Sí | `401` | N/A |
| **Nómina del Padrón** | Listar socios del padrón | `TD`, `CD`, `ADMIN` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES` | `GET /api/v1/socios/` | Sí | `401` | `403` |
| **Legajo Integral** | Consultar ficha/legajo de un socio | `TD`, `CD`, `ADMIN` (todos) · Propio Socio (solo el suyo) | `SOCIO` / otros roles sobre terceros | `GET /api/v1/socios/{id}/legajo/` | Sí | `401` | `403` |
| **Apercibimientos de Socio** | Ver llamados de atención 3:1 | `TD`, `CD`, `REVISORES` (todos) · Propio Socio *(ver brecha §7)* | Terceros ajenos | `GET /api/v1/expedientes/socios/{id}/apercibimientos/` | Sí | `401` | `403` |
| **Alertas de Umbral (-7 / -10)** | Notificación automática al cruzar umbral | Socio afectado, `CD`, `TD` (destinatarios de correo) | — | Disparo automático en `LedgerService` → `EmailOutbox` (sin endpoint REST dedicado) | No | N/A | N/A |

---

### 4.8. Módulo: Calendario Institucional (`/calendario-institucional`)

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Calendario** | Consultar feriados y días hábiles | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/expedientes/calendario/feriados/` | Sí | `401` | `403` |
| **Cálculo de Plazos** | Simular vencimiento hábil | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `POST /api/v1/expedientes/calendario/calcular-plazo/` | Sí | `401` | `403` |
| **Parámetros Feriados** | Configurar feriados institucionales | `ADMIN`, `CD`, `TD` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES` | `POST /api/v1/expedientes/calendario/feriados/` | Sí | `401` | `403` |
| **Plazo de Apelación (Lectura)** | Consultar plazo vigente T01 | `TD`, `CD`, `ADMIN` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES` | `GET /api/v1/expedientes/parametros/plazo-apelacion/` | Sí | `401` | `403` |
| **Plazo de Apelación (Edición)** | Actualizar días hábiles de apelación | `TD`, `ADMIN` | `CD`, `SOCIO`, `AUTORIDAD_SC`, `REVISORES` | `PUT /api/v1/expedientes/parametros/plazo-apelacion/` | Sí | `401` | `403` |

---

### 4.9. Módulo: Reportes y Balances (`/reportes`)

> [!IMPORTANT]
> **Regla Vigente (Código Actual):** Acceso exclusivo para `TD`, `CD` y `REVISORES`. Quedan excluidos `ADMIN`, `AUTORIDAD_SC` y `SOCIO` (`403 Forbidden`). La exportación a **PDF** del Balance Cuatrimestral Art. 137 (`SCRUM-63`) queda **trasladada al Sprint 6**.

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Reportes & Balance** | Acceder a la pantalla | `TD`, `CD`, `REVISORES` | `SOCIO`, `AUTORIDAD_SC`, `ADMIN` | Guard Angular (`TribunalGuard`) | Sí | N/A | Redirige a `/403` |
| **Resumen Analítico** | Consultar métricas y balances | `TD`, `CD`, `REVISORES` | `SOCIO`, `AUTORIDAD_SC`, `ADMIN` | `GET /api/v1/expedientes/reportes/resumen/` | Sí | `401` | `403` |
| **Exportar CSV** | Descargar balance auditable CSV | `TD`, `CD`, `REVISORES` | `SOCIO`, `AUTORIDAD_SC`, `ADMIN` | `GET /api/v1/expedientes/reportes/exportar-csv/` | Sí | `401` | `403` |
| **Vistas Analíticas Adicionales** | T01, Reuniones, Subcomisiones, Histórico/Récords | `TD`, `CD`, `REVISORES` | `SOCIO`, `AUTORIDAD_SC`, `ADMIN` | `GET /api/v1/expedientes/reportes/{t01\|reuniones\|subcomisiones\|subcomision\|historico-records}/` | Sí | `401` | `403` |

---

### 4.10. Módulo: Despacho y Cola de Notificaciones (`notifications` — Solo API / Backend Interno)

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Disparo Interno** | Encolar/enviar email transaccional | Servicios internos (Service Key) o `ADMIN` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | `POST /api/v1/notifications/email/` | Solo API | `401` | `403` |
| **Reintento de Cola** | Forzar reintento manual Outbox | Servicios internos (Service Key) o `ADMIN` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | `POST /api/v1/notifications/email/retry/` | Solo API | `401` | `403` |

---

### 4.11. Módulo: Panel de Administración (`/admin/parametros`)

| Pantalla / Módulo SPA | Acción | Roles Autorizados | Roles Denegados | Método y Endpoint REST | Uso FE | Falta Auth | Falta Permiso |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **Panel Administración** | Acceder a la pantalla | `ADMIN` | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD` | Guard Angular (`TribunalGuard`) | Sí | N/A | Redirige a `/403` |
| **Parámetros del Sistema** | Listar, editar y ver historial auditado | `ADMIN` | Todos los demás roles | `GET /api/v1/admin/parametros/` · `PUT .../{clave}/` · `GET .../{clave}/historial/` | Sí | `401` | `403` |
| **Gestión Miembros TD** | Listar, buscar candidatos, alta y baja TD | `ADMIN` | Todos los demás roles | `GET / POST /api/v1/admin/usuarios-td/` · `GET .../candidatos/` · `DELETE .../{socio_id}/` | Sí | `401` | `403` |
| **Parámetros Vigentes (Lectura)** | Consultar límites de adjuntos, umbrales y plazos | `SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN` | Anónimos | `GET /api/v1/parametros/{adjuntos\|umbrales\|plazos}/` | Sí | `401` | N/A |

---

## 5. Perspectiva Inversa: Resumen de Atribuciones por Rol

```
                  ┌──────────────────────────────────────────────┐
                  │                 SOCIO                        │
                  │  - Causas y legajo propios; presenta T02/T03 │
                  │  - Lectura: Ranking, /por-socio/, Reglam.,   │
                  │    Calendario y Resoluciones publicadas      │
                  └──────────────────────┬───────────────────────┘
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 ▼                                               ▼
   ┌───────────────────────────┐                   ┌───────────────────────────┐
   │       AUTORIDAD_SC        │                   │         REVISORES         │
   │ - Solicitudes T01 su área │                   │ - Apertura T01 instituc.  │
   │ - Gestión Eventos de área │                   │ - Reportes y Balances     │
   │ - Sin Gestión TD/Reportes │                   │ - Sin Gestión TD/Eventos  │
   └─────────────┬─────────────┘                   └─────────────┬─────────────┘
                 │                                               │
                 └───────────────────────┬───────────────────────┘
                                         ▼
   ┌───────────────────────────────────────────────────────────────────────────┐
   │                                  CD                                       │
   │ - Apertura T01 general (Art. 21) · Gestión de Eventos y Asistencias       │
   │ - Edición de Reglamentos y Calendario · Padrón/Legajo y Reportes          │
   │ - SIN gestión ni sustanciación en /gestionar-expedientes (ver brecha §7)  │
   └─────────────────────────────────────┬─────────────────────────────────────┘
                                         ▼
   ┌───────────────────────────────────────────────────────────────────────────┐
   │                                  TD                                       │
   │ - Exclusivo en /gestionar-expedientes (6 estados, visor, T02/T03, fallos) │
   │ - Firma colegiada (3 Activos 4.º/5.º/6.º), exclusión y enmiendas          │
   │ - Reglamentos, Calendario, Eventos, Reportes y Padrón/Legajo              │
   └───────────────────────────────────────────────────────────────────────────┘
   ┌───────────────────────────────────────────────────────────────────────────┐
   │                             ADMIN (CÓMPUTOS)                              │
   │ - Panel /admin/parametros (parámetros auditados y gestión de miembros TD) │
   │ - Calendario, plazo de apelación y Padrón/Legajo                          │
   │ - NEUTRAL: Sin Gestión TD, sin T01, sin Eventos ni Reportes (403)         │
   └───────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Estados Operativos y Control de Acceso por Objeto

### 6.1. Cuenta Deshabilitada / Cesantía (`is_enabled=False`)
* **`is_enabled=False` (Cesanteado / Expulsado / Baja definitiva):** Es el único indicador de bloqueo de cuenta en el modelo `Socio` y produce el bloqueo integral de credenciales. La API rechaza cualquier intento de login, refresh o invocación autenticada con `401 Unauthorized`.

### 6.2. Apartamiento Automático por Conflicto de Miembro del Tribunal (`IsNotInvolvedInExpediente`)
En concordancia con el Art. 93 del Estatuto de AVEIT, Art. 95 del Estatuto, Art. 24 del RPD y la Spec 007 (`specs/007-apartamiento-suplencia/`):
* Si un miembro titular o suplente del Tribunal de Disciplina resulta imputado, solicitante o manifiesta conflicto de interés en un expediente determinado, se activa el **apartamiento automático por conflicto** mediante la inhibición a nivel de objeto (`IsNotInvolvedInExpediente`).
* **Lectura (`SAFE_METHODS`):** Mantiene visibilidad de solo lectura en el Visor de la causa para garantizar la transparencia procesal.
* **Prohibición absoluta (`403 Forbidden`):** Queda inhabilitado para votar/decidir, suscribir resoluciones (`POST /resolucion/firmar/`), transicionar el expediente (`POST/PATCH /transicionar/`) o calificar causales de descargo. Dichas facultades se transfieren al suplente legalmente incorporado.

---

## 7. Estado de Implementación y Brechas Abiertas para Sprint 6

### 7.1. Ítems Implementados y Verificados en Código (`MACRO-07` / `SCRUM-122`)

| Componente | Implementación Verificada en Código | Estado |
| :--- | :--- | :---: |
| **6 Roles RBAC** | `Role` en `backend/socios/models.py` (`SOCIO`, `AUTORIDAD_SC`, `REVISORES`, `CD`, `TD`, `ADMIN`) y `frontend/src/app/services/auth.service.ts`. | Implementado |
| **Cuenta Deshabilitada** | `Socio.is_enabled=False` responde `401 Unauthorized` en login, refresh y requests autenticadas. | Implementado |
| **Permiso Reglamentos** | `CanManageReglamentos` habilita mutaciones exclusivamente a `TD` y `CD` (sin `ADMIN`). | Implementado |
| **Permiso Eventos** | `CanManageEventos` restringe a `CD`, `TD` y `AUTORIDAD_SC`; `ADMIN`, `REVISORES` y `SOCIO` reciben `403`. | Implementado |
| **Permiso Reportes** | `CanViewReportes` habilita las 7 vistas de `/api/v1/expedientes/reportes/*` exclusivamente a `TD`, `CD` y `REVISORES` (sin `ADMIN`, `AUTORIDAD_SC` ni `SOCIO`). | Implementado |
| **Panel Administración** | `IsAdminComputos` protege `/api/v1/admin/*` y `TribunalGuard` protege `/admin/parametros` exclusivamente para `ADMIN`. | Implementado |
| **Cargos Estatutarios** | `LEGACY_POSITION_TO_ROLE` en `backend/accounts/legacy_rbac.py` mapea los 15 cargos legados (1–15). | Implementado |
| **Frontend 403** | Vista dedicada `/403` (*Acceso Denegado*) y resguardo de rutas en `TribunalGuard`. | Implementado |
| **Apartamiento Automático TD** | `IsNotInvolvedInExpediente` permite `SAFE_METHODS` y bloquea mutaciones con `403 Forbidden`. | Implementado |

### 7.2. Brechas Abiertas entre esta Especificación y el Código Actual (Trasladadas al Sprint 6)

| # | Brecha Verificada en Código | Estado Normativo (Regularidad) | Estado Real Actual en Código | Destino |
| :---: | :--- | :--- | :--- | :---: |
| **B-01** | **Acceso de `CD` (y `ADMIN`) a `/gestionar-expedientes`** | `02_Plan_de_Proyecto` §6 y `04_Definicion_del_Producto` §5 reservan tablero, listado, visor, composición y despacho de apertura exclusivamente a `TD` (más socio imputado en su propia causa). | `IsTribunalOrDirectiva` (`board/`, `gestion/`, `composicion/`, `despachar-notificacion/`, `clasificacion/`) y `TribunalGuard` en `/gestionar-expedientes` aún incluyen a `CD`; `IsImputadoOrTribunal` (`detail/`, `visor/`, `resolucion/publicada/`) aún incluye a `CD` y `ADMIN`. | **Trasladada al Sprint 6** |
| **B-02** | **Permiso en `SocioApercibimientosView`** | `GET /api/v1/expedientes/socios/{id}/apercibimientos/` debe restringirse a `TD`, `CD`, `REVISORES` o el propio socio. | Actualmente solo exige `IsAuthenticated` (`backend/expedientes/views/evento_views.py`). | **Trasladada al Sprint 6** |
| **B-03** | **Exportación PDF del Balance Cuatrimestral Art. 137** | Exportación oficial en PDF (`SCRUM-63`). | Los reportes exportan únicamente JSON y CSV. | **Trasladada al Sprint 6** |

> **Persistencia de auditoría:** Los eventos de autenticación se registran en el logger `security` (`backend/accounts/audit.py`), mientras que la auditoría funcional cuenta con tablas persistentes (`AuditoriaConsultaExpediente`, `AuditoriaDescargaEvidencia`, `AuditoriaArticuloReglamento`, `SystemParameterChange`, `TribunalRoleChange` y `CambioEstadoExpediente`).
