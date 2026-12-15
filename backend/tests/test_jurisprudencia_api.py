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

        # PO 6.2: ADMIN (aunque tenga is_staff=True) no tiene puede_ver_expediente
        sub, _ = Subcomision.objects.get_or_create(name="Cómputos")
        admin_user = User.objects.create_user(
            username="admin_jur",
            email="admin_jur@aveit.test",
            password="pw",
            is_staff=True,
        )
        Socio.objects.create(
            user=admin_user,
            numero_socio=92003,
            legajo="92003",
            first_name="Admin",
            last_name="Computos",
            email=admin_user.email,
            subcomision=sub,
            social_year=5,
            role=Role.ADMIN,
            is_enabled=True,
        )
        api_client.force_authenticate(user=admin_user)
        res_admin = api_client.get(self.URL_LIST)
        assert res_admin.status_code == status.HTTP_200_OK
        assert res_admin.data["puede_ver_expediente"] is False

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

    def test_filtra_por_concepto_excluye_no_emitidos_y_valida_filtros(
        self, api_client, actores_juris
    ):
        td_user = actores_juris["td_user"]
        soc_user = actores_juris["soc_user"]
        socio = actores_juris["socio"]

        exp_general_td = Expediente.objects.create(
            numero="EXP-JUR-GEN",
            socio=socio,
            titulo="Caso TD con clasificacion general",
            motivo="Prueba",
            concepto=ConceptoExpedienteEnum.TD,
            clasificacion=ClasificacionExpedienteEnum.GENERAL,
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=exp_general_td,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-JUR-GEN",
            vistos="Vistos",
            considerandos="Considerandos",
            articulos_resolutivos="Resuelve",
            puntos_finales=Decimal("-2.00"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2026, 6, 1, 10, 0, tzinfo=TZ_BA),
        )

        # Expediente no EMITIDO aunque tenga resolución ISSUED previa
        exp_no_emitido = Expediente.objects.create(
            numero="EXP-JUR-APEL",
            socio=socio,
            titulo="En revisión",
            motivo="Prueba",
            concepto=ConceptoExpedienteEnum.TD,
            clasificacion=ClasificacionExpedienteEnum.TD,
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        Resolucion.objects.create(
            expediente=exp_no_emitido,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="EXP-JUR-APEL",
            vistos="No debe mostrarse",
            puntos_finales=Decimal("-1.00"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2026, 6, 2, 10, 0, tzinfo=TZ_BA),
        )

        api_client.force_authenticate(user=soc_user)

        # Excluye no emitidos y permite filtrar por concepto=TD aunque clasificacion=GENERAL
        res = api_client.get(f"{self.URL_LIST}?clasificacion=TD")
        assert res.status_code == status.HTTP_200_OK
        assert res.data["count"] == 1
        assert res.data["results"][0]["expediente_numero"] == "EXP-JUR-GEN"

        assert (
            api_client.get(f"/api/v1/expedientes/jurisprudencia/{exp_no_emitido.id}/").status_code
            == status.HTTP_404_NOT_FOUND
        )

        # Validaciones 400
        assert (
            api_client.get(f"{self.URL_LIST}?fecha_desde=no-es-fecha").status_code
            == status.HTTP_400_BAD_REQUEST
        )
        assert (
            api_client.get(
                f"{self.URL_LIST}?fecha_desde=2026-06-10&fecha_hasta=2026-06-01"
            ).status_code
            == status.HTTP_400_BAD_REQUEST
        )
        assert (
            api_client.get(f"{self.URL_LIST}?puntos_min=5&puntos_max=1").status_code
            == status.HTTP_400_BAD_REQUEST
        )
        assert (
            api_client.get(f"{self.URL_LIST}?tipo=invalido").status_code
            == status.HTTP_400_BAD_REQUEST
        )
        assert (
            api_client.get(f"{self.URL_LIST}?puntos_min=NaN&puntos_max=1").status_code
            == status.HTTP_400_BAD_REQUEST
        )

        # Un socio común ve los impactos de expedientes de terceros (decisión PO)
        res_det_tercero = api_client.get(f"/api/v1/expedientes/jurisprudencia/{exp_general_td.id}/")
        assert res_det_tercero.status_code == status.HTTP_200_OK
        assert len(res_det_tercero.data["impactos"]) == 1

    def test_exclude_id_y_reglamentos_censurados_para_selector_socio(
        self, api_client, actores_juris
    ):
        td_user = actores_juris["td_user"]
        soc_user = actores_juris["soc_user"]
        socio = actores_juris["socio"]

        exp_a = Expediente.objects.create(
            numero="EXP-JUR-101",
            socio=socio,
            titulo="Causa A",
            motivo="Motivo secreto A",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=exp_a,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="101/2026",
            reglamentos_respaldantes=["Art. 14 R.I. con certificado médico"],
            puntos_finales=Decimal("-1.00"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2026, 6, 3, 10, 0, tzinfo=TZ_BA),
        )

        exp_b = Expediente.objects.create(
            numero="EXP-JUR-102",
            socio=socio,
            titulo="Causa B",
            motivo="Motivo secreto B",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=exp_b,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="102/2026",
            reglamentos_respaldantes=["Art. 20 R.I."],
            puntos_finales=Decimal("-2.00"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2026, 6, 4, 10, 0, tzinfo=TZ_BA),
        )

        api_client.force_authenticate(user=soc_user)
        res = api_client.get(f"{self.URL_LIST}?exclude_id={exp_a.id}")
        assert res.status_code == status.HTTP_200_OK
        assert res.data["count"] == 1
        item = res.data["results"][0]
        assert item["expediente_id"] == exp_b.id
        assert "motivo" not in item
        assert item["reglamento_invocado"] == "Art. 20 R.I."

        res_all = api_client.get(self.URL_LIST)
        item_a = next(i for i in res_all.data["results"] if i["expediente_id"] == exp_a.id)
        assert "certificado médico" not in item_a["reglamento_invocado"].lower()

    def test_busqueda_jurisprudencia_por_prefijo_reglamento_motivo_y_llamado(
        self, api_client, actores_juris
    ):
        td_user = actores_juris["td_user"]
        soc_user = actores_juris["soc_user"]
        socio = actores_juris["socio"]

        exp = Expediente.objects.create(
            numero="1/2022",
            socio=socio,
            titulo="Asamblea Ordinaria",
            motivo="Inasistencia injustificada a asamblea anual",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=exp,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="1/2022",
            reglamentos_respaldantes=["Art. 87 inc. b R.I."],
            medidas=["LLAMADO_ATENCION"],
            puntos_finales=Decimal("-0.33"),
            created_by=td_user,
            issued_by=td_user,
            issued_at=datetime(2022, 4, 15, 10, 0, tzinfo=TZ_BA),
        )

        api_client.force_authenticate(user=soc_user)

        for query in ["RES-1/2022", "01/2022", "Art. 87", "Inasistencia asamblea"]:
            res = api_client.get(self.URL_LIST, {"q": query})
            assert res.status_code == status.HTTP_200_OK
            assert res.data["count"] == 1, f"Fallo búsqueda para q={query!r}"

        res_tipo = api_client.get(self.URL_LIST, {"tipo": "llamado_atencion"})
        assert res_tipo.status_code == status.HTTP_200_OK
        assert res_tipo.data["count"] == 1
