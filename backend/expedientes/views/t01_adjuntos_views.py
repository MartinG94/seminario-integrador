"""Vistas REST para carga, listado, descarga y eliminación de adjuntos opcionales de T01."""

import re
from uuid import UUID

from django.core.files.base import ContentFile
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.services.system_parameters import SystemParameterService
from expedientes.domain.evidence_validator import EvidenceValidationError, EvidenceValidator
from expedientes.models import AdjuntoSolicitudT01, SolicitudT01
from expedientes.permissions import CanCreateT01
from expedientes.serializers import AdjuntoSolicitudT01Serializer
from socios.models import Role


def _can_read_solicitud_adjuntos(request: Request, solicitud: SolicitudT01) -> bool:
    """Autoriza lectura de adjuntos T01 según estado de la solicitud y rol/relación del usuario."""
    user = request.user
    if not user or not user.is_authenticated:
        return False

    socio = getattr(user, "socio", None)
    if socio is None or not socio.is_enabled:
        return False

    if solicitud.solicitante_id == socio.pk:
        return True

    if solicitud.estado == SolicitudT01.Estado.ISSUED:
        if socio.role in (Role.TD, Role.CD):
            return True
        expediente = solicitud.expediente
        if expediente is not None and (
            expediente.socio_id == socio.pk or expediente.socios.filter(pk=socio.pk).exists()
        ):
            return True

    return False


def _sanitize_content_disposition_filename(filename: str | None) -> str:
    """Elimina comillas, saltos de línea y caracteres de control del nombre de archivo."""
    cleaned = re.sub(r'[\x00-\x1f\x7f"\\;]+', "_", str(filename or "adjunto")).strip()
    return cleaned or "adjunto"


def _require_t01_owner_for_write(request: Request, solicitud: SolicitudT01) -> None:
    """Exige que la persona usuaria sea la solicitante titular de la Solicitud T01."""
    socio = getattr(request.user, "socio", None)
    if socio is None or solicitud.solicitante_id != socio.pk:
        raise PermissionDenied(
            "Solo la persona solicitante puede modificar los adjuntos de esta solicitud T01."
        )


class AdjuntoSolicitudT01ListCreateView(APIView):
    """Lista y sube archivos adjuntos opcionales de una Solicitud T01."""

    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), CanCreateT01()]
        return [permissions.IsAuthenticated()]

    def get(self, request: Request, pk: UUID) -> Response:
        solicitud = get_object_or_404(SolicitudT01.objects.select_related("expediente"), pk=pk)
        if not _can_read_solicitud_adjuntos(request, solicitud):
            raise PermissionDenied(
                "No tiene autorización para consultar los adjuntos de esta solicitud T01."
            )
        adjuntos = solicitud.adjuntos.all()
        return Response(AdjuntoSolicitudT01Serializer(adjuntos, many=True).data)

    def post(self, request: Request, pk: UUID) -> Response:
        solicitud = get_object_or_404(SolicitudT01, pk=pk)
        _require_t01_owner_for_write(request, solicitud)

        if solicitud.estado == SolicitudT01.Estado.ISSUED:
            return Response(
                {"detail": "Una solicitud emitida es inmutable y no admite nuevos adjuntos."},
                status=status.HTTP_409_CONFLICT,
            )

        files = request.FILES.getlist("archivos")
        if not files and "archivo" in request.FILES:
            files = [request.FILES["archivo"]]
        if not files:
            return Response(
                {"detail": "Debe adjuntar al menos un archivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        limits = SystemParameterService.attachment_limits()
        created: list[AdjuntoSolicitudT01] = []
        try:
            with transaction.atomic():
                solicitud_locked = SolicitudT01.objects.select_for_update().get(pk=solicitud.pk)
                if solicitud_locked.estado == SolicitudT01.Estado.ISSUED:
                    return Response(
                        {
                            "detail": (
                                "Una solicitud emitida es inmutable y no admite nuevos adjuntos."
                            )
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                existing_count = solicitud_locked.adjuntos.count()
                if existing_count + len(files) > limits.cantidad_maxima:
                    raise EvidenceValidationError(
                        f"Se admite un máximo de {limits.cantidad_maxima} archivos adjuntos."
                    )

                existing_hashes = set(
                    solicitud_locked.adjuntos.values_list("sha256_hash", flat=True)
                )
                for file_obj in files:
                    content = file_obj.read()
                    if hasattr(file_obj, "seek"):
                        file_obj.seek(0)
                    filename = getattr(file_obj, "name", "adjunto")
                    validated = EvidenceValidator.validate_file(
                        content=content,
                        filename=filename,
                        max_bytes=limits.tamano_maximo_bytes,
                    )
                    if validated.sha256_hash in existing_hashes:
                        raise EvidenceValidationError(
                            f"El archivo '{validated.filename}' ya fue adjuntado a esta solicitud."
                        )
                    existing_hashes.add(validated.sha256_hash)
                    adjunto = AdjuntoSolicitudT01(
                        solicitud=solicitud_locked,
                        nombre_original=validated.filename,
                        content_type=validated.mime_type,
                        size_bytes=validated.size_bytes,
                        sha256_hash=validated.sha256_hash,
                        uploaded_by=request.user,
                    )
                    adjunto.archivo.save(
                        validated.filename,
                        ContentFile(content),
                        save=False,
                    )
                    adjunto.save()
                    created.append(adjunto)
        except EvidenceValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            AdjuntoSolicitudT01Serializer(created, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class AdjuntoSolicitudT01DetailView(APIView):
    """Descarga o elimina un archivo adjunto puntual de una Solicitud T01."""

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "DELETE":
            return [permissions.IsAuthenticated(), CanCreateT01()]
        return [permissions.IsAuthenticated()]

    def get(self, request: Request, pk: UUID, adjunto_id: UUID) -> HttpResponse:
        solicitud = get_object_or_404(SolicitudT01.objects.select_related("expediente"), pk=pk)
        if not _can_read_solicitud_adjuntos(request, solicitud):
            raise PermissionDenied("No tiene autorización para descargar este adjunto.")

        adjunto = AdjuntoSolicitudT01.objects.filter(id=adjunto_id, solicitud=solicitud).first()
        if adjunto is None:
            raise NotFound("Archivo adjunto no encontrado.")

        with adjunto.archivo.open("rb") as fh:
            payload = fh.read()

        safe_name = _sanitize_content_disposition_filename(adjunto.nombre_original)
        response = HttpResponse(payload, content_type=adjunto.content_type)
        response["Content-Disposition"] = f'inline; filename="{safe_name}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response

    def delete(self, request: Request, pk: UUID, adjunto_id: UUID) -> Response:
        solicitud = get_object_or_404(SolicitudT01, pk=pk)
        _require_t01_owner_for_write(request, solicitud)

        with transaction.atomic():
            solicitud_locked = SolicitudT01.objects.select_for_update().get(pk=solicitud.pk)
            if solicitud_locked.estado == SolicitudT01.Estado.ISSUED:
                return Response(
                    {
                        "detail": (
                            "Una solicitud emitida es inmutable y no permite eliminar adjuntos."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            adjunto = AdjuntoSolicitudT01.objects.filter(
                id=adjunto_id, solicitud=solicitud_locked
            ).first()
            if adjunto is None:
                raise NotFound("Archivo adjunto no encontrado.")

            storage = adjunto.archivo.storage if adjunto.archivo else None
            file_name = adjunto.archivo.name if adjunto.archivo else ""
            adjunto.delete()
            if storage is not None and file_name:
                transaction.on_commit(lambda: storage.delete(file_name))

        return Response(status=status.HTTP_204_NO_CONTENT)
