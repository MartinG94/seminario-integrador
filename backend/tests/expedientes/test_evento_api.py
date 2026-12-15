"""Suite Integral de Pruebas de Integración para API REST de Eventos Institucionales,
Asistencias y Libro Mayor de Apercibimientos (TS3-06.9 a TS3-06.11 / SCRUM-50 / S3-06).

Cubre:
- CA1 / CA2: Sancionabilidad (2 días hábiles) e inhibición en extemporáneas (201).
- CA3: Graduación exacta en escala Decimal (1.5 extraordinaria, 1.0 ordinaria, 0.5 leve).
- CA4: Acumulación de apercibimientos en libro mayor y aislamiento RBAC por socio.
- CA5: Cero UPDATE manual de saldos en MySQL; expedientes generados en estado CREADO.
- CA7: Despacho automático de notificaciones por correo al Outbox con clave de idempotencia.
- CA8: Campos obligatorios y fecha_fin estrictamente opcional (None).
- CA9: Coherencia formal entre categorías (REUNION vs ACTIVIDAD) y subtipos condicionados.
- CA10: Modalidades (SEDE, EXTERNA, VIRTUAL) y obligatoriedad de motivo circunstanciado.
- RBAC: CD, TD y Autoridad de Subcomisión crean/editan;
  Socios ordinarios, Revisores y Admin son rechazados (403).
"""

from datetime import datetime, timedelta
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
    MetodoCapturaAsistenciaEnum,
    ModalidadEventoEnum,
    ModoConvocatoriaEnum,
    SubtipoActividadEnum,
    SubtipoReunionEnum,
)
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from notifications.models import EmailOutbox
from socios.models import Role, Socio, Subcomision

User = get_user_model()


def _extract_results(data):
    """Extrae la lista de resultados tolerando respuestas paginadas o no paginadas."""
    if isinstance(data, dict) and "results" in data:
        return data["results"]
    return data


def _inicio_con_preaviso(ahora: datetime) -> datetime:
    """Devuelve un inicio que cumple el preaviso de 2 días hábiles (RF-26) en cualquier día."""
    return MeetingComplianceService.calculate_notice_deadline(ahora) + timedelta(days=1)


@pytest.fixture
def subcomision_computos(db):
    sub, _ = Subcomision.objects.get_or_create(name="Cómputos")
    return sub


@pytest.fixture
def cd_user(db, subcomision_computos):
    user, _ = User.objects.get_or_create(
        username="cd_autoridad",
        defaults={"email": "cd@aveit.org.ar"},
    )
    user.set_password("secure_password_2026")
    user.save()
    socio, _ = Socio.objects.get_or_create(
        user=user,
        defaults={
            "first_name": "Carla",
            "last_name": "Directiva",
            "legajo": "CD-100",
            "email": "cd@aveit.org.ar",
            "subcomision": subcomision_computos,
            "social_year": 5,
            "role": Role.CD,
            "is_enabled": True,
        },
    )
    return user


@pytest.fixture
def td_user(db, subcomision_computos):
    user, _ = User.objects.get_or_create(
        username="td_miembro",
        defaults={"email": "td@aveit.org.ar"},
    )
    user.set_password("secure_password_2026")
    user.save()
    socio, _ = Socio.objects.get_or_create(
        user=user,
        defaults={
            "first_name": "Tomas",
            "last_name": "Disciplinario",
            "legajo": "TD-200",
            "email": "td@aveit.org.ar",
            "subcomision": subcomision_computos,
            "social_year": 5,
            "role": Role.TD,
            "is_enabled": True,
        },
    )
    return user


@pytest.fixture
def autoridad_sc_user(db, subcomision_computos):
    user, _ = User.objects.get_or_create(
        username="autoridad_sc_lider",
        defaults={"email": "autoridad_sc@aveit.org.ar"},
    )
    user.set_password("secure_password_2026")
    user.save()
    socio, _ = Socio.objects.get_or_create(
        user=user,
        defaults={
            "first_name": "Florencia",
            "last_name": "Autoridad",
            "legajo": "AUT-300",
            "email": "autoridad_sc@aveit.org.ar",
            "subcomision": subcomision_computos,
            "social_year": 4,
            "role": Role.AUTORIDAD_SC,
            "is_enabled": True,
        },
    )
    return user


@pytest.fixture
def socio_user_1(db, subcomision_computos):
    user, _ = User.objects.get_or_create(
        username="socio_martin",
        defaults={"email": "martin@aveit.org.ar"},
    )
    user.set_password("secure_password_2026")
    user.save()
    socio, _ = Socio.objects.get_or_create(
        user=user,
        defaults={
            "first_name": "Martin",
            "last_name": "Guillen",
            "legajo": "SOC-101",
            "email": "martin@aveit.org.ar",
            "subcomision": subcomision_computos,
            "social_year": 3,  # G58
            "role": Role.SOCIO,
            "is_enabled": True,
        },
    )
    return user


@pytest.fixture
def socio_user_2(db, subcomision_computos):
    user, _ = User.objects.get_or_create(
        username="socio_lucas",
        defaults={"email": "lucas@aveit.org.ar"},
    )
    user.set_password("secure_password_2026")
    user.save()
    socio, _ = Socio.objects.get_or_create(
        user=user,
        defaults={
            "first_name": "Lucas",
            "last_name": "Gomez",
            "legajo": "SOC-102",
            "email": "lucas@aveit.org.ar",
            "subcomision": subcomision_computos,
            "social_year": 3,  # G58
            "role": Role.SOCIO,
            "is_enabled": True,
        },
    )
    return user


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestEventoInstitucionalAPI:
    """Pruebas funcionales de los endpoints de Eventos Institucionales."""

    def test_crear_reunion_exitosa_cd_con_fecha_fin_opcional_y_outbox(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        """Creación por CD con fecha_fin=None, cálculo sancionable y outbox (CA1, CA7, CA8)."""
        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()
        inicio = ahora + timedelta(days=5)  # Holgadamente > 2 días hábiles

        payload = {
            "titulo": "Reunión Plenaria Ordinaria",
            "descripcion": "Tratamiento de presupuesto y planificación cuatrimestral",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Sala de reuniones",
            "fecha_programada": inicio.isoformat(),
            "fecha_fin": None,  # Estrictamente opcional (CA8)
            "es_obligatoria": True,
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": [socio_user_1.socio.id, socio_user_2.socio.id],
            "notificar": True,
        }

        response = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.data
        data = response.data

        assert data["titulo"] == "Reunión Plenaria Ordinaria"
        assert data["categoria"] == CategoriaEventoEnum.REUNION
        assert data["tipo"] == SubtipoReunionEnum.DE_SUBCOMISION
        assert data["fecha_fin"] is None
        assert data["es_sancionable"] is True
        assert data["motivo_no_sancionable"] is None
        assert data["total_convocados"] == 2
        assert Decimal(str(data["puntos_sancion"])) == Decimal("-1.00")

        # Comprobar nómina en EventoConvocado sin pre-crear filas AUSENTE en AsistenciaEvento (I4)
        from expedientes.models import EventoConvocado

        evento_id = data["id"]
        assert EventoConvocado.objects.filter(evento_id=evento_id).count() == 2
        assert AsistenciaEvento.objects.filter(evento_id=evento_id).count() == 0

        # Comprobar encolado transaccional en EmailOutbox (CA7)
        outbox_items = EmailOutbox.objects.filter(
            idempotency_key__startswith=f"meeting_notice_{evento_id}_"
        )
        assert outbox_items.count() == 2
        emails_destino = [
            item.to[0] if isinstance(item.to, list) else item.to for item in outbox_items
        ]
        assert "martin@aveit.org.ar" in emails_destino
        assert "lucas@aveit.org.ar" in emails_destino

    def test_permisos_rbac_creacion_eventos(
        self, api_client, cd_user, td_user, autoridad_sc_user, socio_user_1
    ):
        """Autoridades (CD, TD, Autoridad SC) pueden crear y socios son rechazados con 403."""
        ahora = timezone.now()
        inicio = _inicio_con_preaviso(ahora)
        payload = {
            "titulo": "Reunión de Prueba RBAC",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Sala de reuniones",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": [socio_user_1.socio.id],
        }

        # 1. Anónimo -> 401
        res_anon = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_anon.status_code == status.HTTP_401_UNAUTHORIZED

        # 2. Socio ordinario -> 403 Forbidden
        api_client.force_authenticate(user=socio_user_1)
        res_socio = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_socio.status_code == status.HTTP_403_FORBIDDEN

        # 3. CD -> 201 Created
        api_client.force_authenticate(user=cd_user)
        res_cd = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_cd.status_code == status.HTTP_201_CREATED

        # 4. TD -> 201 Created
        api_client.force_authenticate(user=td_user)
        payload["titulo"] = "Reunión convocada por TD"
        res_td = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_td.status_code == status.HTTP_201_CREATED

        # 5. Autoridad de Subcomisión -> 201 Created
        api_client.force_authenticate(user=autoridad_sc_user)
        payload["titulo"] = "Reunión convocada por Autoridad SC"
        res_fisc = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_fisc.status_code == status.HTTP_201_CREATED

    def test_rf1_admin_y_autoridad_sc_acceden_y_revisores_reciben_403(self, api_client, make_socio):
        """RF-1 (P5 del PO, 17/11): ADMIN y AUTORIDAD_SC gestionan eventos; REVISORES no."""
        casos = {
            Role.ADMIN: status.HTTP_200_OK,
            Role.AUTORIDAD_SC: status.HTTP_200_OK,
            Role.REVISORES: status.HTTP_403_FORBIDDEN,
        }
        for indice, (rol, esperado) in enumerate(casos.items()):
            socio = make_socio(legajo=f"7301{indice}", role=rol)
            api_client.force_authenticate(user=socio.user)
            res = api_client.get("/api/v1/expedientes/eventos/")
            assert res.status_code == esperado, rol

    def test_socio_ordinario_no_puede_consultar_eventos_gestion(
        self, api_client, cd_user, socio_user_1
    ):
        """RF-2: Un socio ordinario recibe 403 en /eventos/ y /eventos/{id}/."""
        evento = EventoInstitucional.objects.create(
            titulo="Asamblea General Ordinaria",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ASAMBLEA_ORDINARIA,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=10),
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )

        api_client.force_authenticate(user=socio_user_1)
        res_list = api_client.get("/api/v1/expedientes/eventos/")
        assert res_list.status_code == status.HTTP_403_FORBIDDEN

        res_detail = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/")
        assert res_detail.status_code == status.HTTP_403_FORBIDDEN

    def test_validacion_coherencia_categoria_tipo(self, api_client, cd_user):
        """Verifica rechazo 400 ante incoherencia entre categoría y tipo (CA9)."""
        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()
        inicio = _inicio_con_preaviso(ahora)

        # REUNION con tipo de ACTIVIDAD (MANTENIMIENTO)
        payload_incoherente = {
            "titulo": "Reunión Invalida",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
        }
        res = api_client.post("/api/v1/expedientes/eventos/", payload_incoherente, format="json")
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "tipo" in res.data

        # ACTIVIDAD con tipo de REUNION (ORDINARIA)
        payload_incoherente_2 = {
            "titulo": "Actividad Invalida",
            "categoria": CategoriaEventoEnum.ACTIVIDAD,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
        }
        res2 = api_client.post("/api/v1/expedientes/eventos/", payload_incoherente_2, format="json")
        assert res2.status_code == status.HTTP_400_BAD_REQUEST
        assert "tipo" in res2.data

    def test_validacion_fecha_fin_anterior_a_programada(self, api_client, cd_user):
        """Verifica rechazo 400 si fecha_fin es anterior a fecha_programada (CA8)."""
        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()
        inicio = _inicio_con_preaviso(ahora)
        fin_invalida = inicio - timedelta(hours=2)

        payload = {
            "titulo": "Reunión Cronología Inválida",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "fecha_fin": fin_invalida.isoformat(),
        }
        res = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "fecha_fin" in res.data

    def test_validacion_modalidad_ubicacion_requerida(self, api_client, cd_user, socio_user_1):
        """Verifica lugar obligatorio en presenciales y enlace https:// en VIRTUAL (RF-19/22)."""
        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()
        inicio = _inicio_con_preaviso(ahora)

        # EXTERNA sin ubicacion ni lugar -> 400
        payload_ext = {
            "titulo": "Jornada en Predio",
            "categoria": CategoriaEventoEnum.ACTIVIDAD,
            "tipo": SubtipoActividadEnum.OTRA_ACTIVIDAD,
            "detalle_tarea": "Ordenamiento general de depósito",
            "modalidad": ModalidadEventoEnum.PRESENCIAL_EXTERNA,
            "ubicacion": "",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "socios_ids": [socio_user_1.socio.id],
        }
        res_ext = api_client.post("/api/v1/expedientes/eventos/", payload_ext, format="json")
        assert res_ext.status_code == status.HTTP_400_BAD_REQUEST
        assert "ubicacion" in res_ext.data
        assert "lugar" in res_ext.data

        # PRESENCIAL_SEDE sin lugar -> 400 (no precarga "Sede Central AVEIT", RF-19)
        res_sede = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Sin Lugar",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res_sede.status_code == status.HTTP_400_BAD_REQUEST
        assert "lugar" in res_sede.data

        # VIRTUAL sin enlace https:// -> 400
        payload_virt = {
            "titulo": "Reunión Virtual",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.VIRTUAL,
            "ubicacion": "http://insecure.example.com/meet",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "socios_ids": [socio_user_1.socio.id],
        }
        res_virt = api_client.post("/api/v1/expedientes/eventos/", payload_virt, format="json")
        assert res_virt.status_code == status.HTTP_400_BAD_REQUEST
        assert "ubicacion" in res_virt.data

        # VIRTUAL con enlace https:// válido -> 201
        payload_virt["ubicacion"] = "https://meet.google.com/aveit-td-2026"
        res_virt_ok = api_client.post("/api/v1/expedientes/eventos/", payload_virt, format="json")
        assert res_virt_ok.status_code == status.HTTP_201_CREATED
        assert res_virt_ok.data["ubicacion"] == "https://meet.google.com/aveit-td-2026"
        assert res_virt_ok.data["lugar"] == ""

    def test_convocatoria_con_menos_de_2_dias_habiles_resulta_no_sancionable(
        self, api_client, cd_user, socio_user_1
    ):
        """Con < 2 días hábiles rechaza es_obligatoria=True y acepta False (RF-26)."""
        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()
        inicio_inmediato = ahora + timedelta(hours=3)  # Muy poco preaviso

        payload = {
            "titulo": "Reunión de Emergencia",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.ESPECIAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Aula Magna",
            "es_obligatoria": True,
            "fecha_programada": inicio_inmediato.isoformat(),
            "socios_ids": [socio_user_1.socio.id],
        }
        res_bad = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST

        payload["es_obligatoria"] = False
        res = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        assert res.data["es_obligatoria"] is False
        assert res.data["es_sancionable"] is False
        assert "2 días hábiles" in res.data["motivo_no_sancionable"]

    def test_filtros_y_busqueda_eventos(self, api_client, cd_user):
        """Verifica filtros por categoría, modalidad, estado y búsqueda textual."""
        EventoInstitucional.objects.create(
            titulo="Mantenimiento Sede Norte",
            categoria=CategoriaEventoEnum.ACTIVIDAD,
            tipo=SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_EXTERNA,
            ubicacion="Sede Norte",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=6),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.PROGRAMADA,
            es_sancionable=True,
        )
        EventoInstitucional.objects.create(
            titulo="Reunión Extraordinaria Virtual",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            modalidad=ModalidadEventoEnum.VIRTUAL,
            ubicacion="https://meet.google.com/xyz",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=7),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.PROGRAMADA,
            es_sancionable=False,
        )

        api_client.force_authenticate(user=cd_user)

        # Filtro categoría
        res_cat = api_client.get("/api/v1/expedientes/eventos/?categoria=ACTIVIDAD")
        assert res_cat.status_code == status.HTTP_200_OK
        data_cat = _extract_results(res_cat.data)
        assert all(e["categoria"] == CategoriaEventoEnum.ACTIVIDAD for e in data_cat)

        # Filtro modalidad
        res_mod = api_client.get("/api/v1/expedientes/eventos/?modalidad=VIRTUAL")
        assert res_mod.status_code == status.HTTP_200_OK
        data_mod = _extract_results(res_mod.data)
        assert any(e["modalidad"] == ModalidadEventoEnum.VIRTUAL for e in data_mod)

        # Filtro sancionable
        res_sanc = api_client.get("/api/v1/expedientes/eventos/?es_sancionable=false")
        assert res_sanc.status_code == status.HTTP_200_OK
        data_sanc = _extract_results(res_sanc.data)
        assert any(e["es_sancionable"] is False for e in data_sanc)

        # Búsqueda textual
        res_search = api_client.get("/api/v1/expedientes/eventos/?search=Norte")
        assert res_search.status_code == status.HTTP_200_OK
        data_search = _extract_results(res_search.data)
        assert len(data_search) == 1
        assert "Norte" in data_search[0]["titulo"]


