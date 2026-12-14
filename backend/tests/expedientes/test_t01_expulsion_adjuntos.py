"""Tests de T01 con Pedido de expulsión y archivos adjuntos opcionales (PO 1)."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from core.services.system_parameters import AttachmentLimits
from expedientes.models import AdjuntoSolicitudT01, SolicitudT01
from socios.models import Role, Socio

PDF_BYTES = b"%PDF-1.4\n%test-adjunto-t01\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def mock_padron(monkeypatch):
    """Mockea get_padron_repository para validar socios por id al emitir T01."""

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


@pytest.mark.django_db
class TestSolicitudT01Expulsion:
    """Validaciones de modelo, serializador y emisión para puntaje_especial=EXPULSION."""

    def test_model_allows_expulsion_with_zero_points_and_normalizes_none(self, make_socio):
        solicitante = make_socio(legajo="91001", role=Role.TD, social_year=5)
        solicitud = SolicitudT01.objects.create(
            solicitante=solicitante,
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntaje_especial=SolicitudT01.PuntajeEspecial.EXPULSION,
            puntos=None,
            titulo="Falta gravísima",
            motivo="Hecho grave que amerita pedido de expulsión.",
        )
        assert solicitud.puntos == Decimal("0.00")
        assert solicitud.tipo_accion == SolicitudT01.TipoAccion.SANCTION
        assert solicitud.puntaje_especial == SolicitudT01.PuntajeEspecial.EXPULSION

    def test_model_rejects_expulsion_with_merit_or_nonzero_points(self, make_socio):
        solicitante = make_socio(legajo="91002", role=Role.TD, social_year=5)
        with pytest.raises(ValidationError):
            SolicitudT01.objects.create(
                solicitante=solicitante,
                tipo_accion=SolicitudT01.TipoAccion.MERIT,
                puntaje_especial=SolicitudT01.PuntajeEspecial.EXPULSION,
                puntos=Decimal("0.00"),
                motivo="Inválido como mérito",
            )
        with pytest.raises(ValidationError):
            SolicitudT01.objects.create(
                solicitante=solicitante,
                tipo_accion=SolicitudT01.TipoAccion.SANCTION,
                puntaje_especial=SolicitudT01.PuntajeEspecial.EXPULSION,
                puntos=Decimal("-2.00"),
                motivo="Inválido con puntos distintos de cero",
            )

    def test_normal_sanction_still_requires_negative_points(self, make_socio):
        solicitante = make_socio(legajo="91003", role=Role.TD, social_year=5)
        with pytest.raises(ValidationError):
            SolicitudT01.objects.create(
                solicitante=solicitante,
                tipo_accion=SolicitudT01.TipoAccion.SANCTION,
                puntos=Decimal("0.00"),
                motivo="Sanción común con cero puntos no permitida",
            )

    def test_api_create_and_emit_expulsion_t01(self, make_socio, mock_padron):
        solicitante = make_socio(legajo="91004", role=Role.CD, social_year=4)
        imputado = make_socio(legajo="91005", role=Role.SOCIO, social_year=2)
        client = APIClient()
        client.force_authenticate(user=solicitante.user)

        create_url = reverse("expedientes:solicitud-create")
        resp = client.post(
            create_url,
            {
                "puntaje_especial": "EXPULSION",
                "destinatarios_socios_ids": [imputado.pk],
                "titulo": "Pedido de expulsión estatutaria",
                "motivo": "Incumplimiento reiterado del reglamento interno.",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.data
        assert resp.data["puntaje_especial"] == "EXPULSION"
        assert resp.data["tipo_accion"] == "SANCTION"
        assert Decimal(str(resp.data["puntos"])) == Decimal("0.00")
        assert resp.data["adjuntos"] == []

        solicitud_id = resp.data["id"]
        emit_url = reverse("expedientes:solicitud-emit", kwargs={"pk": solicitud_id})
        emit_resp = client.post(emit_url, {}, format="json")
        assert emit_resp.status_code == 200, emit_resp.data
        assert emit_resp.data["estado"] == "ISSUED"
        assert emit_resp.data["expediente"] is not None

        solicitud = SolicitudT01.objects.select_related("expediente").get(pk=solicitud_id)
        assert solicitud.expediente is not None
        assert solicitud.expediente.puntos == Decimal("0.00")


@pytest.mark.django_db
class TestAdjuntosSolicitudT01API:
    """Pruebas de carga, listado, descarga, borrado, límites y permisos de adjuntos T01."""

    def test_upload_list_download_delete_adjunto_in_draft(self, make_socio, settings, tmp_path):
        settings.MEDIA_ROOT = tmp_path
        solicitante = make_socio(legajo="91010", role=Role.AUTORIDAD_SC, social_year=4)
        solicitud = SolicitudT01.objects.create(
            solicitante=solicitante,
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            titulo="Solicitud con adjunto",
            motivo="Se adjunta acta de respaldo.",
        )

        client = APIClient()
        client.force_authenticate(user=solicitante.user)

        list_url = reverse(
            "expedientes:solicitud-adjuntos-list-create", kwargs={"pk": solicitud.pk}
        )
        upload_resp = client.post(
            list_url,
            {
                "archivo": SimpleUploadedFile(
                    "acta_reunion.pdf", PDF_BYTES, content_type="application/pdf"
                )
            },
            format="multipart",
        )
        assert upload_resp.status_code == 201, upload_resp.data
        assert len(upload_resp.data) == 1
        adjunto_id = upload_resp.data[0]["id"]
        assert upload_resp.data[0]["nombre_original"] == "acta_reunion.pdf"
        assert upload_resp.data[0]["content_type"] == "application/pdf"
        assert upload_resp.data[0]["size_bytes"] == len(PDF_BYTES)

        # GET solicitud detail expone adjuntos
        detail_t01_url = reverse("expedientes:solicitud-detail", kwargs={"pk": solicitud.pk})
        t01_resp = client.get(detail_t01_url)
        assert t01_resp.status_code == 200
        assert len(t01_resp.data["adjuntos"]) == 1
        assert t01_resp.data["adjuntos"][0]["id"] == adjunto_id

        # GET list
        get_list_resp = client.get(list_url)
        assert get_list_resp.status_code == 200
        assert len(get_list_resp.data) == 1

        # GET download
        detail_url = reverse(
            "expedientes:solicitud-adjuntos-detail",
            kwargs={"pk": solicitud.pk, "adjunto_id": adjunto_id},
        )
        dl_resp = client.get(detail_url)
        assert dl_resp.status_code == 200
        assert dl_resp.content == PDF_BYTES
        assert dl_resp["Content-Type"] == "application/pdf"
        assert dl_resp["X-Content-Type-Options"] == "nosniff"

        # DELETE in DRAFT
        del_resp = client.delete(detail_url)
        assert del_resp.status_code == 204
        assert not AdjuntoSolicitudT01.objects.filter(pk=adjunto_id).exists()

    def test_validation_extension_size_max_count_and_duplicate(
        self, make_socio, settings, tmp_path
    ):
        settings.MEDIA_ROOT = tmp_path
        solicitante = make_socio(legajo="91011", role=Role.TD, social_year=5)
        solicitud = SolicitudT01.objects.create(
            solicitante=solicitante,
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            motivo="Validaciones de adjuntos",
        )
        client = APIClient()
        client.force_authenticate(user=solicitante.user)
        url = reverse("expedientes:solicitud-adjuntos-list-create", kwargs={"pk": solicitud.pk})

        # Extensión / magic bytes inválidos
        bad_resp = client.post(
            url,
            {
                "archivo": SimpleUploadedFile(
                    "script.txt", b"hello world", content_type="text/plain"
                )
            },
            format="multipart",
        )
        assert bad_resp.status_code == 400

        # Límite de cantidad máxima y tamaño desde SystemParameterService.attachment_limits()
        with patch(
            "expedientes.views.t01_adjuntos_views.SystemParameterService.attachment_limits",
            return_value=AttachmentLimits(tamano_maximo_mb=1, cantidad_maxima=1),
        ):
            # Archivo válido #1
            ok_resp = client.post(
                url,
                {
                    "archivo": SimpleUploadedFile(
                        "doc1.pdf", PDF_BYTES, content_type="application/pdf"
                    )
                },
                format="multipart",
            )
            assert ok_resp.status_code == 201

            # Segundo archivo excede cantidad_maxima=1
            max_resp = client.post(
                url,
                {"archivo": SimpleUploadedFile("img.png", PNG_BYTES, content_type="image/png")},
                format="multipart",
            )
            assert max_resp.status_code == 400

        # Duplicado (mismo sha256)
        dup_resp = client.post(
            url,
            {"archivo": SimpleUploadedFile("copia.pdf", PDF_BYTES, content_type="application/pdf")},
            format="multipart",
        )
        assert dup_resp.status_code == 400

    def test_permissions_and_immutability_after_emit(
        self, make_socio, mock_padron, settings, tmp_path
    ):
        settings.MEDIA_ROOT = tmp_path
        solicitante = make_socio(legajo="91012", role=Role.CD, social_year=4)
        imputado = make_socio(legajo="91013", role=Role.SOCIO, social_year=2)
        tercero = make_socio(legajo="91014", role=Role.SOCIO, social_year=3)
        td_member = make_socio(legajo="91015", role=Role.TD, social_year=5)

        solicitud = SolicitudT01.objects.create(
            solicitante=solicitante,
            destinatarios_socios_ids=[imputado.pk],
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            titulo="Causa con evidencia",
            motivo="Hecho documentado.",
        )

        list_url = reverse(
            "expedientes:solicitud-adjuntos-list-create", kwargs={"pk": solicitud.pk}
        )

        # Socio común no puede subir
        socio_client = APIClient()
        socio_client.force_authenticate(user=tercero.user)
        assert (
            socio_client.post(
                list_url,
                {"archivo": SimpleUploadedFile("a.pdf", PDF_BYTES, content_type="application/pdf")},
                format="multipart",
            ).status_code
            == 403
        )

        # Solicitante sube un adjunto en DRAFT
        owner_client = APIClient()
        owner_client.force_authenticate(user=solicitante.user)
        up = owner_client.post(
            list_url,
            {"archivo": SimpleUploadedFile("a.pdf", PDF_BYTES, content_type="application/pdf")},
            format="multipart",
        )
        assert up.status_code == 201
        adjunto_id = up.data[0]["id"]
        detail_url = reverse(
            "expedientes:solicitud-adjuntos-detail",
            kwargs={"pk": solicitud.pk, "adjunto_id": adjunto_id},
        )

        # En DRAFT, TD ajeno no puede leer
        td_client = APIClient()
        td_client.force_authenticate(user=td_member.user)
        assert td_client.get(list_url).status_code == 403

        # Emitir T01
        emit_url = reverse("expedientes:solicitud-emit", kwargs={"pk": solicitud.pk})
        assert owner_client.post(emit_url, {}, format="json").status_code == 200

        # En ISSUED, no se puede agregar ni borrar (409)
        assert (
            owner_client.post(
                list_url,
                {"archivo": SimpleUploadedFile("b.png", PNG_BYTES, content_type="image/png")},
                format="multipart",
            ).status_code
            == 409
        )
        assert owner_client.delete(detail_url).status_code == 409

        # En ISSUED, TD e imputado pueden leer y descargar; tercero recibe 403
        assert td_client.get(list_url).status_code == 200
        assert td_client.get(detail_url).status_code == 200

        imp_client = APIClient()
        imp_client.force_authenticate(user=imputado.user)
        assert imp_client.get(list_url).status_code == 200
        assert imp_client.get(detail_url).status_code == 200

        assert socio_client.get(list_url).status_code == 403
        assert socio_client.get(detail_url).status_code == 403
