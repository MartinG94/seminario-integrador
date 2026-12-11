"""Pruebas de integración API para despacho de notificación y auditoría outbox (CA1, CA3).

Valida:
- POST /api/v1/expedientes/{id}/despachar-notificacion/ (200 OK, 401, 403, 404, 409, 422).
- GET /api/v1/expedientes/{id}/notificaciones/ (200 OK, 401, 403, 404).
- Principio 7: Sin exposición de contenidos sensibles en respuestas o logs.
"""

import pytest
from django.core import mail
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import EstadoExpedienteEnum, Expediente
from notifications.models import EmailOutbox, EmailOutboxStatus
from socios.models import Role, Socio, Subcomision


@pytest.fixture(autouse=True)
def ensure_safe_mail_backend(settings) -> None:
    """Principio 5: Salvaguarda operativa de cero envíos reales."""
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.FRONTEND_URL = "https://tribunal.aveit.utn.edu.ar"
    mail.outbox.clear()


@pytest.fixture
def subcomision_test(db) -> Subcomision:
    return Subcomision.objects.create(name="Subcomisión de Cómputos")


@pytest.fixture
def socio_imputado(db, subcomision_test, django_user_model) -> Socio:
    user = django_user_model.objects.create_user(
        username="74201",
        email="socio.imputado@aveit.utn.edu.ar",
        password="Test-Password-2026!",
    )
    return Socio.objects.create(
        user=user,
        legajo="74201",
        first_name="Martín",
        last_name="Guillén",
        email="socio.imputado@aveit.utn.edu.ar",
        subcomision=subcomision_test,
        social_year=3,
        role=Role.SOCIO,
        is_enabled=True,
    )


@pytest.fixture
def socio_regular(db, subcomision_test, django_user_model) -> Socio:
    user = django_user_model.objects.create_user(
        username="74202",
        email="regular@aveit.utn.edu.ar",
        password="Test-Password-2026!",
    )
    return Socio.objects.create(
        user=user,
        legajo="74202",
        first_name="Juan",
        last_name="Pérez",
        email="regular@aveit.utn.edu.ar",
        subcomision=subcomision_test,
        social_year=2,
        role=Role.SOCIO,
        is_enabled=True,
    )


@pytest.fixture
def vocal_td(db, subcomision_test, django_user_model) -> Socio:
    user = django_user_model.objects.create_user(
        username="74203",
        email="vocal.td@aveit.utn.edu.ar",
        password="Test-Password-2026!",
    )
    return Socio.objects.create(
        user=user,
        legajo="74203",
        first_name="Valeria",
        last_name="Gómez",
        email="vocal.td@aveit.utn.edu.ar",
        subcomision=subcomision_test,
        social_year=4,
        role=Role.TD,
        is_enabled=True,
    )


@pytest.fixture
def expediente_creado(db, socio_imputado) -> Expediente:
    return Expediente.objects.create(
        numero="EXP-2026-0701",
        socio=socio_imputado,
        motivo="Inasistencia injustificada a reuniones estatutarias",
        puntos=-1.0,
        estado=EstadoExpedienteEnum.CREADO,
    )


