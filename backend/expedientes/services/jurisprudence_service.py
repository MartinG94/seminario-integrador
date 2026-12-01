"""Consulta de solo lectura del catálogo institucional de resoluciones emitidas."""

from datetime import date

from django.db.models import DateTimeField, Exists, F, OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import Coalesce

from expedientes.models import (
    CambioEstadoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
)


class JurisprudenceCatalogService:
    """Busca expedientes con una resolución oficial emitida, sin leer adjuntos ni votos."""

    @staticmethod
    def list_entries(
        *,
        search: str = "",
        tipo: str = "TODOS",
        desde: date | None = None,
        hasta: date | None = None,
    ) -> QuerySet[Expediente]:
        latest_issued = Resolucion.objects.filter(
            expediente_id=OuterRef("pk"), estado=EstadoResolucionEnum.ISSUED
        ).order_by("-version")
        latest_emission = CambioEstadoExpediente.objects.filter(
            expediente_id=OuterRef("pk"), estado_nuevo=EstadoExpedienteEnum.EMITIDO
        ).order_by("-fecha_hora", "-id")

        queryset = (
            Expediente.objects.select_related("solicitud_t01")
            .filter(estado=EstadoExpedienteEnum.EMITIDO)
            .annotate(
                tiene_resolucion_emitida=Exists(latest_issued),
                resolucion_version=Subquery(latest_issued.values("version")[:1]),
                fecha_catalogo=Coalesce(
                    Subquery(
                        latest_issued.values("issued_at")[:1], output_field=DateTimeField()
                    ),
                    Subquery(
                        latest_emission.values("fecha_hora")[:1], output_field=DateTimeField()
                    ),
                    output_field=DateTimeField(),
                ),
                resolucion_puntos=Subquery(latest_issued.values("puntos_finales")[:1]),
                resolucion_medidas=Subquery(latest_issued.values("medidas")[:1]),
                tipo_accion_solicitud=F("solicitud_t01__tipo_accion"),
            )
            .filter(tiene_resolucion_emitida=True)
        )

        clean_search = search.strip()
        if clean_search:
            queryset = queryset.filter(
                Q(numero__icontains=clean_search)
                | Q(titulo__icontains=clean_search)
                | Q(motivo__icontains=clean_search)
            )

        if tipo == "SANCTION":
            queryset = queryset.filter(
                Q(tipo_accion_solicitud="SANCTION")
                | Q(tipo_accion_solicitud__isnull=True, resolucion_puntos__lt=0)
            )
        elif tipo == "MERIT":
            queryset = queryset.filter(
                Q(tipo_accion_solicitud="MERIT")
                | Q(tipo_accion_solicitud__isnull=True, resolucion_puntos__gt=0)
            )

        if desde:
            queryset = queryset.filter(fecha_catalogo__date__gte=desde)
        if hasta:
            queryset = queryset.filter(fecha_catalogo__date__lte=hasta)

        return queryset.order_by("-fecha_catalogo", "-pk")