@pytest.mark.django_db
class TestAsistenciasYSancionesAPI:
    """Pruebas funcionales de endpoints de asistencias, escala y motivo circunstanciado."""

    def test_reportar_asistencia_motivo_circunstanciado_obligatorio(
        self, api_client, cd_user, socio_user_1
    ):
        """Rechazo 400 si el motivo circunstanciado de algún convocado está en blanco (CA10)."""
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Ordinaria",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=5),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.NOTIFICADO,
            es_sancionable=True,
        )

        api_client.force_authenticate(user=cd_user)
        payload_sin_motivo = {
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": "   ",  # En blanco
                }
            ]
        }
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            payload_sin_motivo,
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "asistencias" in res.data

    def test_reportar_asistencia_escala_1_5_puntos_reunion_extraordinaria(
        self, api_client, cd_user, socio_user_1
    ):
        """
        Verifica que la inasistencia injustificada a una reunión extraordinaria genere
        un expediente por -1.50 puntos (CA3) sin alterar manualmente el saldo en MySQL (CA5).
        """
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Extraordinaria de Presupuesto",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_sancionable=True,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Convocado",
        )

        api_client.force_authenticate(user=cd_user)
        payload = {
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": (
                        "Falta injustificada sin preaviso ni justificación acreditada (Art. 85.b)."
                    ),
                }
            ],
            "cerrar_evento": True,
        }

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            payload,
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        data = res.data

        assert data["es_sancionable"] is True
        assert len(data["expedientes_creados"]) == 1
        exp_info = data["expedientes_creados"][0]
        assert exp_info["socio_id"] == socio_user_1.socio.id
        assert Decimal(str(exp_info["puntos"])) == Decimal("-1.50")

        # Comprobar que el expediente transicionó a JUSTIFICANDO tras notificación automática
        from expedientes.models import Expediente

        expediente = Expediente.objects.get(numero=exp_info["numero"])
        assert expediente.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert expediente.plazo_inicio_at is not None
        assert expediente.plazo_limite_at is not None
        assert expediente.puntos == Decimal("-1.50")

        # Regla 3 / CA5: Comprobar que el saldo del socio permanece inalterado
        socio_actualizado = Socio.objects.get(pk=socio_user_1.socio.id)
        # El saldo no se altera directamente con UPDATE en la emisión
        assert getattr(socio_actualizado, "saldo", Decimal("0.00")) == Decimal("0.00")

    def test_reportar_asistencia_evento_no_sancionable_no_crea_expedientes(
        self, api_client, cd_user, socio_user_1
    ):
        """Evento NO_SANCIONABLE registra la asistencia pero inhiba expedientes (CA2)."""
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Extemporánea",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(hours=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_sancionable=False,
            motivo_no_sancionable="Convocatoria sin preaviso",
        )

        api_client.force_authenticate(user=cd_user)
        payload = {
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": "Falta a reunión extemporánea.",
                }
            ]
        }
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            payload,
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        data = res.data

        assert data["es_sancionable"] is False
        assert len(data["expedientes_creados"]) == 0
        assert len(data["apercibimientos_creados"]) == 0

        # La asistencia fue persistida para fines informativos
        asistencia = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asistencia.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert asistencia.expediente_generado is None

    def test_action_asistencias_get_y_post(self, api_client, cd_user, socio_user_1):
        """Verifica action /api/v1/expedientes/eventos/{id}/asistencias/ para GET y POST."""
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Ordinaria de Cómputos",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now() - timedelta(days=4),
            fecha_programada=timezone.now() + timedelta(days=2),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.NOTIFICADO,
            es_sancionable=True,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Convocado inicial",
        )

        api_client.force_authenticate(user=cd_user)

        # 1. GET asistencias
        res_get = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_get.status_code == status.HTTP_200_OK
        assert len(res_get.data) == 1
        assert res_get.data[0]["socio_id"] == socio_user_1.socio.id

        # 2. POST asistencias para marcar Presente (guardado parcial)
        payload_update = {
            "cerrar_evento": False,
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                    "motivo": "Presente puntualmente en sala.",
                }
            ],
        }
        res_post = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            payload_update,
            format="json",
        )
        assert res_post.status_code == status.HTTP_200_OK

        asistencia = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asistencia.estado_asistencia == EstadoAsistenciaEventoEnum.PRESENTE
        assert asistencia.motivo == "Presente puntualmente en sala."

    def test_action_procesar_asistencias(self, api_client, cd_user, socio_user_1):
        """Verifica action /api/v1/expedientes/eventos/{id}/procesar-asistencias/."""
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Jornada Operativa",
            categoria=CategoriaEventoEnum.ACTIVIDAD,
            tipo=SubtipoActividadEnum.LIMPIEZA_GENERAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_sancionable=True,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Ausencia a voluntariado sin aviso",
        )

        api_client.force_authenticate(user=cd_user)
        res_proc = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
            {},
            format="json",
        )
        assert res_proc.status_code == status.HTTP_200_OK
        assert res_proc.data["es_sancionable"] is True
        assert len(res_proc.data["expedientes_creados"]) == 1


