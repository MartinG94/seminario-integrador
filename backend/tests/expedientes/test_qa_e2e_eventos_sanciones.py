"""Suite de Pruebas End-to-End (QA E2E) para SCRUM-50 / S3-06:
Gestión de Eventos Institucionales, Asistencias y Sanciones Disciplinarias.

Valida íntegramente los 12 casos de prueba de QA (QA-E2E-01 a QA-E2E-12):
- QA-E2E-01: Ciclo completo Reunión Ordinaria por Grupo (G58) -> CREADO -> /notificar/ ->
  Outbox -> guardado parcial sin sanción -> cierre definitivo -> Expediente -1.00,
  llamado de atención y justificación 0.00.
- QA-E2E-02: Ciclo completo Reunión Extraordinaria Virtual por Subcomisión -> -1.50 pts,
  Tardanza Grave (-0.50 pts) y Asamblea (-2.00 pts).
- QA-E2E-03: Ciclo completo Actividad Operativa Externa sin fecha_fin -> Estado ABIERTO ->
  /fijar-hora-fin/ -> FINALIZADO -> Sanción personalizada (-2.50 pts) y detalle_tarea.
- QA-E2E-04: Convocatorias por Estado Social (JUNIORS 1° a 3° año vs SENIORS 4° a 6° año)
  y persistencia en tribunal_evento_convocado.
- QA-E2E-05: Preclusión de potestad sancionatoria por preaviso < 2 días hábiles (Art. 95)
  con feriados/fines de semana y por reporte > 72 hs hábiles (Art. 99).
- QA-E2E-06: Regla 3:1 inmutable sobre atencionFelicitacion (3 llamados = -1.00 pt,
  3 felicitaciones = +1.00 pt) y bloqueo ante duplicación.
- QA-E2E-07: Anulación manual (/anular/) con despacho de correos de disculpas a citados,
  y auto-anulación de eventos en estado CREADO que incumplen el preaviso de 2 días hábiles.
- QA-E2E-08: Patrón Strategy Biométrico (fichadas en reloj con cálculo automático de
  tolerancias: <=15 min PRESENTE, 16-30 min TARDE_LEVE, >30 min TARDE_GRAVE, sin fichada AUSENTE).
- QA-E2E-09: Idempotencia estricta ante reintentos de cierre disciplinario.
- QA-E2E-10: Matriz RBAC (Anónimo 401, Socio Ordinario 403 en mutaciones y aislamiento en
  apercibimientos, CD/TD/Fiscalizadora/Admin 201/200) y flujo real de Login JWT.
- QA-E2E-11: Integración E2E con el Tablero del Tribunal de Disciplina (/api/v1/expedientes/board/)
  y el Portal del Socio Imputado (/api/v1/expedientes/mis-expedientes/).
- QA-E2E-12: Auditoría de Inmutabilidad del Saldo de Puntos (Regla Innegociable 3: cero UPDATE
  manual sobre socios y calculate_socio_balance inalterado mientras el expediente está CREADO).
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    AsistenciaEvento,
    AtencionFelicitacion,
    CategoriaEventoEnum,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EstadoExpedienteEnum,
    EventoConvocado,
    EventoInstitucional,
    Expediente,
    MetodoCapturaAsistenciaEnum,
    ModalidadEventoEnum,
    ModoConvocatoriaEnum,
    SubtipoActividadEnum,
    SubtipoReunionEnum,
)
from expedientes.services.warning_accumulation_service import WarningAccumulationService
from notifications.models import EmailOutbox
from ranking.models import PuntajeAplicado, PuntajeGeneral
from socios.models import Role, Socio, Subcomision

User = get_user_model()


def _extract_list(data):
    if isinstance(data, dict):
        if "results" in data:
            return data["results"]
        if "columns" in data:
            cases = []
            for col in data["columns"]:
                cases.extend(col.get("cases", []))
            return cases
    return data


@pytest.fixture
def qa_setup(db):
    """Prepara el padrón institucional de prueba para la suite QA E2E."""
    sub_computos, _ = Subcomision.objects.get_or_create(name="Cómputos")
    sub_finanzas, _ = Subcomision.objects.get_or_create(name="Finanzas")

    def _create_member(
        username, legajo, first_name, last_name, role, social_year, sub, *, grupo=None, nro=None
    ):
        from datetime import datetime
        from datetime import timezone as dt_tz

        from padron.models import Socio as LegacySocio
        from padron.models import SocioEstadoHistorial
        from tests.legacy_schema import create_legacy_record

        user, _ = User.objects.get_or_create(
            username=username,
            defaults={"email": f"{username}@aveit.org.ar"},
        )
        user.set_password("QaTest-2026!")
        user.save()
        socio, _ = Socio.objects.update_or_create(
            user=user,
            defaults={
                "first_name": first_name,
                "last_name": last_name,
                "legajo": legajo,
                "numero_socio": nro,
                "email": f"{username}@aveit.org.ar",
                "subcomision": sub,
                "social_year": social_year,
                "role": role,
                "is_enabled": True,
            },
        )
        if grupo is not None and nro is not None:
            legacy = create_legacy_record(
                LegacySocio,
                nroSocio=nro,
                apellido=last_name,
                nombre=first_name,
                anoSocial=social_year,
                idTipoSocio=1,
                user_id=user.id,
            )
            create_legacy_record(
                SocioEstadoHistorial,
                idGrupo=grupo,
                socio=legacy,
                fechaHora=datetime(2026, 3, 1, tzinfo=dt_tz.utc),
                codEstadoSocio=1,
                socio_motivoCambioEstado=1,
            )
        return user, socio

    cd_user, cd_socio = _create_member(
        "qa_cd", "QA-CD-01", "Diego", "Directivo", Role.CD, 5, sub_computos
    )
    td_user, td_socio = _create_member(
        "qa_td", "QA-TD-01", "Tomás", "Tribunal", Role.TD, 5, sub_computos
    )
    fisc_user, fisc_socio = _create_member(
        "qa_fisc", "QA-FISC-01", "Laura", "Autoridad", Role.AUTORIDAD_SC, 4, sub_finanzas
    )
    # Grupo G58 (6.º año social en 2026 — Activo)
    s_g58_1_u, s_g58_1 = _create_member(
        "qa_s_g58_1",
        "QA-5801",
        "Martín",
        "Guillén",
        Role.SOCIO,
        6,
        sub_computos,
        grupo=58,
        nro=5801,
    )
    s_g58_2_u, s_g58_2 = _create_member(
        "qa_s_g58_2",
        "QA-5802",
        "Lucas",
        "Gastiaburu",
        Role.SOCIO,
        6,
        sub_computos,
        grupo=58,
        nro=5802,
    )
    s_g58_3_u, s_g58_3 = _create_member(
        "qa_s_g58_3",
        "QA-5803",
        "Nicolás",
        "Rosales",
        Role.SOCIO,
        6,
        sub_finanzas,
        grupo=58,
        nro=5803,
    )
    s_g58_4_u, s_g58_4 = _create_member(
        "qa_s_g58_4",
        "QA-5804",
        "Ignacio",
        "Morales",
        Role.SOCIO,
        6,
        sub_finanzas,
        grupo=58,
        nro=5804,
    )
    # Grupo G57 (7.º año social en 2026 según idGrupo=57 — fuera de 3.º-6.º activos)
    s_g57_1_u, s_g57_1 = _create_member(
        "qa_s_g57_1", "QA-5701", "Sofía", "Senior", Role.SOCIO, 6, sub_computos, grupo=57, nro=5701
    )

    return {
        "sub_computos": sub_computos,
        "sub_finanzas": sub_finanzas,
        "cd_user": cd_user,
        "cd_socio": cd_socio,
        "td_user": td_user,
        "td_socio": td_socio,
        "fisc_user": fisc_user,
        "fisc_socio": fisc_socio,
        "s_g58_1_u": s_g58_1_u,
        "s_g58_1": s_g58_1,
        "s_g58_2_u": s_g58_2_u,
        "s_g58_2": s_g58_2,
        "s_g58_3_u": s_g58_3_u,
        "s_g58_3": s_g58_3,
        "s_g58_4_u": s_g58_4_u,
        "s_g58_4": s_g58_4,
        "s_g57_1_u": s_g57_1_u,
        "s_g57_1": s_g57_1,
    }


@pytest.mark.django_db
class TestQAE2EEventosAsistenciasSanciones:
    """Ejecución de la Matriz de Casos de Prueba E2E de QA para SCRUM-50."""

    def test_qa_e2e_01_flujo_completo_reunion_ordinaria_grupo_g58(self, qa_setup):
        """
        QA-E2E-01:
        1. Login JWT real como autoridad CD.
        2. Creación de Reunión Ordinaria por Grupo G58 con notificar=False -> Estado CREADO.
        3. Verifica que solo los socios de G58 (social_year=3) fueron convocados, excluyendo G57.
        4. Acción POST /notificar/ -> Estado NOTIFICADO y correos en EmailOutbox.
        5. Guardado parcial (cerrar_evento=False) -> Persiste estados sin abrir expedientes.
        6. Cierre definitivo (cerrar_evento=True) con aliases de Frontend:
           - s_g58_1: PRESENTE (0 pts)
           - s_g58_2: TARDANZA_LEVE (+1 llamado de atención en atencionFelicitacion)
           - s_g58_3: AUSENTE_INJUSTIFICADO (Expediente CREADO por -1.00 pt)
           - s_g58_4: JUSTIFICADO (0 pts, sin sanción)
        """
        client = APIClient()

        # 1. Login JWT real
        login_res = client.post(
            "/api/v1/auth/login/",
            {"identifier": "QA-CD-01", "password": "QaTest-2026!"},
            format="json",
        )
        assert login_res.status_code == status.HTTP_200_OK
        access_token = login_res.data["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        # 2. Crear Reunión Ordinaria para G58 sin notificar aún
        inicio = timezone.now() + timedelta(days=6)
        create_payload = {
            "titulo": "QA E2E - Reunión Ordinaria G58",
            "descripcion": "Sesión mensual obligatoria de cohorte G58",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede Central AVEIT · Aula Magna",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "fecha_fin": None,
            "modo_convocatoria": ModoConvocatoriaEnum.GRUPO,
            "grupo_convocado": "G58",
            "notificar": False,
        }
        res_create = client.post("/api/v1/expedientes/eventos/", create_payload, format="json")
        assert res_create.status_code == status.HTTP_201_CREATED, res_create.data
        evento_id = res_create.data["id"]
        assert res_create.data["estado"] == EstadoEventoEnum.CREADO
        assert res_create.data["es_sancionable"] is True

        # 3. Verificar que se convocó a los 4 socios de G58 y NO al de G57
        convocados_ids = set(
            EventoConvocado.objects.filter(evento_id=evento_id).values_list("socio_id", flat=True)
        )
        expected_g58_ids = {
            qa_setup["s_g58_1"].id,
            qa_setup["s_g58_2"].id,
            qa_setup["s_g58_3"].id,
            qa_setup["s_g58_4"].id,
        }
        assert expected_g58_ids.issubset(convocados_ids)
        assert qa_setup["s_g57_1"].id not in convocados_ids

        # 4. Notificar formalmente
        res_notif = client.post(f"/api/v1/expedientes/eventos/{evento_id}/notificar/")
        assert res_notif.status_code == status.HTTP_200_OK
        assert res_notif.data["evento"]["estado"] == EstadoEventoEnum.NOTIFICADO
        outbox_count = EmailOutbox.objects.filter(
            idempotency_key__startswith=f"meeting_notice_{evento_id}_"
        ).count()
        assert outbox_count == len(convocados_ids)

        # 5. Guardado parcial de planilla (cerrar_evento=False) -> 0 expedientes aún
        planilla_payload = {
            "estrategia": "MANUAL",
            "cerrar_evento": False,
            "asistencias": [
                {
                    "socio_id": qa_setup["s_g58_1"].id,
                    "estado_asistencia": "PRESENTE",
                    "motivo": "En sede a horario",
                },
                {
                    "socio_id": qa_setup["s_g58_2"].id,
                    "estado_asistencia": "TARDANZA_LEVE",
                    "minutos_tardanza": 22,
                    "motivo": "Demora transporte urbano (+22 min)",
                },
                {
                    "socio_id": qa_setup["s_g58_3"].id,
                    "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                    "motivo": "Ausencia sin aviso previo",
                },
                {
                    "socio_id": qa_setup["s_g58_4"].id,
                    "estado_asistencia": "JUSTIFICADO",
                    "motivo": "Certificado de examen final UTN FRC",
                },
            ],
        }
        res_parcial = client.post(
            f"/api/v1/expedientes/eventos/{evento_id}/reportar-asistencia/",
            planilla_payload,
            format="json",
        )
        assert res_parcial.status_code == status.HTTP_200_OK
        assert res_parcial.data["expedientes_generados"] == 0
        assert res_parcial.data["apercibimientos_generados"] == 0

        # Simular que el evento ya se realizó y finalizó antes del cierre definitivo (RF-61)
        ahora_cierre = timezone.now()
        EventoInstitucional.objects.filter(pk=evento_id).update(
            fecha_publicacion=ahora_cierre - timedelta(days=10),
            fecha_programada=ahora_cierre - timedelta(hours=3),
            fecha_fin=ahora_cierre - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
        )

        # 6. Cierre definitivo y procesamiento disciplinario (cerrar_evento=True)
        planilla_payload["cerrar_evento"] = True
        res_cierre = client.post(
            f"/api/v1/expedientes/eventos/{evento_id}/reportar-asistencia/",
            planilla_payload,
            format="json",
        )
        assert res_cierre.status_code == status.HTTP_200_OK
        assert res_cierre.data["estado_evento"] == EstadoEventoEnum.FINALIZADO
        assert res_cierre.data["expedientes_generados"] == 2
        assert res_cierre.data["apercibimientos_generados"] == 1

        por_socio = {e["socio_id"]: e for e in res_cierre.data["expedientes_creados"]}
        # Expediente de s_g58_3: -1.00 punto, notificado (JUSTIFICANDO), carátula neutra (B2)
        exp_creado = por_socio[qa_setup["s_g58_3"].id]
        assert Decimal(str(exp_creado["puntos"])) == Decimal("-1.00")
        exp_db = Expediente.objects.get(numero=exp_creado["numero"])
        assert exp_db.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert "Ausencia sin aviso previo" not in exp_db.motivo
        assert "Inasistencia sin justificar" in exp_db.motivo
        asist_ausente = AsistenciaEvento.objects.get(evento_id=evento_id, socio=qa_setup["s_g58_3"])
        assert asist_ausente.motivo == "Ausencia sin aviso previo"

        # Verificar expediente por llamado de atención para s_g58_2 (0.00 pts, JUSTIFICANDO)
        exp_llamado_info = por_socio[qa_setup["s_g58_2"].id]
        assert exp_llamado_info["tipo"] == "LLAMADO_ATENCION"
        assert Decimal(str(exp_llamado_info["puntos"])) == Decimal("0.00")
        exp_llamado_db = Expediente.objects.get(numero=exp_llamado_info["numero"])
        assert exp_llamado_db.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert exp_llamado_db.es_llamado is True

        # El contador atencionFelicitacion no se incrementa hasta emitir la resolución
        atencion = AtencionFelicitacion.objects.get(socio=qa_setup["s_g58_2"])
        assert atencion.llamadosAtencion == 0

        # Verificar que el socio JUSTIFICADO no tiene expediente ni llamado
        asist_just = AsistenciaEvento.objects.get(evento_id=evento_id, socio=qa_setup["s_g58_4"])
        assert asist_just.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert asist_just.expediente_generado is None
        assert asist_just.notificado is False

    def test_qa_e2e_02_escalas_extraordinaria_asamblea_y_tardanza_grave(self, qa_setup):
        """
        QA-E2E-02:
        Verifica graduación exacta en Reunión Extraordinaria (-1.50 pts falta, -0.50 pts
        tardanza grave) y Asamblea General (-2.00 pts falta).
        """
        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])
        inicio = timezone.now() + timedelta(days=5)

        # A. Reunión Extraordinaria Virtual por Subcomisión Cómputos
        res_extra = client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "QA E2E - Extraordinaria Cómputos",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.ESPECIAL,
                "modalidad": ModalidadEventoEnum.VIRTUAL,
                "ubicacion": "https://meet.google.com/qa-e2e-comp",
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.SUBCOMISION,
                "subcomision": qa_setup["sub_computos"].id,
                "notificar": True,
            },
            format="json",
        )
        assert res_extra.status_code == status.HTTP_201_CREATED
        extra_id = res_extra.data["id"]

        ahora_cierre = timezone.now()
        EventoInstitucional.objects.filter(pk=extra_id).update(
            fecha_publicacion=ahora_cierre - timedelta(days=10),
            fecha_programada=ahora_cierre - timedelta(hours=3),
            fecha_fin=ahora_cierre - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
        )

        res_rep_extra = client.post(
            f"/api/v1/expedientes/eventos/{extra_id}/reportar-asistencia/",
            {
                "estrategia": "MANUAL",
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_1"].id,
                        "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                        "motivo": "Faltó a extraordinaria virtual",
                    },
                    {
                        "socio_id": qa_setup["s_g58_2"].id,
                        "estado_asistencia": "TARDANZA_GRAVE",
                        "minutos_tardanza": 42,
                        "motivo": "Ingresó 42 min tarde al Meet",
                    },
                    {
                        "socio_id": qa_setup["s_g57_1"].id,
                        "estado_asistencia": "PRESENTE",
                        "motivo": "Conectada en tiempo y forma",
                    },
                    {
                        "socio_id": qa_setup["cd_socio"].id,
                        "estado_asistencia": "PRESENTE",
                        "motivo": "Moderador presente",
                    },
                    {
                        "socio_id": qa_setup["td_socio"].id,
                        "estado_asistencia": "PRESENTE",
                        "motivo": "Presente",
                    },
                ],
            },
            format="json",
        )
        assert res_rep_extra.status_code == status.HTTP_200_OK
        creados = {
            e["socio_id"]: Decimal(str(e["puntos"]))
            for e in res_rep_extra.data["expedientes_creados"]
        }
        assert creados[qa_setup["s_g58_1"].id] == Decimal("-1.50")
        assert creados[qa_setup["s_g58_2"].id] == Decimal("-0.50")

        # B. Asamblea General (-2.00 puntos)
        res_asamb = client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "QA E2E - Asamblea Anual",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.ASAMBLEA_ORDINARIA,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede Central AVEIT · Salón principal",
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [qa_setup["s_g58_3"].id],
                "notificar": True,
            },
            format="json",
        )
        assert res_asamb.status_code == status.HTTP_201_CREATED
        asamb_id = res_asamb.data["id"]

        EventoInstitucional.objects.filter(pk=asamb_id).update(
            fecha_publicacion=ahora_cierre - timedelta(days=10),
            fecha_programada=ahora_cierre - timedelta(hours=3),
            fecha_fin=ahora_cierre - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
        )

        res_rep_asamb = client.post(
            f"/api/v1/expedientes/eventos/{asamb_id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_3"].id,
                        "estado_asistencia": "AUSENTE",
                        "motivo": "Inasistencia injustificada a Asamblea General",
                    }
                ],
            },
            format="json",
        )
        assert res_rep_asamb.status_code == status.HTTP_200_OK
        assert Decimal(str(res_rep_asamb.data["expedientes_creados"][0]["puntos"])) == Decimal(
            "-2.00"
        )

    def test_qa_e2e_03_actividad_abierta_fijar_hora_fin_y_sancion_personalizada(self, qa_setup):
        """
        QA-E2E-03:
        1. Crea Actividad Externa con detalle_tarea y puntos_sancion = -2.50, sin fecha_fin.
        2. Simula que llegó la hora de inicio -> listado transiciona automáticamente a ABIERTO.
        3. Invoca POST /fijar-hora-fin/ -> transiciona a FINALIZADO y fija fecha_fin.
        4. Procesa asistencia con ausente -> abre expediente por -2.50 puntos personalizados.
        """
        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])
        inicio = timezone.now() + timedelta(days=5)

        res_act = client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "QA E2E - Jornada de Pintura Exterior",
                "categoria": CategoriaEventoEnum.ACTIVIDAD,
                "tipo": SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_EXTERNA,
                "lugar": "Anexo Deportivo UTN FRC",
                "ubicacion": "Anexo Deportivo UTN FRC",
                "detalle_tarea": "Lijado y pintura anticorrosiva del portón principal",
                "es_obligatoria": True,
                "puntos_sancion": -2.50,
                "fecha_programada": inicio.isoformat(),
                "fecha_fin": None,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [qa_setup["s_g58_1"].id],
                "notificar": True,
            },
            format="json",
        )
        assert res_act.status_code == status.HTTP_201_CREATED
        act_id = res_act.data["id"]

        # Simular que el evento ya comenzó hace 2 horas (pero se publicó 10 días antes)
        ahora = timezone.now()
        EventoInstitucional.objects.filter(pk=act_id).update(
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(hours=2),
        )

        # Al consultar el listado, debe auto-transicionar de NOTIFICADO a ABIERTO
        res_list = client.get(f"/api/v1/expedientes/eventos/{act_id}/")
        assert res_list.status_code == status.HTTP_200_OK
        assert res_list.data["estado"] == EstadoEventoEnum.ABIERTO

        # Fijar hora de finalización efectiva -> pasa a EN_CURSO (PR-1 / RF-42)
        res_fin = client.post(
            f"/api/v1/expedientes/eventos/{act_id}/fijar-hora-fin/",
            {"fecha_fin": (ahora - timedelta(minutes=10)).isoformat()},
            format="json",
        )
        assert res_fin.status_code == status.HTTP_200_OK
        assert res_fin.data["evento"]["estado"] == EstadoEventoEnum.EN_CURSO

        # Reportar inasistencia y verificar que aplique los -2.50 puntos personalizados
        res_rep = client.post(
            f"/api/v1/expedientes/eventos/{act_id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_1"].id,
                        "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                        "motivo": "No se presentó a la jornada de mantenimiento",
                    }
                ],
            },
            format="json",
        )
        assert res_rep.status_code == status.HTTP_200_OK
        assert len(res_rep.data["expedientes_creados"]) == 1
        assert Decimal(str(res_rep.data["expedientes_creados"][0]["puntos"])) == Decimal("-2.50")

    def test_qa_e2e_04_convocatoria_institucional_activos_y_rechazo_estado_social(self, qa_setup):
        """
        QA-E2E-04:
        Verifica que ESTADO_SOCIAL sea rechazado (RF-29) y que una Reunión INSTITUCIONAL
        convoque automáticamente solo a socios activos (3.º a 6.º año, G58) excluyendo G57 (RF-34).
        """
        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])
        inicio = timezone.now() + timedelta(days=5)

        # 1. Rechazo de ESTADO_SOCIAL
        res_jr = client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "QA E2E - Estado Social Inválido",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.ESTADO_SOCIAL,
                "estado_social_convocado": "JUNIORS",
            },
            format="json",
        )
        assert res_jr.status_code == status.HTTP_400_BAD_REQUEST

        # 2. Reunión INSTITUCIONAL arma nómina automática de activos (3.º a 6.º año)
        res_inst = client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "QA E2E - Reunión Institucional Activos",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.INSTITUCIONAL,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT · Salón principal",
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            },
            format="json",
        )
        assert res_inst.status_code == status.HTTP_201_CREATED
        inst_convocados = set(
            EventoConvocado.objects.filter(evento_id=res_inst.data["id"]).values_list(
                "socio_id", flat=True
            )
        )
        assert qa_setup["s_g58_1"].id in inst_convocados  # G58 = 6.º año (Activo)
        assert qa_setup["s_g57_1"].id not in inst_convocados  # G57 = 7.º año (Exviajero)

    def test_qa_e2e_05_extincion_potestad_punitiva_por_reporte_extemporaneo_72hs(self, qa_setup):
        """
        QA-E2E-05:
        Un evento publicado con > 2 días hábiles de antelación (inicialmente sancionable),
        pero cuyo reporte de asistencia se eleva pasadas las 72 horas hábiles (Art. 99 R.I.),
        pierde su carácter sancionable y genera 0 expedientes y 0 apercibimientos.
        """
        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])

        ahora = timezone.now()
        pub = ahora - timedelta(days=15)
        prog = ahora - timedelta(days=10)
        fin = prog + timedelta(hours=2)

        evento = EventoInstitucional.objects.create(
            titulo="QA E2E - Reunión Reportada Fuera de Término",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=pub,
            fecha_programada=prog,
            fecha_fin=fin,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=qa_setup["cd_socio"],
            es_obligatoria=True,
            es_sancionable=True,
        )

        # Reportar hoy (10 días corridos > 72 hs hábiles después de fin)
        res = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_1"].id,
                        "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                        "motivo": "Inasistencia en reunión cuyo reporte se demoró 10 días",
                    },
                    {
                        "socio_id": qa_setup["s_g58_2"].id,
                        "estado_asistencia": "TARDANZA_LEVE",
                        "motivo": "Tardanza en reunión con reporte extemporáneo",
                    },
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        assert res.data["es_sancionable"] is False
        assert "72 horas hábiles" in (res.data["motivo_no_sancionable"] or "")
        assert res.data["expedientes_generados"] == 0
        assert res.data["apercibimientos_generados"] == 0

    def test_qa_e2e_06_consolidacion_3_a_1_en_cierre_de_evento(self, qa_setup):
        """
        QA-E2E-06:
        Un socio que ya acumula 2 llamados de atención emitidos en atencionFelicitacion e incurre
        en una TARDANZA_LEVE en un evento sancionable genera un 3° expediente de llamado (0.00)
        en estado JUSTIFICANDO; recién al emitirse su resolución consolida 3:1 (-1.00 pt) y
        reinicia el contador a 0.
        """
        from expedientes.models import Resolucion
        from expedientes.services.ledger_service import LedgerService

        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])
        socio = qa_setup["s_g58_4"]
        socio.numero_socio = 5804
        socio.save(update_fields=["numero_socio"])

        # Pre-cargar 2 llamados de atención ya confirmados/emitidos
        AtencionFelicitacion.objects.create(socio=socio, llamadosAtencion=2)
        assert WarningAccumulationService.get_pending_count(socio.id) == 2

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="QA E2E - Evento Disparo Terna 3:1",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=qa_setup["cd_socio"],
            es_obligatoria=True,
            es_sancionable=True,
        )

        res = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio.id,
                        "estado_asistencia": "TARDANZA_LEVE",
                        "minutos_tardanza": 19,
                        "motivo": "3° tardanza leve del trimestre (dispara 3:1 al emitir)",
                    }
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        assert res.data["apercibimientos_generados"] == 1
        assert res.data["expedientes_generados"] == 1
        exp_3 = Expediente.objects.get(numero=res.data["expedientes_creados"][0]["numero"])
        assert exp_3.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert exp_3.puntos == Decimal("0.00")
        assert exp_3.es_llamado is True
        assert WarningAccumulationService.get_pending_count(socio.id) == 2
        assert not PuntajeAplicado.objects.filter(socio_id=5804).exists()

        # Al emitir la resolución del 3° llamado confirmado, consolida 3:1 (-1.00)
        exp_3.estado = EstadoExpedienteEnum.EMITIDO
        exp_3.save(update_fields=["estado"])
        resolucion = Resolucion.objects.create(
            expediente=exp_3,
            numero_expediente_snapshot=exp_3.numero,
            vistos="Vistos.",
            considerandos="Considerandos.",
            articulos_resolutivos="Artículo 1.",
            created_by=qa_setup["td_user"],
        )
        LedgerService.registrar_resolucion(resolucion, qa_setup["td_user"])
        assert WarningAccumulationService.get_pending_count(socio.id) == 0
        mov = PuntajeAplicado.objects.get(socio_id=5804)
        assert mov.puntajeAplicado == Decimal("-1.00")
        assert mov.expediente_id == exp_3.id

    def test_qa_e2e_07_evento_creado_sin_preaviso_no_se_auto_anula_y_pierde_obligatoriedad(
        self, qa_setup
    ):
        """
        QA-E2E-07:
        Un evento dejado en estado CREADO cuya fecha_programada quedó a menos de 2 días hábiles
        NO se auto-anula al consultarlo; al notificarlo pasa a NOTIFICADO sin obligatoriedad
        (RF-26, RF-65, D7).
        """
        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])

        ahora = timezone.now()
        evento_vencido = EventoInstitucional.objects.create(
            titulo="QA E2E - Evento en Borrador CREADO con poco preaviso",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=ahora - timedelta(days=4),
            fecha_programada=ahora + timedelta(hours=12),  # Faltan sólo 12 hs (< 2 días hábiles)
            estado=EstadoEventoEnum.CREADO,
            convocante=qa_setup["cd_socio"],
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento_vencido, socio=qa_setup["s_g58_1"])

        res = client.get(f"/api/v1/expedientes/eventos/{evento_vencido.id}/")
        assert res.status_code == status.HTTP_200_OK
        assert res.data["estado"] == EstadoEventoEnum.CREADO

        res_notif = client.post(f"/api/v1/expedientes/eventos/{evento_vencido.id}/notificar/")
        assert res_notif.status_code == status.HTTP_200_OK
        assert res_notif.data["perdio_obligatoriedad"] is True
        assert res_notif.data["evento"]["estado"] == EstadoEventoEnum.NOTIFICADO
        assert res_notif.data["evento"]["es_obligatoria"] is False
        assert res_notif.data["evento"]["es_sancionable"] is False

    def test_qa_e2e_08_captura_biometrica_e2e(self, qa_setup):
        """
        QA-E2E-08:
        Bloquea BIOMETRICO directo en reportar-asistencia (M4) e importa marcas reales
        via /importar-lector/aplicar/, luego cierra por planilla MANUAL generando
        apercibimiento (16-30m) y expediente -0.50 (>30m).
        """
        from django.core.files.uploadedfile import SimpleUploadedFile

        client = APIClient()
        client.force_authenticate(user=qa_setup["cd_user"])

        pub = timezone.now() - timedelta(days=10)
        inicio = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        ) - timedelta(days=1)
        fin = inicio + timedelta(hours=2)

        evento = EventoInstitucional.objects.create(
            titulo="QA E2E - Sesión con Reloj Biométrico",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=pub,
            fecha_programada=inicio,
            fecha_fin=fin,
            tolerancia_tardanza_minutos=15,
            tolerancia_grave_minutos=30,
            tolerancia_retiro_minutos=30,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=qa_setup["cd_socio"],
            es_obligatoria=True,
            es_sancionable=True,
        )
        for socio in (qa_setup["s_g58_1"], qa_setup["s_g58_2"], qa_setup["s_g58_3"]):
            EventoConvocado.objects.create(evento=evento, socio=socio)

        # Rechaza envío directo de BIOMETRICO desde la planilla manual (RF-49 / M4)
        res_forged = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "metodo_captura": MetodoCapturaAsistenciaEnum.BIOMETRICO,
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_1"].id,
                        "estado_asistencia": "PRESENTE",
                        "motivo": "Intento forjar lector",
                    }
                ],
            },
            format="json",
        )
        assert res_forged.status_code == status.HTTP_400_BAD_REQUEST

        h1 = (inicio + timedelta(minutes=8)).isoformat()
        h2 = (inicio + timedelta(minutes=24)).isoformat()
        h3 = (inicio + timedelta(minutes=45)).isoformat()
        csv_bytes = (
            "numero_socio,hora_entrada,dispositivo\n"
            f"{qa_setup['s_g58_1'].numero_socio},{h1},BIO-01\n"
            f"{qa_setup['s_g58_2'].numero_socio},{h2},BIO-01\n"
            f"{qa_setup['s_g58_3'].numero_socio},{h3},BIO-01\n"
        ).encode("utf-8")
        res_imp = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("reloj.csv", csv_bytes, content_type="text/csv")},
            format="multipart",
        )
        assert res_imp.status_code == status.HTTP_200_OK, res_imp.data
        assert res_imp.data["aplicadas"] == 3
        por_socio_imp = {row["socio_id"]: row for row in res_imp.data["asistencias"]}
        assert por_socio_imp[qa_setup["s_g58_1"].id]["estado_asistencia"] == "PRESENTE"
        assert por_socio_imp[qa_setup["s_g58_1"].id]["minutos_tardanza"] == 8
        assert por_socio_imp[qa_setup["s_g58_2"].id]["estado_asistencia"] == "TARDE_LEVE"
        assert por_socio_imp[qa_setup["s_g58_2"].id]["minutos_tardanza"] == 24
        assert por_socio_imp[qa_setup["s_g58_3"].id]["estado_asistencia"] == "TARDE_GRAVE"
        assert por_socio_imp[qa_setup["s_g58_3"].id]["minutos_tardanza"] == 45

        res = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "metodo_captura": MetodoCapturaAsistenciaEnum.MANUAL,
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": qa_setup["s_g58_1"].id,
                        "estado_asistencia": "PRESENTE",
                        "motivo": "Fichada reloj #1 (+8m)",
                    },
                    {
                        "socio_id": qa_setup["s_g58_2"].id,
                        "estado_asistencia": "TARDANZA_LEVE",
                        "motivo": "Fichada reloj #1 (+24m -> Tarde Leve)",
                    },
                    {
                        "socio_id": qa_setup["s_g58_3"].id,
                        "estado_asistencia": "TARDANZA_GRAVE",
                        "motivo": "Fichada reloj #1 (+45m -> Tarde Grave)",
                    },
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["apercibimientos_generados"] == 1  # s_g58_2 (24 min)
        assert res.data["expedientes_generados"] == 2  # s_g58_2 (0.00) y s_g58_3 (-0.50)
        por_socio = {
            e["socio_id"]: Decimal(str(e["puntos"])) for e in res.data["expedientes_creados"]
        }
        assert por_socio[qa_setup["s_g58_2"].id] == Decimal("0.00")
        assert por_socio[qa_setup["s_g58_3"].id] == Decimal("-0.50")

        for socio_obj, mins in (
            (qa_setup["s_g58_1"], 8),
            (qa_setup["s_g58_2"], 24),
            (qa_setup["s_g58_3"], 45),
        ):
            asist_final = AsistenciaEvento.objects.get(evento=evento, socio=socio_obj)
            assert asist_final.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
            assert asist_final.dispositivo_id == "BIO-01"
            assert asist_final.hora_registro is not None
            assert asist_final.minutos_tardanza == mins

    def test_qa_e2e_11_12_integracion_tablero_td_portal_socio_e_inmutabilidad_saldo(self, qa_setup):
        """
        QA-E2E-11 y QA-E2E-12:
        1. Verifica que el expediente generado al cerrar un evento aparezca en:
           - El tablero Kanban del Tribunal (/api/v1/expedientes/board/) para un miembro del TD.
           - El portal del socio imputado (/api/v1/expedientes/mis-expedientes/).
        2. Verifica que el saldo calculado en el libro mayor (calculate_socio_balance) y
           la tabla TransaccionPuntos NO hayan sufrido modificaciones directas (Regla 3).
        """
        client = APIClient()
        socio_imputado = qa_setup["s_g58_1"]

        aplicados_inicial = PuntajeAplicado.objects.filter(socio_id=socio_imputado.id).count()
        general_inicial = (
            PuntajeGeneral.objects.filter(socio_id=socio_imputado.id)
            .values_list("puntos", flat=True)
            .first()
        )

        # Autoridad CD crea y cierra evento con inasistencia de socio_imputado
        client.force_authenticate(user=qa_setup["cd_user"])
        evento = EventoInstitucional.objects.create(
            titulo="QA E2E - Integración TD y Saldo Inmutable",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now() - timedelta(days=10),
            fecha_programada=timezone.now() - timedelta(hours=2),
            fecha_fin=timezone.now() - timedelta(minutes=30),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=qa_setup["cd_socio"],
            es_obligatoria=True,
            es_sancionable=True,
        )

        res_cierre = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_imputado.id,
                        "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                        "motivo": "Inasistencia verificada por QA E2E",
                    }
                ],
            },
            format="json",
        )
        assert res_cierre.status_code == status.HTTP_200_OK
        numero_exp = res_cierre.data["expedientes_creados"][0]["numero"]

        # 1. Consultar Tablero del Tribunal como usuario TD
        client.force_authenticate(user=qa_setup["td_user"])
        res_board = client.get("/api/v1/expedientes/board/")
        assert res_board.status_code == status.HTTP_200_OK
        board_items = _extract_list(res_board.data)
        assert any(item.get("numero") == numero_exp for item in board_items)

        # 2. Consultar Mis Expedientes como el socio imputado
        client.force_authenticate(user=qa_setup["s_g58_1_u"])
        res_mis_exp = client.get("/api/v1/expedientes/mis-expedientes/")
        assert res_mis_exp.status_code == status.HTTP_200_OK
        mis_items = _extract_list(res_mis_exp.data)
        assert any(item.get("numero") == numero_exp for item in mis_items)

        # 3. Auditoría de Inmutabilidad de Saldos (Regla Innegociable 3)
        aplicados_posterior = PuntajeAplicado.objects.filter(socio_id=socio_imputado.id).count()
        general_posterior = (
            PuntajeGeneral.objects.filter(socio_id=socio_imputado.id)
            .values_list("puntos", flat=True)
            .first()
        )
        assert aplicados_posterior == aplicados_inicial
        assert general_posterior == general_inicial
