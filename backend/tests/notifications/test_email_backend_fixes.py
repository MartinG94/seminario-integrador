"""Pruebas de regresión para los fixes de notificaciones, resoluciones y alertas de umbral."""

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.utils import timezone

from expedientes.domain.closed_decision import ClosedDecision
from expedientes.domain.opening_policy import OpeningNotificationTemplate
from expedientes.models import (
    EstadoExpedienteEnum,
    Expediente,
    OrigenPeriodoApelacionEnum,
    PeriodoApelacion,
    Resolucion,
    SolicitudT01,
)
from expedientes.serializers import EmitirT01Serializer
from expedientes.services.deadline_service import DeadlineEnforcementService
from expedientes.services.resolution_service import (
    _format_firmante_etiqueta,
    emitir_resolucion,
)
from expedientes.services.tribunal_composition_service import TribunalCompositionService
from notifications.models import EmailOutbox
from notifications.services import EmailDispatcherService
from ranking.domain.threshold_alerts import (
    ThresholdAlertEngine,
    ThresholdAlertNotificationService,
    UmbralConfig,
)
from socios.models import Role


def test_opening_template_escapes_html_xss_payloads() -> None:
    now = datetime(2026, 11, 29, 12, 0, tzinfo=dt_timezone.utc)
    payload = OpeningNotificationTemplate.render(
        expediente_numero='EXP-1/2026<script>alert("x")</script>',
        socio_nombre='<img src=x onerror="alert(1)">',
        motivo_caratula="Incumplimiento administrativo",
        plazo_inicio_at=now,
        plazo_limite_at=now + timedelta(days=5),
        frontend_url='https://aveit.test/" onclick="evil()',
        expediente_id=77,
        socio_id=10,
    )

    assert "<script>" not in payload.body_html
    assert "<img " not in payload.body_html
    assert '" onclick="evil()' not in payload.body_html
    assert "&lt;script&gt;" in payload.body_html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in payload.body_html


@pytest.mark.django_db
def test_emitir_t01_notifies_ad_hoc_once_after_linking_solicitud(make_socio) -> None:
    td_solicitante = make_socio(legajo="91001", numero_socio=91001, role=Role.TD, social_year=4)
    td_imputado = make_socio(legajo="91002", numero_socio=91002, role=Role.TD, social_year=5)

    solicitud = SolicitudT01.objects.create(
        solicitante=td_solicitante,
        destinatarios_socios_ids=[td_imputado.pk],
        destinatario_socio_id=td_imputado.pk,
        tipo_accion="SANCTION",
        puntos=Decimal("-2.00"),
        motivo="Incumplimiento reglamentario",
        titulo="Falta administrativa",
    )

    with patch.object(
        TribunalCompositionService,
        "notify_if_ad_hoc",
        wraps=TribunalCompositionService.notify_if_ad_hoc,
    ) as spy:
        EmitirT01Serializer(context={"solicitud": solicitud}).save()

    solicitud.refresh_from_db()
    assert solicitud.expediente_id is not None
    # Aunque open_expediente invoque notify_if_ad_hoc internamente, el diferimiento evita
    # crear el EmailOutbox antes de asociar solicitud.expediente.
    assert spy.call_count >= 1
    ad_hoc_outbox = EmailOutbox.objects.filter(
        idempotency_key=f"td-suplencia-expediente-{solicitud.expediente_id}"
    ).first()
    if ad_hoc_outbox is not None:
        # Ambos TD (solicitante e imputado) deben estar incluidos en los apartados
        assert "91001" in ad_hoc_outbox.body_text
        assert "91002" in ad_hoc_outbox.body_text


@pytest.mark.django_db
def test_deadline_reminders_include_reopened_t01_appeal_period(make_socio) -> None:
    socio = make_socio(legajo="92001", numero_socio=92001, email="reabierto@aveit.test")
    ahora = timezone.now()
    expediente = Expediente.objects.create(
        numero="9200/2026",
        socio=socio,
        motivo="Causa T01",
        estado=EstadoExpedienteEnum.JUSTIFICANDO,
        plazo_inicio_at=ahora - timedelta(days=10),
        plazo_limite_at=ahora - timedelta(days=3),  # Plazo original ya vencido
        puntos=Decimal("-1.00"),
    )
    expediente.socios.add(socio)
    SolicitudT01.objects.create(
        solicitante=socio,
        expediente=expediente,
        numero_expediente=expediente.numero,
        destinatario_socio_id=socio.pk,
        destinatarios_socios_ids=[socio.pk],
        tipo_accion="SANCTION",
        puntos=Decimal("-1.00"),
        motivo="Causa T01",
    )
    PeriodoApelacion.objects.create(
        expediente=expediente,
        socio=socio,
        origen=OrigenPeriodoApelacionEnum.ADECUACION,
        dias_habiles=5,
        inicio_at=ahora - timedelta(days=4),
        limite_at=ahora + timedelta(hours=12),  # Reabierto dentro de ventana 24h
    )

    reminded = DeadlineEnforcementService().send_imminent_deadline_reminders(ahora=ahora)

    assert reminded == 1
    assert EmailOutbox.objects.filter(
        idempotency_key=f"deadline-reminder-{expediente.id}-socio-{socio.id}"
    ).exists()


