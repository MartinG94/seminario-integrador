"""Pruebas de regresión para correcciones críticas y de PO (backend-core).

Cubre:
- CRÍTICO-01: POST y PATCH de resolución con reglamentos_respaldantes sobre SolicitudT01 ISSUED.
- ALTO-01: ResolucionFirmarView captura DictamenNoCerradoError y devuelve 400 Bad Request.
- ALTO-02: ExpedienteWorkflowService.transition a JUSTIFICANDO recalcula siempre plazo_inicio_at
  y plazo_limite_at.
- PO 5: POST /api/v1/expedientes/ con {} devuelve 400 Bad Request (no 500).
- PO 8: CSV de autoridades exporta columna "N.º de Socio" en lugar de "Legajo".
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from rest_framework import status

from expedientes.models import (
    EstadoExpedienteEnum,
    Expediente,
    Resolucion,
    SolicitudT01,
    TipoDescargoEnum,
)
from expedientes.services.resolution_service import DictamenNoCerradoError
from expedientes.services.workflow_service import ExpedienteWorkflowService
from socios.models import Role

TZ_BA = ZoneInfo("America/Argentina/Buenos_Aires")


@pytest.mark.django_db
class TestCritico01ResolucionConT01Emitida:
    """CRÍTICO-01: No mutar SolicitudT01 ISSUED al guardar reglamentos_respaldantes."""

    def test_post_y_patch_resolucion_con_t01_issued_no_falla_500(
        self, make_socio, authenticate
    ) -> None:
        td_socio = make_socio(legajo="91001", role=Role.TD, social_year=5)
        imputado = make_socio(legajo="91002", role=Role.SOCIO, social_year=2)
        expediente = Expediente.objects.create(
            numero="EXP-9101/2026",
            socio=imputado,
            motivo="Prueba resolución con T01 emitida",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        expediente.socios.add(imputado)
        solicitud = SolicitudT01.objects.create(
            expediente=expediente,
            solicitante=td_socio,
            destinatario_socio_id=imputado.id,
            destinatarios_socios_ids=[imputado.id],
            titulo="Solicitud emitida inmutable",
            motivo="Motivo original",
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            estado=SolicitudT01.Estado.ISSUED,
            reglamentos_respaldantes=["Art. 10 RI"],
        )

        # Usar otro TD no involucrado (no solicitante) para redactar/editar la resolución
        td_redactor = make_socio(legajo="91003", role=Role.TD, social_year=4)
        client = authenticate(td_redactor)

        res_post = client.post(
            f"/api/v1/expedientes/{expediente.id}/resolucion/",
            {
                "vistos": "Visto el expediente.",
                "considerandos": "Considerando los antecedentes.",
                "articulos_resolutivos": "Artículo 1°: Aplicar sanción.",
                "puntos_finales": "-1.00",
                "reglamentos_respaldantes": ["Art. 10 RI", "Art. 25 Estatuto"],
                "auto_firmar": False,
            },
            format="json",
        )
        assert res_post.status_code == status.HTTP_201_CREATED
        resolucion = Resolucion.objects.get(expediente=expediente)
        assert resolucion.reglamentos_respaldantes == ["Art. 10 RI", "Art. 25 Estatuto"]
        solicitud.refresh_from_db()
        assert solicitud.reglamentos_respaldantes == ["Art. 10 RI"]

        res_patch = client.patch(
            f"/api/v1/expedientes/{expediente.id}/resolucion/",
            {"reglamentos_respaldantes": ["Art. 10 RI", "Art. 25 Estatuto", "Art. 30 RI"]},
            format="json",
        )
        assert res_patch.status_code == status.HTTP_200_OK
        resolucion.refresh_from_db()
        assert resolucion.reglamentos_respaldantes == [
            "Art. 10 RI",
            "Art. 25 Estatuto",
            "Art. 30 RI",
        ]
        solicitud.refresh_from_db()
        assert solicitud.reglamentos_respaldantes == ["Art. 10 RI"]


@pytest.mark.django_db
class TestAlto01FirmarDictamenNoCerrado:
    """ALTO-01: ResolucionFirmarView devuelve 400 cuando DictamenNoCerradoError es lanzada."""

    def test_firmar_dictamen_no_cerrado_devuelve_400(self, make_socio, authenticate) -> None:
        td_socio = make_socio(legajo="91011", role=Role.TD, social_year=5)
        imputado = make_socio(legajo="91012", role=Role.SOCIO, social_year=2)
        expediente = Expediente.objects.create(
            numero="EXP-9102/2026",
            socio=imputado,
            motivo="Prueba dictamen no cerrado",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.PENDIENTE_CORREOS,
        )
        expediente.socios.add(imputado)
        Resolucion.objects.create(
            expediente=expediente,
            version=1,
            numero_expediente_snapshot=expediente.numero,
            vistos="Visto",
            considerandos="Considerando",
            articulos_resolutivos="Se resuelve",
            puntos_finales=Decimal("-1.00"),
            created_by=td_socio.user,
        )

        client = authenticate(td_socio)
        with patch(
            "expedientes.resolution_views.registrar_firma_resolucion",
            side_effect=DictamenNoCerradoError("Faltan valoraciones previas del dictamen."),
        ):
            response = client.post(
                f"/api/v1/expedientes/{expediente.id}/resolucion/firmar/",
                {},
                format="json",
            )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "dictamen" in response.json()


@pytest.mark.django_db
class TestAlto02RecalculoPlazoJustificando:
    """ALTO-02: Transicionar a JUSTIFICANDO recalcula siempre plazo_inicio_at y plazo_limite_at."""

    def test_transition_a_justificando_recalcula_plazo_preexistente(self, make_socio) -> None:
        imputado = make_socio(legajo="91021", role=Role.SOCIO, social_year=2)
        plazo_viejo_inicio = datetime(2025, 1, 10, 10, 0, tzinfo=TZ_BA)
        plazo_viejo_limite = plazo_viejo_inicio + timedelta(days=5)
        expediente = Expediente.objects.create(
            numero="EXP-9103/2026",
            socio=imputado,
            motivo="Prueba recálculo de plazo",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.CREADO,
            plazo_inicio_at=plazo_viejo_inicio,
            plazo_limite_at=plazo_viejo_limite,
        )
        expediente.socios.add(imputado)

        ahora = datetime(2026, 6, 1, 12, 0, tzinfo=TZ_BA)
        actualizado = ExpedienteWorkflowService.transition(
            expediente_id=expediente.id,
            estado_nuevo=EstadoExpedienteEnum.JUSTIFICANDO,
            actor="TD_TEST",
            motivo="Inicio de período de justificaciones.",
            ahora=ahora,
            recalcular_plazo_vencido=True,
        )
        assert actualizado.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert actualizado.plazo_inicio_at == ahora
        assert actualizado.plazo_limite_at is not None
        assert actualizado.plazo_limite_at > ahora
        assert actualizado.plazo_limite_at != plazo_viejo_limite


@pytest.mark.django_db
class TestPo5SolicitudT01PayloadVacio:
    """PO 5: POST /api/v1/expedientes/ con {} responde 400 Bad Request y nunca 500."""

    def test_post_solicitud_t01_vacia_devuelve_400(self, make_socio, authenticate) -> None:
        autoridad = make_socio(legajo="91031", role=Role.TD, social_year=5)
        client = authenticate(autoridad)

        response = client.post("/api/v1/expedientes/", {}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert "tipo_accion" in data


@pytest.mark.django_db
class TestPo8ReportesCsvAutoridadesHeader:
    """PO 8: CSV de autoridades usa 'N.º de Socio' en lugar de 'Legajo'."""

    def test_csv_autoridades_header_usa_numero_de_socio(self, make_socio, authenticate) -> None:
        td_socio = make_socio(legajo="91041", role=Role.TD, social_year=5)
        client = authenticate(td_socio)

        response = client.get(
            "/api/v1/expedientes/reportes/exportar-csv/",
            {"seccion": "autoridades"},
        )
        assert response.status_code == status.HTTP_200_OK
        first_line = response.content.decode("utf-8-sig").splitlines()[0]
        assert first_line.startswith("N.º de Socio,")
        assert "Legajo" not in first_line


@pytest.mark.django_db
class TestPresentarDescargoPersisteReferencias:
    """PO 4: PresentarDescargoView persiste expedientes_referenciados en DescargoExpediente."""

    def test_presentar_descargo_guarda_expedientes_referenciados(
        self, make_socio, authenticate
    ) -> None:
        imputado = make_socio(legajo="91051", role=Role.SOCIO, social_year=2)
        from expedientes.models import EstadoResolucionEnum, Resolucion

        antecedente = Expediente.objects.create(
            numero="EXP-9104/2026",
            socio=imputado,
            motivo="Antecedente emitido",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=antecedente,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=antecedente.numero,
            created_by=imputado.user,
        )
        expediente = Expediente.objects.create(
            numero="EXP-9105/2026",
            socio=imputado,
            motivo="Expediente en justificación",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(hours=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        expediente.socios.add(imputado)

        client = authenticate(imputado)
        response = client.post(
            f"/api/v1/expedientes/{expediente.id}/descargo/",
            {
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Presento descargo extraordinario con expediente de referencia emitido.",
                "expedientes_referenciados": [antecedente.id],
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        descargo = expediente.descargos.get(socio=imputado)
        assert descargo.expedientes_referenciados == [antecedente.id]
