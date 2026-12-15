"""Servicio de Jurisprudencia Histórica Pública (SCRUM-125)."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Max, OuterRef, Q, QuerySet, Subquery, TextField
from django.db.models.functions import Cast
from rest_framework.exceptions import NotFound, ValidationError

from expedientes.domain.medical_redaction import censurar_datos_salud
from expedientes.models import (
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Resolucion,
    TipoAsientoLibroMayorEnum,
)
from expedientes.services.publication_service import (
    construir_publicacion,
    es_autoridad,
    identificador_resolucion,
)


def _parse_date(raw: str | None, field_name: str = "fecha") -> date | None:
    if not raw or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValidationError({field_name: f"Formato de fecha inválido: {raw}"}) from exc


def _parse_decimal(raw: str | None, field_name: str = "puntos") -> Decimal | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        val = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError({field_name: f"Valor numérico inválido: {raw}"}) from exc
    if not val.is_finite():
        raise ValidationError({field_name: f"Valor numérico inválido: {raw}"})
    return val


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
        concepto: str | None = None,
        tipo: str | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
        puntos_min: str | None = None,
        puntos_max: str | None = None,
        exclude_id: int | None = None,
    ) -> QuerySet[Resolucion]:
        """Retorna únicamente resoluciones ISSUED de expedientes EMITIDOS (última versión)."""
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
                expediente__estado=EstadoExpedienteEnum.EMITIDO,
                version=Subquery(latest_version_sq),
            )
            .select_related("expediente")
            .annotate(
                _reglamentos_text=Cast("reglamentos_respaldantes", output_field=TextField()),
                _medidas_text=Cast("medidas", output_field=TextField()),
            )
            .order_by("-issued_at", "-id")
        )

        if q and q.strip():
            raw_term = q.strip()
            normalized_term = re.sub(
                r"^(?:RES(?:OLUCI[ÓO]N)?|EXP)\s*[-:#]*\s*",
                "",
                raw_term,
                flags=re.IGNORECASE,
            ).strip()
            normalized_term = re.sub(r"^0+(\d+/\d{4})$", r"\1", normalized_term)
            search_term = normalized_term or raw_term
            tokens = [t for t in search_term.split() if t]
            for token in tokens:
                token_norm = re.sub(r"^0+(\d+/\d{4})$", r"\1", token)
                qs = qs.filter(
                    Q(numero_expediente_snapshot__icontains=token_norm)
                    | Q(expediente__numero__icontains=token_norm)
                    | Q(expediente__titulo__icontains=token)
                    | Q(expediente__motivo__icontains=token)
                    | Q(vistos__icontains=token)
                    | Q(considerandos__icontains=token)
                    | Q(articulos_resolutivos__icontains=token)
                    | Q(_reglamentos_text__icontains=token)
                )

        filtro_concepto = (concepto or clasificacion or "").strip()
        if filtro_concepto:
            qs = qs.filter(
                Q(expediente__clasificacion__iexact=filtro_concepto)
                | Q(expediente__concepto__iexact=filtro_concepto)
            )

        if tipo and tipo.strip():
            t = tipo.strip().lower()
            if t == "sancion":
                qs = qs.filter(puntos_finales__lt=Decimal("0"))
            elif t == "premio":
                qs = qs.filter(puntos_finales__gt=Decimal("0"))
            elif t == "llamado_atencion":
                qs = qs.filter(
                    Q(_medidas_text__icontains="LLAMADO")
                    | Q(asientos_libro_mayor__tipo=TipoAsientoLibroMayorEnum.LLAMADO_ATENCION)
                ).distinct()
            elif t == "felicitacion":
                qs = qs.filter(
                    Q(_medidas_text__icontains="FELICITACION")
                    | Q(asientos_libro_mayor__tipo=TipoAsientoLibroMayorEnum.FELICITACION)
                ).distinct()
            else:
                raise ValidationError({"tipo": f"Tipo de filtro inválido: {tipo}"})

        d_desde = _parse_date(fecha_desde, "fecha_desde")
        d_hasta = _parse_date(fecha_hasta, "fecha_hasta")
        if d_desde is not None and d_hasta is not None and d_desde > d_hasta:
            raise ValidationError(
                {"fecha_desde": "La fecha desde no puede ser posterior a la fecha hasta."}
            )
        if d_desde is not None:
            qs = qs.filter(issued_at__date__gte=d_desde)
        if d_hasta is not None:
            qs = qs.filter(issued_at__date__lte=d_hasta)

        p_min = _parse_decimal(puntos_min, "puntos_min")
        p_max = _parse_decimal(puntos_max, "puntos_max")
        if p_min is not None and p_max is not None and p_min > p_max:
            raise ValidationError(
                {"puntos_min": "El puntaje mínimo no puede superar al puntaje máximo."}
            )
        if p_min is not None:
            qs = qs.filter(puntos_finales__gte=p_min)
        if p_max is not None:
            qs = qs.filter(puntos_finales__lte=p_max)

        if exclude_id is not None and exclude_id > 0:
            qs = qs.exclude(expediente_id=exclude_id)

        return qs

    @classmethod
    def serializar_item(cls, resolucion: Resolucion, user: Any) -> dict[str, Any]:
        """Serializa un ítem resumido y sanitizado para la tabla de Jurisprudencia."""
        expediente = resolucion.expediente
        titulo_raw = expediente.titulo or ""
        titulo_sanitizado = censurar_datos_salud(titulo_raw)
        reglamentos_sanitizados = [
            censurar_datos_salud(r) if isinstance(r, str) else str(r)
            for r in (resolucion.reglamentos_respaldantes or [])
            if r
        ]
        reglamento_invocado = " · ".join(reglamentos_sanitizados)
        return {
            "expediente_id": expediente.pk,
            "expediente_numero": resolucion.numero_expediente_snapshot or expediente.numero,
            "resolucion_identificador": identificador_resolucion(resolucion),
            "version": resolucion.version,
            "fecha_emision": resolucion.issued_at.isoformat() if resolucion.issued_at else None,
            "clasificacion": expediente.clasificacion,
            "concepto": expediente.concepto,
            "titulo": titulo_sanitizado,
            "reglamentos_respaldantes": reglamentos_sanitizados,
            "reglamento_invocado": reglamento_invocado,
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
                expediente__estado=EstadoExpedienteEnum.EMITIDO,
            )
            .select_related("expediente")
            .order_by("-version")
            .first()
        )
        if resolucion is None:
            raise NotFound("No existe resolución oficial publicada para este expediente.")

        publicacion = construir_publicacion(resolucion, user, incluir_todos_imputados=True)
        publicacion["puede_ver_expediente"] = es_autoridad(user)
        publicacion["clasificacion"] = resolucion.expediente.clasificacion
        publicacion["concepto"] = resolucion.expediente.concepto
        publicacion["puntos_finales"] = (
            f"{resolucion.puntos_finales:.2f}" if resolucion.puntos_finales is not None else None
        )
        publicacion["tipo"] = _inferir_tipo(resolucion)
        return resolucion, publicacion
