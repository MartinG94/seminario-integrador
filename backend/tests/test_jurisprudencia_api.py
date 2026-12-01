"""Tests para Jurisprudencia Histórica API (SCRUM-125)."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    AuditoriaConsultaExpediente,
    ClasificacionExpedienteEnum,
    ConceptoExpedienteEnum,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
    TipoAccesoAuditoriaEnum,
)
from socios.models import Role, Socio, Subcomision

User = get_user_model()
TZ_BA = ZoneInfo("America/Argentina/Buenos_Aires")


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def actores_juris(db):
    sub, _ = Subcomision.objects.get_or_create(name="Cómputos")
    td_user = User.objects.create_user(username="td_jur", email="td_jur@aveit.test", password="pw")
    Socio.objects.create(
        user=td_user,
        numero_socio=92001,
        legajo="92001",
        first_name="Autoridad",
        last_name="TD",
        email=td_user.email,
        subcomision=sub,
        social_year=5,
        role=Role.TD,
        is_enabled=True,
    )

    soc_user = User.objects.create_user(
        username="soc_jur", email="soc_jur@aveit.test", password="pw"
    )
    socio = Socio.objects.create(
        user=soc_user,
        numero_socio=92002,
        legajo="92002",
        first_name="Socio",
        last_name="Comun",
        email=soc_user.email,
        subcomision=sub,
        social_year=2,
        role=Role.SOCIO,
        is_enabled=True,
    )
    return {"td_user": td_user, "soc_user": soc_user, "socio": socio}


@pytest.mark.django_db
class TestJurisprudenciaAPI:
    URL_LIST = "/api/v1/expedientes/jurisprudencia/"

    def test_requiere_autenticacion_y_permite_socio_y_autoridad(self, api_client, actores_juris):
        assert api_client.get(self.URL_LIST).status_code == status.HTTP_401_UNAUTHORIZED

        api_client.force_authenticate(user=actores_juris["soc_user"])
        res_soc = api_client.get(self.URL_LIST)
        assert res_soc.status_code == status.HTTP_200_OK
        assert res_soc.data["puede_ver_expediente"] is False

        api_client.force_authenticate(user=actores_juris["td_user"])
        res_td = api_client.get(self.URL_LIST)
        assert res_td.status_code == status.HTTP_200_OK
        assert res_td.data["puede_ver_expediente"] is True

    def test_solo_issued_censura_salud_filtros_y_auditoria(self, api_client, actores_juris):
        td_user = actores_juris["td_user"]
        soc_user = actores_juris["soc_user"]
        socio = actores_juris["socio"]

        exp_issued = Expediente.objects.create(
            numero="EXP-JUR-001",
            socio=socio,
            titulo="Inasistencia con certificado médico de internación",
            motivo="Inasistencia",
            concepto=ConceptoExpedienteEnum.TD,
            clasificacion=ClasificacionExpedienteEnum.TD,
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=exp_issued,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-JUR-001",
            vistos="Visto el diagnóstico médico y certificado de salud presentado.",
            considerandos="Considerando la situación evaluada por el tribunal.",
            articulos_resolutivos="Se resuelve aplicar -1.50 puntos.",
            puntos_finales=Decimal("-1.50"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2026, 5, 10, 15, 0, tzinfo=TZ_BA),
        )

        exp_draft = Expediente.objects.create(
            numero="EXP-JUR-002",
            socio=socio,
            titulo="Borrador oculto",
            motivo="Prueba",
            concepto=ConceptoExpedienteEnum.GSA,
            clasificacion=ClasificacionExpedienteEnum.GSA,
            estado=EstadoExpedienteEnum.ESPERA_RESOLUCION,
        )
        Resolucion.objects.create(
            expediente=exp_draft,
            version=1,
            estado=EstadoResolucionEnum.DRAFT,
            numero_expediente_snapshot="EXP-JUR-002",
            vistos="No debe publicarse",
            puntos_finales=Decimal("2.00"),
            created_by=td_user,
        )

        api_client.force_authenticate(user=soc_user)

        # Listado: solo ISSUED, paginado, sin datos médicos crudos
        res = api_client.get(self.URL_LIST)
        assert res.status_code == status.HTTP_200_OK
        assert res.data["count"] == 1
        assert res.data["page"] == 1
        assert len(res.data["results"]) == 1
        item = res.data["results"][0]
        assert item["expediente_numero"] == "EXP-JUR-001"
        assert item["tipo"] == "sancion"
        assert item["puede_ver_expediente"] is False
        assert "diagnóstico" not in item["titulo"].lower()

        # Filtros
        res_tipo = api_client.get(f"{self.URL_LIST}?tipo=sancion&clasificacion=TD&puntos_max=-1")
        assert res_tipo.status_code == status.HTTP_200_OK
        assert res_tipo.data["count"] == 1

        res_empty = api_client.get(f"{self.URL_LIST}?tipo=premio")
        assert res_empty.status_code == status.HTTP_200_OK
        assert res_empty.data["count"] == 0

        # Detalle + auditoría + censura de datos de salud
        detail_url = f"/api/v1/expedientes/jurisprudencia/{exp_issued.id}/"
        res_det = api_client.get(detail_url)
        assert res_det.status_code == status.HTTP_200_OK
        assert res_det.data["expediente_numero"] == "EXP-JUR-001"
        assert "descargos" not in res_det.data
        assert "evidencias" not in res_det.data
        assert AuditoriaConsultaExpediente.objects.filter(
            expediente=exp_issued,
            tipo_acceso=TipoAccesoAuditoriaEnum.CONSULTA,
        ).exists()

        # Borrador retorna 404
        assert (
            api_client.get(f"/api/v1/expedientes/jurisprudencia/{exp_draft.id}/").status_code
            == status.HTTP_404_NOT_FOUND
        )

        # PDF oficial + headers + auditoría
        pdf_url = f"/api/v1/expedientes/jurisprudencia/{exp_issued.id}/pdf/"
        res_pdf = api_client.get(pdf_url)
        assert res_pdf.status_code == status.HTTP_200_OK
        assert res_pdf["Content-Type"] == "application/pdf"
        assert res_pdf["X-Content-Type-Options"] == "nosniff"
        assert res_pdf["Cache-Control"] == "no-store"
        assert res_pdf.content.startswith(b"%PDF")
        assert AuditoriaConsultaExpediente.objects.filter(
            expediente=exp_issued,
            tipo_acceso=TipoAccesoAuditoriaEnum.DESCARGA_PDF,
        ).exists()
