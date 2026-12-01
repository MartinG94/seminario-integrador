"""Servicio de Jurisprudencia Histórica Pública (SCRUM-125)."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Max, OuterRef, Q, QuerySet, Subquery
from rest_framework.exceptions import NotFound

from expedientes.domain.medical_redaction import censurar_datos_salud
from expedientes.models import (
    EstadoResolucionEnum,
    Resolucion,
    TipoAsientoLibroMayorEnum,
)
from expedientes.services.publication_service import (
    construir_publicacion,
    es_autoridad,
    identificador_resolucion,
)


def _parse_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _parse_decimal(raw: str | None) -> Decimal | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None


def _inferir_tipo(resolucion: Resolucion) -> str:
    pts = resolucion.puntos_finales
    if pts is not None:
        if pts < Decimal("0"):
            return "sancion"
        if pts > Decimal("0"):
            return "premio"
    medidas_str = " ".join(str(m) for m in (resolucion.medidas or [])).upper()
    if "LLAMADO" in medidas_str:
        return "llamado_atencion"
    if "FELICITACION" in medidas_str:
        return "felicitacion"
    return "sin_impacto"


class JurisprudenciaService:
    """Consulta y sanitización de resoluciones emitidas para Jurisprudencia Histórica."""

    @classmethod
    def listar_resoluciones(
        cls,
        *,
        q: str | None = None,
        clasificacion: str | None = None,
        tipo: str | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
        puntos_min: str | None = None,
        puntos_max: str | None = None,
    ) -> QuerySet[Resolucion]:
        """Retorna únicamente resoluciones ISSUED (última versión emitida por expediente)."""
        latest_version_sq = (
            Resolucion.objects.filter(
                expediente_id=OuterRef("expediente_id"),
                estado=EstadoResolucionEnum.ISSUED,
            )
            .values("expediente_id")
            .annotate(max_ver=Max("version"))
            .values("max_ver")[:1]
        )

        qs = (
            Resolucion.objects.filter(
                estado=EstadoResolucionEnum.ISSUED,
                version=Subquery(latest_version_sq),
            )
            .select_related("expediente")
            .order_by("-issued_at", "-id")
        )

        if q and q.strip():
            term = q.strip()
            qs = qs.filter(
                Q(numero_expediente_snapshot__icontains=term)
                | Q(expediente__numero__icontains=term)
                | Q(expediente__titulo__icontains=term)
                | Q(vistos__icontains=term)
                | Q(considerandos__icontains=term)
                | Q(articulos_resolutivos__icontains=term)
            )

        if clasificacion and clasificacion.strip():
            qs = qs.filter(expediente__clasificacion__iexact=clasificacion.strip())

        if tipo and tipo.strip():
            t = tipo.strip().lower()
            if t == "sancion":
                qs = qs.filter(puntos_finales__lt=Decimal("0"))
            elif t == "premio":
                qs = qs.filter(puntos_finales__gt=Decimal("0"))
            elif t == "llamado_atencion":
                qs = qs.filter(
                    Q(medidas__icontains="LLAMADO")
                    | Q(asientos_libro_mayor__tipo=TipoAsientoLibroMayorEnum.LLAMADO_ATENCION)
                ).distinct()
            elif t == "felicitacion":
                qs = qs.filter(
                    Q(medidas__icontains="FELICITACION")
                    | Q(asientos_libro_mayor__tipo=TipoAsientoLibroMayorEnum.FELICITACION)
                ).distinct()

        d_desde = _parse_date(fecha_desde)
        if d_desde is not None:
            qs = qs.filter(issued_at__date__gte=d_desde)

        d_hasta = _parse_date(fecha_hasta)
        if d_hasta is not None:
            qs = qs.filter(issued_at__date__lte=d_hasta)

        p_min = _parse_decimal(puntos_min)
        if p_min is not None:
            qs = qs.filter(puntos_finales__gte=p_min)

        p_max = _parse_decimal(puntos_max)
        if p_max is not None:
            qs = qs.filter(puntos_finales__lte=p_max)

        return qs

    @classmethod
    def serializar_item(cls, resolucion: Resolucion, user: Any) -> dict[str, Any]:
        """Serializa un ítem resumido y sanitizado para la tabla de Jurisprudencia."""
        expediente = resolucion.expediente
        titulo_raw = expediente.titulo or ""
        titulo_sanitizado = censurar_datos_salud(titulo_raw)
        return {
            "expediente_id": expediente.pk,
            "expediente_numero": resolucion.numero_expediente_snapshot or expediente.numero,
            "resolucion_identificador": identificador_resolucion(resolucion),
            "version": resolucion.version,
            "fecha_emision": resolucion.issued_at.isoformat() if resolucion.issued_at else None,
            "clasificacion": expediente.clasificacion,
            "concepto": expediente.concepto,
            "titulo": titulo_sanitizado,
            "puntos_finales": (
                f"{resolucion.puntos_finales:.2f}"
                if resolucion.puntos_finales is not None
                else None
            ),
            "medidas": list(resolucion.medidas or []),
            "tipo": _inferir_tipo(resolucion),
            "contenido_hash": resolucion.contenido_hash,
            "puede_ver_expediente": es_autoridad(user),
        }

    @classmethod
    def obtener_detalle(cls, expediente_id: int, user: Any) -> tuple[Resolucion, dict[str, Any]]:
        """Obtiene la publicación sanitizada de la última resolución emitida del expediente."""
        resolucion = (
            Resolucion.objects.filter(
                expediente_id=expediente_id,
                estado=EstadoResolucionEnum.ISSUED,
            )
            .select_related("expediente")
            .order_by("-version")
            .first()
        )
        if resolucion is None:
            raise NotFound("No existe resolución oficial publicada para este expediente.")

        publicacion = construir_publicacion(resolucion, user)
        publicacion["puede_ver_expediente"] = es_autoridad(user)
        publicacion["clasificacion"] = resolucion.expediente.clasificacion
        publicacion["concepto"] = resolucion.expediente.concepto
        publicacion["puntos_finales"] = (
            f"{resolucion.puntos_finales:.2f}" if resolucion.puntos_finales is not None else None
        )
        publicacion["tipo"] = _inferir_tipo(resolucion)
        return resolucion, publicacion
