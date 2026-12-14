"""Pruebas unitarias y de API para el reporte estructurado de errores de envío SMTP en eventos."""

import smtplib
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    CategoriaEventoEnum,
    EstadoEventoEnum,
    EventoConvocado,
    EventoInstitucional,
    ModalidadEventoEnum,
    ModoConvocatoriaEnum,
    SubtipoReunionEnum,
)
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from notifications.models import EmailOutbox, EmailOutboxStatus
from notifications.services import EmailDispatcherService
from socios.models import Role


def _future_notice_start() -> str:
    return (
        MeetingComplianceService.calculate_notice_deadline(timezone.now()) + timedelta(days=1)
    ).isoformat()


def _assert_plain_user_message(text: str) -> None:
    """Verifica que el mensaje al usuario sea texto plano sin HTML ni trazas técnicas."""
    assert text and isinstance(text, str)
    for forbidden in (
        "<",
        ">",
        "Traceback",
        "SMTPSenderRefused",
        "SMTPAuthenticationError",
        "ConnectionRefusedError",
        "TimeoutError",
        "Errno",
    ):
        assert forbidden not in text


class TestEmailErrorClassificationAndSummary:
    """Pruebas unitarias de clasificación de errores SMTP y resumen estructurado."""

    @pytest.mark.parametrize(
        ("raw_error", "expected_reason"),
        [
            (
                "SMTPAuthenticationError: (535, b'5.7.8 Username and Password not accepted')",
                "error de autenticación con el servidor de correo",
            ),
            (
                "SMTPSenderRefused: (530, b'5.7.0 Authentication Required.', 'noreply@aveit.org')",
                "error de autenticación con el servidor de correo",
            ),
            (
                "SMTPSenderRefused: (553, b'Sender rejected', 'noreply@aveit.org')",
                "rechazo del remitente por parte del servidor de correo",
            ),
            (
                "SMTPRecipientsRefused: {'bad@example.com': (550, b'User unknown')}",
                "rechazo de la dirección de correo destinataria",
            ),
            (
                "ConnectionRefusedError: [Errno 111] Connection refused",
                "no se pudo conectar con el servidor de correo",
            ),
            (
                "TimeoutError: timed out",
                "tiempo de espera agotado al conectar con el servidor de correo",
            ),
            (
                "RuntimeError: fallo inesperado",
                "no se pudo completar el envío con el servidor de correo",
            ),
        ],
    )
    def test_classify_email_error_reason(self, raw_error: str, expected_reason: str) -> None:
        reason = EmailDispatcherService.classify_email_error_reason(raw_error)
        assert reason == expected_reason
        _assert_plain_user_message(reason)

    def test_summarize_dispatch_full_success(self) -> None:
        sent_item = EmailOutbox(
            to=["socio@aveit.org.ar"],
            subject="Convocatoria",
            body_text="Texto",
            status=EmailOutboxStatus.SENT,
        )
        summary = EmailDispatcherService.summarize_dispatch([sent_item], context="creacion")

        assert summary == {
            "total": 1,
            "enviados": 1,
            "pendientes": 0,
            "fallidos": 0,
            "hubo_error": False,
            "nivel": "success",
            "motivo": None,
            "mensaje": "Se envió correctamente el correo de convocatoria.",
        }

    def test_summarize_dispatch_partial_failure_returns_warning(self) -> None:
        sent_item = EmailOutbox(
            to=["uno@aveit.org.ar"],
            subject="Convocatoria",
            body_text="Texto",
            status=EmailOutboxStatus.SENT,
        )
        pending_item = EmailOutbox(
            to=["dos@aveit.org.ar"],
            subject="Convocatoria",
            body_text="Texto",
            status=EmailOutboxStatus.PENDING,
            last_error="ConnectionRefusedError: [Errno 111] Connection refused",
        )
        summary = EmailDispatcherService.summarize_dispatch(
            [sent_item, pending_item], context="creacion"
        )

        assert summary["total"] == 2
        assert summary["enviados"] == 1
        assert summary["pendientes"] == 1
        assert summary["fallidos"] == 0
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "warning"
        assert summary["motivo"] == "no se pudo conectar con el servidor de correo"
        assert "1 de 2 enviados" in summary["mensaje"]
        assert "1 pendiente de reintento" in summary["mensaje"]
        _assert_plain_user_message(summary["mensaje"])

    def test_summarize_dispatch_failed_status_counted_as_fallido(self) -> None:
        failed_item = EmailOutbox(
            to=["dos@aveit.org.ar"],
            subject="Cancelación",
            body_text="Texto",
            status=EmailOutboxStatus.FAILED,
            last_error=(
                "SMTPAuthenticationError: (535, b'5.7.8 Username and Password not accepted')"
            ),
        )
        summary = EmailDispatcherService.summarize_dispatch([failed_item], context="cancelacion")

        assert summary["total"] == 1
        assert summary["enviados"] == 0
        assert summary["pendientes"] == 0
        assert summary["fallidos"] == 1
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "error"
        assert summary["motivo"] == "error de autenticación con el servidor de correo"
        assert "1 fallido" in summary["mensaje"]
        _assert_plain_user_message(summary["mensaje"])