@pytest.mark.django_db
class TestDespacharNotificacionAperturaAPI:
    """Pruebas del endpoint POST /api/v1/expedientes/<id>/despachar-notificacion/"""

    def test_api_despachar_notificacion_success_200(
        self, vocal_td, expediente_creado, socio_imputado
    ) -> None:
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["expediente_id"] == expediente_creado.id
        assert data["numero"] == "EXP-2026-0701"
        assert data["estado"] == "justificando"
        assert "plazo_inicio_at" in data
        assert "plazo_limite_at" in data
        assert "outbox_id" in data
        assert (
            data["idempotency_key"]
            == f"opening-expediente-{expediente_creado.id}-socio-{socio_imputado.id}"
        )

        assert data["outbox_status"] == EmailOutboxStatus.SENT
        assert data["mensaje"] == (
            "Expediente EXP-2026-0701 en Justificando: se notificó la apertura al socio por correo."
        )

        expediente_creado.refresh_from_db()
        assert expediente_creado.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert EmailOutbox.objects.count() == 1

    def test_api_despachar_notificacion_reports_pending_email(
        self, vocal_td, expediente_creado, monkeypatch
    ) -> None:
        """SCRUM-138 A-08: the response never claims delivery when the email is pending."""
        from notifications.services import EmailDispatcherService

        def failing_dispatch(outbox):
            raise ConnectionError("smtp down")

        monkeypatch.setattr(EmailDispatcherService, "dispatch", staticmethod(failing_dispatch))
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["estado"] == "justificando"
        assert data["outbox_status"] == EmailOutboxStatus.PENDING
        assert data["mensaje"] == (
            "Expediente EXP-2026-0701 en Justificando, pero el correo de apertura quedó "
            "pendiente de envío. El sistema lo reintentará automáticamente."
        )

    def test_api_despachar_notificacion_reports_failed_email_without_promising_retry(
        self, vocal_td, expediente_creado, monkeypatch
    ) -> None:
        """SCRUM-138 A-08: a FAILED email (retries exhausted) is not reported as pending."""
        from notifications.services import EmailDispatcherService

        def exhausted_dispatch(outbox):
            outbox.status = EmailOutboxStatus.FAILED
            outbox.save(update_fields=["status"])
            return False

        monkeypatch.setattr(EmailDispatcherService, "dispatch", staticmethod(exhausted_dispatch))
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["outbox_status"] == EmailOutboxStatus.FAILED
        assert data["mensaje"] == (
            "Expediente EXP-2026-0701 en Justificando, pero no se pudo enviar el correo de "
            "apertura. Revisá la dirección de correo del socio y reenviá la notificación."
        )

    def test_api_despachar_notificacion_forbidden_for_t01_requester_td_403(
        self, vocal_td, expediente_creado
    ) -> None:
        """SCRUM-138 A-03: the TD who requested the sanction (T01) cannot dispatch it."""
        from expedientes.models import SolicitudT01

        SolicitudT01.objects.create(
            solicitante=vocal_td,
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            expediente=expediente_creado,
        )
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        expediente_creado.refresh_from_db()
        assert expediente_creado.estado == EstadoExpedienteEnum.CREADO
        assert EmailOutbox.objects.count() == 0

    def test_automatic_opening_with_health_motive_dispatches(self, expediente_creado) -> None:
        """SCRUM-138 A-02: the automatic path is not blocked by a motive it never sends."""
        from expedientes.services.opening_notification_service import (
            OpeningNotificationService,
        )

        Expediente.objects.filter(pk=expediente_creado.pk).update(
            motivo="Ausencia con licencia médica"
        )
        expediente_creado.refresh_from_db()

        assert OpeningNotificationService.notify_automatic_expediente(expediente_creado) is True
        expediente_creado.refresh_from_db()
        assert expediente_creado.estado == EstadoExpedienteEnum.JUSTIFICANDO
        assert "médica" not in EmailOutbox.objects.get().body_text

    def test_api_despachar_notificacion_anonymous_401(self, expediente_creado) -> None:
        client = APIClient()
        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_api_despachar_notificacion_forbidden_for_socio_403(
        self, socio_regular, expediente_creado
    ) -> None:
        client = APIClient()
        client.force_authenticate(user=socio_regular.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_api_despachar_notificacion_not_found_404(self, vocal_td) -> None:
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = "/api/v1/expedientes/99999/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_api_despachar_notificacion_conflict_409(self, vocal_td, expediente_creado) -> None:
        expediente_creado.estado = EstadoExpedienteEnum.REVISION_RESOLUCION
        expediente_creado.save(update_fields=["estado"])

        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_409_CONFLICT
        assert "revision_resolucion" in response.json()["detail"]

    def test_api_despachar_notificacion_missing_email_422(
        self, vocal_td, expediente_creado, socio_imputado
    ) -> None:
        Socio.objects.filter(id=socio_imputado.id).update(email="")

        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "no posee dirección de correo" in response.json()["detail"]

    def test_api_despachar_notificacion_with_health_motive_opens_without_leaking_it(
        self, vocal_td, expediente_creado
    ) -> None:
        """SCRUM-138 A-02: the motive is never sent, so a health term cannot block the opening."""
        motivo = "Ausencia por diagnóstico psiquiátrico"
        Expediente.objects.filter(pk=expediente_creado.pk).update(motivo=motivo)
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_200_OK
        expediente_creado.refresh_from_db()
        assert expediente_creado.estado == EstadoExpedienteEnum.JUSTIFICANDO
        outbox = EmailOutbox.objects.get()
        for field in (outbox.subject, outbox.body_text, outbox.body_html or ""):
            assert "diagnóstico" not in field
            assert "psiquiátrico" not in field
        message = mail.outbox[0]
        pdf_name, pdf_content, _ = message.attachments[0]
        assert pdf_name.endswith(".pdf")
        pdf_text = pdf_content.decode("latin-1")
        assert "psiqui" not in pdf_text
        assert "diagn" not in pdf_text

    def test_api_despachar_notificacion_forbidden_for_involved_td_403(
        self, vocal_td, expediente_creado
    ) -> None:
        """SCRUM-138 A-03: a TD who is a party to the case cannot dispatch its opening."""
        expediente_creado.socios.add(vocal_td)
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/despachar-notificacion/"
        response = client.post(url, {}, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        expediente_creado.refresh_from_db()
        assert expediente_creado.estado == EstadoExpedienteEnum.CREADO
        assert EmailOutbox.objects.count() == 0


@pytest.mark.django_db
class TestExpedienteNotificacionesAPI:
    """Pruebas del endpoint GET /api/v1/expedientes/<id>/notificaciones/"""

    def test_api_consultar_notificaciones_td_200(
        self, vocal_td, expediente_creado, socio_imputado
    ) -> None:
        EmailOutbox.objects.create(
            to=[socio_imputado.email],
            subject="[SGD-AVEIT] Notificación Autos EXP-2026-0701",
            body_text="Texto formal",
            status=EmailOutboxStatus.PENDING,
            retry_count=1,
            max_retries=5,
            last_error="SMTPConnectError: connection refused",
            idempotency_key=f"opening-exp-{expediente_creado.id}-socio-{socio_imputado.id}",
            metadata={"expediente_id": expediente_creado.id, "socio_id": socio_imputado.id},
        )

        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/notificaciones/"
        response = client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data) == 1
        item = data[0]
        assert item["destinatario"] == [socio_imputado.email]
        assert item["estado"] == "PENDING"
        assert item["reintentos"] == 1
        assert item["max_reintentos"] == 5
        assert "SMTPConnectError" in item["ultimo_error"]
        assert "created_at" in item

    def test_api_consultar_notificaciones_anonymous_401(self, expediente_creado) -> None:
        client = APIClient()
        url = f"/api/v1/expedientes/{expediente_creado.id}/notificaciones/"
        response = client.get(url)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_api_consultar_notificaciones_forbidden_for_socio_403(
        self, socio_regular, expediente_creado
    ) -> None:
        client = APIClient()
        client.force_authenticate(user=socio_regular.user)

        url = f"/api/v1/expedientes/{expediente_creado.id}/notificaciones/"
        response = client.get(url)

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_api_consultar_notificaciones_not_found_404(self, vocal_td) -> None:
        client = APIClient()
        client.force_authenticate(user=vocal_td.user)

        url = "/api/v1/expedientes/99999/notificaciones/"
        response = client.get(url)

        assert response.status_code == status.HTTP_404_NOT_FOUND
