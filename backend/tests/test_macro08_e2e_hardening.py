"""Pruebas E2E y de endurecimiento (Hardening) para MACRO-08 (SCRUM-127)."""

from __future__ import annotations

import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework import status

from expedientes.domain.medical_redaction import TEXTO_RESERVADO
from expedientes.models import (
    AsientoLibroMayor,
    AuditoriaConsultaExpediente,
    ConceptoExpedienteEnum,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Resolucion,
    SolicitudT01,
    TipoDescargoEnum,
)
from ranking.models import PuntajeAplicado
from socios.models import Role, Socio

pytestmark = pytest.mark.django_db


@pytest.fixture
def mock_padron(monkeypatch):
    """Provee lookup de padrón para emisión de SolicitudT01."""

    def _get_by_id(socio_id):
        socio = Socio.objects.filter(pk=socio_id).first()
        if not socio:
            return None
        return SimpleNamespace(
            socio_id=socio.id,
            legajo=socio.legajo,
            dni="30111222",
            first_name=socio.first_name,
            last_name=socio.last_name,
            email=socio.email,
            subcomision=socio.subcomision,
            social_year=socio.social_year,
            category=socio.category,
            is_active=socio.is_enabled,
            membership_status=SimpleNamespace(value="ENABLED"),
        )

    repo = SimpleNamespace(get_by_id=_get_by_id)
    monkeypatch.setattr("expedientes.serializers.get_padron_repository", lambda: repo)
    return repo


def _assert_no_secrets_leaked(payload_bytes: bytes) -> None:
    text = payload_bytes.decode("utf-8", errors="ignore")
    assert settings.SECRET_KEY not in text
    db_password = settings.DATABASES["default"].get("PASSWORD") or ""
    if db_password:
        assert db_password not in text


