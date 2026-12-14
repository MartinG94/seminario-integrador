"""Tests para Balance Cuatrimestral Art. 137 (SCRUM-124) y Reportes reales sin mocks."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    AsientoLibroMayor,
    ConceptoExpedienteEnum,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
    TipoAsientoLibroMayorEnum,
)
from expedientes.services.balance_cuatrimestral_service import BalanceCuatrimestralService
from expedientes.services.reportes_service import ReportesService
from socios.models import Role, Socio, Subcomision

User = get_user_model()
TZ_BA = ZoneInfo("America/Argentina/Buenos_Aires")


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def subcom_computos(db) -> Subcomision:
    sub, _ = Subcomision.objects.get_or_create(name="Cómputos")
    return sub


@pytest.fixture
def subcom_gsa(db) -> Subcomision:
    sub, _ = Subcomision.objects.get_or_create(name="GSA")
    return sub


@pytest.fixture
def actores_balance(db, subcom_computos, subcom_gsa):
    td_user = User.objects.create_user(username="td_bal", email="td_bal@aveit.test", password="pw")
    td_socio = Socio.objects.create(
        user=td_user,
        numero_socio=91001,
        legajo="91001",
        first_name="Tribunal",
        last_name="Admin",
        email=td_user.email,
        subcomision=subcom_computos,
        social_year=5,
        role=Role.TD,
        is_enabled=True,
    )

    socio_u = User.objects.create_user(
        username="soc_bal", email="soc_bal@aveit.test", password="pw"
    )
    socio_jr = Socio.objects.create(
        user=socio_u,
        numero_socio=91002,
        legajo="91002",
        first_name="Lucía",
        last_name="Junior",
        email=socio_u.email,
        subcomision=subcom_computos,
        social_year=2,
        role=Role.SOCIO,
        is_enabled=True,
    )

    sr_u = User.objects.create_user(username="sr_bal", email="sr_bal@aveit.test", password="pw")
    socio_sr3 = Socio.objects.create(
        user=sr_u,
        numero_socio=91003,
        legajo="91003",
        first_name="Tomás",
        last_name="SeniorTres",
        email=sr_u.email,
        subcomision=subcom_gsa,
        social_year=3,
        role=Role.SOCIO,
        is_enabled=True,
    )
    return {"td_user": td_user, "td_socio": td_socio, "jr": socio_jr, "sr3": socio_sr3}


@pytest.mark.django_db
class TestBalanceCuatrimestral:
    URL_JSON = "/api/v1/expedientes/reportes/balance-cuatrimestral/"
    URL_PDF = "/api/v1/expedientes/reportes/balance-cuatrimestral/pdf/"
    URL_CSV = "/api/v1/expedientes/reportes/balance-cuatrimestral/csv/"

    def test_rbac_balance_cuatrimestral(self, api_client, actores_balance):
        assert api_client.get(self.URL_JSON).status_code == status.HTTP_401_UNAUTHORIZED

        api_client.force_authenticate(user=actores_balance["jr"].user)
        assert api_client.get(self.URL_JSON).status_code == status.HTTP_403_FORBIDDEN
        assert api_client.get(self.URL_PDF).status_code == status.HTTP_403_FORBIDDEN
        assert api_client.get(self.URL_CSV).status_code == status.HTTP_403_FORBIDDEN

        api_client.force_authenticate(user=actores_balance["td_user"])
        assert api_client.get(self.URL_JSON).status_code == status.HTTP_200_OK

    def test_validacion_cuatrimestre_invalido(self, api_client, actores_balance):
        with pytest.raises(ValueError):
            BalanceCuatrimestralService.generar(anio=2026, cuatrimestre=3)

        api_client.force_authenticate(user=actores_balance["td_user"])
        res = api_client.get(f"{self.URL_JSON}?anio=2026&cuatrimestre=3")
        assert res.status_code == status.HTTP_400_BAD_REQUEST

    def test_agregacion_libro_mayor_y_categorias_1_2_vs_3_6(
        self, api_client, actores_balance, subcom_gsa
    ):
        td_user = actores_balance["td_user"]
        jr = actores_balance["jr"]
        sr3 = actores_balance["sr3"]

        exp1 = Expediente.objects.create(
            numero="EXP-BAL-001",
            socio=jr,
            titulo="Falta en reunión",
            motivo="Inasistencia",
            concepto=ConceptoExpedienteEnum.COMP,
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        res1 = Resolucion.objects.create(
            expediente=exp1,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-BAL-001",
            puntos_finales=Decimal("-2.00"),
            created_by=td_user,
        )
        AsientoLibroMayor.objects.create(
            resolucion=res1,
            expediente=exp1,
            socio=jr,
            nro_socio=jr.numero_socio,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("-2.00"),
            hash_anterior="0" * 64,
            hash_transaccion="a" * 64,
            created_at=datetime(2026, 3, 15, 10, 0, tzinfo=TZ_BA),
        )

        exp2 = Expediente.objects.create(
            numero="EXP-BAL-002",
            socio=sr3,
            titulo="Mérito institucional",
            motivo="Colaboración",
            concepto=ConceptoExpedienteEnum.GSA,
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        res2 = Resolucion.objects.create(
            expediente=exp2,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-BAL-002",
            puntos_finales=Decimal("3.50"),
            created_by=td_user,
        )
        AsientoLibroMayor.objects.create(
            resolucion=res2,
            expediente=exp2,
            socio=sr3,
            nro_socio=sr3.numero_socio,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("3.50"),
            hash_anterior="0" * 64,
            hash_transaccion="b" * 64,
            created_at=datetime(2026, 4, 20, 12, 0, tzinfo=TZ_BA),
        )
        # Asiento en 2do cuatrimestre (no debe contar en saldo_periodo del C1, pero sí en C2)
        exp3 = Expediente.objects.create(
            numero="EXP-BAL-003",
            socio=sr3,
            titulo="Mérito C2",
            motivo="Colaboración C2",
            concepto=ConceptoExpedienteEnum.GSA,
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        res3 = Resolucion.objects.create(
            expediente=exp3,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-BAL-003",
            puntos_finales=Decimal("1.00"),
            created_by=td_user,
        )
        AsientoLibroMayor.objects.create(
            resolucion=res3,
            expediente=exp3,
            socio=sr3,
            nro_socio=sr3.numero_socio,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("1.00"),
            hash_anterior="b" * 64,
            hash_transaccion="c" * 64,
            created_at=datetime(2026, 8, 10, 12, 0, tzinfo=TZ_BA),
        )

        bal1 = BalanceCuatrimestralService.generar(anio=2026, cuatrimestre=1)
        bal2 = BalanceCuatrimestralService.generar(anio=2026, cuatrimestre=1)
        assert bal1["sha256_hash"] == bal2["sha256_hash"]
        assert len(bal1["sha256_hash"]) == 64

        assert bal1["kpis"]["puntos_positivos"] == 3.5
        assert bal1["kpis"]["puntos_negativos"] == -2.0
        assert bal1["kpis"]["saldo_periodo"] == 1.5
        assert bal1["kpis"]["total_junior"] == 1
        assert bal1["kpis"]["total_senior"] == 2  # td_socio (5to) + sr3 (3ro)

        nomina = {row["numero_socio"]: row for row in bal1["nomina_socios"]}
        assert nomina[91002]["categoria_display"] == "Junior"
        assert nomina[91002]["saldo_periodo"] == -2.0
        assert nomina[91003]["categoria_display"] == "Senior"
        assert nomina[91003]["saldo_periodo"] == 3.5
        assert nomina[91003]["saldo_acumulado"] == 3.5

        # Verificar PDF y CSV endpoints
        api_client.force_authenticate(user=td_user)
        pdf_res = api_client.get(f"{self.URL_PDF}?anio=2026&cuatrimestre=1")
        assert pdf_res.status_code == status.HTTP_200_OK
        assert pdf_res["Content-Type"] == "application/pdf"
        assert pdf_res["X-Content-Type-Options"] == "nosniff"
        assert pdf_res["Cache-Control"] == "no-store"
        assert len(pdf_res["X-Report-SHA256"]) == 64
        assert pdf_res.content.startswith(b"%PDF")

        csv_res = api_client.get(
            f"{self.URL_CSV}?anio=2026&cuatrimestre=1&subcomision_id={subcom_gsa.id}"
        )
        assert csv_res.status_code == status.HTTP_200_OK
        assert csv_res.content.startswith(b"\xef\xbb\xbf")
        assert len(csv_res["X-Report-SHA256"]) == 64
        csv_text = csv_res.content.decode("utf-8-sig")
        assert "SeniorTres" in csv_text
        assert "3.50" in csv_text
        assert "Junior" not in csv_text

    def test_reportes_sin_datos_retornan_ceros_y_listas_vacias(self, db, subcom_computos):
        t01 = ReportesService.obtener_metricas_t01()
        assert t01["kpis"]["expedientes_generados"] == 0
        assert t01["kpis"]["tiempo_vida_promedio_dias"] == 0.0
        assert t01["expedientes_por_clasificacion"] == []
        assert t01["distribucion_por_grupo"] == []
        assert t01["distribucion_puntos"] == []

        reuniones = ReportesService.obtener_metricas_reuniones()
        assert reuniones["kpis"]["expedientes_generados"] == 0
        assert reuniones["kpis"]["socios_alcanzados"] == 0
        assert reuniones["kpis"]["puntos_por_inasistencias"] == 0.0
        assert reuniones["expedientes_por_categoria"] == []
        assert reuniones["proporcion_aprobacion"] == []
        assert reuniones["socios_por_grupo"] == []

        sub = ReportesService.obtener_metricas_subcomision(subcom_computos.id)
        assert sub["kpis"]["puntaje_ciclo_t01"] == 0.0
        assert sub["distribucion_puntos"] == []

        hist = ReportesService.obtener_historico_y_records()
        assert hist["kpis"]["total_expedientes_historicos"] == 0
        assert hist["record_absoluto"] is None
        assert hist["top_historico"] == []
        assert hist["serie_anual"] == []
        assert hist["distribucion_historica_puntos"] == []
