"""Tests de regresión para EXPULSION, DescargoVersion, Visor T01, RBAC ADMIN y Reportes N+1."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from expedientes.domain.causal_resolution import CausalDecision
from expedientes.domain.puntaje_especial import (
    PuntajeEspecial,
    format_puntaje_especial,
    parse_puntaje_especial,
)
from expedientes.models import (
    AdjuntoSolicitudT01,
    AsientoLibroMayor,
    AsistenciaEvento,
    DescargoExpediente,
    DescargoVersion,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EstadoExpedienteEnum,
    EventoInstitucional,
    Expediente,
    OperacionDescargoEnum,
    Resolucion,
    SolicitudT01,
    TipoDescargoEnum,
    detectar_medida_expediente,
)
from expedientes.services.causal_resolution_service import CausalResolutionService
from expedientes.services.descargo_version_service import DescargoVersionService
from expedientes.services.ledger_service import LedgerService
from expedientes.services.reportes_service import ReportesMetricsService
from expedientes.services.resolution_service import (
    ExpedienteConsolidatedDecisionProvider,
    emitir_resolucion,
)
from expedientes.services.t03_valuation_service import T03ValuationService
from expedientes.views.t01_adjuntos_views import _sanitize_content_disposition_filename
from ranking.domain.ledger import TipoAsiento, TipoImpacto, clasificar_impacto, impacta_libro_mayor
from ranking.models import PuntajeAplicado
from socios.models import Role, Subcomision


@pytest.mark.django_db
class TestExpulsionLifecycle:
    """Ciclo completo de EXPULSION: dominio, T02/T03, dictamen y libro mayor sin deshabilitar."""

    def test_domain_and_detectar_medida_expulsion(self, make_socio):
        assert parse_puntaje_especial("EXPULSION") == PuntajeEspecial.EXPULSION
        assert parse_puntaje_especial("Expulsión") == PuntajeEspecial.EXPULSION
        assert format_puntaje_especial(PuntajeEspecial.EXPULSION) == "Expulsión"

        impacto = clasificar_impacto("EXPULSION")
        assert impacto.tipo == TipoImpacto.EXPULSION
        assert impacto.puntos == Decimal("0.00")
        assert impacta_libro_mayor(impacto) is False

        solicitante = make_socio(legajo="92001", role=Role.CD, social_year=4)
        imputado = make_socio(legajo="92002", role=Role.SOCIO, social_year=2)
        exp = Expediente.objects.create(
            numero="EXP-92001/2026",
            socio=imputado,
            motivo="Falta gravísima",
            puntos=Decimal("0.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        SolicitudT01.objects.create(
            solicitante=solicitante,
            expediente=exp,
            destinatarios_socios_ids=[imputado.pk],
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntaje_especial=SolicitudT01.PuntajeEspecial.EXPULSION,
            puntos=Decimal("0.00"),
            motivo="Falta gravísima",
            estado=SolicitudT01.Estado.ISSUED,
        )
        assert detectar_medida_expediente(exp) == "EXPULSION"

    def test_causal_t03_and_emit_expulsion_keeps_socio_enabled(self, make_socio):
        solicitante = make_socio(legajo="92010", role=Role.CD, social_year=4)
        imputado = make_socio(legajo="92011", role=Role.SOCIO, social_year=2, numero_socio=9211)
        td_user = make_socio(legajo="92012", role=Role.TD, social_year=5)

        exp = Expediente.objects.create(
            numero="EXP-92010/2026",
            socio=imputado,
            motivo="Solicitud de expulsión",
            puntos=Decimal("0.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        exp.socios.add(imputado)
        SolicitudT01.objects.create(
            solicitante=solicitante,
            expediente=exp,
            destinatarios_socios_ids=[imputado.pk],
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntaje_especial=SolicitudT01.PuntajeEspecial.EXPULSION,
            puntos=Decimal("0.00"),
            motivo="Solicitud de expulsión",
            estado=SolicitudT01.Estado.ISSUED,
        )
        descargo = DescargoExpediente.objects.create(
            expediente=exp,
            socio=imputado,
            tipo=TipoDescargoEnum.T02_CERTIFICADO,
            causal="Causal de descargo",
            texto="Texto del descargo",
        )

        # T02 decide con puntaje_final="EXPULSION" no debe lanzar InvalidOperation
        decision = CausalResolutionService.decide(
            expediente_id=exp.id,
            descargo_id=descargo.id,
            decision=CausalDecision.REJECTED,
            fundamento="Corresponde mantener el pedido de expulsión.",
            evidencia_ids=None,
            user=td_user.user,
            puntaje_final="EXPULSION",
        )
        assert decision.descargo_snapshot["puntaje_final"] == "EXPULSION"

        # T03 valuation con puntaje_final="EXPULSION"
        descargo.tipo = TipoDescargoEnum.T03_EXTRAORDINARIO
        descargo.save(update_fields=["tipo"])
        val = T03ValuationService.register(
            expediente_id=exp.id,
            descargo_id=descargo.id,
            resultado="REJECTED",
            fundamento="Fundamento suficiente para valoración T03 de expulsión.",
            antecedente_ids=[],
            puntaje_final="EXPULSION",
            user=td_user.user,
        )
        assert val.puntaje_final == "EXPULSION"

        # Dictamen consolidado
        provider = ExpedienteConsolidatedDecisionProvider()
        closed = provider.get_closed_decision(exp.id)
        assert closed is not None
        assert closed.resultado == "EXPULSION"
        assert closed.medidas == ["EXPULSION"]
        assert closed.puntos_finales == Decimal("0.00")

        # Emisión de resolución -> asiento inmutable EXPULSION con 0.00 sin desactivar socio
        exp.estado = EstadoExpedienteEnum.PENDIENTE_CORREOS
        exp.save(update_fields=["estado"])
        resolucion = Resolucion.objects.create(
            expediente=exp,
            created_by=td_user.user,
            vistos="Vistos del expediente.",
            considerandos="Considerandos del expediente.",
            articulos_resolutivos="Artículo 1: Disponer la expulsión.",
            firmantes=[
                {"social_year": 4, "legajo": "92013"},
                {"social_year": 5, "legajo": "92012"},
                {"social_year": 6, "legajo": "92014"},
            ],
        )
        emitida = emitir_resolucion(resolucion, td_user.user, provider)
        assert emitida.medidas == ["EXPULSION"]
        assert emitida.puntos_finales == Decimal("0.00")

        asiento = AsientoLibroMayor.objects.get(resolucion=emitida, socio=imputado)
        assert asiento.tipo == TipoAsiento.EXPULSION
        assert asiento.puntos == Decimal("0.00")
        assert asiento.puntaje_aplicado_id is None
        assert PuntajeAplicado.objects.filter(expediente_id=exp.id).count() == 0

        imputado.refresh_from_db()
        assert imputado.is_enabled is True
        assert LedgerService.verificar_cadena(imputado).valida is True


@pytest.mark.django_db
class TestDescargoVersionAndVisorRefs:
    """Persistencia de expedientes_referenciados en DescargoVersion y exposición en Visor."""

    def test_descargo_version_persists_expedientes_referenciados(self, make_socio):
        imputado = make_socio(legajo="92020", role=Role.SOCIO, social_year=2)
        exp = Expediente.objects.create(
            numero="EXP-92020/2026",
            socio=imputado,
            motivo="Causa con precedente",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        descargo = DescargoExpediente.objects.create(
            expediente=exp,
            socio=imputado,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Descargo con antecedentes",
            expedientes_referenciados=[101, 202],
        )
        version = DescargoVersionService.registrar_version(
            descargo, OperacionDescargoEnum.PRESENTADO, imputado
        )
        version.refresh_from_db()
        assert isinstance(version, DescargoVersion)
        assert version.expedientes_referenciados == [101, 202]

    def test_visor_exposes_t01_adjuntos_and_descargo_refs(self, make_socio, settings, tmp_path):
        settings.MEDIA_ROOT = tmp_path
        solicitante = make_socio(legajo="92030", role=Role.CD, social_year=4)
        imputado = make_socio(legajo="92031", role=Role.SOCIO, social_year=2)
        td_member = make_socio(legajo="92032", role=Role.TD, social_year=5)

        antecedente = Expediente.objects.create(
            numero="EXP-92029/2026",
            socio=imputado,
            motivo="Antecedente emitido",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        exp = Expediente.objects.create(
            numero="EXP-92030/2026",
            socio=imputado,
            motivo="Causa actual",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        exp.socios.add(imputado)
        solicitud = SolicitudT01.objects.create(
            solicitante=solicitante,
            expediente=exp,
            destinatarios_socios_ids=[imputado.pk],
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            motivo="Causa actual",
            estado=SolicitudT01.Estado.ISSUED,
        )
        adj = AdjuntoSolicitudT01(
            solicitud=solicitud,
            nombre_original='acta"\r\nprueba.pdf',
            content_type="application/pdf",
            size_bytes=10,
            sha256_hash="a" * 64,
            uploaded_by=solicitante.user,
        )
        adj.archivo.save("acta_prueba.pdf", ContentFile(b"%PDF-1.4\n"), save=False)
        adj.save()

        DescargoExpediente.objects.create(
            expediente=exp,
            socio=imputado,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Me remito al antecedente.",
            expedientes_referenciados=[antecedente.id],
        )

        client = APIClient()
        client.force_authenticate(user=td_member.user)
        resp = client.get(f"/api/v1/expedientes/{exp.id}/visor/")
        assert resp.status_code == 200
        assert resp.data["solicitud_t01_id"] == str(solicitud.id)
        assert len(resp.data["solicitud_t01_adjuntos"]) == 1
        assert resp.data["solicitud_t01_adjuntos"][0]["id"] == str(adj.id)

        descargo_dto = resp.data["involucrados"][0]["descargo"]
        assert descargo_dto["expedientes_referenciados"] == [antecedente.id]
        assert len(descargo_dto["expedientes_referenciados_detalle"]) == 1
        assert descargo_dto["expedientes_referenciados_detalle"][0]["id"] == antecedente.id

        # Sanitización de Content-Disposition
        sanitized = _sanitize_content_disposition_filename('acta"\r\nprueba;evil.pdf')
        assert '"' not in sanitized
        assert "\r" not in sanitized
        assert "\n" not in sanitized
        assert ";" not in sanitized


@pytest.mark.django_db
class TestAdminRbacShielding:
    """Role.ADMIN (incluso con is_staff=True) denegado en por-socio, apercibimientos y Visor."""

    def test_admin_is_staff_denied_on_por_socio_apercibimientos_and_visor_flags(self, make_socio):
        admin_socio = make_socio(legajo="92040", role=Role.ADMIN, social_year=4)
        admin_socio.user.is_staff = True
        admin_socio.user.save(update_fields=["is_staff"])

        imputado = make_socio(legajo="92041", role=Role.SOCIO, social_year=2, numero_socio=9241)
        exp = Expediente.objects.create(
            numero="EXP-92040/2026",
            socio=imputado,
            motivo="Prueba RBAC ADMIN",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )

        client = APIClient()
        client.force_authenticate(user=admin_socio.user)

        por_socio_url = reverse("expedientes:expedientes-por-socio")
        resp_por_socio = client.get(f"{por_socio_url}?numero_socio=9241")
        assert resp_por_socio.status_code == 403

        aperc_resp = client.get(f"/api/v1/expedientes/socios/{imputado.id}/apercibimientos/")
        assert aperc_resp.status_code == 403

        from expedientes.serializers.visor_serializers import ExpedienteVisorSerializer

        visor_data = ExpedienteVisorSerializer(
            exp, context={"request": SimpleNamespace(user=admin_socio.user)}
        ).data
        assert visor_data["puede_resolver_causal"] is False
        assert visor_data["puede_dictar_resolucion"] is False

        # Socio deshabilitado también recibe 401/403 en apercibimientos
        imputado.is_enabled = False
        imputado.save(update_fields=["is_enabled"])
        imp_client = APIClient()
        imp_client.force_authenticate(user=imputado.user)
        assert imp_client.get(
            f"/api/v1/expedientes/socios/{imputado.id}/apercibimientos/"
        ).status_code in (401, 403)


@pytest.mark.django_db
class TestReportesQueryCountRegression:
    """Regresión N+1 en ReportesService.calculate_resumen."""

    def test_calculate_resumen_uses_bounded_queries_with_asistencias_origen(self, make_socio):
        sub_a, _ = Subcomision.objects.get_or_create(name="Subcomisión Alpha")
        sub_b, _ = Subcomision.objects.get_or_create(name="Subcomisión Beta")
        convocante = make_socio(legajo="92050", role=Role.CD, social_year=4)
        convocante.subcomision = sub_a
        convocante.save(update_fields=["subcomision"])
        evento = EventoInstitucional.objects.create(
            titulo="Reunión de prueba N+1",
            fecha_programada=timezone.now() - timedelta(days=2),
            fecha_publicacion=timezone.now() - timedelta(days=5),
            estado=EstadoEventoEnum.FINALIZADO,
            convocante=convocante,
            subcomision=sub_b,
        )

        for i in range(15):
            soc = make_socio(legajo=f"9210{i}", role=Role.SOCIO, social_year=2)
            soc.subcomision = sub_a
            soc.save(update_fields=["subcomision"])
            exp = Expediente.objects.create(
                numero=f"EXP-9210{i}/2026",
                socio=soc,
                motivo="Inasistencia",
                puntos=Decimal("-1.00"),
                estado=EstadoExpedienteEnum.EMITIDO,
            )
            AsistenciaEvento.objects.create(
                evento=evento,
                socio=soc,
                estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
                expediente_generado=exp,
            )

        with CaptureQueriesContext(connection) as ctx:
            resumen = ReportesMetricsService.calculate_resumen()

        assert resumen["kpis_resumen"]["total_expedientes"] >= 15
        # Sin N+1 sobre asistencias_origen (antes hacía >2*N+queries por cada expediente)
        assert len(ctx) < 80, f"Demasiadas queries en calculate_resumen: {len(ctx)}"