class TestMacro08E2EAndHardening:
    """Flujo E2E completo MACRO-08: T01 -> descargo -> resolución -> libro mayor -> reportes."""

    def test_full_e2e_flow_and_security_hardening(
        self, make_socio, authenticate, mock_padron, monkeypatch, caplog
    ):
        caplog.set_level(logging.INFO)

        # Actores: Autoridad SC (inicia T01), Socio imputado y 3 vocales TD (4°, 5°, 6°)
        autoridad = make_socio(
            legajo="95001", role=Role.AUTORIDAD_SC, social_year=4, numero_socio=95001
        )
        imputado = make_socio(legajo="95002", role=Role.SOCIO, social_year=3, numero_socio=95002)
        td_4 = make_socio(legajo="95004", role=Role.TD, social_year=4, numero_socio=95004)
        td_5 = make_socio(legajo="95005", role=Role.TD, social_year=5, numero_socio=95005)
        td_6 = make_socio(legajo="95006", role=Role.TD, social_year=6, numero_socio=95006)

        # 1. T01: Creación de solicitud T01 por autoridad de subcomisión
        client = authenticate(autoridad)
        resp_t01 = client.post(
            "/api/v1/expedientes/",
            {
                "tipo_accion": "SANCTION",
                "puntos": "-2.00",
                "titulo": "Inasistencia a plenario",
                "motivo": "Inasistencia injustificada a plenario institucional",
                "destinatarios_socios_ids": [imputado.id],
            },
            format="json",
        )
        assert resp_t01.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK), resp_t01.data
        solicitud_id = resp_t01.data["id"]

        # Emisión de solicitud T01 -> genera Expediente
        resp_emit_t01 = client.post(
            f"/api/v1/expedientes/{solicitud_id}/emitir/", {}, format="json"
        )
        assert resp_emit_t01.status_code == status.HTTP_200_OK, resp_emit_t01.data

        expediente = SolicitudT01.objects.get(pk=solicitud_id).expediente
        assert expediente is not None
        expediente.concepto = ConceptoExpedienteEnum.TD
        expediente.save(update_fields=["concepto"])

        # Transición de Expediente Creado -> En período de justificaciones por TD
        client = authenticate(td_5)
        resp_esp = client.post(
            f"/api/v1/expedientes/{expediente.id}/transicionar/",
            {"to_status": EstadoExpedienteEnum.JUSTIFICANDO},
            format="json",
        )
        assert resp_esp.status_code == status.HTTP_200_OK, resp_esp.data

        # 2. Descargo del socio imputado (incluye dato de salud para verificar censura posterior)
        from django.core.files.uploadedfile import SimpleUploadedFile

        client = authenticate(imputado)
        pdf_cert = SimpleUploadedFile(
            "certificado_medico.pdf", b"%PDF-1.4 certificado medico", content_type="application/pdf"
        )
        resp_ev = client.post(
            f"/api/v1/expedientes/{expediente.id}/evidencia/",
            {"archivos": [pdf_cert], "tipo_descargo": TipoDescargoEnum.T02_CERTIFICADO},
            format="multipart",
        )
        assert resp_ev.status_code == status.HTTP_201_CREATED, resp_ev.data
        evidencia_id = resp_ev.data[0]["id"]

        resp_descargo = client.post(
            f"/api/v1/expedientes/{expediente.id}/descargo/",
            {
                "tipo": TipoDescargoEnum.T02_CERTIFICADO,
                "causal": "Motivo personal",
                "texto": (
                    "Presentó certificado médico por reposo de 48 horas. Se solicita evaluación."
                ),
                "evidencia_ids": [evidencia_id],
            },
            format="json",
        )
        assert resp_descargo.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK), (
            resp_descargo.data
        )
        descargo_id = (
            DescargoExpediente.objects.filter(expediente=expediente, socio=imputado)
            .order_by("-id")
            .first()
            .id
        )

        # 3. Simular vencimiento de plazo de 5 días hábiles y transicionar a revisión
        monkeypatch.setattr(
            "expedientes.services.t01_appeal_service.T01AppealService.effective_deadline",
            staticmethod(lambda _exp: timezone.now() - timedelta(days=1)),
        )
        client = authenticate(td_5)
        resp_rev = client.post(
            f"/api/v1/expedientes/{expediente.id}/transicionar/",
            {"to_status": EstadoExpedienteEnum.REVISION_RESOLUCION},
            format="json",
        )
        assert resp_rev.status_code == status.HTTP_200_OK, resp_rev.data

        resp_decision = client.post(
            f"/api/v1/expedientes/{expediente.id}/descargos/{descargo_id}/decisiones/",
            {
                "decision": "REJECTED",
                "justificacion": "Certificado presentado fuera de término reglamentario.",
                "puntaje_final": "-2.00",
            },
            format="json",
        )
        assert resp_decision.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK), (
            resp_decision.data
        )

        # Asegurar estado apto para confección de resolución si aún está en espera
        expediente.refresh_from_db()
        if expediente.estado not in (
            EstadoExpedienteEnum.REVISION_RESOLUCION,
            EstadoExpedienteEnum.ESPERA_RESOLUCION,
        ):
            expediente.estado = EstadoExpedienteEnum.REVISION_RESOLUCION
            expediente.save(update_fields=["estado"])

        # 4. Confección de borrador de Resolución
        resp_res = client.post(
            f"/api/v1/expedientes/{expediente.id}/resolucion/",
            {
                "vistos": "Visto el expediente disciplinario por inasistencia.",
                "considerandos": (
                    "El socio presentó certificado médico por gripe. "
                    "Corresponde aplicar la sanción reglamentaria."
                ),
                "articulos_resolutivos": "Art. 1: Aplicar -2.00 puntos al socio imputado.",
            },
            format="json",
        )
        assert resp_res.status_code in (status.HTTP_201_CREATED, status.HTTP_200_OK), resp_res.data

        # 5. Firma colegiada de los 3 años (4°, 5° ya firmó al crear, 6°)
        for vocal in (td_4, td_6):
            client = authenticate(vocal)
            resp_firma = client.post(
                f"/api/v1/expedientes/{expediente.id}/resolucion/firmar/",
                {},
                format="json",
            )
            assert resp_firma.status_code == status.HTTP_200_OK, resp_firma.data

        # 6. La 3ra firma colegiada emite automáticamente la resolución e impacta el Libro Mayor
        resolucion = Resolucion.objects.get(expediente=expediente)
        assert resolucion.estado == EstadoResolucionEnum.ISSUED

        assert AsientoLibroMayor.objects.filter(expediente=expediente, socio=imputado).exists()
        assert PuntajeAplicado.objects.filter(
            socio_id=imputado.numero_socio, expediente_id=expediente.id
        ).exists()

        # 7. Balance Cuatrimestral Art. 137 (JSON, PDF, CSV) con rol autorizado (TD)
        hoy = timezone.localdate()
        cuatrimestre = 1 if hoy.month <= 6 else 2
        bal_url = (
            f"/api/v1/expedientes/reportes/balance-cuatrimestral/"
            f"?anio={hoy.year}&cuatrimestre={cuatrimestre}"
        )
        resp_bal = client.get(bal_url)
        assert resp_bal.status_code == status.HTTP_200_OK, resp_bal.data
        assert "sha256_hash" in resp_bal.data
        assert "kpis" in resp_bal.data
        _assert_no_secrets_leaked(resp_bal.content)

        resp_bal_pdf = client.get(
            f"/api/v1/expedientes/reportes/balance-cuatrimestral/pdf/"
            f"?anio={hoy.year}&cuatrimestre={cuatrimestre}"
        )
        assert resp_bal_pdf.status_code == status.HTTP_200_OK
        assert resp_bal_pdf["Content-Type"].startswith("application/pdf")
        assert resp_bal_pdf.headers.get("X-Content-Type-Options") == "nosniff"
        assert "no-store" in resp_bal_pdf.headers.get("Cache-Control", "")
        assert len(resp_bal_pdf.headers.get("X-Report-SHA256", "")) == 64

        resp_bal_csv = client.get(
            f"/api/v1/expedientes/reportes/balance-cuatrimestral/csv/"
            f"?anio={hoy.year}&cuatrimestre={cuatrimestre}"
        )
        assert resp_bal_csv.status_code == status.HTTP_200_OK
        assert resp_bal_csv.content.startswith(b"\xef\xbb\xbf")
        assert len(resp_bal_csv.headers.get("X-Report-SHA256", "")) == 64
        _assert_no_secrets_leaked(resp_bal_csv.content)

        # 8. RBAC: Socio ordinario recibe 403 en Balance Cuatrimestral, pero 200 en Jurisprudencia
        client_socio = authenticate(imputado)
        assert client_socio.get(bal_url).status_code == status.HTTP_403_FORBIDDEN
        assert (
            client_socio.get(
                f"/api/v1/expedientes/reportes/balance-cuatrimestral/pdf/"
                f"?anio={hoy.year}&cuatrimestre={cuatrimestre}"
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            client_socio.get(
                f"/api/v1/expedientes/reportes/balance-cuatrimestral/csv/"
                f"?anio={hoy.year}&cuatrimestre={cuatrimestre}"
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )

        # 9. Jurisprudencia Histórica (listado, detalle, PDF, sanitización médica y auditoría)
        resp_juris = client_socio.get("/api/v1/expedientes/jurisprudencia/")
        assert resp_juris.status_code == status.HTTP_200_OK, resp_juris.data
        assert resp_juris.data["count"] >= 1
        item = next(
            (r for r in resp_juris.data["results"] if r["expediente_id"] == expediente.id), None
        )
        assert item is not None
        assert item["puede_ver_expediente"] is False
        _assert_no_secrets_leaked(resp_juris.content)

        resp_juris_det = client_socio.get(f"/api/v1/expedientes/jurisprudencia/{expediente.id}/")
        assert resp_juris_det.status_code == status.HTTP_200_OK, resp_juris_det.data
        det_text = resp_juris_det.content.decode("utf-8", errors="ignore")
        assert "certificado médico" not in det_text.lower()
        assert TEXTO_RESERVADO in det_text
        _assert_no_secrets_leaked(resp_juris_det.content)

        resp_juris_pdf = client_socio.get(
            f"/api/v1/expedientes/jurisprudencia/{expediente.id}/pdf/"
        )
        assert resp_juris_pdf.status_code == status.HTTP_200_OK
        assert resp_juris_pdf["Content-Type"].startswith("application/pdf")
        assert resp_juris_pdf.headers.get("X-Content-Type-Options") == "nosniff"
        assert "no-store" in resp_juris_pdf.headers.get("Cache-Control", "")

        assert AuditoriaConsultaExpediente.objects.filter(
            expediente=expediente, usuario=imputado.user
        ).exists()

        # Ningún log contiene secretos
        assert settings.SECRET_KEY not in caplog.text

    def test_unauthenticated_access_blocked(self, api_client):
        assert (
            api_client.get(
                "/api/v1/expedientes/reportes/balance-cuatrimestral/?anio=2026&cuatrimestre=1"
            ).status_code
            == status.HTTP_401_UNAUTHORIZED
        )
        assert (
            api_client.get("/api/v1/expedientes/jurisprudencia/").status_code
            == status.HTTP_401_UNAUTHORIZED
        )