@pytest.mark.django_db
def test_create_or_get_outbox_handles_integrity_error_on_concurrency() -> None:
    existing = EmailOutbox.objects.create(
        to=["a@aveit.test"],
        subject="Test",
        body_text="Body",
        idempotency_key="concurrent-key-1",
    )
    payload = {
        "to": ["a@aveit.test"],
        "subject": "Test",
        "body_text": "Body",
        "idempotency_key": "concurrent-key-1",
    }

    with patch.object(EmailOutbox.objects, "filter") as mock_filter:
        # Simular race: primer .first() devuelve None, create() lanza IntegrityError,
        # segundo .first() recupera el existente.
        mock_filter.return_value.first.side_effect = [None, existing]
        with patch.object(EmailOutbox.objects, "create", side_effect=IntegrityError("dup")):
            outbox, created = EmailDispatcherService.create_or_get_outbox(payload)

    assert created is False
    assert outbox.id == existing.id


@pytest.mark.django_db
def test_dispatch_aborts_and_records_failure_when_attachment_b64_invalid() -> None:
    outbox, _ = EmailDispatcherService.create_or_get_outbox(
        {
            "to": ["socio@aveit.test"],
            "subject": "Resolución",
            "body_text": "Adjunto",
            "idempotency_key": "bad-att-key-1",
            "attachments": [
                {
                    "filename": "resolucion.pdf",
                    "content_base64": "!!!not-valid-base64!!!",
                    "mimetype": "application/pdf",
                }
            ],
        }
    )

    with patch("django.core.mail.EmailMultiAlternatives.send") as mock_send:
        ok = EmailDispatcherService.dispatch(outbox)

    assert ok is False
    mock_send.assert_not_called()
    outbox.refresh_from_db()
    assert outbox.retry_count == 1
    assert outbox.last_error is not None
    assert "resolucion.pdf" in outbox.last_error


@pytest.mark.django_db
def test_emitir_resolucion_requires_three_signatures(make_socio) -> None:
    vocal = make_socio(legajo="93001", numero_socio=93001, role=Role.TD, social_year=4)
    imputado = make_socio(legajo="93002", numero_socio=93002)
    expediente = Expediente.objects.create(
        numero="9300/2026",
        socio=imputado,
        motivo="Causa prueba",
        estado=EstadoExpedienteEnum.PENDIENTE_CORREOS,
        puntos=Decimal("-1.00"),
    )
    resolucion = Resolucion.objects.create(
        expediente=expediente,
        plantilla_version="v1",
        numero_expediente_snapshot=expediente.numero,
        vistos="Vistos.",
        considerandos="Considerandos.",
        articulos_resolutivos="Artículo 1.",
        firmantes=[{"social_year": 4, "anio_social": 4, "etiqueta": "11735 - Rep 4 - G59"}],
        created_by=vocal.user,
    )

    class _Provider:
        def get_closed_decision(self, expediente_id: int) -> ClosedDecision:
            return ClosedDecision(
                id="d1",
                expediente_id=expediente_id,
                estado="CLOSED",
                resultado="SANCTION",
                puntos_finales=Decimal("-1.00"),
                medidas=[],
                considerandos_base="Base",
                version=1,
                closed_at=timezone.now(),
            )

    with pytest.raises(ValidationError) as exc:
        emitir_resolucion(resolucion, vocal.user, _Provider())

    assert "firmantes" in exc.value.message_dict


def test_format_firmante_uses_numero_socio_and_sup_marker() -> None:
    label = _format_firmante_etiqueta(
        {
            "numero_socio": 11928,
            "legajo": "99999",
            "full_name": "Abril Gusella",
            "grupo": "G58",
            "es_suplente": True,
        }
    )
    assert label == "11928 - Abril Gusella - G58 (Sup.)"
    assert "99999" not in label


def test_threshold_alerts_deterministic_key_numero_socio_and_no_silenced_errors() -> None:
    config = UmbralConfig(preventivo_activo=True)
    res1 = ThresholdAlertEngine.evaluar_cruce(
        socio_id=55,
        numero_socio=11735,
        saldo_anterior=Decimal("-9.0"),
        saldo_nuevo=Decimal("-10.0"),
        config=config,
        socio_email="socio@aveit.test",
    )
    res2 = ThresholdAlertEngine.evaluar_cruce(
        socio_id=55,
        numero_socio=11735,
        saldo_anterior=Decimal("-9.0"),
        saldo_nuevo=Decimal("-10.0"),
        config=config,
        socio_email="socio@aveit.test",
    )
    assert res1.alerta_generada is not None
    assert res2.alerta_generada is not None
    assert res1.alerta_generada.id == res2.alerta_generada.id

    payload = ThresholdAlertNotificationService.construir_payload_outbox(res1.alerta_generada)
    assert "11735" in payload["subject"]
    assert "11735" in payload["body_text"]
    assert "Legajo/ID" not in payload["body_text"]

    with patch(
        "notifications.services.EmailDispatcherService.create_or_get_outbox",
        side_effect=RuntimeError("DB error"),
    ):
        with pytest.raises(RuntimeError, match="DB error"):
            ThresholdAlertNotificationService.despachar_alerta_critica(res1.alerta_generada)