@pytest.mark.django_db
class TestEventoEmailNotificationApi:
    """Pruebas de integración HTTP para reporte de fallos SMTP en eventos."""

    def _build_create_payload(self, socio_ids: list[int], *, notificar: bool) -> dict:
        return {
            "titulo": "Reunión Ordinaria de Prueba SMTP",
            "categoria": CategoriaEventoEnum.REUNION,
            "tipo": SubtipoReunionEnum.ESPECIAL,
            "modalidad": ModalidadEventoEnum.PRESENCIAL_SEDE,
            "lugar": "Sede AVEIT · Aula 1",
            "es_obligatoria": True,
            "fecha_programada": _future_notice_start(),
            "modo_convocatoria": ModoConvocatoriaEnum.PERSONALIZADA,
            "socios_ids": socio_ids,
            "notificar": notificar,
        }

    def test_create_without_notificar_returns_null_notificacion_correo(self, make_socio) -> None:
        cd = make_socio(legajo="88101", role=Role.CD)
        socio = make_socio(legajo="88102", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        res = client.post(
            "/api/v1/expedientes/eventos/",
            self._build_create_payload([socio.id], notificar=False),
            format="json",
        )

        assert res.status_code == status.HTTP_201_CREATED
        assert res.data["notificacion_correo"] is None

    def test_create_with_notificar_success_reports_sent_summary(self, make_socio) -> None:
        cd = make_socio(legajo="88103", role=Role.CD)
        socio = make_socio(legajo="88104", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        res = client.post(
            "/api/v1/expedientes/eventos/",
            self._build_create_payload([socio.id], notificar=True),
            format="json",
        )

        assert res.status_code == status.HTTP_201_CREATED
        summary = res.data["notificacion_correo"]
        assert summary is not None
        assert summary["hubo_error"] is False
        assert summary["nivel"] == "success"
        assert summary["total"] == 1
        assert summary["enviados"] == 1
        assert summary["pendientes"] == 0
        assert summary["fallidos"] == 0
        assert summary["motivo"] is None
        _assert_plain_user_message(summary["mensaje"])

    def test_create_with_smtp_auth_error_returns_structured_error_summary(self, make_socio) -> None:
        cd = make_socio(legajo="88105", role=Role.CD)
        socio = make_socio(legajo="88106", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        smtp_error = smtplib.SMTPSenderRefused(
            530, b"5.7.0 Authentication Required.", "noreply@aveit.org.ar"
        )
        with patch("notifications.services.EmailMultiAlternatives.send", side_effect=smtp_error):
            res = client.post(
                "/api/v1/expedientes/eventos/",
                self._build_create_payload([socio.id], notificar=True),
                format="json",
            )

        assert res.status_code == status.HTTP_201_CREATED
        summary = res.data["notificacion_correo"]
        assert summary is not None
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "error"
        assert summary["total"] == 1
        assert summary["enviados"] == 0
        assert summary["pendientes"] == 1
        assert summary["fallidos"] == 0
        assert summary["motivo"] == "error de autenticación con el servidor de correo"
        _assert_plain_user_message(summary["mensaje"])

        outbox = EmailOutbox.objects.get(
            idempotency_key=f"meeting_notice_{res.data['id']}_socio_{socio.id}"
        )
        assert outbox.status == EmailOutboxStatus.PENDING
        assert "SMTPSenderRefused" in (outbox.last_error or "")

    def test_create_with_partial_smtp_failure_returns_warning_summary(self, make_socio) -> None:
        cd = make_socio(legajo="88107", role=Role.CD)
        socio_1 = make_socio(legajo="88108", role=Role.SOCIO)
        socio_2 = make_socio(legajo="88109", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        with patch(
            "notifications.services.EmailMultiAlternatives.send",
            side_effect=[1, ConnectionRefusedError("Connection refused")],
        ):
            res = client.post(
                "/api/v1/expedientes/eventos/",
                self._build_create_payload([socio_1.id, socio_2.id], notificar=True),
                format="json",
            )

        assert res.status_code == status.HTTP_201_CREATED
        summary = res.data["notificacion_correo"]
        assert summary is not None
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "warning"
        assert summary["total"] == 2
        assert summary["enviados"] == 1
        assert summary["pendientes"] == 1
        assert summary["fallidos"] == 0
        assert summary["motivo"] == "no se pudo conectar con el servidor de correo"
        _assert_plain_user_message(summary["mensaje"])

    def test_notificar_action_with_smtp_timeout_reports_structured_error(self, make_socio) -> None:
        cd = make_socio(legajo="88110", role=Role.CD)
        socio = make_socio(legajo="88111", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión Pendiente de Notificación",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede Central",
            fecha_publicacion=timezone.now(),
            fecha_programada=MeetingComplianceService.calculate_notice_deadline(timezone.now())
            + timedelta(days=1),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio)

        with patch(
            "notifications.services.EmailMultiAlternatives.send",
            side_effect=TimeoutError("timed out"),
        ):
            res = client.post(f"/api/v1/expedientes/eventos/{evento.id}/notificar/")

        assert res.status_code == status.HTTP_200_OK
        assert res.data["evento"]["estado"] == EstadoEventoEnum.NOTIFICADO
        summary = res.data["notificacion_correo"]
        assert summary is not None
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "error"
        assert summary["pendientes"] == 1
        assert summary["enviados"] == 0
        assert summary["motivo"] == "tiempo de espera agotado al conectar con el servidor de correo"
        _assert_plain_user_message(summary["mensaje"])

    def test_anular_notified_event_with_smtp_failure_reports_structured_error(
        self, make_socio
    ) -> None:
        cd = make_socio(legajo="88112", role=Role.CD)
        socio = make_socio(legajo="88113", role=Role.SOCIO)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión a Anular con Error SMTP",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede Central",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=4),
            estado=EstadoEventoEnum.NOTIFICADO,
            convocante=cd,
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio)

        with patch(
            "notifications.services.EmailMultiAlternatives.send",
            side_effect=ConnectionRefusedError("Connection refused"),
        ):
            res = client.post(
                f"/api/v1/expedientes/eventos/{evento.id}/anular/",
                {"motivo": "Suspensión por fuerza mayor"},
                format="json",
            )

        assert res.status_code == status.HTTP_200_OK
        assert res.data["evento"]["estado"] == EstadoEventoEnum.ANULADO
        summary = res.data["notificacion_correo"]
        assert summary is not None
        assert summary["hubo_error"] is True
        assert summary["nivel"] == "error"
        assert summary["total"] == 1
        assert summary["pendientes"] == 1
        assert summary["motivo"] == "no se pudo conectar con el servidor de correo"
        _assert_plain_user_message(summary["mensaje"])

    def test_anular_unnotified_event_returns_null_notificacion_correo(self, make_socio) -> None:
        cd = make_socio(legajo="88114", role=Role.CD)
        client = APIClient()
        client.force_authenticate(user=cd.user)

        evento = EventoInstitucional.objects.create(
            titulo="Borrador a Anular",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede Central",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.now() + timedelta(days=4),
            estado=EstadoEventoEnum.CREADO,
            convocante=cd,
            es_obligatoria=True,
            es_sancionable=True,
        )

        res = client.post(
            f"/api/v1/expedientes/eventos/{evento.id}/anular/",
            {"motivo": "Cancelación de borrador"},
            format="json",
        )

        assert res.status_code == status.HTTP_200_OK
        assert res.data["notificacion_correo"] is None