@pytest.mark.django_db
class TestRegistroApercibimientosAPI:
    """Pruebas del libro de llamados de atención y control de acceso (CA4)."""

    def test_socio_no_puede_consultar_apercibimientos_de_otro_socio(
        self, api_client, socio_user_1, socio_user_2
    ):
        """Verifica que un socio ordinario reciba 403 al consultar apercibimientos ajenos."""
        AtencionFelicitacion.objects.create(
            socio=socio_user_2.socio,
            llamadosAtencion=1,
        )

        api_client.force_authenticate(user=socio_user_1)
        res = api_client.get(f"/api/v1/expedientes/socios/{socio_user_2.socio.id}/apercibimientos/")
        assert res.status_code == status.HTTP_403_FORBIDDEN

    def test_socio_consulta_propios_apercibimientos(self, api_client, socio_user_1):
        """Verifica que un socio pueda consultar su propio registro de llamados de atención."""
        AtencionFelicitacion.objects.create(
            socio=socio_user_1.socio,
            llamadosAtencion=1,
        )

        api_client.force_authenticate(user=socio_user_1)
        res = api_client.get(f"/api/v1/expedientes/socios/{socio_user_1.socio.id}/apercibimientos/")
        assert res.status_code == status.HTTP_200_OK
        assert len(res.data) == 1
        assert res.data[0]["socio_id"] == socio_user_1.socio.id
        assert res.data[0]["llamadosAtencion"] == 1

    def test_autoridades_consultan_apercibimientos_de_cualquier_socio(
        self, api_client, cd_user, td_user, socio_user_1
    ):
        """Verifica que CD y TD puedan consultar el libro de llamados de cualquier socio."""
        AtencionFelicitacion.objects.create(
            socio=socio_user_1.socio,
            llamadosAtencion=1,
        )

        # CD
        api_client.force_authenticate(user=cd_user)
        res_cd = api_client.get(
            f"/api/v1/expedientes/socios/{socio_user_1.socio.id}/apercibimientos/"
        )
        assert res_cd.status_code == status.HTTP_200_OK
        assert len(res_cd.data) == 1

        # TD
        api_client.force_authenticate(user=td_user)
        res_td = api_client.get(
            f"/api/v1/expedientes/socios/{socio_user_1.socio.id}/apercibimientos/"
        )
        assert res_td.status_code == status.HTTP_200_OK
        assert len(res_td.data) == 1

    def test_viewset_apercibimientos_filtrado_por_socio(self, api_client, cd_user, socio_user_1):
        """Verifica filtros de socio en /api/v1/expedientes/apercibimientos/."""
        AtencionFelicitacion.objects.create(
            socio=socio_user_1.socio,
            llamadosAtencion=2,
            felicitaciones=1,
        )

        api_client.force_authenticate(user=cd_user)
        res = api_client.get(
            f"/api/v1/expedientes/apercibimientos/?socio_id={socio_user_1.socio.id}"
        )
        assert res.status_code == status.HTTP_200_OK
        data = _extract_results(res.data)
        assert len(data) == 1
        assert data[0]["llamadosAtencion"] == 2
        assert data[0]["felicitaciones"] == 1

    def test_notificar_evento_transiciona_estado_y_despacha_correos(
        self, api_client, cd_user, socio_user_1
    ):
        """Un evento en estado CREADO se notifica vía /notificar/, transicionando a NOTIFICADO."""
        api_client.force_authenticate(user=cd_user)
        inicio = timezone.now() + timedelta(days=5)
        payload = {
            "titulo": "Asamblea Extraordinaria",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.ESPECIAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Salón principal",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": [socio_user_1.socio.id],
            "notificar": False,
        }
        res = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        evento_id = res.data["id"]
        assert res.data["estado"] == EstadoEventoEnum.CREADO

        # Notificar mediante acción
        res_notif = api_client.post(f"/api/v1/expedientes/eventos/{evento_id}/notificar/")
        assert res_notif.status_code == status.HTTP_200_OK
        assert res_notif.data["evento"]["estado"] == EstadoEventoEnum.NOTIFICADO

        # Verificar outbox
        outbox = EmailOutbox.objects.filter(
            idempotency_key__startswith=f"meeting_notice_{evento_id}_"
        )
        assert outbox.count() == 1

    def test_anular_evento_notificado_despacha_aviso_cancelacion(
        self, api_client, cd_user, socio_user_1
    ):
        """Anulación de evento notificado despacha aviso formal con disculpas y motivo."""
        api_client.force_authenticate(user=cd_user)
        inicio = timezone.now() + timedelta(days=5)
        evento = EventoInstitucional.objects.create(
            titulo="Jornada Suspendida",
            categoria=CategoriaEventoEnum.ACTIVIDAD,
            tipo=SubtipoActividadEnum.OTRA_ACTIVIDAD,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now(),
            fecha_programada=inicio,
            estado=EstadoEventoEnum.NOTIFICADO,
            detalle_tarea="Limpieza y ordenamiento",
            convocante=cd_user.socio,
            es_sancionable=True,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Convocado",
        )

        res_anular = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/anular/",
            {"motivo": "Inclemencias climáticas severas"},
            format="json",
        )
        assert res_anular.status_code == status.HTTP_200_OK
        assert res_anular.data["evento"]["estado"] == EstadoEventoEnum.ANULADO
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoEnum.ANULADO
        assert evento.motivo_cancelacion == "Inclemencias climáticas severas"

        # Verificar correo de disculpas/cancelación en outbox
        cancel_emails = EmailOutbox.objects.filter(
            idempotency_key__startswith=f"meeting_cancellation_{evento.id}_"
        )
        assert cancel_emails.count() == 1
        assert "Cancelación de Convocatoria" in cancel_emails.first().subject
        assert "disculpas" in (cancel_emails.first().body_html or "").lower()

    def test_fijar_hora_fin_evento_abierto(self, api_client, cd_user, socio_user_1, socio_user_2):
        """Fijar hora fin pasa ABIERTO -> EN_CURSO (PR-1), valida rango y recalcula BIOMETRICO."""
        api_client.force_authenticate(user=cd_user)
        inicio = timezone.now() - timedelta(hours=3)
        evento = EventoInstitucional.objects.create(
            titulo="Reunión sin hora fin",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=timezone.now() - timedelta(days=5),
            fecha_programada=inicio,
            fecha_fin=None,
            tolerancia_tardanza_minutos=15,
            tolerancia_grave_minutos=30,
            estado=EstadoEventoEnum.ABIERTO,
            convocante=cd_user.socio,
        )
        # Socio 1: fichó entrada a horario y salió 40 min antes de fin -> pasa a RETIRO_GRAVE
        a1 = AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            hora_registro=inicio + timedelta(minutes=2),
            hora_salida=inicio + timedelta(hours=2) - timedelta(minutes=40),
        )
        # Socio 2: fichó con el lector pero ya fue pasado manualmente a JUSTIFICADO -> se preserva
        a2 = AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            hora_registro=inicio + timedelta(minutes=2),
            hora_salida=inicio + timedelta(hours=2) - timedelta(minutes=40),
            motivo="Se retiró por parcial",
        )

        # Rechaza fin <= inicio y fin > ahora
        res_before = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/fijar-hora-fin/",
            {"fecha_fin": (inicio - timedelta(minutes=5)).isoformat()},
            format="json",
        )
        assert res_before.status_code == status.HTTP_400_BAD_REQUEST

        res_future = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/fijar-hora-fin/",
            {"fecha_fin": (timezone.now() + timedelta(hours=1)).isoformat()},
            format="json",
        )
        assert res_future.status_code == status.HTTP_400_BAD_REQUEST

        hora_fin = (inicio + timedelta(hours=2)).isoformat()
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/fijar-hora-fin/",
            {"fecha_fin": hora_fin},
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        assert res.data["evento"]["estado"] == EstadoEventoEnum.EN_CURSO
        assert res.data["evento"]["fecha_fin"] is not None
        assert res.data["recalculos_aplicados"] == 1

        a1.refresh_from_db()
        a2.refresh_from_db()
        assert a1.estado_asistencia == EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE
        assert a2.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO

    def test_anular_exige_motivo_minimo_5_caracteres(self, api_client, cd_user):
        """TS5-86.12 / R3-001: POST /anular/ rechaza motivo vacío o < 5 caracteres."""
        api_client.force_authenticate(user=cd_user)
        evento = EventoInstitucional.objects.create(
            titulo="Evento para probar anulación",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=5),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
        )
        for bad_motivo in ("", "   ", "abc", "1234"):
            res_bad = api_client.post(
                f"/api/v1/expedientes/eventos/{evento.id}/anular/",
                {"motivo": bad_motivo},
                format="json",
            )
            assert res_bad.status_code == status.HTTP_400_BAD_REQUEST
            assert "motivo" in res_bad.data

    def test_crear_actividad_con_sancion_personalizada_y_detalle_tarea(
        self, api_client, cd_user, socio_user_1
    ):
        """Actividad exige detalle_tarea y permite puntaje de sanción configurable."""
        api_client.force_authenticate(user=cd_user)
        inicio = timezone.now() + timedelta(days=5)

        # 1. Sin detalle_tarea -> 400
        bad_payload = {
            "titulo": "Actividad Sin Detalle",
            "categoria": CategoriaEventoEnum.ACTIVIDAD,
            "tipo": SubtipoActividadEnum.LIMPIEZA_GENERAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": [socio_user_1.socio.id],
        }
        res_bad = api_client.post("/api/v1/expedientes/eventos/", bad_payload, format="json")
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST
        assert "detalle_tarea" in res_bad.data

        # 2. Con detalle_tarea y sanción personalizada
        good_payload = {
            "titulo": "Pintura de Fachada",
            "categoria": CategoriaEventoEnum.ACTIVIDAD,
            "tipo": SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Frente",
            "es_obligatoria": True,
            "fecha_programada": inicio.isoformat(),
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "detalle_tarea": "Pintar frente de la sede y reparar rejas",
            "puntos_sancion": -2.5,
            "socios_ids": [socio_user_1.socio.id],
        }
        res_good = api_client.post("/api/v1/expedientes/eventos/", good_payload, format="json")
        assert res_good.status_code == status.HTTP_201_CREATED
        assert Decimal(str(res_good.data["puntos_sancion"])) == Decimal("-2.50")
        assert res_good.data["detalle_tarea"] == "Pintar frente de la sede y reparar rejas"

    def test_convocatoria_rechaza_estado_social_y_soporta_vista_previa_y_editar_convocados(
        self, api_client, cd_user, make_legacy_socio
    ):
        """Rechaza ESTADO_SOCIAL (RF-29), previsualiza grupos (RF-35) y quita en CREADO (RF-36)."""
        api_client.force_authenticate(user=cd_user)
        s_g58 = make_legacy_socio(nro_socio=7101, social_year=6, grupo=58)
        s_g59 = make_legacy_socio(nro_socio=7102, social_year=5, grupo=59)

        inicio = timezone.now() + timedelta(days=5)
        res_bad = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Estado Social Inválida",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.ESTADO_SOCIAL,
                "estado_social_convocado": "JUNIORS",
            },
            format="json",
        )
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST

        # Vista previa por grupos con exclusión
        res_preview = api_client.post(
            "/api/v1/expedientes/eventos/vista-previa-convocados/",
            {
                "modo_convocatoria": ModoConvocatoriaEnum.GRUPO,
                "grupo_convocado": "58, G59",
                "excluidos_ids": [s_g59.id],
            },
            format="json",
        )
        assert res_preview.status_code == status.HTTP_200_OK
        assert res_preview.data["total"] == 1
        assert res_preview.data["convocados"][0]["socio_id"] == s_g58.id
        assert res_preview.data["convocados"][0]["grupo"] == "G58"

        # Grupo inexistente devuelve 400 sin fallback masivo
        res_err = api_client.post(
            "/api/v1/expedientes/eventos/vista-previa-convocados/",
            {"modo_convocatoria": ModoConvocatoriaEnum.GRUPO, "grupo_convocado": "G99"},
            format="json",
        )
        assert res_err.status_code == status.HTTP_400_BAD_REQUEST

        # Crear evento en CREADO y quitar un convocado con PUT /convocados/
        res_create = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Multigrupo Editable",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_GRUPO,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT · Aula 1",
                "es_obligatoria": True,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.GRUPO,
                "grupo_convocado": "G58, G59",
                "notificar": False,
            },
            format="json",
        )
        assert res_create.status_code == status.HTTP_201_CREATED
        evento_id = res_create.data["id"]

        res_put = api_client.put(
            f"/api/v1/expedientes/eventos/{evento_id}/convocados/",
            {"excluidos_ids": [s_g59.id]},
            format="json",
        )
        assert res_put.status_code == status.HTTP_200_OK
        assert res_put.data["convocados_ids"] == [s_g58.id]

        # Quitar a todos queda bloqueado (RF-37)
        res_empty = api_client.put(
            f"/api/v1/expedientes/eventos/{evento_id}/convocados/",
            {"excluidos_ids": [s_g58.id]},
            format="json",
        )
        assert res_empty.status_code == status.HTTP_400_BAD_REQUEST

        # Tras notificar, ya no se pueden quitar convocados (S-3)
        EventoInstitucional.objects.filter(pk=evento_id).update(estado=EstadoEventoEnum.NOTIFICADO)
        res_locked = api_client.put(
            f"/api/v1/expedientes/eventos/{evento_id}/convocados/",
            {"excluidos_ids": [s_g58.id]},
            format="json",
        )
        assert res_locked.status_code == status.HTTP_400_BAD_REQUEST

    def test_buscar_socios_habilita_fiscalizadora_incluye_pasivos_y_rechaza_socio(
        self, api_client, make_socio, make_legacy_socio
    ):
        """GET /eventos/buscar-socios/ permite AUTORIDAD_SC, excluye bajas y da 403 a SOCIO."""
        fisc_socio = make_socio(legajo="7201", role=Role.AUTORIDAD_SC)
        socio_ord = make_socio(legajo="7202", role=Role.SOCIO)
        pasivo_g63 = make_legacy_socio(nro_socio=7203, social_year=1, grupo=63)
        deshabilitado = make_legacy_socio(nro_socio=7204, social_year=4, grupo=60, is_enabled=False)

        # SOCIO recibe 403 (RF-2)
        api_client.force_authenticate(user=socio_ord.user)
        res_forbidden = api_client.get("/api/v1/expedientes/eventos/buscar-socios/?q=Apellido")
        assert res_forbidden.status_code == status.HTTP_403_FORBIDDEN

        # AUTORIDAD_SC recibe 200, incluye 1.º año (G63) y excluye no habilitados (B3, RF-33/38)
        api_client.force_authenticate(user=fisc_socio.user)
        res_ok = api_client.get(
            f"/api/v1/expedientes/eventos/buscar-socios/?q={pasivo_g63.last_name}"
        )
        assert res_ok.status_code == status.HTTP_200_OK
        results = res_ok.data["results"]
        ids = {item["id"] for item in results}
        assert pasivo_g63.id in ids
        assert deshabilitado.id not in ids
        pasivo_item = next(item for item in results if item["id"] == pasivo_g63.id)
        assert pasivo_item["grupo"] == "G63"
        assert pasivo_item["social_year"] == 1

    def test_alta_congela_puntos_sancion_y_valida_tolerancias_y_es_obligatoria(
        self, api_client, cd_user, socio_user_1
    ):
        """TS5-86.8: congela puntos de parámetro, exige es_obligatoria y tolerancia leve < grave."""
        from core.models import SystemParameterChange

        api_client.force_authenticate(user=cd_user)
        inicio = timezone.now() + timedelta(days=5)

        # Rechaza omitir es_obligatoria, tolerancia leve >= grave y puntaje no negativo en actividad
        res_missing = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Incompleta",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.INSTITUCIONAL,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": inicio.isoformat(),
                "tolerancia_tardanza_minutos": 30,
                "tolerancia_grave_minutos": 20,
            },
            format="json",
        )
        assert res_missing.status_code == status.HTTP_400_BAD_REQUEST
        assert "es_obligatoria" in res_missing.data

        res_bad_act = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Actividad Puntaje Cero",
                "categoria": CategoriaEventoEnum.ACTIVIDAD,
                "tipo": SubtipoActividadEnum.OTRA_ACTIVIDAD,
                "detalle_tarea": "Ordenar archivos de tesorería",
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "es_obligatoria": True,
                "puntos_sancion": 0,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res_bad_act.status_code == status.HTTP_400_BAD_REQUEST
        assert "puntos_sancion" in res_bad_act.data

        # Parametrizar a -2.5 e ignorar puntos_sancion enviado por cliente en REUNION
        SystemParameterChange.objects.create(
            key="puntaje_falta_reunion_subcomision",
            value="-2.5",
            previous_value="-1.0",
            author=cd_user,
        )
        res_ok = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión con Puntaje Parametrizado",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT · Sala B",
                "es_obligatoria": True,
                "puntos_sancion": -9.0,
                "tolerancia_tardanza_minutos": 12,
                "tolerancia_grave_minutos": 25,
                "fecha_programada": inicio.isoformat(),
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res_ok.status_code == status.HTTP_201_CREATED, res_ok.data
        assert Decimal(str(res_ok.data["puntos_sancion"])) == Decimal("-2.50")
        assert res_ok.data["tolerancia_tardanza_minutos"] == 12
        assert res_ok.data["tolerancia_grave_minutos"] == 25
        assert res_ok.data["tolerancia_retiro_minutos"] == 12

    def test_verificar_preaviso_y_list_sincroniza_estado_efectivo_y_pendientes(
        self, api_client, cd_user, socio_user_1
    ):
        """TS5-86.9/10: /verificar-preaviso/, B4 estado efectivo en list y pendientes_hora_fin."""
        from expedientes.models import EventoConvocado

        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()

        res_cerca = api_client.get(
            "/api/v1/expedientes/eventos/verificar-preaviso/",
            {"fecha_programada": (ahora + timedelta(hours=4)).isoformat()},
        )
        assert res_cerca.status_code == status.HTTP_200_OK
        assert res_cerca.data["permite_obligatoria"] is False

        res_lejos = api_client.get(
            "/api/v1/expedientes/eventos/verificar-preaviso/",
            {"fecha_programada": (ahora + timedelta(days=7)).isoformat()},
        )
        assert res_lejos.status_code == status.HTTP_200_OK
        assert res_lejos.data["permite_obligatoria"] is True
        assert res_lejos.data["dias_habiles"] >= 2

        # B4: evento NOTIFICADO ya iniciado sin fecha_fin pasa a ABIERTO en GET list
        ev_abierto = EventoInstitucional.objects.create(
            titulo="Evento Sin Hora de Fin",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=ahora - timedelta(days=4),
            fecha_programada=ahora - timedelta(hours=1),
            fecha_fin=None,
            estado=EstadoEventoEnum.NOTIFICADO,
            convocante=cd_user.socio,
        )
        EventoConvocado.objects.create(evento=ev_abierto, socio=socio_user_1.socio)

        res_list = api_client.get("/api/v1/expedientes/eventos/")
        assert res_list.status_code == status.HTTP_200_OK
        assert res_list.data["pendientes_hora_fin"] >= 1
        item = next(e for e in res_list.data["results"] if e["id"] == ev_abierto.id)
        assert item["estado"] == EstadoEventoEnum.ABIERTO
        assert item["estado_display"] == "Falta hora de fin"
        assert item["total_convocados"] == 1

    def test_reportar_asistencia_con_aliases_frontend_y_justificado(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        """Acepta aliases del Frontend (AUSENTE_INJUSTIFICADO, TARDANZA_LEVE, JUSTIFICADO)."""
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión con Aliases Frontend",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_sancionable=True,
        )

        api_client.force_authenticate(user=cd_user)
        payload = {
            "estrategia": "MANUAL",
            "cerrar_evento": True,
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": "AUSENTE_INJUSTIFICADO",
                    "motivo": "Inasistencia sin aviso",
                },
                {
                    "socio_id": socio_user_2.socio.id,
                    "estado_asistencia": "JUSTIFICADO",
                    "motivo": "Certificado de examen final",
                },
            ],
        }
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            payload,
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["expedientes_generados"] == 1
        assert res.data["apercibimientos_generados"] == 0
        assert res.data["asistencias_procesadas"] == 2

        # Guardia RF-66: reintentar cierre sobre FINALIZADO devuelve 400 y no duplica expedientes
        from expedientes.models import Expediente

        exp_antes = Expediente.objects.count()
        res_retry = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            payload,
            format="json",
        )
        assert res_retry.status_code == status.HTTP_400_BAD_REQUEST
        assert "finalizado" in str(res_retry.data).lower()
        assert Expediente.objects.count() == exp_antes

    def test_permission_can_record_event_attendance_rf46(
        self, api_client, cd_user, td_user, autoridad_sc_user, socio_user_1
    ):
        """RF-46: Solo CD o el responsable (convocante) pueden guardar/cerrar asistencia."""
        admin_user, _ = User.objects.get_or_create(
            username="admin_no_convocante", defaults={"email": "admin_ev@aveit.org.ar"}
        )
        Socio.objects.get_or_create(
            user=admin_user,
            defaults={
                "first_name": "Admin",
                "last_name": "Sistema",
                "legajo": "ADM-991",
                "email": "admin_ev@aveit.org.ar",
                "subcomision": cd_user.socio.subcomision,
                "social_year": 5,
                "role": Role.ADMIN,
                "is_enabled": True,
            },
        )
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Permisos RF-46",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=autoridad_sc_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        payload = {
            "cerrar_evento": False,
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                    "motivo": "Asistió",
                }
            ],
        }

        # ADMIN ve el evento ajeno pero no puede tomar asistencia (200 con flag False y 403 al POST)
        api_client.force_authenticate(user=admin_user)
        res_det = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/")
        assert res_det.status_code == status.HTTP_200_OK
        assert res_det.data["puede_tomar_asistencia"] is False
        res_post = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            payload,
            format="json",
        )
        assert res_post.status_code == status.HTTP_403_FORBIDDEN

        # No-ADMIN (TD, CD) no ven ni operan eventos creados por otro convocante (404)
        for foreign_user in (td_user, cd_user):
            api_client.force_authenticate(user=foreign_user)
            assert (
                api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/").status_code
                == status.HTTP_404_NOT_FOUND
            )
            assert (
                api_client.post(
                    f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
                    payload,
                    format="json",
                ).status_code
                == status.HTTP_404_NOT_FOUND
            )

        # El convocante (aunque sea AUTORIDAD_SC) sí tiene permiso (200)
        api_client.force_authenticate(user=autoridad_sc_user)
        res_det = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/")
        assert res_det.status_code == status.HTTP_200_OK
        assert res_det.data["puede_tomar_asistencia"] is True
        res_post = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            payload,
            format="json",
        )
        assert res_post.status_code == status.HTTP_200_OK

    def test_biometrico_guardado_manual_conserva_origen_y_bloquea_ausente_b1(
        self, api_client, cd_user, socio_user_1
    ):
        """B1: Guardado manual sobre fila BIOMETRICO conserva origen/horas y bloquea AUSENTE."""
        ahora = timezone.now()
        prog = ahora - timedelta(hours=3)
        fin = ahora - timedelta(hours=1)
        hora_in = prog + timedelta(minutes=22)
        hora_out = fin - timedelta(minutes=10)
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Biométrica API B1",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=prog,
            fecha_fin=fin,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.TARDE_LEVE,
            hora_registro=hora_in,
            hora_salida=hora_out,
            minutos_tardanza=22,
            minutos_retiro_anticipado=10,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="REL-01",
            motivo="",
        )

        api_client.force_authenticate(user=cd_user)
        res_ok = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "metodo_captura": "MANUAL",
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.JUSTIFICADO,
                        "motivo": "Presentó certificado",
                    }
                ],
            },
            format="json",
        )
        assert res_ok.status_code == status.HTTP_200_OK
        asist_db = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asist_db.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert asist_db.dispositivo_id == "REL-01"
        assert asist_db.hora_registro == hora_in
        assert asist_db.hora_salida == hora_out

        # Intentar pasarla a AUSENTE en payload manual -> 400 sin modificar la fila
        res_bad = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "metodo_captura": "MANUAL",
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Intento de pasar a ausente",
                    }
                ],
            },
            format="json",
        )
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST
        asist_db.refresh_from_db()
        assert asist_db.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert asist_db.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO

    def test_rf46_no_responsables_reciben_403_al_reportar_procesar_e_importar(
        self, api_client, cd_user, td_user, autoridad_sc_user, socio_user_1, make_socio
    ):
        """S14: TD y ADMIN que no son responsables no reportan, cierran ni importan (RF-46)."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        admin = make_socio(legajo="73120", role=Role.ADMIN)
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión RF-46 acciones",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=autoridad_sc_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        payload = {
            "cerrar_evento": True,
            "asistencias": [
                {
                    "socio_id": socio_user_1.socio.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": "Sin aviso",
                }
            ],
        }
        base = f"/api/v1/expedientes/eventos/{evento.id}"

        # ADMIN ve el evento ajeno pero recibe 403 al intentar reportar/procesar/importar
        api_client.force_authenticate(user=admin.user)
        for accion in ("reportar-asistencia", "procesar-asistencias"):
            res = api_client.post(f"{base}/{accion}/", payload, format="json")
            assert res.status_code == status.HTTP_403_FORBIDDEN, (admin.user, accion)
        archivo = SimpleUploadedFile(
            "lector.csv", b"numero,entrada\n1,2026-11-20 18:00\n", content_type="text/csv"
        )
        res_imp = api_client.post(
            f"{base}/importar-lector/aplicar/", {"archivo": archivo}, format="multipart"
        )
        assert res_imp.status_code == status.HTTP_403_FORBIDDEN, admin.user

        # TD (no-ADMIN y no convocante) recibe 404 porque el evento ajeno no es visible
        api_client.force_authenticate(user=td_user)
        for accion in ("reportar-asistencia", "procesar-asistencias"):
            res = api_client.post(f"{base}/{accion}/", payload, format="json")
            assert res.status_code == status.HTTP_404_NOT_FOUND, (td_user, accion)
        archivo_td = SimpleUploadedFile(
            "lector.csv", b"numero,entrada\n1,2026-11-20 18:00\n", content_type="text/csv"
        )
        res_imp_td = api_client.post(
            f"{base}/importar-lector/aplicar/", {"archivo": archivo_td}, format="multipart"
        )
        assert res_imp_td.status_code == status.HTTP_404_NOT_FOUND, td_user

        evento.refresh_from_db()
        assert evento.estado == EstadoEventoEnum.EN_CURSO
        assert not AsistenciaEvento.objects.filter(evento=evento).exists()

    def test_usuario_de_gestion_deshabilitado_recibe_403_en_eventos(self, api_client, make_socio):
        """S14: un CD con is_enabled=False no accede a la gestión de eventos."""
        cd_baja = make_socio(legajo="73121", role=Role.CD, is_enabled=False)
        api_client.force_authenticate(user=cd_baja.user)
        res = api_client.get("/api/v1/expedientes/eventos/")
        assert res.status_code == status.HTTP_403_FORBIDDEN

    def test_asistencias_get_sin_registro_y_motivo_reservado_rf47_rf67_rf68(
        self,
        api_client,
        cd_user,
        td_user,
        autoridad_sc_user,
        socio_user_1,
        socio_user_2,
        make_socio,
    ):
        """RF-47, RF-67 y RF-68: Cruce EventoConvocado con SIN_REGISTRO y visibilidad de motivo."""
        from expedientes.models import Expediente

        user_sin_reg, _ = User.objects.get_or_create(
            username="socio_sin_reg", defaults={"email": "sinreg@aveit.org.ar"}
        )
        socio_sin_reg, _ = Socio.objects.get_or_create(
            user=user_sin_reg,
            defaults={
                "first_name": "Silvia",
                "last_name": "SinRegistro",
                "legajo": "99911",
                "email": "sinreg@aveit.org.ar",
                "subcomision": cd_user.socio.subcomision,
                "social_year": 4,
                "role": Role.SOCIO,
                "is_enabled": True,
            },
        )
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Privacidad Motivos",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        for s in (socio_user_1.socio, socio_user_2.socio, socio_sin_reg):
            EventoConvocado.objects.create(evento=evento, socio=s)

        exp = Expediente.objects.create(
            numero="EXP-TEST-PRIV-01",
            socio=socio_user_1.socio,
            motivo="Inasistencia sin justificar a Reunión Privacidad Motivos.",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.CREADO,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Motivo reservado del ausente con expediente",
            expediente_generado=exp,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            motivo="Motivo privado médico sin expediente",
        )

        # CD (autorizado total) ve motivos y SIN_REGISTRO
        api_client.force_authenticate(user=cd_user)
        res_cd = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_cd.status_code == status.HTTP_200_OK
        by_socio_cd = {row["socio_id"]: row for row in res_cd.data}
        assert len(by_socio_cd) == 3
        assert by_socio_cd[socio_sin_reg.id]["estado_asistencia"] == "SIN_REGISTRO"
        assert by_socio_cd[socio_sin_reg.id]["motivo"] == ""
        assert by_socio_cd[socio_sin_reg.id]["motivo_reservado"] is False
        assert (
            by_socio_cd[socio_user_1.socio.id]["motivo"]
            == "Motivo reservado del ausente con expediente"
        )
        assert (
            by_socio_cd[socio_user_2.socio.id]["motivo"] == "Motivo privado médico sin expediente"
        )

        # ADMIN (ve todos los eventos, pero no es convocante ni CD) recibe "Reservado"
        admin_viewer = make_socio(legajo="73129", role=Role.ADMIN)
        api_client.force_authenticate(user=admin_viewer.user)
        res_admin = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_admin.status_code == status.HTTP_200_OK
        by_socio_admin = {row["socio_id"]: row for row in res_admin.data}
        assert by_socio_admin[socio_user_1.socio.id]["motivo"] == "Reservado"
        assert by_socio_admin[socio_user_1.socio.id]["motivo_reservado"] is True
        assert by_socio_admin[socio_user_2.socio.id]["motivo"] == "Reservado"
        assert by_socio_admin[socio_user_2.socio.id]["motivo_reservado"] is True
        assert by_socio_admin[socio_sin_reg.id]["motivo"] == ""

        # No-ADMIN (AUTORIDAD_SC, TD) no ven eventos ajenos -> 404
        for foreign_user in (autoridad_sc_user, td_user):
            api_client.force_authenticate(user=foreign_user)
            res_foreign = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
            assert res_foreign.status_code == status.HTTP_404_NOT_FOUND

    def test_cierre_bloqueado_y_no_obligatoria_sin_actuaciones_rf61_62_65(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        """RF-61, RF-62 y RF-65: Bloqueos por evento no terminado / incompleto / no obligatorio."""
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Bloqueos Cierre",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=None,
            estado=EstadoEventoEnum.ABIERTO,
            convocante=cd_user.socio,
            es_obligatoria=False,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)

        api_client.force_authenticate(user=cd_user)
        # 1. Sin fecha_fin -> 400 (RF-61)
        res_no_fin = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Presente",
                    },
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Faltó",
                    },
                ],
            },
            format="json",
        )
        assert res_no_fin.status_code == status.HTTP_400_BAD_REQUEST

        # Fijamos hora real de fin pasada
        evento.fecha_fin = ahora - timedelta(hours=1)
        evento.estado = EstadoEventoEnum.EN_CURSO
        evento.save(update_fields=["fecha_fin", "estado"])

        # 2. Falta socio_user_2 (SIN_REGISTRO) -> 400 (RF-62)
        res_incompleto = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Presente",
                    }
                ],
            },
            format="json",
        )
        assert res_incompleto.status_code == status.HTTP_400_BAD_REQUEST

        # 3. Completo pero no obligatorio -> 200 FINALIZADO con 0 actuaciones (RF-65)
        res_ok = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Presente",
                    },
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "No asistió",
                    },
                ],
            },
            format="json",
        )
        assert res_ok.status_code == status.HTTP_200_OK
        assert res_ok.data["estado_evento"] == EstadoEventoEnum.FINALIZADO
        assert res_ok.data["expedientes_generados"] == 0
        assert res_ok.data["apercibimientos_generados"] == 0

    def test_cierre_con_motivo_sensible_caratula_neutra_y_outbox_limpio_b2(
        self, api_client, cd_user, socio_user_1
    ):
        """B2: Un motivo sensible en asistencia no se filtra a expediente.motivo ni EmailOutbox."""
        from expedientes.models import Expediente
        from expedientes.services.opening_notification_service import OpeningNotificationService

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Asamblea Cierre Seguro B2",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        motivo_salud = "Falta por internación médica y diagnóstico reservado"

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": motivo_salud,
                    }
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        exp = Expediente.objects.get(numero=res.data["expedientes_creados"][0]["numero"])
        assert motivo_salud not in exp.motivo
        assert "diagnóstico" not in exp.motivo.lower()
        assert "Art." not in exp.motivo

        notif_res = OpeningNotificationService.dispatch_opening(expediente_id=exp.id)
        _, outbox = notif_res
        assert motivo_salud not in outbox.body_text
        assert "diagnóstico" not in outbox.body_text.lower()

    def test_importar_lector_vista_previa_y_aplicar_i7_rf55_59(
        self, api_client, cd_user, autoridad_sc_user, socio_user_1, socio_user_2
    ):
        """TS5-86.17: vista-previa no persiste y aplicar revalida archivo creando BIOMETRICO."""
        import io
        import json

        import openpyxl
        from django.core.files.uploadedfile import SimpleUploadedFile

        ahora = timezone.now()
        prog = ahora - timedelta(hours=3)
        fin = ahora - timedelta(hours=1)
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Lector API C8",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=prog,
            fecha_fin=fin,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            tolerancia_tardanza_minutos=15,
            tolerancia_grave_minutos=30,
            tolerancia_retiro_minutos=30,
            es_obligatoria=True,
        )
        # Aseguramos numero_socio distinto en ambos convocados
        socio_user_1.socio.numero_socio = 5001
        socio_user_1.socio.save(update_fields=["numero_socio"])
        socio_user_2.socio.numero_socio = 5002
        socio_user_2.socio.save(update_fields=["numero_socio"])
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)

        llegada_ok = (prog + timedelta(minutes=20)).isoformat()
        csv_content = (
            "numero_socio,hora_entrada,dispositivo\n"
            f"5001,{llegada_ok},BIO-SEDE-01\n"
            f"9999,{llegada_ok},BIO-SEDE-01\n"
        ).encode("utf-8")

        # 1. Usuario no-ADMIN que no es convocante recibe 404 (evento ajeno invisible)
        api_client.force_authenticate(user=autoridad_sc_user)
        file_denied = SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")
        res_denied = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            {"archivo": file_denied},
            format="multipart",
        )
        assert res_denied.status_code == status.HTTP_404_NOT_FOUND

        # 2. CD ejecuta vista-previa -> 200 sin persistir
        api_client.force_authenticate(user=cd_user)
        file_prev = SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")
        res_prev = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            {"archivo": file_prev},
            format="multipart",
        )
        assert res_prev.status_code == status.HTTP_200_OK, res_prev.data
        assert res_prev.data["filas_validas"] == 1
        assert res_prev.data["filas_con_error"] == 1
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

        # 2b. CD ejecuta vista-previa con .xlsx -> 200 sin persistir
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["numero_socio", "hora_entrada", "dispositivo"])
        ws.append([5001, llegada_ok, "BIO-XLSX-01"])
        xlsx_buf = io.BytesIO()
        wb.save(xlsx_buf)
        wb.close()
        res_xlsx = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            {
                "archivo": SimpleUploadedFile(
                    "reloj.xlsx",
                    xlsx_buf.getvalue(),
                    content_type=(
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    ),
                )
            },
            format="multipart",
        )
        assert res_xlsx.status_code == status.HTTP_200_OK, res_xlsx.data
        assert res_xlsx.data["filas_validas"] == 1
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

        # 3. CD ejecuta aplicar reenviando el archivo y mapa_columnas -> persiste 1 BIOMETRICO
        file_apply = SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")
        res_apply = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {
                "archivo": file_apply,
                "mapa_columnas": json.dumps(
                    {"numero": "numero_socio", "entrada": "hora_entrada", "equipo": "dispositivo"}
                ),
            },
            format="multipart",
        )
        assert res_apply.status_code == status.HTTP_200_OK, res_apply.data
        assert res_apply.data["aplicadas"] == 1
        assert res_apply.data["ignoradas"] == 1

        asist_1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asist_1.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert asist_1.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_LEVE
        assert asist_1.dispositivo_id == "BIO-SEDE-01"
        assert asist_1.motivo == ""
        # socio_user_2 no figura en el archivo: queda Ausente por lector, sin horarios
        assert res_apply.data["ausentes_por_lector"] == 1
        asist_2 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert asist_2.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert asist_2.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert asist_2.hora_registro is None

    def test_mis_convocatorias_para_socio_rf69_a_rf72(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        """RF-69 a RF-72: /mis-convocatorias/ devuelve solo convocatorias notificadas del socio."""
        from expedientes.models import Expediente

        ahora = timezone.now()
        ev_creado = EventoInstitucional.objects.create(
            titulo="Evento Borrador No Notificado",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora,
            fecha_programada=ahora + timedelta(days=5),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_creado, socio=socio_user_1.socio)

        ev_ajeno = EventoInstitucional.objects.create(
            titulo="Evento De Otro Socio",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=6),
            fecha_programada=ahora + timedelta(days=4),
            estado=EstadoEventoEnum.NOTIFICADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_ajeno, socio=socio_user_2.socio)

        ev_virtual = EventoInstitucional.objects.create(
            titulo="Reunión Virtual Convocada",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.VIRTUAL,
            ubicacion="https://meet.google.com/aveit-socio",
            descripcion="Orden del día institucional",
            fecha_publicacion=ahora - timedelta(days=6),
            fecha_programada=ahora + timedelta(days=3),
            estado=EstadoEventoEnum.NOTIFICADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_virtual, socio=socio_user_1.socio)

        ev_con_exp = EventoInstitucional.objects.create(
            titulo="Actividad Con Expediente Propio",
            categoria=CategoriaEventoEnum.ACTIVIDAD,
            tipo=SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_EXTERNA,
            lugar="Predio Deportivo",
            detalle_tarea="Reparar bancos y mesas",
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(days=2),
            fecha_fin=ahora - timedelta(days=2) + timedelta(hours=3),
            estado=EstadoEventoEnum.FINALIZADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_con_exp, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=ev_con_exp, socio=socio_user_2.socio)

        exp = Expediente.objects.create(
            numero="EXP-TEST-CONV-01",
            socio=socio_user_1.socio,
            motivo="Inasistencia sin justificar a Actividad Con Expediente Propio.",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.CREADO,
        )
        AsistenciaEvento.objects.create(
            evento=ev_con_exp,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Mi motivo propio visible para mí",
            expediente_generado=exp,
        )
        AsistenciaEvento.objects.create(
            evento=ev_con_exp,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            motivo="Motivo secreto de socio 2",
        )

        api_client.force_authenticate(user=socio_user_1)
        res = api_client.get("/api/v1/expedientes/mis-convocatorias/")
        assert res.status_code == status.HTTP_200_OK
        ids = {item["evento_id"] for item in res.data}
        assert ids == {ev_virtual.id, ev_con_exp.id}
        assert ev_creado.id not in ids
        assert ev_ajeno.id not in ids

        by_id = {item["evento_id"]: item for item in res.data}
        assert by_id[ev_virtual.id]["enlace_virtual"] == "https://meet.google.com/aveit-socio"
        assert by_id[ev_virtual.id]["mi_asistencia"] == "SIN_REGISTRO"
        assert by_id[ev_virtual.id]["mi_motivo"] == ""

        assert by_id[ev_con_exp.id]["detalle_tarea"] == "Reparar bancos y mesas"
        assert by_id[ev_con_exp.id]["mi_asistencia"] == EstadoAsistenciaEventoEnum.AUSENTE
        assert by_id[ev_con_exp.id]["mi_motivo"] == "Mi motivo propio visible para mí"
        assert by_id[ev_con_exp.id]["expediente_generado_id"] == exp.id
        assert by_id[ev_con_exp.id]["expediente_generado_numero"] == "EXP-TEST-CONV-01"
        assert "Motivo secreto de socio 2" not in str(res.data)


@pytest.mark.django_db
class TestRutasDirectasEventosAPI:
    """Verifica compatibilidad con la ruta directa /api/v1/eventos/."""

    def test_ruta_directa_api_v1_eventos(self, api_client, cd_user):
        """Verifica que /api/v1/eventos/ resuelva correctamente a EventoInstitucionalViewSet."""
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Directa",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=5),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.NOTIFICADO,
            es_sancionable=True,
        )

        api_client.force_authenticate(user=cd_user)
        res_list = api_client.get("/api/v1/eventos/")
        assert res_list.status_code == status.HTTP_200_OK
        data = _extract_results(res_list.data)
        assert any(e["id"] == evento.id for e in data)

        res_detail = api_client.get(f"/api/v1/eventos/{evento.id}/asistencias/")
        assert res_detail.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestWU1NominaYEsquema:
    """Pruebas TDD de WU-1 (B1, M3): nómina obligatoria, deduplicación y no convocados."""

    def test_alta_personalizada_sin_socios_devuelve_400_y_no_crea_evento(
        self, api_client, cd_user
    ) -> None:
        api_client.force_authenticate(user=cd_user)
        antes = EventoInstitucional.objects.count()
        base_payload = {
            "titulo": "Reunión Personalizada Vacía",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "fecha_programada": (timezone.now() + timedelta(days=5)).isoformat(),
            "es_obligatoria": True,
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
        }

        res_vacia = api_client.post(
            "/api/v1/expedientes/eventos/",
            {**base_payload, "socios_ids": []},
            format="json",
        )
        assert res_vacia.status_code == status.HTTP_400_BAD_REQUEST
        assert "convocatoria" in res_vacia.data

        res_omitida = api_client.post(
            "/api/v1/expedientes/eventos/",
            base_payload,
            format="json",
        )
        assert res_omitida.status_code == status.HTTP_400_BAD_REQUEST
        assert EventoInstitucional.objects.count() == antes

    def test_alta_personalizada_deduplica_y_persiste_nomina_completa(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ) -> None:
        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Deduplicada",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (timezone.now() + timedelta(days=5)).isoformat(),
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [
                    socio_user_1.socio.id,
                    socio_user_2.socio.id,
                    socio_user_1.socio.id,
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED, res.data
        assert res.data["total_convocados"] == 2
        convocados_db = set(
            EventoConvocado.objects.filter(evento_id=res.data["id"]).values_list(
                "socio_id", flat=True
            )
        )
        assert convocados_db == {socio_user_1.socio.id, socio_user_2.socio.id}

    def test_alta_grupo_persiste_nomina_paridad_con_preview(
        self, api_client, cd_user, make_legacy_socio
    ) -> None:
        s1 = make_legacy_socio(nro_socio=7901, social_year=5, grupo=58)
        s2 = make_legacy_socio(nro_socio=7902, social_year=5, grupo=58)

        api_client.force_authenticate(user=cd_user)
        preview = api_client.post(
            "/api/v1/expedientes/eventos/vista-previa-convocados/",
            {"modo_convocatoria": ModoConvocatoriaEnum.GRUPO, "grupo_convocado": "58"},
            format="json",
        )
        assert preview.status_code == status.HTTP_200_OK, preview.data
        assert {s1.id, s2.id}.issubset({c["socio_id"] for c in preview.data["convocados"]})

        res = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión Grupo 58 Paridad",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (timezone.now() + timedelta(days=5)).isoformat(),
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.GRUPO,
                "grupo_convocado": "58",
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED, res.data
        assert res.data["total_convocados"] == preview.data["total"]
        assert (
            EventoConvocado.objects.filter(evento_id=res.data["id"]).count()
            == preview.data["total"]
        )

    def test_reportar_asistencia_rechaza_socio_no_convocado_con_400(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Con Nómina Acotada",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)

        api_client.force_authenticate(user=cd_user)
        from expedientes.models import Expediente

        exp_antes = Expediente.objects.count()
        for cerrar in (False, True):
            res = api_client.post(
                f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
                {
                    "cerrar_evento": cerrar,
                    "asistencias": [
                        {
                            "socio_id": socio_user_2.socio.id,
                            "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                            "motivo": "No fue convocado",
                        }
                    ],
                },
                format="json",
            )
            assert res.status_code == status.HTTP_400_BAD_REQUEST
            assert "no fueron convocados" in str(res.data).lower()

        evento.refresh_from_db()
        assert evento.estado == EstadoEventoEnum.EN_CURSO
        assert AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_2.socio).count() == 0
        assert Expediente.objects.count() == exp_antes

    def test_reportar_asistencia_conserva_fallback_historico_sin_convocados(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Histórico Sin EventoConvocado",
            categoria=CategoriaEventoEnum.REUNION,
            tipo="ORDINARIA",
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Histórico sin nómina",
                    }
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        assert res.data["total_asistencias"] == 1
        assert AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_1.socio).count() == 1

    def test_reportar_asistencia_biometrica_rechaza_no_convocado_en_historico_por_criterio(
        self, api_client, cd_user, make_legacy_socio, socio_user_2
    ) -> None:
        make_legacy_socio(nro_socio=7903, social_year=5, grupo=58)

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Histórico Grupo Sin Filas",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            modo_convocatoria=ModoConvocatoriaEnum.GRUPO,
            grupo_convocado="58",
            es_obligatoria=True,
            es_sancionable=True,
        )
        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Ajeno al grupo en histórico",
                    }
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "no fueron convocados" in str(res.data).lower()

        from django.core.exceptions import ValidationError

        from expedientes.services.attendance_processing_service import (
            AttendanceProcessingService,
        )

        with pytest.raises(ValidationError, match="no fueron convocados"):
            AttendanceProcessingService.process_event_attendance(
                evento_id=evento.id,
                metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
                cerrar_evento=False,
                marcaciones=[
                    {
                        "socio_id": socio_user_2.socio.id,
                        "motivo": "Ajeno en modo biométrico",
                    }
                ],
            )
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

    def test_biometric_strategy_rechaza_no_convocado_y_lista_vacia(
        self, cd_user, socio_user_1
    ) -> None:
        from expedientes.domain.attendance_strategy import BiometricAttendanceStrategy

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Estrategia Biométrica",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=False,
            es_sancionable=False,
        )
        with pytest.raises(ValueError, match="no fueron convocados"):
            BiometricAttendanceStrategy().process(
                evento=evento,
                marcaciones=[{"socio_id": socio_user_1.socio.id}],
                convocados_ids=[],
            )

    def test_reportar_asistencia_rechaza_socio_id_duplicado_en_payload(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Duplicados Payload",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=False,
            es_sancionable=False,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Marca 1",
                    },
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Marca 2",
                    },
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

    def test_manual_strategy_rechaza_lista_vacia_explicita(self, cd_user, socio_user_1) -> None:
        from expedientes.domain.attendance_strategy import ManualAttendanceStrategy

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Lista Vacía Estrategia",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=False,
            es_sancionable=False,
        )
        with pytest.raises(ValueError, match="no fueron convocados"):
            ManualAttendanceStrategy().process(
                evento=evento,
                marcaciones=[
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                    }
                ],
                convocados_ids=[],
            )

    def test_sql_init_sin_fk_hacia_socio_lista(self) -> None:
        from pathlib import Path

        sql_path = (
            Path(__file__).resolve().parents[2].parent
            / "docker"
            / "mysql"
            / "init"
            / "03-scrum50-eventos-asistencias-apercibimientos.sql"
        )
        if not sql_path.exists():
            pytest.skip("El directorio docker/mysql/init no está montado en este entorno")
        sql_text = sql_path.read_text(encoding="utf-8")
        assert "REFERENCES `socio_lista`" not in sql_text
        assert "REFERENCES `tribunal_evento`" in sql_text

    def test_sql_espejo_core_sin_fk_hacia_socio_lista(self) -> None:
        """H2: el espejo versionado en backend/ (visible en el contenedor) tampoco las declara."""
        from pathlib import Path

        espejo = (
            Path(__file__).resolve().parents[2]
            / "core"
            / "sql"
            / "03-scrum50-eventos-asistencias-apercibimientos.sql"
        )
        sql_text = espejo.read_text(encoding="utf-8")
        assert "REFERENCES `socio_lista`" not in sql_text
        assert "REFERENCES `tribunal_evento`" in sql_text


@pytest.mark.django_db
class TestWU2CicloDeVidaYPermisos:
    """Pruebas TDD de WU-2 (B4, B3, M5): 405 PATCH/PUT/DELETE, guardas estado y timestamps."""

    def test_patch_put_delete_evento_devuelven_405_y_no_modifican_ni_borran(
        self, api_client, cd_user, td_user, autoridad_sc_user, socio_user_1
    ) -> None:
        admin_user, _ = User.objects.get_or_create(
            username="admin_wu2_test",
            defaults={"email": "admin_wu2@aveit.org.ar"},
        )
        Socio.objects.get_or_create(
            user=admin_user,
            defaults={
                "first_name": "Admin",
                "last_name": "WU2",
                "legajo": "ADM-WU2",
                "email": "admin_wu2@aveit.org.ar",
                "subcomision": cd_user.socio.subcomision,
                "social_year": 5,
                "role": Role.ADMIN,
                "is_enabled": True,
            },
        )
        ahora = timezone.now()
        fecha_prog = ahora + timedelta(days=5)
        evento = EventoInstitucional.objects.create(
            titulo="Evento Protegido WU2",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=ahora,
            fecha_programada=fecha_prog,
            fecha_fin=fecha_prog + timedelta(hours=2),
            convocante=cd_user.socio,
            estado=EstadoEventoEnum.CREADO,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)

        for actor in (cd_user, td_user, autoridad_sc_user, admin_user):
            api_client.force_authenticate(user=actor)
            res_patch = api_client.patch(
                f"/api/v1/expedientes/eventos/{evento.id}/",
                {"convocante": td_user.socio.id, "es_obligatoria": False},
                format="json",
            )
            assert res_patch.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

            res_put = api_client.put(
                f"/api/v1/expedientes/eventos/{evento.id}/",
                {"titulo": "Pisar Todo"},
                format="json",
            )
            assert res_put.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

            res_del = api_client.delete(f"/api/v1/expedientes/eventos/{evento.id}/")
            assert res_del.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

        # RBAC precede al 405: socio ordinario -> 403 y anónimo -> 401
        api_client.force_authenticate(user=socio_user_1)
        assert (
            api_client.patch(f"/api/v1/expedientes/eventos/{evento.id}/", {}).status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            api_client.delete(f"/api/v1/expedientes/eventos/{evento.id}/").status_code
            == status.HTTP_403_FORBIDDEN
        )
        api_client.force_authenticate(user=None)
        assert (
            api_client.patch(f"/api/v1/expedientes/eventos/{evento.id}/", {}).status_code
            == status.HTTP_401_UNAUTHORIZED
        )

        evento.refresh_from_db()
        assert evento.convocante_id == cd_user.socio.id
        assert evento.es_obligatoria is True
        assert evento.estado == EstadoEventoEnum.CREADO

        # Regresión: PUT /eventos/{id}/convocados/ sigue operativo en CREADO
        api_client.force_authenticate(user=cd_user)
        res_conv = api_client.put(
            f"/api/v1/expedientes/eventos/{evento.id}/convocados/",
            {"excluidos_ids": []},
            format="json",
        )
        assert res_conv.status_code == status.HTTP_200_OK

    def test_reportar_asistencia_rechaza_evento_finalizado_en_ambos_modos(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from expedientes.models import AtencionFelicitacion, Expediente

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Finalizado Inmutable",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=ahora - timedelta(days=2, hours=2),
            fecha_fin=ahora - timedelta(days=2),
            fecha_hora_cierre_efectivo=ahora - timedelta(days=2),
            estado=EstadoEventoEnum.FINALIZADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        asist_orig = AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            motivo="Certificado original",
        )
        exp_antes = Expediente.objects.count()
        aperc_antes = AtencionFelicitacion.objects.count()
        asist_antes = AsistenciaEvento.objects.filter(evento=evento).count()
        api_client.force_authenticate(user=cd_user)

        for url, payload in (
            (
                f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
                {
                    "cerrar_evento": False,
                    "asistencias": [
                        {
                            "socio_id": socio_user_1.socio.id,
                            "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                            "motivo": "Intento reapertura",
                        }
                    ],
                },
            ),
            (
                f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
                {
                    "cerrar_evento": True,
                    "asistencias": [
                        {
                            "socio_id": socio_user_1.socio.id,
                            "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                            "motivo": "Intento recierre",
                        }
                    ],
                },
            ),
            (
                f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
                {
                    "cerrar_evento": True,
                    "asistencias": [
                        {
                            "socio_id": socio_user_1.socio.id,
                            "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                            "motivo": "Intento recierre por asistencias",
                        }
                    ],
                },
            ),
            (
                f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
                {"cerrar_evento": False},
            ),
            (
                f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
                {"cerrar_evento": True},
            ),
        ):
            res = api_client.post(url, payload, format="json")
            assert res.status_code == status.HTTP_400_BAD_REQUEST, (url, res.data)
            assert "finalizado" in str(res.data).lower() or "asistencias" in str(res.data).lower()

        asist_orig.refresh_from_db()
        assert asist_orig.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert AsistenciaEvento.objects.filter(evento=evento).count() == asist_antes
        assert AtencionFelicitacion.objects.count() == aperc_antes
        assert Expediente.objects.count() == exp_antes

    def test_reportar_asistencia_rechaza_evento_creado_sin_notificar(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from expedientes.models import Expediente

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Borrador CREADO",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        exp_antes = Expediente.objects.count()
        api_client.force_authenticate(user=cd_user)

        for cerrar in (False, True):
            res = api_client.post(
                f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
                {
                    "cerrar_evento": cerrar,
                    "asistencias": [
                        {
                            "socio_id": socio_user_1.socio.id,
                            "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                            "motivo": "Cierre sin notificar",
                        }
                    ],
                },
                format="json",
            )
            assert res.status_code == status.HTTP_400_BAD_REQUEST
            assert "no fue notificado" in str(res.data).lower()

        evento.refresh_from_db()
        assert evento.estado == EstadoEventoEnum.CREADO
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0
        assert Expediente.objects.count() == exp_antes

    def test_fechas_de_reporte_y_cierre_del_cliente_son_ignoradas(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        ahora = timezone.now()
        # Caso A: evento vencido (> 15 días sin reportar) con fecha_reporte falsa en payload
        fin_viejo = ahora - timedelta(days=15)
        ev_fuera_plazo = EventoInstitucional.objects.create(
            titulo="Evento Fuera De 72h",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=25),
            fecha_programada=fin_viejo - timedelta(hours=2),
            fecha_fin=fin_viejo,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=ev_fuera_plazo, socio=socio_user_1.socio)
        api_client.force_authenticate(user=cd_user)

        res_spoof = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_fuera_plazo.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "fecha_reporte": (fin_viejo + timedelta(hours=1)).isoformat(),
                "fecha_hora_cierre_efectivo": (ahora - timedelta(minutes=10)).isoformat(),
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Ausente fuera de plazo",
                    }
                ],
            },
            format="json",
        )
        assert res_spoof.status_code == status.HTTP_200_OK, res_spoof.data
        assert res_spoof.data["es_sancionable"] is False
        assert res_spoof.data["expedientes_generados"] == 0
        ev_fuera_plazo.refresh_from_db()
        assert ev_fuera_plazo.fecha_hora_cierre_efectivo == fin_viejo

        # Caso B: evento sin fecha_fin con fecha_hora_cierre_efectivo falsa -> 400 (RF-61)
        ev_sin_fin = EventoInstitucional.objects.create(
            titulo="Evento Sin Hora Fin",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=6),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=None,
            estado=EstadoEventoEnum.ABIERTO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=ev_sin_fin, socio=socio_user_1.socio)
        res_sin_fin = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_sin_fin.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "fecha_hora_cierre_efectivo": (ahora - timedelta(hours=1)).isoformat(),
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Intento cierre sin fecha_fin real",
                    }
                ],
            },
            format="json",
        )
        assert res_sin_fin.status_code == status.HTTP_400_BAD_REQUEST

    def test_importar_lector_aplicar_rechaza_finalizado_y_creado(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        if not socio_user_1.socio.numero_socio:
            socio_user_1.socio.numero_socio = 9088
            socio_user_1.socio.save(update_fields=["numero_socio"])

        ahora = timezone.now()
        api_client.force_authenticate(user=cd_user)
        for estado_ev in (EstadoEventoEnum.FINALIZADO, EstadoEventoEnum.CREADO):
            evento = EventoInstitucional.objects.create(
                titulo=f"Evento Importador {estado_ev}",
                categoria=CategoriaEventoEnum.REUNION,
                tipo=SubtipoReunionEnum.DE_SUBCOMISION,
                modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
                fecha_publicacion=ahora - timedelta(days=5),
                fecha_programada=ahora - timedelta(hours=3),
                fecha_fin=ahora - timedelta(hours=1),
                estado=estado_ev,
                convocante=cd_user.socio,
            )
            EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
            csv_file = SimpleUploadedFile(
                "lector.csv",
                f"numero_socio,hora_llegada\n{socio_user_1.socio.numero_socio},18:05\n".encode(),
                content_type="text/csv",
            )
            res = api_client.post(
                f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
                {"archivo": csv_file},
                format="multipart",
            )
            assert res.status_code == status.HTTP_400_BAD_REQUEST
            assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

    def test_procesar_asistencias_parsea_cerrar_evento_y_no_cierra_con_string_false(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Procesar String False",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="Sin aviso",
        )
        api_client.force_authenticate(user=cd_user)

        # String "false" sin asistencias no puede interpretarse como truthy y cerrar el evento
        res_false = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
            {"asistencias": [], "cerrar_evento": "false"},
            format="json",
        )
        assert res_false.status_code == status.HTTP_400_BAD_REQUEST
        evento.refresh_from_db()
        assert evento.estado == EstadoEventoEnum.EN_CURSO

        # Con fechas spoofeadas en procesar-asistencias, prevalece timezone.now()
        fin_viejo = ahora - timedelta(days=15)
        EventoInstitucional.objects.filter(pk=evento.id).update(
            fecha_publicacion=ahora - timedelta(days=25),
            fecha_programada=fin_viejo - timedelta(hours=2),
            fecha_fin=fin_viejo,
        )
        res_close = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
            {
                "cerrar_evento": True,
                "fecha_reporte": (fin_viejo + timedelta(hours=1)).isoformat(),
                "fecha_hora_cierre_efectivo": (ahora - timedelta(minutes=5)).isoformat(),
            },
            format="json",
        )
        assert res_close.status_code == status.HTTP_200_OK, res_close.data
        assert res_close.data["es_sancionable"] is False
        assert res_close.data["expedientes_generados"] == 0
        evento.refresh_from_db()
        assert evento.fecha_reporte >= ahora
        assert evento.fecha_hora_cierre_efectivo == fin_viejo

    def test_fijar_hora_fin_rechaza_evento_creado(self, api_client, cd_user) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Borrador Hora Fin",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=None,
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
        )
        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/fijar-hora-fin/",
            {"fecha_fin": (ahora - timedelta(hours=1)).isoformat()},
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        evento.refresh_from_db()
        assert evento.fecha_fin is None


@pytest.mark.django_db
class TestWU3IntegridadCreacionYBiometria:
    """Pruebas TDD de WU-3 (M2, M4): timestamps de servidor y bloqueo BIOMETRICO."""

    def test_alta_ignora_fecha_publicacion_del_cliente_y_rechaza_preaviso_insuficiente(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        api_client.force_authenticate(user=cd_user)
        antes = EventoInstitucional.objects.count()
        before_call = timezone.now()
        fecha_prog = before_call + timedelta(hours=4)
        payload = {
            "titulo": "Reunión Sin Preaviso Spoofeado",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT",
            "fecha_publicacion": (before_call - timedelta(days=10)).isoformat(),
            "fecha_programada": fecha_prog.isoformat(),
            "es_obligatoria": True,
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": [socio_user_1.socio.id],
        }

        res_bad = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_bad.status_code == status.HTTP_400_BAD_REQUEST, res_bad.data
        assert "es_obligatoria" in res_bad.data
        assert EventoInstitucional.objects.count() == antes

        payload["es_obligatoria"] = False
        res_ok = api_client.post("/api/v1/expedientes/eventos/", payload, format="json")
        assert res_ok.status_code == status.HTTP_201_CREATED, res_ok.data
        ev = EventoInstitucional.objects.get(pk=res_ok.data["id"])
        assert ev.fecha_publicacion >= before_call

    def test_alta_rechaza_fecha_programada_pasada_o_actual(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        api_client.force_authenticate(user=cd_user)
        antes = EventoInstitucional.objects.count()
        ahora = timezone.now()
        res = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Evento Con Inicio Pasado",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (ahora - timedelta(minutes=5)).isoformat(),
                "es_obligatoria": False,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST, res.data
        assert "fecha_programada" in res.data
        assert EventoInstitucional.objects.count() == antes

    def test_reportar_y_procesar_asistencia_rechazan_biometrico_y_no_guardan_horas_del_lector(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ) -> None:
        ahora = timezone.now()
        prog = ahora - timedelta(hours=3)
        fin = ahora - timedelta(hours=1)
        evento = EventoInstitucional.objects.create(
            titulo="Evento Sin Biometría Forjada",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=prog,
            fecha_fin=fin,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)
        api_client.force_authenticate(user=cd_user)

        for method, url in (
            ("post", f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/"),
            ("post", f"/api/v1/expedientes/eventos/{evento.id}/asistencias/"),
            ("put", f"/api/v1/expedientes/eventos/{evento.id}/asistencias/"),
            ("patch", f"/api/v1/expedientes/eventos/{evento.id}/asistencias/"),
            ("post", f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/"),
        ):
            for extra in (
                {"metodo_captura": MetodoCapturaAsistenciaEnum.BIOMETRICO},
                {"estrategia": MetodoCapturaAsistenciaEnum.BIOMETRICO},
                {
                    "estrategia": MetodoCapturaAsistenciaEnum.MANUAL,
                    "metodo_captura": MetodoCapturaAsistenciaEnum.BIOMETRICO,
                },
            ):
                res_bio = getattr(api_client, method)(
                    url,
                    {
                        **extra,
                        "cerrar_evento": False,
                        "asistencias": [
                            {
                                "socio_id": socio_user_1.socio.id,
                                "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                                "hora_registro": (prog + timedelta(minutes=25)).isoformat(),
                                "hora_salida": fin.isoformat(),
                                "motivo": "Marca fabricada",
                            }
                        ],
                    },
                    format="json",
                )
                assert res_bio.status_code == status.HTTP_400_BAD_REQUEST, (
                    method,
                    url,
                    extra,
                    res_bio.data,
                )
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0

        # En MANUAL tampoco guarda hora_registro, hora_salida ni dispositivo_id del payload
        res_man = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "metodo_captura": MetodoCapturaAsistenciaEnum.MANUAL,
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "hora_registro": (prog + timedelta(minutes=5)).isoformat(),
                        "hora_salida": fin.isoformat(),
                        "dispositivo_id": "RELOJ_FALSO",
                        "motivo": "Presente en planilla",
                    }
                ],
            },
            format="json",
        )
        assert res_man.status_code == status.HTTP_200_OK, res_man.data
        asist_1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asist_1.metodo_captura == MetodoCapturaAsistenciaEnum.MANUAL
        assert asist_1.hora_registro is None
        assert asist_1.hora_salida is None
        assert asist_1.dispositivo_id is None

        # Regresión: fila BIOMETRICO importada conserva marca/horas en MANUAL y rechaza AUSENTE
        hora_in = prog + timedelta(minutes=20)
        asist_bio = AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.TARDE_LEVE,
            hora_registro=hora_in,
            hora_salida=fin,
            minutos_tardanza=20,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="RELOJ_01",
            motivo="",
        )
        res_edit_bio = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "estrategia": MetodoCapturaAsistenciaEnum.MANUAL,
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.JUSTIFICADO,
                        "motivo": "Certificado válido",
                    }
                ],
            },
            format="json",
        )
        assert res_edit_bio.status_code == status.HTTP_200_OK
        asist_bio.refresh_from_db()
        assert asist_bio.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert asist_bio.hora_registro == hora_in
        assert asist_bio.dispositivo_id == "RELOJ_01"

        res_ausente_bio = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "metodo_captura": MetodoCapturaAsistenciaEnum.MANUAL,
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Intento ausente sobre bio",
                    }
                ],
            },
            format="json",
        )
        assert res_ausente_bio.status_code == status.HTTP_400_BAD_REQUEST

    def test_manual_sin_minutos_inventados_y_biometric_sin_motivo_relleno(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ) -> None:
        from expedientes.domain.attendance_strategy import BiometricAttendanceStrategy

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Sin Rellenos",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=False,
            es_sancionable=False,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)
        api_client.force_authenticate(user=cd_user)

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                        "motivo": "Llegó tarde manual",
                    },
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE,
                        "motivo": "Se retiró antes manual",
                    },
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        a1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        a2 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert a1.minutos_tardanza == 0
        assert a2.minutos_retiro_anticipado == 0

        records = BiometricAttendanceStrategy().process(
            evento=evento,
            marcaciones=[{"socio_id": socio_user_1.socio.id, "hora_registro": None}],
            convocados_ids=[socio_user_1.socio.id],
        )
        assert len(records) == 1
        assert records[0].motivo == ""

        # Cierre con fila BIOMETRICO sin motivo rechaza por RF-48 (sin motivo de relleno)
        AsistenciaEvento.objects.filter(evento=evento).delete()
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.TARDE_LEVE,
            hora_registro=ahora - timedelta(hours=2, minutes=40),
            minutos_tardanza=20,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="BIO-01",
            motivo="",
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
            motivo="Presente",
        )
        res_sin_motivo = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/procesar-asistencias/",
            {"cerrar_evento": True},
            format="json",
        )
        assert res_sin_motivo.status_code == status.HTTP_400_BAD_REQUEST
        assert "motivo" in str(res_sin_motivo.data).lower()

        from expedientes.domain.attendance_strategy import ManualAttendanceStrategy

        with pytest.raises(ValueError, match="negativo"):
            ManualAttendanceStrategy().process(
                evento=evento,
                marcaciones=[
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_LEVE,
                        "minutos_tardanza": -5,
                    }
                ],
                convocados_ids=[socio_user_1.socio.id],
            )


@pytest.mark.django_db
class TestWU4ImportadorSeguroYManual:
    """Pruebas TDD de WU-4 (M6, m-01): preservación manual/JUSTIFICADO y errores 400."""

    def test_reimportar_no_pisa_justificado_ni_edicion_manual_previa(
        self, api_client, cd_user, socio_user_1, socio_user_2, make_legacy_socio
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        socio_3 = make_legacy_socio(nro_socio=9103, social_year=5, grupo=58)
        socio_3.numero_socio = 9103
        socio_3.save(update_fields=["numero_socio"])
        socio_user_1.socio.numero_socio = 9101
        socio_user_1.socio.save(update_fields=["numero_socio"])
        socio_user_2.socio.numero_socio = 9102
        socio_user_2.socio.save(update_fields=["numero_socio"])

        prog = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        ) - timedelta(days=1)
        fin = prog + timedelta(hours=2)
        evento = EventoInstitucional.objects.create(
            titulo="Evento Reimportación M6",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=prog - timedelta(days=5),
            fecha_programada=prog,
            fecha_fin=fin,
            tolerancia_tardanza_minutos=15,
            tolerancia_grave_minutos=30,
            tolerancia_retiro_minutos=15,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        for socio in (socio_user_1.socio, socio_user_2.socio, socio_3):
            EventoConvocado.objects.create(evento=evento, socio=socio)

        # socio_1: JUSTIFICADO manual -> no se debe pisar nunca (RF-47)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
            motivo="Certificado médico válido",
        )
        # socio_2: fila BIOMETRICO previa (+40m -> TARDE_GRAVE) editada manualmente a PRESENTE (D8)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            hora_registro=prog + timedelta(minutes=40),
            minutos_tardanza=40,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="BIO-01",
            motivo="Llegada autorizada por CD",
        )
        # socio_3: fila BIOMETRICO sin edición manual (+20m -> TARDE_LEVE) -> sí actualiza estado
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_3,
            estado_asistencia=EstadoAsistenciaEventoEnum.TARDE_LEVE,
            hora_registro=prog + timedelta(minutes=20),
            minutos_tardanza=20,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="BIO-01",
            motivo="",
        )

        h_tarde_grave = (prog + timedelta(minutes=45)).isoformat()
        csv_bytes = (
            "numero_socio,hora_entrada,dispositivo\n"
            f"9101,{h_tarde_grave},BIO-02\n"
            f"9102,{h_tarde_grave},BIO-02\n"
            f"9103,{h_tarde_grave},BIO-02\n"
        ).encode("utf-8")

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("reimp.csv", csv_bytes, content_type="text/csv")},
            format="multipart",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["aplicadas"] == 3

        a1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert a1.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert a1.motivo == "Certificado médico válido"
        assert a1.minutos_tardanza == 45
        assert a1.dispositivo_id == "BIO-02"

        a2 = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert a2.estado_asistencia == EstadoAsistenciaEventoEnum.PRESENTE
        assert a2.motivo == "Llegada autorizada por CD"
        assert a2.minutos_tardanza == 45
        assert a2.dispositivo_id == "BIO-02"

        a3 = AsistenciaEvento.objects.get(evento=evento, socio=socio_3)
        assert a3.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_GRAVE
        assert a3.minutos_tardanza == 45
        assert a3.dispositivo_id == "BIO-02"

    def test_importar_csv_con_campo_excedido_devuelve_400_con_detail(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        socio_user_1.socio.numero_socio = 9104
        socio_user_1.socio.save(update_fields=["numero_socio"])
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento CSV Corrupto",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        api_client.force_authenticate(user=cd_user)

        campo_largo = "x" * 140000
        csv_bad = f"numero_socio,hora_entrada,dispositivo\n9104,10:00,{campo_largo}\n".encode()
        for url in (
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
        ):
            res = api_client.post(
                url,
                {
                    "archivo": SimpleUploadedFile(
                        "giant_field.csv", csv_bad, content_type="text/csv"
                    )
                },
                format="multipart",
            )
            assert res.status_code == status.HTTP_400_BAD_REQUEST
            assert "detail" in res.data

    def test_importar_archivo_mayor_a_2mb_devuelve_400_sin_leerlo_entero(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIRequestFactory, force_authenticate

        from expedientes.views.evento_views import EventoInstitucionalViewSet

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Evento Archivo Grande",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)

        api_client.force_authenticate(user=cd_user)
        big_file = SimpleUploadedFile(
            "grande.csv", b"a" * ((2 * 1024 * 1024) + 1), content_type="text/csv"
        )
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            {"archivo": big_file},
            format="multipart",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "2 MB" in res.data["detail"]

        class _SpyLargeFile:
            name = "gigante.csv"
            size = (2 * 1024 * 1024) + 1

            def read(self, *_args, **_kwargs) -> bytes:
                raise AssertionError("No debe leerse el archivo si size supera 2 MB")

        factory = APIRequestFactory()
        raw_req = factory.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/"
        )
        force_authenticate(raw_req, user=cd_user)
        view = EventoInstitucionalViewSet()
        view.action_map = {}
        drf_req = view.initialize_request(raw_req)
        drf_req.FILES["archivo"] = _SpyLargeFile()

        with pytest.raises(ValidationError, match="2 MB"):
            view._run_biometric_import(drf_req, evento, require_complete_mapping=False)

    def test_importar_dispositivo_mayor_a_100_caracteres_reporta_error_por_fila_sin_500(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        socio_user_1.socio.numero_socio = 9105
        socio_user_1.socio.save(update_fields=["numero_socio"])
        prog = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        ) - timedelta(days=1)
        evento = EventoInstitucional.objects.create(
            titulo="Evento Dispositivo Largo",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=prog - timedelta(days=5),
            fecha_programada=prog,
            fecha_fin=prog + timedelta(hours=2),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        api_client.force_authenticate(user=cd_user)

        dev_120 = "D" * 120
        csv_dev = (
            "numero_socio,hora_entrada,dispositivo\n"
            f"9105,{(prog + timedelta(minutes=5)).isoformat()},{dev_120}\n"
        ).encode("utf-8")

        res_prev = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/vista-previa/",
            {"archivo": SimpleUploadedFile("dev.csv", csv_dev, content_type="text/csv")},
            format="multipart",
        )
        assert res_prev.status_code == status.HTTP_200_OK
        assert res_prev.data["filas_validas"] == 0
        assert res_prev.data["filas_con_error"] == 1
        assert "100" in (res_prev.data["resultados"][0]["error"] or "")

        res_ap = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("dev.csv", csv_dev, content_type="text/csv")},
            format="multipart",
        )
        assert res_ap.status_code == status.HTTP_400_BAD_REQUEST
        assert AsistenciaEvento.objects.filter(evento=evento).count() == 0


@pytest.mark.django_db
class TestWU5NotificacionesYMisConvocatorias:
    """Pruebas TDD de WU-5 (B2, M1, M13): excluidos, hora ART/links/HTML y borradores anulados."""

    def test_guardar_y_notificar_grupo_con_excluidos_no_encola_correo_a_excluidos(
        self, api_client, cd_user, make_legacy_socio
    ) -> None:
        from notifications.models import EmailOutbox

        s_ok_1 = make_legacy_socio(nro_socio=9201, social_year=6, grupo=58)
        s_ok_2 = make_legacy_socio(nro_socio=9202, social_year=6, grupo=58)
        s_excl = make_legacy_socio(nro_socio=9203, social_year=6, grupo=58)

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Reunión G58 Con Excluido B2",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_GRUPO,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (timezone.now() + timedelta(days=6)).isoformat(),
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.GRUPO,
                "grupo_convocado": "58",
                "excluidos_ids": [s_excl.id],
                "notificar": True,
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED, res.data
        ev_id = res.data["id"]

        convocados_ids = set(
            EventoConvocado.objects.filter(evento_id=ev_id).values_list("socio_id", flat=True)
        )
        assert {s_ok_1.id, s_ok_2.id}.issubset(convocados_ids)
        assert s_excl.id not in convocados_ids

        outboxes = list(EmailOutbox.objects.filter(metadata__evento_id=ev_id))
        assert len(outboxes) == len(convocados_ids)
        assert not any(ob.metadata.get("socio_id") == s_excl.id for ob in outboxes)
        assert not EmailOutbox.objects.filter(
            idempotency_key=f"meeting_notice_{ev_id}_socio_{s_excl.id}"
        ).exists()

    def test_correos_convocatoria_y_cancelacion_usan_hora_local_y_hash_link(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from zoneinfo import ZoneInfo

        from notifications.models import EmailOutbox

        art_tz = ZoneInfo("America/Argentina/Buenos_Aires")
        inicio_18_art = timezone.localtime(timezone.now() + timedelta(days=7), art_tz).replace(
            hour=18, minute=0, second=0, microsecond=0
        )

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": 'Reunión <script>alert(1)</script> & "Test"',
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_GRUPO,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sala <b>A</b>",
                "fecha_programada": inicio_18_art.isoformat(),
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
                "notificar": True,
            },
            format="json",
        )
        assert res.status_code == status.HTTP_201_CREATED, res.data
        ev_id = res.data["id"]

        ob = EmailOutbox.objects.get(
            idempotency_key=f"meeting_notice_{ev_id}_socio_{socio_user_1.socio.id}"
        )
        assert "a las 18:00 hs" in ob.body_text
        assert "a las 18:00 hs" in ob.body_html
        assert "21:00 hs" not in ob.body_text
        assert "sancionable" not in ob.body_text.lower()
        assert "DE_GRUPO" not in ob.body_text
        assert "Reunión Institucional" not in ob.body_text
        assert "Asistencia obligatoria" in ob.body_text
        assert "Reunión de Grupo" in ob.body_text
        assert "/#/mis-convocatorias" in ob.body_text
        assert "/#/mis-convocatorias" in ob.body_html
        assert "<script>" not in ob.body_html
        assert "&lt;script&gt;" in ob.body_html
        assert "<b>" not in ob.body_html
        assert "&lt;b&gt;" in ob.body_html

        # Anulación: mismas reglas (hora ART, link /#/, sin enum, html.escape de título y motivo)
        res_anul = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_id}/anular/",
            {"motivo": "Suspensión <img src=x onerror=alert(1)> por corte"},
            format="json",
        )
        assert res_anul.status_code == status.HTTP_200_OK, res_anul.data
        ob_cancel = EmailOutbox.objects.get(
            idempotency_key=f"meeting_cancellation_{ev_id}_socio_{socio_user_1.socio.id}"
        )
        assert "a las 18:00 hs" in ob_cancel.body_text
        assert "a las 18:00 hs" in ob_cancel.body_html
        assert "DE_GRUPO" not in ob_cancel.body_text
        assert "Reunión de Grupo" in ob_cancel.body_text
        assert "/#/mis-convocatorias" in ob_cancel.body_text
        assert "/#/mis-convocatorias" in ob_cancel.body_html
        assert "<script>" not in ob_cancel.body_html
        assert "&lt;script&gt;" in ob_cancel.body_html
        assert "<img" not in ob_cancel.body_html
        assert "&lt;img" in ob_cancel.body_html

        # Cruce medianoche UTC (22:00 ART = 01:00 UTC del día siguiente) + escape ubicacion
        inicio_22_art = timezone.localtime(timezone.now() + timedelta(days=8), art_tz).replace(
            hour=22, minute=0, second=0, microsecond=0
        )
        fecha_art_str = inicio_22_art.strftime("%d/%m/%Y a las 22:00 hs")
        res_ext = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Jornada Nocturna ART",
                "categoria": CategoriaEventoEnum.ACTIVIDAD,
                "tipo": SubtipoActividadEnum.OTRA_ACTIVIDAD,
                "detalle_tarea": "Control operativo en predio",
                "modalidad": ModalidadEventoEnum.PRESENCIAL_EXTERNA,
                "lugar": "Predio Norte",
                "ubicacion": "Av. <u>Central</u> 123",
                "fecha_programada": inicio_22_art.isoformat(),
                "es_obligatoria": False,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
                "notificar": True,
            },
            format="json",
        )
        assert res_ext.status_code == status.HTTP_201_CREATED, res_ext.data
        ob_ext = EmailOutbox.objects.get(
            idempotency_key=f"meeting_notice_{res_ext.data['id']}_socio_{socio_user_1.socio.id}"
        )
        assert fecha_art_str in ob_ext.body_text
        assert fecha_art_str in ob_ext.body_html
        assert "Informativa (sin asistencia obligatoria)" in ob_ext.body_text
        assert "sancionable" not in ob_ext.body_text.lower()
        assert "<u>" not in ob_ext.body_html
        assert "&lt;u&gt;" in ob_ext.body_html

    def test_mis_convocatorias_oculta_borrador_anulado_y_muestra_notificado_anulado(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ) -> None:
        from notifications.models import EmailOutbox

        api_client.force_authenticate(user=cd_user)
        inicio = (timezone.now() + timedelta(days=7)).isoformat()

        # Borrador CREADO -> anulado sin notificar nunca
        res_a = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Borrador Anulado M13",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": inicio,
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
                "notificar": False,
            },
            format="json",
        )
        assert res_a.status_code == status.HTTP_201_CREATED
        ev_a_id = res_a.data["id"]
        assert (
            api_client.post(
                f"/api/v1/expedientes/eventos/{ev_a_id}/anular/",
                {"motivo": "Cancelado antes de difundir"},
                format="json",
            ).status_code
            == status.HTTP_200_OK
        )

        # Evento notificado posteriormente (CREADO -> quitar socio_2 -> POST /notificar/ -> ANULADO)
        res_b = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Notificado Luego Anulado M13",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": inicio,
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id, socio_user_2.socio.id],
                "notificar": False,
            },
            format="json",
        )
        assert res_b.status_code == status.HTTP_201_CREATED
        ev_b_id = res_b.data["id"]
        assert (
            api_client.put(
                f"/api/v1/expedientes/eventos/{ev_b_id}/convocados/",
                {"excluidos_ids": [socio_user_2.socio.id]},
                format="json",
            ).status_code
            == status.HTTP_200_OK
        )
        assert (
            api_client.post(f"/api/v1/expedientes/eventos/{ev_b_id}/notificar/").status_code
            == status.HTTP_200_OK
        )
        # Incluso si el Outbox quedó en FAILED, el evento ya fue notificado formalmente
        EmailOutbox.objects.filter(
            idempotency_key=f"meeting_notice_{ev_b_id}_socio_{socio_user_1.socio.id}"
        ).update(status="FAILED")
        assert (
            api_client.post(
                f"/api/v1/expedientes/eventos/{ev_b_id}/anular/",
                {"motivo": "Reprogramado tras citar"},
                format="json",
            ).status_code
            == status.HTTP_200_OK
        )

        api_client.force_authenticate(user=socio_user_1)
        res_list = api_client.get("/api/v1/expedientes/mis-convocatorias/")
        assert res_list.status_code == status.HTTP_200_OK
        por_id = {item["evento_id"]: item for item in res_list.data}
        assert ev_a_id not in por_id
        assert ev_b_id in por_id
        assert por_id[ev_b_id]["estado"] == EstadoEventoEnum.ANULADO
        assert por_id[ev_b_id]["motivo_cancelacion"] == "Reprogramado tras citar"

        api_client.force_authenticate(user=socio_user_2)
        res_list_2 = api_client.get("/api/v1/expedientes/mis-convocatorias/")
        assert ev_b_id not in {item["evento_id"] for item in res_list_2.data}


@pytest.mark.django_db
class TestWU6MensajesYFechasLocales:
    """Pruebas TDD de WU-6 (M14, m-02): textos sin códigos internos, RF-62 combinado y ART."""

    @staticmethod
    def _assert_sin_jerga_tecnica(msg: str) -> None:
        import re

        assert not re.search(
            r"RF-\d+|Art\.|Opciones:|_[A-Z]{2,}|\bREUNION\b|\bACTIVIDAD\b",
            msg,
        ), f"Mensaje con jerga interna prohibida: {msg!r}"

    def test_mensajes_backend_sin_rf_art_ni_enums_crudos(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        from expedientes.domain.attendance_strategy import AttendanceStrategyFactory

        api_client.force_authenticate(user=cd_user)
        ahora = timezone.now()

        # 1. Mismatch categoría / tipo
        res_tipo = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Categoría Inválida",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoActividadEnum.MANTENIMIENTO_GENERAL,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (ahora + timedelta(days=5)).isoformat(),
                "es_obligatoria": True,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res_tipo.status_code == status.HTTP_400_BAD_REQUEST
        self._assert_sin_jerga_tecnica(str(res_tipo.data["tipo"]))

        # 2. Menos de 2 días hábiles -> motivo_no_sancionable sin "Art. 95"
        res_pre = api_client.post(
            "/api/v1/expedientes/eventos/",
            {
                "titulo": "Sin Preaviso M14",
                "categoria": CategoriaEventoEnum.REUNION,
                "tipo": SubtipoReunionEnum.DE_SUBCOMISION,
                "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
                "lugar": "Sede AVEIT",
                "fecha_programada": (ahora + timedelta(hours=3)).isoformat(),
                "es_obligatoria": False,
                "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
                "socios_ids": [socio_user_1.socio.id],
            },
            format="json",
        )
        assert res_pre.status_code == status.HTTP_201_CREATED
        self._assert_sin_jerga_tecnica(res_pre.data["motivo_no_sancionable"] or "")

        # 3. Cierre sin fecha_fin, estado inválido y motivo vacío (sin RF-61/Opciones/RF-48)
        ev = EventoInstitucional.objects.create(
            titulo="Evento Mensajes M14",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=None,
            estado=EstadoEventoEnum.ABIERTO,
            convocante=cd_user.socio,
            es_obligatoria=False,
        )
        EventoConvocado.objects.create(evento=ev, socio=socio_user_1.socio)

        res_fin = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Ok",
                    }
                ],
            },
            format="json",
        )
        assert res_fin.status_code == status.HTTP_400_BAD_REQUEST
        self._assert_sin_jerga_tecnica(str(res_fin.data["detail"]))

        res_est = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/reportar-asistencia/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": "CUALQUIER_COSA",
                    }
                ],
            },
            format="json",
        )
        assert res_est.status_code == status.HTTP_400_BAD_REQUEST
        self._assert_sin_jerga_tecnica(str(res_est.data))

        res_mot = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "",
                    }
                ],
            },
            format="json",
        )
        assert res_mot.status_code == status.HTTP_400_BAD_REQUEST
        self._assert_sin_jerga_tecnica(str(res_mot.data))

        # 4. Cierre no obligatorio y reporte extemporáneo > 72h (sin Art. ni RF-65)
        ev.fecha_fin = ahora - timedelta(hours=1)
        ev.estado = EstadoEventoEnum.EN_CURSO
        ev.save(update_fields=["fecha_fin", "estado"])
        res_no_obl = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Ok",
                    }
                ],
            },
            format="json",
        )
        assert res_no_obl.status_code == status.HTTP_200_OK
        self._assert_sin_jerga_tecnica(res_no_obl.data["motivo_no_sancionable"] or "")

        ev_72 = EventoInstitucional.objects.create(
            titulo="Evento Extemporáneo M14",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=25),
            fecha_programada=ahora - timedelta(days=15, hours=2),
            fecha_fin=ahora - timedelta(days=15),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_72, socio=socio_user_1.socio)
        res_72 = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_72.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Ok",
                    }
                ],
            },
            format="json",
        )
        assert res_72.status_code == status.HTTP_200_OK
        self._assert_sin_jerga_tecnica(res_72.data["motivo_no_sancionable"] or "")

        with pytest.raises(ValueError) as exc_info:
            AttendanceStrategyFactory.get_strategy("OTRO")
        self._assert_sin_jerga_tecnica(str(exc_info.value))

    def test_cierre_rf62_reporta_conteo_combinado_sin_registro_y_sin_motivo(
        self, api_client, cd_user, socio_user_1, socio_user_2, make_legacy_socio
    ) -> None:
        s3 = make_legacy_socio(nro_socio=9301, social_year=5, grupo=58)
        s4 = make_legacy_socio(nro_socio=9302, social_year=5, grupo=58)
        s5 = make_legacy_socio(nro_socio=9303, social_year=5, grupo=58)

        ahora = timezone.now()
        ev = EventoInstitucional.objects.create(
            titulo="Evento Conteos Cierre",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=6),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        for socio in (socio_user_1.socio, socio_user_2.socio, s3, s4, s5):
            EventoConvocado.objects.create(evento=ev, socio=socio)

        # 2 filas guardadas con motivo vacío, y 3 convocados sin registro
        AsistenciaEvento.objects.create(
            evento=ev,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            motivo="",
        )
        AsistenciaEvento.objects.create(
            evento=ev,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
            motivo="   ",
        )

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/procesar-asistencias/",
            {"cerrar_evento": True},
            format="json",
        )
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        detail = str(res.data["detail"])
        assert "3" in detail
        assert "2" in detail
        assert "Sin registro" in detail
        assert "motivo" in detail.lower()
        self._assert_sin_jerga_tecnica(detail)

        # Ahora completamos los 3 faltantes con motivo, quedando solo 2 sin motivo
        for s in (s3, s4, s5):
            AsistenciaEvento.objects.create(
                evento=ev,
                socio=s,
                estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
                motivo="Presente",
            )
        res_solo_mot = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/procesar-asistencias/",
            {"cerrar_evento": True},
            format="json",
        )
        assert res_solo_mot.status_code == status.HTTP_400_BAD_REQUEST
        detail_mot = str(res_solo_mot.data["detail"])
        assert "2" in detail_mot
        assert "motivo" in detail_mot.lower()
        self._assert_sin_jerga_tecnica(detail_mot)

    def test_evento_nocturno_2230_art_registra_fecha_hecho_y_notificacion_en_fecha_local(
        self, api_client, cd_user, socio_user_1, monkeypatch
    ) -> None:
        from datetime import timezone as dt_tz
        from zoneinfo import ZoneInfo

        from expedientes.services.warning_accumulation_service import WarningAccumulationService

        art_tz = ZoneInfo("America/Argentina/Buenos_Aires")
        prog_art = timezone.localtime(timezone.now(), art_tz).replace(
            hour=22, minute=30, second=0, microsecond=0
        ) - timedelta(days=1)
        expected_local_date = prog_art.date()
        # Guardar explicitamente en UTC (01:30 del día siguiente) para reproducir m-02
        prog_utc = prog_art.astimezone(dt_tz.utc)
        assert prog_utc.date() > expected_local_date

        ev = EventoInstitucional.objects.create(
            titulo="Reunión Nocturna 22:30 ART",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=prog_utc - timedelta(days=7),
            fecha_programada=prog_utc,
            fecha_fin=prog_utc + timedelta(minutes=30),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=ev, socio=socio_user_1.socio)

        fechas_hecho_recibidas = []
        orig_register = WarningAccumulationService.register_warning.__func__

        @classmethod
        def _spy_register(cls, **kwargs):
            fechas_hecho_recibidas.append(kwargs.get("fecha_hecho"))
            return orig_register(cls, **kwargs)

        monkeypatch.setattr(WarningAccumulationService, "register_warning", _spy_register)

        api_client.force_authenticate(user=cd_user)
        res = api_client.post(
            f"/api/v1/expedientes/eventos/{ev.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_LEVE,
                        "motivo": "Llegó tarde a reunión nocturna",
                    }
                ],
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK, res.data
        asist = AsistenciaEvento.objects.get(evento=ev, socio=socio_user_1.socio)
        assert asist.fechaNotificacion == expected_local_date
        assert fechas_hecho_recibidas == [expected_local_date]


@pytest.mark.django_db
class TestWU8MensajesYResguardoMotivo:
    """Pruebas WU-8: etiqueta 'En curso' (m-13) y no sobrescribir motivo con 'Reservado' (m-10)."""

    def test_estado_display_en_curso_unificado_y_no_guarda_motivo_reservado(
        self, api_client, cd_user, td_user, socio_user_1, socio_user_2
    ) -> None:
        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Reunión En Curso WU-8",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=7),
            fecha_programada=ahora - timedelta(hours=2),
            fecha_fin=ahora - timedelta(minutes=15),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            motivo="Motivo real confidencial",
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
        )
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE,
            motivo="Presente a horario",
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
        )

        api_client.force_authenticate(user=socio_user_1)
        res_conv = api_client.get("/api/v1/expedientes/mis-convocatorias/")
        assert res_conv.status_code == status.HTTP_200_OK
        item = next(row for row in res_conv.data if row["evento_id"] == evento.id)
        assert item["estado_display"] == "En curso"

        api_client.force_authenticate(user=cd_user)
        res_ev = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/")
        assert res_ev.status_code == status.HTTP_200_OK
        assert res_ev.data["estado_display"] == "En curso"

        # Enviar "Reservado" no debe sobrescribir ni persistirse como literal
        res_cierre = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Reservado",
                    }
                ],
            },
            format="json",
        )
        assert res_cierre.status_code == status.HTTP_200_OK
        asist = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert asist.motivo == "Motivo real confidencial"


@pytest.mark.django_db
class TestWU10HigienePrivacidadYConcurrencia:
    """Pruebas WU-10: privacidad observaciones/email, D3 buscar-socios y updated_at/locks."""

    def test_asistencia_serializer_oculta_observaciones_si_motivo_reservado_y_omite_socio_email(
        self, api_client, cd_user, make_socio, socio_user_1
    ) -> None:
        ahora = timezone.now()
        fisc = make_socio(legajo="9910", role=Role.AUTORIDAD_SC)
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Privacidad Asistencia WU-10",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=2),
            fecha_fin=ahora - timedelta(minutes=15),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_1.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            motivo="Motivo médico personal reservado",
            observaciones="Diagnóstico clínico confidencial adjunto",
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
        )

        # ADMIN ve el evento ajeno con motivo_reservado=True (oculta motivo, obs y socio_email)
        admin_viewer = make_socio(legajo="9919", role=Role.ADMIN)
        api_client.force_authenticate(user=admin_viewer.user)
        res_admin = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_admin.status_code == status.HTTP_200_OK
        row_admin = next(r for r in res_admin.data if r["socio_id"] == socio_user_1.socio.id)
        assert "socio_email" not in row_admin
        assert row_admin["motivo_reservado"] is True
        assert row_admin["motivo"] == "Reservado"
        assert row_admin["observaciones"] == ""

        # No-ADMIN (AUTORIDAD_SC) no ve el evento ajeno -> 404
        api_client.force_authenticate(user=fisc.user)
        res_fisc = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_fisc.status_code == status.HTTP_404_NOT_FOUND

        # CD (autoridad con acceso) ve motivo/observaciones reales, sin socio_email
        api_client.force_authenticate(user=cd_user)
        res_cd = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")
        assert res_cd.status_code == status.HTTP_200_OK
        row_cd = next(r for r in res_cd.data if r["socio_id"] == socio_user_1.socio.id)
        assert "socio_email" not in row_cd
        assert row_cd["motivo_reservado"] is False
        assert row_cd["motivo"] == "Motivo médico personal reservado"
        assert row_cd["observaciones"] == "Diagnóstico clínico confidencial adjunto"

    def test_buscar_socios_no_usa_fallback_social_year_sin_grupo(
        self, api_client, cd_user, make_socio
    ) -> None:
        socio_sin_grupo = make_socio(legajo="9911", role=Role.SOCIO, social_year=4)

        api_client.force_authenticate(user=cd_user)
        res = api_client.get(
            f"/api/v1/expedientes/eventos/buscar-socios/?q={socio_sin_grupo.last_name}"
        )
        assert res.status_code == status.HTTP_200_OK
        items = _extract_results(res.data)
        found = next(item for item in items if item["id"] == socio_sin_grupo.id)
        assert found["grupo"] is None
        assert found["social_year"] is None

    def test_notificar_anular_fijar_hora_fin_y_sync_actualizan_updated_at(
        self, api_client, cd_user, socio_user_1
    ) -> None:
        ahora = timezone.now()
        old_ts = ahora - timedelta(days=10)

        # 1) Sync NOTIFICADO -> ABIERTO en GET /eventos/ actualiza updated_at
        ev_sync = EventoInstitucional.objects.create(
            titulo="Evento Sync UpdatedAt WU-10",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=5),
            fecha_programada=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.NOTIFICADO,
            convocante=cd_user.socio,
        )
        EventoInstitucional.objects.filter(pk=ev_sync.pk).update(updated_at=old_ts)

        api_client.force_authenticate(user=cd_user)
        res_list = api_client.get("/api/v1/expedientes/eventos/")
        assert res_list.status_code == status.HTTP_200_OK
        ev_sync.refresh_from_db()
        assert ev_sync.estado == EstadoEventoEnum.ABIERTO
        assert ev_sync.updated_at > old_ts

        # 2) POST /notificar/ avanza updated_at y ejecuta bajo bloqueo atómico
        ev_notificar = EventoInstitucional.objects.create(
            titulo="Evento Notificar Atomic WU-10",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=1),
            fecha_programada=ahora + timedelta(days=5),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_notificar, socio=socio_user_1.socio)
        EventoInstitucional.objects.filter(pk=ev_notificar.pk).update(updated_at=old_ts)

        res_notif = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_notificar.id}/notificar/", {}, format="json"
        )
        assert res_notif.status_code == status.HTTP_200_OK
        ev_notificar.refresh_from_db()
        assert ev_notificar.estado == EstadoEventoEnum.NOTIFICADO
        assert ev_notificar.updated_at > old_ts

        # 3) POST /fijar-hora-fin/ avanza updated_at
        ev_fin = EventoInstitucional.objects.create(
            titulo="Evento Hora Fin Atomic WU-10",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=4),
            fecha_programada=ahora - timedelta(hours=2),
            estado=EstadoEventoEnum.ABIERTO,
            convocante=cd_user.socio,
        )
        EventoInstitucional.objects.filter(pk=ev_fin.pk).update(updated_at=old_ts)

        res_fin = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_fin.id}/fijar-hora-fin/",
            {"fecha_fin": (ahora - timedelta(minutes=10)).isoformat()},
            format="json",
        )
        assert res_fin.status_code == status.HTTP_200_OK
        ev_fin.refresh_from_db()
        assert ev_fin.estado == EstadoEventoEnum.EN_CURSO
        assert ev_fin.updated_at > old_ts

        # 4) POST /anular/ avanza updated_at
        ev_anular = EventoInstitucional.objects.create(
            titulo="Evento Anular Atomic WU-10",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=1),
            fecha_programada=ahora + timedelta(days=4),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd_user.socio,
        )
        EventoInstitucional.objects.filter(pk=ev_anular.pk).update(updated_at=old_ts)

        res_anular = api_client.post(
            f"/api/v1/expedientes/eventos/{ev_anular.id}/anular/",
            {"motivo": "Cancelación institucional de prueba WU-10."},
            format="json",
        )
        assert res_anular.status_code == status.HTTP_200_OK
        ev_anular.refresh_from_db()
        assert ev_anular.estado == EstadoEventoEnum.ANULADO
        assert ev_anular.updated_at > old_ts


@pytest.mark.django_db
def test_subcomisiones_convocables_por_rol_con_cantidad_de_habilitados(api_client, make_socio):
    """R1/R21 (revisión visual 02/12): el asistente lista las subcomisiones con su cantidad de
    socios habilitados para todos los roles que gestionan eventos, y rechaza a quien no gestiona."""
    vacia, _ = Subcomision.objects.get_or_create(name="Rifas")
    admin = make_socio(legajo="7401", role=Role.ADMIN)
    autoridad = make_socio(legajo="7402", role=Role.AUTORIDAD_SC)
    socio = make_socio(legajo="7403", role=Role.SOCIO)
    make_socio(legajo="7404", role=Role.SOCIO, is_enabled=False)
    url = "/api/v1/expedientes/eventos/subcomisiones-convocables/"

    api_client.force_authenticate(user=socio.user)
    assert api_client.get(url).status_code == status.HTTP_403_FORBIDDEN

    for usuario in (admin, autoridad):
        api_client.force_authenticate(user=usuario.user)
        res = api_client.get(url)
        assert res.status_code == status.HTTP_200_OK, usuario.role
        por_id = {item["id"]: item for item in res.data}
        computos = por_id[admin.subcomision_id]
        assert computos["nombre"] == admin.subcomision.name
        assert computos["cantidad_socios"] == 3
        assert por_id[vacia.id]["cantidad_socios"] == 0
        nombres = [item["nombre"] for item in res.data]
        assert nombres == sorted(nombres)


@pytest.mark.django_db
def test_grupos_convocables_lista_los_grupos_vigentes_con_cantidad_de_habilitados(
    api_client, make_socio, make_legacy_socio
):
    """R9 (revisión visual 02/12): el asistente ofrece los grupos convocables (años sociales 1 a 7)
    con su cantidad de socios habilitados, en lugar de pedir los números de memoria."""
    anio = timezone.localdate().year
    grupo_sexto = (anio - 1962) - 6
    grupo_cuarto = (anio - 1962) - 4
    make_legacy_socio(nro_socio=7951, social_year=6, grupo=grupo_sexto)
    make_legacy_socio(nro_socio=7952, social_year=6, grupo=grupo_sexto)
    make_legacy_socio(nro_socio=7953, social_year=6, grupo=grupo_sexto, is_enabled=False)
    make_legacy_socio(nro_socio=7954, social_year=4, grupo=grupo_cuarto)
    make_legacy_socio(nro_socio=7955, social_year=6, grupo=(anio - 1962) - 9)
    autoridad = make_socio(legajo="7956", role=Role.AUTORIDAD_SC)
    socio = make_socio(legajo="7957", role=Role.SOCIO)
    url = "/api/v1/expedientes/eventos/grupos-convocables/"

    api_client.force_authenticate(user=socio.user)
    assert api_client.get(url).status_code == status.HTTP_403_FORBIDDEN

    api_client.force_authenticate(user=autoridad.user)
    res = api_client.get(url)
    assert res.status_code == status.HTTP_200_OK
    esperados = sorted((anio - 1962) - anio_social for anio_social in range(1, 8))
    assert [item["grupo"] for item in res.data] == esperados
    por_grupo = {item["grupo"]: item for item in res.data}
    assert por_grupo[grupo_sexto] == {"grupo": grupo_sexto, "anio_social": 6, "cantidad_socios": 2}
    assert por_grupo[grupo_cuarto]["cantidad_socios"] == 1
    assert (anio - 1962) - 9 not in por_grupo
    assert sum(item["cantidad_socios"] for item in res.data) == 3


@pytest.mark.django_db
def test_planilla_expone_grupo_y_nombre_separados_por_columna(
    api_client, cd_user, socio_user_1, socio_user_2, monkeypatch
):
    """SCRUM-138 A-15: una columna por dato (notasPO 276) y Grupo, como en el prototipo del PO."""
    ahora = timezone.now()
    evento = EventoInstitucional.objects.create(
        titulo="Reunión planilla por columnas",
        categoria=CategoriaEventoEnum.REUNION,
        tipo=SubtipoReunionEnum.DE_SUBCOMISION,
        modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
        fecha_publicacion=ahora - timedelta(days=8),
        fecha_programada=ahora - timedelta(hours=3),
        fecha_fin=ahora - timedelta(hours=1),
        estado=EstadoEventoEnum.EN_CURSO,
        convocante=cd_user.socio,
        es_obligatoria=True,
    )
    con_registro, sin_registro = socio_user_1.socio, socio_user_2.socio
    for socio in (con_registro, sin_registro):
        EventoConvocado.objects.create(evento=evento, socio=socio)
    AsistenciaEvento.objects.create(
        evento=evento, socio=con_registro, estado_asistencia=EstadoAsistenciaEventoEnum.PRESENTE
    )
    monkeypatch.setattr(
        "expedientes.views.evento_views.DbGroupMembershipAdapter.group_by_socio_id",
        lambda self, ids: {con_registro.id: 59, sin_registro.id: None},
    )

    api_client.force_authenticate(user=cd_user)
    res = api_client.get(f"/api/v1/expedientes/eventos/{evento.id}/asistencias/")

    assert res.status_code == status.HTTP_200_OK
    filas = {fila["socio_id"]: fila for fila in res.data}
    assert filas[con_registro.id]["socio_grupo"] == "G59"
    assert filas[sin_registro.id]["socio_grupo"] is None
    assert filas[con_registro.id]["socio_apellido"] == con_registro.last_name
    assert filas[con_registro.id]["socio_nombre_pila"] == con_registro.first_name
    assert filas[sin_registro.id]["socio_apellido"] == sin_registro.last_name
    assert filas[con_registro.id]["socio_nombre"] == (
        f"{con_registro.first_name} {con_registro.last_name}"
    )


@pytest.mark.django_db
class TestAusentePorLectorAPI:
    """Convocados without a reader mark are recorded as absent by the reader."""

    MOTIVO_LECTOR = "No registró ingreso en el lector."

    def _evento_con_dos_convocados(self, cd_user, socio_user_1, socio_user_2):
        ahora = timezone.now()
        prog = ahora - timedelta(hours=3)
        evento = EventoInstitucional.objects.create(
            titulo="Reunión Lector Ausentes",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=ahora - timedelta(days=8),
            fecha_programada=prog,
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=cd_user.socio,
            tolerancia_tardanza_minutos=15,
            tolerancia_grave_minutos=30,
            es_obligatoria=True,
        )
        socio_user_1.socio.numero_socio = 6001
        socio_user_1.socio.save(update_fields=["numero_socio"])
        socio_user_2.socio.numero_socio = 6002
        socio_user_2.socio.save(update_fields=["numero_socio"])
        EventoConvocado.objects.create(evento=evento, socio=socio_user_1.socio)
        EventoConvocado.objects.create(evento=evento, socio=socio_user_2.socio)
        return evento, prog

    def _importar_solo_socio_1(self, api_client, evento, prog):
        from django.core.files.uploadedfile import SimpleUploadedFile

        llegada = (prog + timedelta(minutes=2)).isoformat()
        csv_content = f"numero_socio,hora_entrada\n6001,{llegada}\n".encode()
        return api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")},
            format="multipart",
        )

    def test_convocado_sin_marca_queda_ausente_por_lector(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)

        res = self._importar_solo_socio_1(api_client, evento, prog)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["aplicadas"] == 1
        assert res.data["ausentes_por_lector"] == 1
        ausente = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert ausente.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert ausente.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert ausente.hora_registro is None
        assert ausente.hora_salida is None
        assert ausente.motivo == self.MOTIVO_LECTOR
        presente = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert presente.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert presente.hora_registro is not None

    def test_convocado_con_fila_con_error_no_queda_ausente(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        from django.core.files.uploadedfile import SimpleUploadedFile

        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        llegada = (prog + timedelta(minutes=2)).isoformat()
        csv_content = f"numero_socio,hora_entrada\n6001,{llegada}\n6002,no-es-una-fecha\n".encode()

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")},
            format="multipart",
        )

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["aplicadas"] == 1
        assert res.data["ignoradas"] == 1
        assert res.data["ausentes_por_lector"] == 0
        assert not AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_2.socio).exists()

    def test_no_pisa_lo_cargado_por_el_responsable(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_user_2.socio,
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO,
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
            motivo="Presentó certificado médico.",
        )
        api_client.force_authenticate(user=cd_user)

        res = self._importar_solo_socio_1(api_client, evento, prog)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["ausentes_por_lector"] == 0
        fila = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert fila.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert fila.metodo_captura == MetodoCapturaAsistenciaEnum.MANUAL
        assert fila.motivo == "Presentó certificado médico."

    def test_cierre_con_ausente_por_lector_conserva_el_origen(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        self._importar_solo_socio_1(api_client, evento, prog)

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/reportar-asistencia/",
            {
                "cerrar_evento": True,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Asistencia registrada por el lector.",
                    },
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": self.MOTIVO_LECTOR,
                    },
                ],
            },
            format="json",
        )

        assert res.status_code == status.HTTP_200_OK, res.data
        ausente = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert ausente.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert ausente.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert ausente.motivo == self.MOTIVO_LECTOR

    def test_cambio_del_responsable_pasa_el_origen_a_manual(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        self._importar_solo_socio_1(api_client, evento, prog)

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "metodo_captura": "MANUAL",
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Llegó a horario y no registró su huella.",
                    }
                ],
            },
            format="json",
        )

        assert res.status_code == status.HTTP_200_OK, res.data
        fila = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert fila.estado_asistencia == EstadoAsistenciaEventoEnum.PRESENTE
        assert fila.metodo_captura == MetodoCapturaAsistenciaEnum.MANUAL
        assert fila.motivo == "Llegó a horario y no registró su huella."

    def _aplicar_csv(self, api_client, evento, csv_content: bytes):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/importar-lector/aplicar/",
            {"archivo": SimpleUploadedFile("reloj.csv", csv_content, content_type="text/csv")},
            format="multipart",
        )

    def test_convocado_con_dispositivo_invalido_no_queda_ausente(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        llegada = (prog + timedelta(minutes=2)).isoformat()
        equipo_largo = "X" * 101
        csv_content = (
            f"numero_socio,hora_entrada,equipo\n6001,{llegada},R1\n6002,{llegada},{equipo_largo}\n"
        ).encode()

        res = self._aplicar_csv(api_client, evento, csv_content)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["aplicadas"] == 1
        assert res.data["ignoradas"] == 1
        assert res.data["ausentes_por_lector"] == 0
        assert not AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_2.socio).exists()

    def test_reaplicar_el_archivo_no_duplica_ausentes(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        self._importar_solo_socio_1(api_client, evento, prog)

        res = self._importar_solo_socio_1(api_client, evento, prog)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["ausentes_por_lector"] == 0
        filas = AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_2.socio)
        assert filas.count() == 1
        assert filas.get().motivo == self.MOTIVO_LECTOR

    def test_convocado_deshabilitado_no_queda_ausente(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        socio_user_2.socio.is_enabled = False
        socio_user_2.socio.save(update_fields=["is_enabled"])
        api_client.force_authenticate(user=cd_user)

        res = self._importar_solo_socio_1(api_client, evento, prog)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["ausentes_por_lector"] == 0
        assert not AsistenciaEvento.objects.filter(evento=evento, socio=socio_user_2.socio).exists()

    def test_evento_sin_nomina_usa_el_criterio_de_convocatoria(
        self, api_client, cd_user, socio_user_1, socio_user_2, monkeypatch
    ):
        from expedientes.services.meeting_notice_notification_service import (
            MeetingNoticeNotificationService,
        )

        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        EventoConvocado.objects.filter(evento=evento).delete()
        monkeypatch.setattr(
            MeetingNoticeNotificationService,
            "resolve_convocados",
            classmethod(lambda cls, ev, *a, **k: [socio_user_1.socio, socio_user_2.socio]),
        )
        api_client.force_authenticate(user=cd_user)

        res = self._importar_solo_socio_1(api_client, evento, prog)

        assert res.status_code == status.HTTP_200_OK, res.data
        assert res.data["ausentes_por_lector"] == 1
        ausente = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert ausente.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert ausente.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO

    def test_guardar_ausente_por_lector_sin_cambios_conserva_el_origen(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        self._importar_solo_socio_1(api_client, evento, prog)

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "metodo_captura": "MANUAL",
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_2.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": self.MOTIVO_LECTOR,
                    }
                ],
            },
            format="json",
        )

        assert res.status_code == status.HTTP_200_OK, res.data
        fila = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_2.socio)
        assert fila.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
        assert fila.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert fila.motivo == self.MOTIVO_LECTOR

    def test_fichado_en_el_lector_no_puede_pasar_a_ausente(
        self, api_client, cd_user, socio_user_1, socio_user_2
    ):
        evento, prog = self._evento_con_dos_convocados(cd_user, socio_user_1, socio_user_2)
        api_client.force_authenticate(user=cd_user)
        self._importar_solo_socio_1(api_client, evento, prog)

        res = api_client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/asistencias/",
            {
                "metodo_captura": "MANUAL",
                "cerrar_evento": False,
                "asistencias": [
                    {
                        "socio_id": socio_user_1.socio.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Intento de pasarlo a ausente.",
                    }
                ],
            },
            format="json",
        )

        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert "No se puede pasar a Ausente" in str(res.data)
        fila = AsistenciaEvento.objects.get(evento=evento, socio=socio_user_1.socio)
        assert fila.estado_asistencia != EstadoAsistenciaEventoEnum.AUSENTE
        assert fila.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert fila.hora_registro is not None
