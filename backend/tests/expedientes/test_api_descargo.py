"""Tests de API para el endpoint de presentación de descargos reglamentarios (FASE 4 / S3-02).

Cubre:
1. Presentación válida dentro de plazo (200 OK / 201 Created).
2. Límite exacto inclusivo (now == plazo_limite_at) aceptado por el servidor.
3. Rechazo estricto posterior al plazo devolviendo 409 Conflict con mensaje explicativo.
4. Buzzer-beater / condición de carrera con bloqueo pesimista en servidor.
5. Control de acceso RBAC: socio titular vs otros socios (403 Forbidden).
6. Rechazo si el expediente no está en estado 'justificando' (409 Conflict).
7. Edición del descargo ya presentado mientras el plazo siga abierto (notasPO, ítem 31).
8. Endpoint de consulta de expedientes del socio (/api/v1/expedientes/mis-expedientes/).
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    DescargoExpediente,
    EstadoExpedienteEnum,
    EvidenciaDescargo,
    Expediente,
    TipoDescargoEnum,
)
from socios.models import Role, Socio, Subcomision

BA_TZ = ZoneInfo("America/Argentina/Buenos_Aires")
User = get_user_model()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def socio_titular(db) -> Socio:
    user = User.objects.create_user(
        username="74907",
        email="74907@aveit.test",
        password="secure_password_123",
    )
    sub = Subcomision.objects.create(name="Cómputos")
    return Socio.objects.create(
        user=user,
        legajo="74907",
        first_name="Lucas",
        last_name="Gastiaburu",
        email="74907@aveit.test",
        subcomision=sub,
        social_year=4,
        role=Role.SOCIO,
    )


@pytest.fixture
def otro_socio(db) -> Socio:
    user = User.objects.create_user(
        username="85194",
        email="85194@aveit.test",
        password="secure_password_123",
    )
    sub = Subcomision.objects.create(name="Deportes")
    return Socio.objects.create(
        user=user,
        legajo="85194",
        first_name="Lucas",
        last_name="Guillén",
        email="85194@aveit.test",
        subcomision=sub,
        social_year=4,
        role=Role.SOCIO,
    )


@pytest.mark.django_db(transaction=True)
class TestDescargoEndpoint:
    """Suite de pruebas del endpoint REST de descargos."""

    def test_presentar_descargo_dentro_del_plazo_exitoso(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Socio titular presenta descargo T02 dentro del plazo -> 200/201 OK."""
        api_client.force_authenticate(user=socio_titular.user)

        limite = timezone.now() + timedelta(days=2)
        exp = Expediente.objects.create(
            numero="EXP-201/2026",
            socio=socio_titular,
            motivo="Inasistencia",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=limite,
            descargo_presentado=False,
        )

        ev = EvidenciaDescargo.objects.create(
            expediente=exp,
            socio=socio_titular,
            contenido_blob=b"%PDF-1.4 certificado utn",
            nombre_original="certificado_utn.pdf",
            extension=".pdf",
            mime_type="application/pdf",
            tamanio_bytes=24,
            sha256_hash="a" * 64,
        )

        payload = {
            "tipo": TipoDescargoEnum.T02_CERTIFICADO,
            "causal": "Examen Académico Universitario en UTN FRC",
            "evidencia_ids": [str(ev.id)],
            "texto": "Presento constancia de examen aprobada.",
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )

        assert response.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
        exp.refresh_from_db()
        assert exp.descargo_presentado is True
        assert exp.descargo_archivo == "certificado_utn.pdf"
        assert exp.descargo_causal == "Examen Académico Universitario en UTN FRC"
        assert exp.descargo_tipo == TipoDescargoEnum.T02_CERTIFICADO
        assert exp.descargo_presentado_at is not None

    def test_presentar_descargo_despues_del_vencimiento_devuelve_409(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Socio titular intenta enviar descargo luego del vencimiento -> 409 Conflict."""
        api_client.force_authenticate(user=socio_titular.user)

        # Límite vencido hace 1 minuto
        limite = timezone.now() - timedelta(minutes=1)
        exp = Expediente.objects.create(
            numero="EXP-202/2026",
            socio=socio_titular,
            motivo="Falta de reporte",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=7),
            plazo_limite_at=limite,
            descargo_presentado=False,
        )

        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": "Intentando justificar fuera de término.",
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        data = response.json()
        assert "expirado" in data.get("detail", "").lower()
        exp.refresh_from_db()
        assert exp.descargo_presentado is False

    def test_otro_socio_no_puede_presentar_descargo(
        self, api_client: APIClient, socio_titular: Socio, otro_socio: Socio
    ) -> None:
        """Un socio no puede presentar descargo en expediente ajeno (403 Forbidden)."""
        api_client.force_authenticate(user=otro_socio.user)

        exp = Expediente.objects.create(
            numero="EXP-203/2026",
            socio=socio_titular,
            motivo="Inasistencia ajena",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now(),
            plazo_limite_at=timezone.now() + timedelta(days=3),
            descargo_presentado=False,
        )

        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": "Intento de presentación ajena.",
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_consulta_mis_expedientes_con_deadline(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """El endpoint /api/v1/expedientes/mis-expedientes/ expone plazo_limite_at."""
        api_client.force_authenticate(user=socio_titular.user)

        limite = timezone.now() + timedelta(days=4)
        Expediente.objects.create(
            numero="EXP-204/2026",
            socio=socio_titular,
            motivo="Causa abierta",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now(),
            plazo_limite_at=limite,
            descargo_presentado=False,
        )

        response = api_client.get("/api/v1/expedientes/mis-expedientes/")
        assert response.status_code == status.HTTP_200_OK
        items = response.json()
        assert len(items) >= 1
        item = items[0]
        assert item["numero"] == "EXP-204/2026"
        assert item["plazo_limite_at"] is not None
        assert "esta_en_plazo" in item

    def test_edita_descargo_ya_presentado_dentro_del_plazo(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Con la ventana abierta, un nuevo envío corrige el descargo existente (ítem 31)."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-205/2026",
            socio=socio_titular,
            motivo="Corrección de descargo",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        exp.socios.add(socio_titular)
        url = f"/api/v1/expedientes/{exp.id}/descargo/"

        first = api_client.post(
            url,
            {"tipo": TipoDescargoEnum.T03_EXTRAORDINARIO, "texto": "Primer descargo."},
            format="json",
        )
        assert first.status_code == status.HTTP_201_CREATED

        ev = EvidenciaDescargo.objects.create(
            expediente=exp,
            socio=socio_titular,
            contenido_blob=b"%PDF-1.4 certificado",
            nombre_original="certificado.pdf",
            extension=".pdf",
            mime_type="application/pdf",
            tamanio_bytes=20,
            sha256_hash="b" * 64,
        )

        response = api_client.post(
            url,
            {"tipo": TipoDescargoEnum.T02_CERTIFICADO, "evidencia_ids": [str(ev.id)]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        descargos = DescargoExpediente.objects.filter(expediente=exp, socio=socio_titular)
        assert descargos.count() == 1
        descargo = descargos.get()
        assert descargo.tipo == TipoDescargoEnum.T02_CERTIFICADO
        assert descargo.archivo == "certificado.pdf"
        assert descargo.texto == ""
        exp.refresh_from_db()
        assert exp.descargo_presentado is True
        assert exp.descargo_tipo == TipoDescargoEnum.T02_CERTIFICADO
        assert exp.descargo_texto == ""

    def test_edita_descargo_legado_sin_registro_individual(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Un descargo guardado sólo en el expediente también es editable dentro del plazo."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-208/2026",
            socio=socio_titular,
            motivo="Descargo previo",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
            descargo_presentado=True,
            descargo_texto="Primer descargo válido",
        )

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {"tipo": TipoDescargoEnum.T03_EXTRAORDINARIO, "texto": "Descargo corregido."},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        exp.refresh_from_db()
        assert exp.descargo_texto == "Descargo corregido."

    def test_rechaza_editar_descargo_con_plazo_vencido(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Vencida la ventana de 5 días hábiles, el descargo queda firme."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-209/2026",
            socio=socio_titular,
            motivo="Descargo firme",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=8),
            plazo_limite_at=timezone.now() - timedelta(minutes=1),
        )
        exp.socios.add(socio_titular)
        DescargoExpediente.objects.create(
            expediente=exp,
            socio=socio_titular,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Descargo original.",
        )

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {"tipo": TipoDescargoEnum.T03_EXTRAORDINARIO, "texto": "Corrección tardía."},
            format="json",
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert DescargoExpediente.objects.get(expediente=exp).texto == "Descargo original."

    def test_rechaza_descargo_si_no_esta_en_estado_justificando(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Si el expediente no está en 'justificando', rechaza con HTTP 409 Conflict."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-206/2026",
            socio=socio_titular,
            motivo="Estado prematuro",
            estado=EstadoExpedienteEnum.CREADO,
            descargo_presentado=False,
        )

        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": "Descargo antes de apertura.",
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )
        assert response.status_code == status.HTTP_409_CONFLICT
        data = response.json()
        assert "no admitiendo descargos" in data.get("detail", "").lower()

    def test_expediente_inexistente_retorna_404(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Si se envía descargo a un ID inexistente, devuelve HTTP 404 Not Found."""
        api_client.force_authenticate(user=socio_titular.user)

        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": "Descargo a la nada.",
        }

        response = api_client.post("/api/v1/expedientes/999999/descargo/", payload, format="json")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_presentar_descargo_en_limite_exacto_inclusivo(
        self, api_client: APIClient, socio_titular: Socio, monkeypatch
    ) -> None:
        """En el límite exacto (now == plazo_limite_at), se acepta el descargo (201 Created)."""
        api_client.force_authenticate(user=socio_titular.user)

        exact_limit = timezone.now() + timedelta(days=2)
        exp = Expediente.objects.create(
            numero="EXP-207/2026",
            socio=socio_titular,
            motivo="Límite exacto buzzer-beater",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=3),
            plazo_limite_at=exact_limit,
            descargo_presentado=False,
        )

        # Simulamos que el servidor evalúa exactamente en el microsegundo del deadline
        monkeypatch.setattr("expedientes.views.timezone.now", lambda: exact_limit)

        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": "Descargo ingresado en el límite exacto.",
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )
        assert response.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
        exp.refresh_from_db()
        assert exp.descargo_presentado is True

    def test_descargo_t03_rechaza_texto_excediendo_limite_5000_caracteres(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Si el texto de justificación supera los 5000 caracteres, responde 400 Bad Request."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-208/2026",
            socio=socio_titular,
            motivo="Causa abierta para probar límite de caracteres",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now(),
            plazo_limite_at=timezone.now() + timedelta(days=3),
            descargo_presentado=False,
        )
        exp.socios.add(socio_titular)

        texto_largo = "A" * 5001
        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": texto_largo,
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        body = response.json()
        assert "texto" in body
        assert "5000" in str(body["texto"])

    def test_descargo_t03_acepta_texto_en_limite_5000_caracteres(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Un texto de exactamente 5000 caracteres es válido y se procesa correctamente."""
        api_client.force_authenticate(user=socio_titular.user)

        exp = Expediente.objects.create(
            numero="EXP-209/2026",
            socio=socio_titular,
            motivo="Causa abierta para probar límite exacto de 5000 caracteres",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now(),
            plazo_limite_at=timezone.now() + timedelta(days=3),
            descargo_presentado=False,
        )
        exp.socios.add(socio_titular)

        texto_exacto = "B" * 5000
        payload = {
            "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
            "texto": texto_exacto,
        }

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/", payload, format="json"
        )
        assert response.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
        descargo = DescargoExpediente.objects.get(expediente=exp, socio=socio_titular)
        assert descargo.texto == texto_exacto

    def test_socio_cd_involucrado_sin_descargo_muestra_descargo_presentado_false(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        """Un socio con rol CD involucrado en un expediente con otro socio que sí tiene descargo
        debe ver descargo_presentado=False en mis-expedientes mientras no haya presentado
        el propio."""
        from django.contrib.auth.models import User

        from socios.models import Role

        user_cd = User.objects.create_user(username="cd_user", password="secret_password")
        socio_cd = Socio.objects.create(
            user=user_cd,
            first_name="Diego",
            last_name="Sanchez",
            legajo="87414",
            email="cd@aveit.utn.edu.ar",
            role=Role.CD,
            social_year=5,
            is_enabled=True,
        )

        exp = Expediente.objects.create(
            numero="EXP-300/2026",
            socio=socio_titular,
            motivo="Causa con multiples involucrados",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now(),
            plazo_limite_at=timezone.now() + timedelta(days=3),
            descargo_presentado=False,
        )
        exp.socios.add(socio_titular, socio_cd)

        # El socio titular presenta su descargo
        DescargoExpediente.objects.create(
            expediente=exp,
            socio=socio_titular,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Descargo del primer socio",
            es_vigente=True,
        )

        api_client.force_authenticate(user=user_cd)
        response = api_client.get("/api/v1/expedientes/mis-expedientes/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        item = next((x for x in data if x["id"] == exp.id), None)
        assert item is not None
        assert item["descargo_presentado"] is False
        assert item["descargo_texto"] is None

    def test_socio_excluido_no_puede_presentar_retirar_ni_subir_evidencia(
        self, api_client: APIClient, socio_titular: Socio, otro_socio: Socio
    ) -> None:
        """Un socio excluido fundadamente recibe 403 en descargo, retiro y subida de evidencia."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from expedientes.models import DescargoVersion
        from notifications.models import EmailOutbox

        exp = Expediente.objects.create(
            numero="EXP-301/2026",
            socio=socio_titular,
            motivo="Causa compartida",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        exp.socios.add(socio_titular, otro_socio)
        descargo_excl = DescargoExpediente.objects.create(
            expediente=exp,
            socio=otro_socio,
            tipo=TipoDescargoEnum.T02_CERTIFICADO,
            es_vigente=False,
            esta_excluido=True,
            motivo_exclusion="Exclusión fundada del expediente.",
            puntaje_ratificado="0.00",
        )

        api_client.force_authenticate(user=otro_socio.user)

        resp_post = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {"tipo": TipoDescargoEnum.T03_EXTRAORDINARIO, "texto": "Intento tras exclusión."},
            format="json",
        )
        assert resp_post.status_code == status.HTTP_403_FORBIDDEN

        resp_del = api_client.delete(f"/api/v1/expedientes/{exp.id}/descargo/")
        assert resp_del.status_code == status.HTTP_403_FORBIDDEN

        pdf = SimpleUploadedFile("prueba.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        resp_ev = api_client.post(
            f"/api/v1/expedientes/{exp.id}/evidencia/",
            {"archivos": [pdf]},
            format="multipart",
        )
        assert resp_ev.status_code == status.HTTP_403_FORBIDDEN

        descargo_excl.refresh_from_db()
        assert descargo_excl.esta_excluido is True
        assert descargo_excl.es_vigente is False
        assert not DescargoVersion.objects.filter(descargo=descargo_excl).exists()
        assert not EvidenciaDescargo.objects.filter(expediente=exp, socio=otro_socio).exists()
        assert not EmailOutbox.objects.exists()

    def test_t02_rechaza_archivo_texto_libre_sin_evidencia_ids(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        api_client.force_authenticate(user=socio_titular.user)
        exp = Expediente.objects.create(
            numero="EXP-302/2026",
            socio=socio_titular,
            motivo="Validación T02",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        exp.socios.add(socio_titular)

        resp = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {"tipo": TipoDescargoEnum.T02_CERTIFICADO, "archivo": "trucho.pdf"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert not DescargoExpediente.objects.filter(expediente=exp, socio=socio_titular).exists()

    def test_t02_y_t03_rechazan_evidencia_inexistente_o_de_otro_socio(
        self, api_client: APIClient, socio_titular: Socio, otro_socio: Socio
    ) -> None:
        import uuid

        exp = Expediente.objects.create(
            numero="EXP-303/2026",
            socio=socio_titular,
            motivo="Validación pertenencia evidencia",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        exp.socios.add(socio_titular, otro_socio)

        ev_ajena = EvidenciaDescargo.objects.create(
            expediente=exp,
            socio=otro_socio,
            contenido_blob=b"%PDF-1.4 ajeno",
            nombre_original="secreto_otro_socio.pdf",
            extension=".pdf",
            mime_type="application/pdf",
            tamanio_bytes=14,
            sha256_hash="c" * 64,
        )

        api_client.force_authenticate(user=socio_titular.user)

        for tipo_payload in (
            {"tipo": TipoDescargoEnum.T02_CERTIFICADO},
            {"tipo": TipoDescargoEnum.T03_EXTRAORDINARIO, "texto": "Fundamento T03."},
        ):
            resp_random = api_client.post(
                f"/api/v1/expedientes/{exp.id}/descargo/",
                {**tipo_payload, "evidencia_ids": [str(uuid.uuid4())]},
                format="json",
            )
            assert resp_random.status_code == status.HTTP_400_BAD_REQUEST

            resp_ajeno = api_client.post(
                f"/api/v1/expedientes/{exp.id}/descargo/",
                {**tipo_payload, "evidencia_ids": [str(ev_ajena.id)]},
                format="json",
            )
            assert resp_ajeno.status_code == status.HTTP_400_BAD_REQUEST

        assert not DescargoExpediente.objects.filter(expediente=exp, socio=socio_titular).exists()
        exp.refresh_from_db()
        assert not exp.descargo_archivo

    def test_t02_con_evidencia_valida_usa_nombre_original_e_ignora_archivo_libre(
        self, api_client: APIClient, socio_titular: Socio
    ) -> None:
        exp = Expediente.objects.create(
            numero="EXP-304/2026",
            socio=socio_titular,
            motivo="Nombre real evidencia",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=3),
        )
        exp.socios.add(socio_titular)
        ev = EvidenciaDescargo.objects.create(
            expediente=exp,
            socio=socio_titular,
            contenido_blob=b"%PDF-1.4 real",
            nombre_original="certificado_real.pdf",
            extension=".pdf",
            mime_type="application/pdf",
            tamanio_bytes=13,
            sha256_hash="d" * 64,
        )

        api_client.force_authenticate(user=socio_titular.user)
        resp = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {
                "tipo": TipoDescargoEnum.T02_CERTIFICADO,
                "archivo": "falso.pdf",
                "evidencia_ids": [str(ev.id)],
            },
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED
        descargo = DescargoExpediente.objects.get(expediente=exp, socio=socio_titular)
        assert descargo.archivo == "certificado_real.pdf"
        exp.refresh_from_db()
        assert exp.descargo_archivo == "certificado_real.pdf"

    def test_coimputado_excluido_no_impide_marcar_descargo_presentado(
        self, api_client: APIClient, socio_titular: Socio, otro_socio: Socio
    ) -> None:
        """SCRUM-138 B-F3-6: un coimputado excluido ya no debe descargo, así que el
        descargo del único involucrado activo completa la causa."""
        api_client.force_authenticate(user=socio_titular.user)
        exp = Expediente.objects.create(
            numero="EXP-310/2026",
            socio=socio_titular,
            motivo="Causa con un coimputado excluido",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
            plazo_inicio_at=timezone.now() - timedelta(days=1),
            plazo_limite_at=timezone.now() + timedelta(days=2),
            descargo_presentado=False,
        )
        exp.socios.add(socio_titular, otro_socio)
        DescargoExpediente.objects.create(
            expediente=exp,
            socio=otro_socio,
            tipo=TipoDescargoEnum.T02_CERTIFICADO,
            texto="",
            es_vigente=False,
            esta_excluido=True,
        )
        ev = EvidenciaDescargo.objects.create(
            expediente=exp,
            socio=socio_titular,
            contenido_blob=b"%PDF-1.4 certificado",
            nombre_original="certificado_utn.pdf",
            extension=".pdf",
            mime_type="application/pdf",
            tamanio_bytes=20,
            sha256_hash="e" * 64,
        )

        response = api_client.post(
            f"/api/v1/expedientes/{exp.id}/descargo/",
            {
                "tipo": TipoDescargoEnum.T02_CERTIFICADO,
                "causal": "Examen Académico Universitario en UTN FRC",
                "evidencia_ids": [str(ev.id)],
                "texto": "Presento constancia de examen aprobada.",
            },
            format="json",
        )

        assert response.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
        exp.refresh_from_db()
        assert exp.descargo_presentado is True
