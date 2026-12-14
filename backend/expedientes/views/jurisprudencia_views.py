"""Vistas de API REST para Jurisprudencia Histórica (SCRUM-125)."""

from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.domain.search_query import sanitize_search_query
from core.pagination import PaginatedAPIViewMixin, StandardResultsSetPagination
from expedientes.models import AuditoriaConsultaExpediente, TipoAccesoAuditoriaEnum
from expedientes.publication_views import ip_cliente, nombre_archivo_pdf
from expedientes.services.jurisprudencia_service import JurisprudenciaService
from expedientes.services.publication_service import documento_pdf_publicado, es_autoridad
from expedientes.services.resolution_pdf import build_resolution_preview_pdf


def _auditar_consulta(request: Request, expediente, tipo_acceso: str) -> None:
    user = request.user
    socio = getattr(user, "socio", None)
    legajo = str(socio.legajo) if socio and socio.legajo else ""
    rol = str(socio.role) if socio and socio.role else ("ADMIN" if user.is_staff else "USUARIO")
    AuditoriaConsultaExpediente.objects.create(
        expediente=expediente,
        usuario=user.username or legajo or str(user),
        legajo=legajo,
        rol=rol,
        tipo_acceso=tipo_acceso,
        ip_address=ip_cliente(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
    )


class JurisprudenciaListView(PaginatedAPIViewMixin, APIView):
    """GET /api/v1/expedientes/jurisprudencia/ — listado paginado de resoluciones emitidas."""

    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get(self, request: Request) -> Response:
        raw_exclude = request.query_params.get("exclude_id")
        exclude_id: int | None = None
        if raw_exclude is not None and str(raw_exclude).strip().isdigit():
            val = int(str(raw_exclude).strip())
            if val > 0:
                exclude_id = val

        qs = JurisprudenciaService.listar_resoluciones(
            q=sanitize_search_query(request.query_params.get("q")) or None,
            clasificacion=request.query_params.get("clasificacion"),
            concepto=request.query_params.get("concepto"),
            tipo=request.query_params.get("tipo"),
            fecha_desde=request.query_params.get("fecha_desde"),
            fecha_hasta=request.query_params.get("fecha_hasta"),
            puntos_min=request.query_params.get("puntos_min"),
            puntos_max=request.query_params.get("puntos_max"),
            exclude_id=exclude_id,
        )
        page = self.paginate_queryset(qs)
        results = [JurisprudenciaService.serializar_item(res, request.user) for res in page]
        response = self.get_paginated_response(results)
        response.data["page"] = response.data["current_page"]
        response.data["puede_ver_expediente"] = es_autoridad(request.user)
        return response


class JurisprudenciaDetailView(APIView):
    """GET /api/v1/expedientes/jurisprudencia/<expediente_id>/ — publicación sanitizada."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request, expediente_id: int) -> Response:
        resolucion, publicacion = JurisprudenciaService.obtener_detalle(expediente_id, request.user)
        _auditar_consulta(request, resolucion.expediente, TipoAccesoAuditoriaEnum.CONSULTA)
        return Response(publicacion, status=status.HTTP_200_OK)


class JurisprudenciaPdfView(APIView):
    """GET /api/v1/expedientes/jurisprudencia/<expediente_id>/pdf/ — PDF oficial sanitizado."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request, expediente_id: int) -> HttpResponse:
        resolucion, publicacion = JurisprudenciaService.obtener_detalle(expediente_id, request.user)
        _auditar_consulta(request, resolucion.expediente, TipoAccesoAuditoriaEnum.DESCARGA_PDF)
        pdf_bytes = build_resolution_preview_pdf(documento_pdf_publicado(publicacion))
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="{nombre_archivo_pdf(publicacion["expediente_numero"])}"'
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response
