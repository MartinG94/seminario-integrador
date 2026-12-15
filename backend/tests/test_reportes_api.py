"""Pruebas unitarias e integración de la API de Reportes e Indicadores (SCRUM-63)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    ClasificacionExpedienteEnum,
    EstadoExpedienteEnum,
    Expediente,
)
from socios.models import Role, Socio, Subcomision

User = get_user_model()


@pytest.fixture
def auth_client(base_subcomision):
    user = User.objects.create_user(
        username="td_tester",
        email="td@aveit.org.ar",
        password="password123",
    )
    Socio.objects.create(
        user=user,
        legajo="90001",
        first_name="Tester",
        last_name="Tribunal",
        email="td@aveit.org.ar",
        subcomision=base_subcomision,
        social_year=5,
        role=Role.TD,
        is_enabled=True,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def base_subcomision():
    sub, _ = Subcomision.objects.get_or_create(
        name="Gestión Social y Ambiental",
        defaults={"description": "GSA"},
    )
    return sub


@pytest.fixture
def sample_socio(base_subcomision):
    user = User.objects.create_user(
        username="11779",
        email="diego@aveit.org.ar",
        first_name="Diego Gabriel",
        last_name="Sanchez Turu Michel",
    )
    socio, _ = Socio.objects.get_or_create(
        legajo="87414",
        defaults={
            "user": user,
            "first_name": "Diego Gabriel",
            "last_name": "Sanchez Turu Michel",
            "email": "diego@aveit.org.ar",
            "subcomision": base_subcomision,
            "social_year": 6,
            "role": Role.SOCIO,
            "is_enabled": True,
        },
    )
    return socio


@pytest.fixture
def sample_expediente(sample_socio):
    exp = Expediente.objects.create(
        numero="EXP-TEST-001/2026",
        socio=sample_socio,
        motivo="Reconocimiento por participación destacada en eventos",
        puntos=Decimal("2.00"),
        estado=EstadoExpedienteEnum.EMITIDO,
        clasificacion=ClasificacionExpedienteEnum.GSA,
    )
    return exp


@pytest.mark.django_db
class TestReportesAPI:
    """Verifica los endpoints analíticos de la pantalla de Reportes."""

    def test_reportes_t01_metrics(self, auth_client, sample_expediente):
        url = reverse("expedientes:reportes-t01")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data

        assert "kpis" in data
        assert "tiempo_vida_promedio_dias" in data["kpis"]
        assert data["kpis"]["tiempo_vida_promedio_dias"] >= 0

        assert "expedientes_por_clasificacion" in data
        assert isinstance(data["expedientes_por_clasificacion"], list)
        assert len(data["expedientes_por_clasificacion"]) > 0

        assert "distribucion_por_grupo" in data
        assert "distribucion_puntos" in data

    def test_reportes_reuniones_metrics(self, auth_client):
        url = reverse("expedientes:reportes-reuniones")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data

        assert "kpis" in data
        assert "expedientes_por_categoria" in data
        assert "proporcion_aprobacion" in data
        assert "socios_por_grupo" in data

    def test_reportes_reuniones_metrics_con_expedientes(self, auth_client, sample_socio):
        Expediente.objects.create(
            numero="EXP-REU-001/2026",
            socio=sample_socio,
            motivo="Inasistencia injustificada a asamblea ordinaria",
            puntos=Decimal("-2.00"),
            estado=EstadoExpedienteEnum.EMITIDO,
            clasificacion=ClasificacionExpedienteEnum.GSA,
        )
        Expediente.objects.create(
            numero="EXP-REU-002/2026",
            socio=sample_socio,
            motivo="Inasistencia a reunión de subcomisión",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.CREADO,
            clasificacion=ClasificacionExpedienteEnum.GSA,
        )

        url = reverse("expedientes:reportes-reuniones")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data
        assert data["kpis"]["expedientes_generados"] == 2
        tipos = {row["tipo"]: row["cantidad"] for row in data["proporcion_aprobacion"]}
        assert tipos["Aprobado por TD"] == 1
        assert tipos["En Trámite"] == 1

    def test_reportes_subcomisiones_list(self, auth_client, base_subcomision):
        url = reverse("expedientes:reportes-subcomisiones")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        assert isinstance(response.data, list)
        nombres = [s["nombre"] for s in response.data]
        assert base_subcomision.name in nombres

    def test_reportes_subcomision_detail_and_intra_inter(
        self, auth_client, base_subcomision, sample_expediente
    ):
        url = reverse("expedientes:reportes-subcomision")
        response = auth_client.get(f"{url}?subcomision_id={base_subcomision.id}")

        assert response.status_code == status.HTTP_200_OK
        data = response.data

        assert "subcomision" in data
        assert data["subcomision"]["id"] == base_subcomision.id

        assert "intra_vs_inter" in data
        assert len(data["intra_vs_inter"]) == 2
        # Gráfico de barras acordado: Intra vs Inter
        tipos = [b["tipo"] for b in data["intra_vs_inter"]]
        assert any("Intra-Subcomisión" in t for t in tipos)
        assert any("Inter-Subcomisiones" in t for t in tipos)

        assert "tabla_socios" in data
        assert isinstance(data["tabla_socios"], list)
        assert len(data["tabla_socios"]) > 0

    def test_reportes_historico_records_highscores(self, auth_client, sample_expediente):
        url = reverse("expedientes:reportes-historico-records")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data

        assert "record_absoluto" in data
        assert data["record_absoluto"] is None
        assert data["top_historico"] == []
        assert data["kpis"]["total_expedientes_historicos"] == Expediente.objects.count()
        assert isinstance(data["serie_anual"], list)
        assert isinstance(data["distribucion_historica_puntos"], list)

    def test_patch_expediente_clasificacion(self, auth_client, sample_expediente):
        url = reverse(
            "expedientes:expediente-clasificacion-patch",
            kwargs={"pk": sample_expediente.pk},
        )
        response = auth_client.patch(url, {"clasificacion": "CD"}, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["clasificacion"] == "CD"

        sample_expediente.refresh_from_db()
        assert sample_expediente.clasificacion == ClasificacionExpedienteEnum.CD

    def test_patch_expediente_clasificacion_invalida(self, auth_client, sample_expediente):
        url = reverse(
            "expedientes:expediente-clasificacion-patch",
            kwargs={"pk": sample_expediente.pk},
        )
        response = auth_client.patch(
            url, {"clasificacion": "CLASIFICACION_INEXISTENTE"}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_patch_expediente_clasificacion_td_only_and_dynamic_catalog(
        self, auth_client, sample_expediente, base_subcomision
    ):
        from core.domain.system_parameters import DEFAULT_CLASIFICACIONES_EXPEDIENTE
        from core.models import SystemParameterChange

        url = reverse(
            "expedientes:expediente-clasificacion-patch",
            kwargs={"pk": sample_expediente.pk},
        )

        # CD role must be rejected (403)
        cd_user = User.objects.create_user(username="cd_only", password="password123")
        Socio.objects.create(
            user=cd_user,
            legajo="90002",
            first_name="CD",
            last_name="User",
            email="cd_only@aveit.org.ar",
            subcomision=base_subcomision,
            social_year=5,
            role=Role.CD,
            is_enabled=True,
        )
        cd_client = APIClient()
        cd_client.force_authenticate(user=cd_user)
        assert cd_client.patch(url, {"clasificacion": "CD"}, format="json").status_code == 403

        # Involved TD member must be rejected (403)
        involved_user = sample_expediente.socio.user
        sample_expediente.socio.role = Role.TD
        sample_expediente.socio.save(update_fields=["role"])
        involved_client = APIClient()
        involved_client.force_authenticate(user=involved_user)
        assert (
            involved_client.patch(url, {"clasificacion": "CD"}, format="json").status_code == 403
        )

        # Custom active classification works, inactive is rejected (400)
        catalog = [dict(item) for item in DEFAULT_CLASIFICACIONES_EXPEDIENTE] + [
            {"codigo": "BECAS", "etiqueta": "Becas Estudiantiles", "activo": True},
            {"codigo": "INACTIVA", "etiqueta": "Inactiva", "activo": False},
        ]
        SystemParameterChange.objects.create(key="clasificaciones_expediente", value=catalog)

        assert auth_client.patch(url, {"clasificacion": "INACTIVA"}, format="json").status_code == (
            400
        )
        res_ok = auth_client.patch(url, {"clasificacion": "becas"}, format="json")
        assert res_ok.status_code == status.HTTP_200_OK
        assert res_ok.data["clasificacion"] == "BECAS"
        assert res_ok.data["clasificacion_display"] == "Becas Estudiantiles"

    def test_distribucion_clasificacion_includes_inactive_and_custom(self, sample_socio):
        from core.domain.system_parameters import DEFAULT_CLASIFICACIONES_EXPEDIENTE
        from core.models import SystemParameterChange
        from expedientes.services.reportes_service import ReportesService

        catalog = [dict(item) for item in DEFAULT_CLASIFICACIONES_EXPEDIENTE] + [
            {"codigo": "ARCHIVADA", "etiqueta": "Área Archivada", "activo": False},
        ]
        SystemParameterChange.objects.create(key="clasificaciones_expediente", value=catalog)

        Expediente.objects.create(
            numero="EXP-INACT-001/2026",
            socio=sample_socio,
            motivo="Caso área archivada",
            clasificacion="ARCHIVADA",
        )
        dist = ReportesService._calcular_distribucion_clasificacion(Expediente.objects.all())
        match = next((d for d in dist if d["clasificacion"] == "ARCHIVADA"), None)
        assert match is not None
        assert match["label"] == "Área Archivada"
        assert match["cantidad"] == 1

    def test_distribucion_puntos_separates_llamados_y_felicitaciones(self, sample_socio):
        from expedientes.services.reportes_service import ReportesService

        Expediente.objects.create(
            numero="EXP-PTS-1/2026",
            socio=sample_socio,
            motivo="Llamado leve",
            puntos=Decimal("-0.25"),
        )
        Expediente.objects.create(
            numero="EXP-PTS-2/2026",
            socio=sample_socio,
            motivo="Felicitación",
            puntos=Decimal("0.25"),
        )
        Expediente.objects.create(
            numero="EXP-PTS-3/2026",
            socio=sample_socio,
            motivo="Sanción",
            puntos=Decimal("-2.00"),
        )
        Expediente.objects.create(
            numero="EXP-PTS-4/2026",
            socio=sample_socio,
            motivo="Neutro",
            puntos=Decimal("0.00"),
        )

        dist = ReportesService._calcular_distribucion_puntos(Expediente.objects.all())
        by_label = {item["label"]: item for item in dist}
        assert by_label["Llamado de Atención"] == {
            "puntaje": None,
            "label": "Llamado de Atención",
            "tipo": "negativo",
            "cantidad": 1,
        }
        assert by_label["Felicitación"] == {
            "puntaje": None,
            "label": "Felicitación",
            "tipo": "positivo",
            "cantidad": 1,
        }
        assert by_label["-2 pts"]["tipo"] == "negativo"
        assert by_label["0 pts"]["tipo"] == "neutro"
        assert not any(item["puntaje"] in (0.25, -0.25) for item in dist)

    def test_reportes_reuniones_anio_filter_and_anios_disponibles(self, auth_client, sample_socio):
        from datetime import datetime
        from datetime import timezone as dt_timezone

        e25 = Expediente.objects.create(
            numero="EXP-REU-2025/2025",
            socio=sample_socio,
            motivo="Inasistencia reunión 2025",
            puntos=Decimal("-1.00"),
        )
        e26 = Expediente.objects.create(
            numero="EXP-REU-2026/2026",
            socio=sample_socio,
            motivo="Inasistencia reunión 2026",
            puntos=Decimal("-1.50"),
        )
        Expediente.objects.filter(pk=e25.pk).update(
            created_at=datetime(2025, 5, 10, tzinfo=dt_timezone.utc)
        )
        Expediente.objects.filter(pk=e26.pk).update(
            created_at=datetime(2026, 5, 10, tzinfo=dt_timezone.utc)
        )

        url = reverse("expedientes:reportes-reuniones")
        response = auth_client.get(f"{url}?anio=2025")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["anios_disponibles"] == [2026, 2025]
        assert response.data["kpis"]["expedientes_generados"] == 1

    def test_expediente_serializers_and_filter_expose_clasificacion(self, sample_expediente):
        from expedientes.filters import ExpedienteFilter
        from expedientes.serializers import ExpedienteListSerializer

        data = ExpedienteListSerializer(
            Expediente.objects.filter(pk=sample_expediente.pk), many=True
        ).data
        assert data[0]["clasificacion"] == "GSA"
        assert data[0]["clasificacion_display"] == "Gestión Social y Ambiental"

        assert (
            ExpedienteFilter({"clasificacion": "gsa"}, queryset=Expediente.objects.all()).qs.count()
            == 1
        )
        assert (
            ExpedienteFilter({"concepto": "gsa"}, queryset=Expediente.objects.all()).qs.count()
            == 1
        )

    def test_historico_records_incluye_socios_historicos_de_libro_mayor(
        self, sample_socio, sample_expediente
    ):
        from django.contrib.auth import get_user_model

        from expedientes.models import (
            AsientoLibroMayor,
            EstadoResolucionEnum,
            Resolucion,
            TipoAsientoLibroMayorEnum,
        )
        from expedientes.services.reportes_service import ReportesService
        from socios.models import Socio

        user_hist = get_user_model().objects.create_user(username="99881")
        egresado = Socio.objects.create(
            user=user_hist,
            legajo="99881",
            numero_socio=11263,
            first_name="Franco",
            last_name="Ermeninto",
            email="franco.e@aveit.utn.edu.ar",
            social_year=6,
            is_enabled=False,
        )
        res = Resolucion.objects.create(
            expediente=sample_expediente,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=sample_expediente.numero,
            puntos_finales=Decimal("17.00"),
            created_by=user_hist,
        )
        AsientoLibroMayor.objects.create(
            resolucion=res,
            expediente=sample_expediente,
            socio=egresado,
            nro_socio=11263,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("17.00"),
            hash_anterior="0" * 64,
            hash_transaccion="a" * 64,
        )
        AsientoLibroMayor.objects.create(
            resolucion=res,
            expediente=sample_expediente,
            socio=sample_socio,
            nro_socio=sample_socio.numero_socio,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("5.00"),
            hash_anterior="0" * 64,
            hash_transaccion="b" * 64,
        )

        hist = ReportesService.obtener_historico_y_records()
        assert hist["top_historico"][0]["socio_numero"] == 11263
        assert hist["top_historico"][0]["puntaje_historico"] == 17.0
        assert hist["record_absoluto"]["socio_numero"] == 11263

    def test_reportes_t01_y_subcomision_filtran_por_anio(self, auth_client, sample_socio):
        from datetime import datetime
        from datetime import timezone as dt_timezone

        e24 = Expediente.objects.create(
            numero="EXP-T01-2024/2024",
            socio=sample_socio,
            motivo="Expediente 2024",
            puntos=Decimal("2.00"),
        )
        e26 = Expediente.objects.create(
            numero="EXP-T01-2026/2026",
            socio=sample_socio,
            motivo="Expediente 2026",
            puntos=Decimal("-1.00"),
        )
        Expediente.objects.filter(pk=e24.pk).update(
            created_at=datetime(2024, 6, 1, tzinfo=dt_timezone.utc)
        )
        Expediente.objects.filter(pk=e26.pk).update(
            created_at=datetime(2026, 6, 1, tzinfo=dt_timezone.utc)
        )

        res_t01 = auth_client.get(f"{reverse('expedientes:reportes-t01')}?anio=2024")
        assert res_t01.status_code == status.HTTP_200_OK
        assert res_t01.data["anios_disponibles"] == [2026, 2024]
        assert res_t01.data["kpis"]["expedientes_generados"] == 1
        assert res_t01.data["distribucion_por_grupo"][0]["grupo"] == "G56"

        res_t01_2026 = auth_client.get(f"{reverse('expedientes:reportes-t01')}?anio=2026")
        assert res_t01_2026.status_code == status.HTTP_200_OK
        assert res_t01_2026.data["distribucion_por_grupo"][0]["grupo"] == "G58"

        res_t01_all = auth_client.get(reverse("expedientes:reportes-t01"))
        assert res_t01_all.status_code == status.HTTP_200_OK
        grupos_all = {g["grupo"] for g in res_t01_all.data["distribucion_por_grupo"]}
        assert grupos_all == {"G56", "G58"}

        res_sub = auth_client.get(
            f"{reverse('expedientes:reportes-subcomision')}?subcomision_id={sample_socio.subcomision_id}&anio=2024"
        )
        assert res_sub.status_code == status.HTTP_200_OK
        assert res_sub.data["anios_disponibles"] == [2026, 2024]
        assert res_sub.data["kpis"]["puntaje_ciclo_t01"] == 2.0
