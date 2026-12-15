"""Lógica de negocio y consultas optimizadas para el Ranking Reconciliado (SGD-AVEIT)."""

import re
import unicodedata
from decimal import Decimal
from typing import Any, Optional

from django.db.models import (
    Case,
    CharField,
    DecimalField,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Abs, Cast, Coalesce, Concat, Round

from padron.models import Socio, SocioEstadoHistorial, SocioEstudio, Subcomision
from ranking.models import PuntajeAplicado, PuntajeGeneral


def make_accent_insensitive_regex(text: str) -> str:
    """
    Construye un patrón regex compatible con SQLite y MySQL que empareja
    caracteres con y sin tilde en español (ej: 'perez' -> 'p[eéèëêEÉÈËÊ]r[eéèëêEÉÈËÊ]z').
    """
    replacements = {
        "a": "[aáàäâAÁÀÄÂ]",
        "e": "[eéèëêEÉÈËÊ]",
        "i": "[iíìïîIÍÌÏÎ]",
        "o": "[oóòöôOÓÒÖÔ]",
        "u": "[uúùüûUÚÙÜÛ]",
        "n": "[nñNÑ]",
    }
    pattern_parts = []
    for char in text:
        nfkd = unicodedata.normalize("NFKD", char)
        base_char = nfkd[0].lower()
        if base_char in replacements:
            pattern_parts.append(replacements[base_char])
        elif char.isspace():
            pattern_parts.append(r"\s+")
        else:
            pattern_parts.append(re.escape(char))
    return "".join(pattern_parts)


def calculate_reconciliation(
    saldo_historico: Optional[Decimal], saldo_cache: Optional[Decimal]
) -> tuple[Decimal, Decimal, Decimal, bool]:
    """
    Calcula los valores reconciliados usando aritmética decimal exacta.
    """
    precision = Decimal("0.01")
    sh = Decimal(str(saldo_historico or 0)).quantize(precision)
    sc = Decimal(str(saldo_cache or 0)).quantize(precision)
    diff = (sh - sc).quantize(precision)
    reconciled = diff == Decimal("0.00")
    return sh, sc, diff, reconciled


JUNIOR_SIN_SUBCOMISION_ANOS = (1, 2)
SIN_SUBCOMISION = "Sin Subcomisión"


def get_reconciled_ranking_queryset() -> QuerySet[Socio]:
    """
    Retorna un QuerySet de Socio con todas las anotaciones necesarias para el ranking
    resueltas a nivel de base de datos en una única consulta optimizada (cero N+1).
    """
    saldo_historico_subquery = (
        PuntajeAplicado.objects.filter(socio_id=OuterRef("pk"))
        .values("socio_id")
        .annotate(total=Sum("puntajeAplicado"))
        .values("total")[:1]
    )

    saldo_cache_subquery = PuntajeGeneral.objects.filter(socio_id=OuterRef("pk")).values("puntos")[
        :1
    ]

    legajo_subquery = (
        SocioEstudio.objects.filter(socio_id=OuterRef("pk"))
        .order_by("compositeKey")
        .annotate(legajo_str=Cast("nroLegajo", output_field=CharField()))
        .values("legajo_str")[:1]
    )

    grupo_subquery = (
        SocioEstadoHistorial.objects.filter(socio_id=OuterRef("pk"))
        .order_by("-fechaHora", "-idEstadoHistorial")
        .values("idGrupo")[:1]
    )

    estado_subquery = (
        SocioEstadoHistorial.objects.filter(socio_id=OuterRef("pk"))
        .order_by("-fechaHora", "-idEstadoHistorial")
        .values("codEstadoSocio")[:1]
    )

    # padron declara la FK no nullable; select_related produciría un INNER JOIN
    # que excluiría socios sin subcomisión. La subconsulta preserva esos casos
    # legados sin modificar padron ni agregar consultas por socio.
    return Socio.objects.annotate(
        _subcomision_nombre=Subquery(
            Subcomision.objects.filter(pk=OuterRef("subcomision_id")).values("nombre")[:1],
            output_field=CharField(),
        ),
        saldo_historico_calc=Coalesce(
            Subquery(
                saldo_historico_subquery, output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        ),
        saldo_cache_calc=Coalesce(
            Subquery(
                saldo_cache_subquery, output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        ),
        legajo_calc=Coalesce(
            Subquery(legajo_subquery, output_field=CharField()),
            Cast("nroSocio", output_field=CharField()),
            output_field=CharField(),
        ),
        grupo_id_calc=Subquery(
            grupo_subquery,
            output_field=IntegerField(),
        ),
        cod_estado_calc=Subquery(
            estado_subquery,
            output_field=IntegerField(),
        ),
        grupo_sort_calc=Coalesce(
            Subquery(grupo_subquery, output_field=IntegerField()),
            Value(2147483647),
            output_field=IntegerField(),
        ),
        subcomision_nombre_calc=Case(
            When(anoSocial__in=JUNIOR_SIN_SUBCOMISION_ANOS, then=Value(SIN_SUBCOMISION)),
            default=Coalesce("_subcomision_nombre", Value(SIN_SUBCOMISION)),
            output_field=CharField(),
        ),
    )


def filter_ranking_queryset(
    queryset: QuerySet[Socio],
    categoria: Optional[str] = None,
    subcomision: Optional[str] = None,
    grupo: Optional[str] = None,
    solo_alertas: Optional[bool] = None,
    search: Optional[str] = None,
    reconciliado: Optional[bool] = None,
) -> QuerySet[Socio]:
    """Aplica filtros de búsqueda, categoría, subcomisión, grupo, alertas y reconciliación."""
    qs = queryset

    # Filtro por categoría (ACTIVO/SENIOR, PASIVO/JUNIOR y estados del padrón)
    if categoria:
        cat_upper = categoria.strip().upper()
        if cat_upper in ("ACTIVO", "SENIOR"):
            qs = qs.filter(anoSocial__gte=3).filter(
                Q(cod_estado_calc__in=(1, 2)) | Q(cod_estado_calc__isnull=True)
            )
        elif cat_upper in ("PASIVO", "JUNIOR"):
            qs = qs.filter(Q(anoSocial__lt=3) | Q(anoSocial__isnull=True)).filter(
                Q(cod_estado_calc__in=(1, 2)) | Q(cod_estado_calc__isnull=True)
            )
        elif cat_upper == "INACTIVO_JUNIOR":
            qs = qs.filter(cod_estado_calc=3)
        elif cat_upper == "INACTIVO_SENIOR":
            qs = qs.filter(cod_estado_calc=4)
        elif cat_upper == "BAJA":
            qs = qs.filter(cod_estado_calc=5)
        elif cat_upper == "EX_VIAJERO":
            qs = qs.filter(cod_estado_calc=6)
        elif cat_upper == "EN_ESPERA":
            qs = qs.filter(cod_estado_calc=7)
        elif cat_upper == "OTRO":
            qs = qs.filter(cod_estado_calc=8)
        elif cat_upper == "SIN_CATEGORIA":
            qs = qs.filter(cod_estado_calc=9)

    # Filtro por grupo institucional (ej. 'G58', '58', 'SIN_GRUPO')
    if grupo:
        g_clean = grupo.strip()
        if g_clean.upper() in ("SIN_GRUPO", "SIN GRUPO", "NONE", "NULL"):
            qs = qs.filter(grupo_id_calc__isnull=True)
        else:
            digits = "".join(ch for ch in g_clean if ch.isdigit())
            if digits:
                qs = qs.filter(grupo_id_calc=int(digits))

    # Filtro por umbral de alerta vigente: el preventivo si está activo, si no el crítico.
    if solo_alertas is True:
        qs = qs.filter(saldo_historico_calc__lte=alert_threshold())

    # Filtro por subcomisión (por nombre insensible a acentos, ID numérico o sin subcomisión)
    if subcomision:
        sub_str = subcomision.strip()
        if sub_str:
            if sub_str.lower() in (
                "sin subcomision",
                "sin subcomisión",
                "ninguna",
                "none",
                "null",
                "99",
            ):
                qs = qs.filter(
                    Q(anoSocial__in=JUNIOR_SIN_SUBCOMISION_ANOS)
                    | Q(subcomision__isnull=True)
                    | Q(_subcomision_nombre__iexact=SIN_SUBCOMISION)
                    | Q(subcomision_id=99)
                )
            elif sub_str.isdigit():
                if int(sub_str) == 99:
                    qs = qs.filter(
                        Q(anoSocial__in=JUNIOR_SIN_SUBCOMISION_ANOS)
                        | Q(subcomision__isnull=True)
                        | Q(_subcomision_nombre__iexact=SIN_SUBCOMISION)
                        | Q(subcomision_id=99)
                    )
                else:
                    qs = qs.exclude(anoSocial__in=JUNIOR_SIN_SUBCOMISION_ANOS).filter(
                        subcomision_id=int(sub_str)
                    )
            else:
                sub_pattern = f"^{make_accent_insensitive_regex(sub_str)}$"
                qs = qs.exclude(anoSocial__in=JUNIOR_SIN_SUBCOMISION_ANOS).filter(
                    Q(_subcomision_nombre__iexact=sub_str)
                    | Q(_subcomision_nombre__iregex=sub_pattern)
                )

    # Filtro de búsqueda textual por nombre, apellido, nroSocio,
    # nombre completo, legajo o subcomisión (insensible a acentos y multi-término)
    if search:
        q_clean = search.strip()
        if q_clean:
            tokens = q_clean.split()
            qs = qs.annotate(
                full_name_direct=Concat("nombre", Value(" "), "apellido"),
                full_name_reverse=Concat("apellido", Value(" "), "nombre"),
            )
            for tok in tokens:
                tok_pat = make_accent_insensitive_regex(tok)
                legajo_match = SocioEstudio.objects.filter(
                    socio_id=OuterRef("pk"),
                    nroLegajo__icontains=tok,
                )
                qs = qs.filter(
                    Q(nombre__icontains=tok)
                    | Q(nombre__iregex=tok_pat)
                    | Q(apellido__icontains=tok)
                    | Q(apellido__iregex=tok_pat)
                    | Q(full_name_direct__icontains=tok)
                    | Q(full_name_direct__iregex=tok_pat)
                    | Q(full_name_reverse__icontains=tok)
                    | Q(full_name_reverse__iregex=tok_pat)
                    | Q(_subcomision_nombre__icontains=tok)
                    | Q(_subcomision_nombre__iregex=tok_pat)
                    | Q(subcomision_nombre_calc__icontains=tok)
                    | Q(subcomision_nombre_calc__iregex=tok_pat)
                    | Q(nroSocio__icontains=tok)
                    | Q(legajo_calc__icontains=tok)
                    | Q(legajo_calc__iregex=tok_pat)
                    | Exists(legajo_match)
                )

    # Filtro por reconciliado (True / False) con tolerancia numérica estricta idéntica a Python
    if reconciliado is not None:
        qs = qs.annotate(
            _reconciled_diff=Round(Abs(F("saldo_historico_calc") - F("saldo_cache_calc")), 2)
        )
        if reconciliado:
            qs = qs.filter(_reconciled_diff=Decimal("0.00"))
        else:
            qs = qs.filter(_reconciled_diff__gt=Decimal("0.00"))

    return qs


def order_ranking_queryset(
    queryset: QuerySet[Socio], ordering: Optional[str] = None
) -> QuerySet[Socio]:
    """Aplica ordenamiento al ranking con orden por defecto descendente por saldo."""
    if not ordering:
        # Por defecto: mayor saldo primero, desempata por apellido, nombre y nroSocio
        return queryset.order_by("-saldo_historico_calc", "apellido", "nombre", "nroSocio")

    ordering_map: dict[str, tuple[str, ...]] = {
        "id": ("nroSocio",),
        "+id": ("nroSocio",),
        "-id": ("-nroSocio",),
        "saldo": ("saldo_historico_calc", "apellido", "nombre"),
        "+saldo": ("saldo_historico_calc", "apellido", "nombre"),
        "-saldo": ("-saldo_historico_calc", "apellido", "nombre"),
        "puntos": ("saldo_historico_calc", "apellido", "nombre"),
        "+puntos": ("saldo_historico_calc", "apellido", "nombre"),
        "-puntos": ("-saldo_historico_calc", "apellido", "nombre"),
        "merito": ("-saldo_historico_calc", "apellido", "nombre"),
        "+merito": ("-saldo_historico_calc", "apellido", "nombre"),
        "-merito": ("saldo_historico_calc", "apellido", "nombre"),
        "sancion": ("saldo_historico_calc", "apellido", "nombre"),
        "+sancion": ("saldo_historico_calc", "apellido", "nombre"),
        "-sancion": ("-saldo_historico_calc", "apellido", "nombre"),
        "apellido": ("apellido", "nombre"),
        "+apellido": ("apellido", "nombre"),
        "-apellido": ("-apellido", "nombre"),
        "nombre": ("nombre", "apellido"),
        "+nombre": ("nombre", "apellido"),
        "-nombre": ("-nombre", "apellido"),
        "legajo": ("legajo_calc", "apellido", "nombre"),
        "+legajo": ("legajo_calc", "apellido", "nombre"),
        "-legajo": ("-legajo_calc", "apellido", "nombre"),
        "subcomision": ("subcomision_nombre_calc", "apellido", "nombre"),
        "+subcomision": ("subcomision_nombre_calc", "apellido", "nombre"),
        "-subcomision": ("-subcomision_nombre_calc", "apellido", "nombre"),
        "grupo": ("grupo_sort_calc", "apellido", "nombre"),
        "+grupo": ("grupo_sort_calc", "apellido", "nombre"),
        "-grupo": ("-grupo_sort_calc", "apellido", "nombre"),
        "categoria": ("_categoria_sort", "apellido", "nombre"),
        "+categoria": ("_categoria_sort", "apellido", "nombre"),
        "-categoria": ("-_categoria_sort", "apellido", "nombre"),
        "diferencia": ("_signed_diff", "apellido", "nombre"),
        "+diferencia": ("_signed_diff", "apellido", "nombre"),
        "-diferencia": ("-_signed_diff", "apellido", "nombre"),
        "reconciliado": ("_reconciled_bool", "apellido", "nombre"),
        "+reconciliado": ("_reconciled_bool", "apellido", "nombre"),
        "-reconciliado": ("-_reconciled_bool", "apellido", "nombre"),
    }

    raw_tokens = [tok.strip().lower() for tok in ordering.split(",") if tok.strip()]
    if not raw_tokens:
        return queryset.order_by("-saldo_historico_calc", "apellido", "nombre", "nroSocio")

    qs = queryset
    needs_categoria_annotation = any("categoria" in tok for tok in raw_tokens)
    if needs_categoria_annotation:
        qs = qs.annotate(
            _categoria_sort=Case(
                When(anoSocial__gte=3, then=Value("ACTIVO")),
                default=Value("PASIVO"),
                output_field=CharField(),
            )
        )
    needs_diff_annotations = any("diferencia" in tok or "reconciliado" in tok for tok in raw_tokens)
    if needs_diff_annotations:
        qs = qs.annotate(
            _reconciled_diff=Round(Abs(F("saldo_historico_calc") - F("saldo_cache_calc")), 2),
            _signed_diff=Round(F("saldo_historico_calc") - F("saldo_cache_calc"), 2),
            _reconciled_bool=Case(
                When(_reconciled_diff=Decimal("0.00"), then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            ),
        )

    combined_fields: list[str] = []
    seen: set[str] = set()

    for tok in raw_tokens:
        fields = ordering_map.get(tok)
        if fields:
            for f in fields:
                norm_f = f.lstrip("+-")
                if norm_f not in seen:
                    seen.add(norm_f)
                    combined_fields.append(f)

    if combined_fields:
        if "nroSocio" not in seen:
            combined_fields.append("nroSocio")
        return qs.order_by(*combined_fields)

    return qs.order_by("-saldo_historico_calc", "apellido", "nombre", "nroSocio")


def get_ranking_filter_options() -> dict[str, list[str]]:
    """Retorna valores distintos y ordenados de subcomisiones y grupos disponibles en el ranking."""
    rows = (
        get_reconciled_ranking_queryset()
        .values_list("subcomision_nombre_calc", "grupo_id_calc")
        .distinct()
    )
    subcomisiones: set[str] = set()
    grupo_ids: set[int] = set()
    for sub_nombre, grupo_id in rows:
        if sub_nombre is not None and str(sub_nombre).strip():
            subcomisiones.add(str(sub_nombre).strip())
        if grupo_id is not None:
            grupo_ids.add(int(grupo_id))
    return {
        "subcomisiones": sorted(subcomisiones),
        "grupos": [f"G{gid}" for gid in sorted(grupo_ids)],
    }


from ranking.domain.threshold_alerts import (  # noqa: E402
    ActoAprobadoResolver,
    EvaluacionCruceResult,
    RegistroAlerta,
    ThresholdAlertEngine,
    UmbralConfig,
)


def configured_threshold() -> UmbralConfig:
    """Umbrales vigentes del panel de administración (Spec 012); el crítico sigue fijo en -10."""
    from core.services.system_parameters import SystemParameterService

    try:
        umbral, activo = SystemParameterService.preventive_threshold()
    except Exception:
        return UmbralConfig()
    return UmbralConfig(umbral_preventivo=umbral, preventivo_activo=activo)


def alert_threshold() -> Decimal:
    """Saldo desde el cual un socio figura "en alerta" en el ranking (parámetros vigentes)."""
    from core.services.system_parameters import SystemParameterService

    preventivo, activo = SystemParameterService.preventive_threshold()
    return preventivo if activo else SystemParameterService.critical_threshold()


def evaluate_socio_threshold_crossing(
    socio_id: int,
    saldo_anterior: Decimal,
    saldo_nuevo: Decimal,
    config: Optional[UmbralConfig] = None,
    socio_email: Optional[str] = None,
    despachar_outbox: bool = False,
    socio_nombre: str = "",
    numero_socio: Optional[int | str] = None,
    historial_alertas: Optional[list[RegistroAlerta]] = None,
    resolver_acto: Optional[ActoAprobadoResolver] = None,
    metadata_adicional: Optional[dict[str, Any]] = None,
) -> EvaluacionCruceResult:
    """Evalúa cruces de umbrales (-10 crítico y preventivo) ante movimientos de saldo (S5-06)."""
    umbral_cfg = config or configured_threshold()
    return ThresholdAlertEngine.evaluar_cruce(
        socio_id=socio_id,
        saldo_anterior=saldo_anterior,
        saldo_nuevo=saldo_nuevo,
        config=umbral_cfg,
        socio_email=socio_email,
        despachar_outbox=despachar_outbox,
        socio_nombre=socio_nombre,
        numero_socio=numero_socio,
        historial_alertas=historial_alertas,
        resolver_acto=resolver_acto,
        metadata_adicional=metadata_adicional,
    )


def reevaluate_socio_reversal(
    socio_id: int,
    saldo_anterior: Decimal,
    saldo_resultante: Decimal,
    historial_alertas: list[RegistroAlerta],
    config: Optional[UmbralConfig] = None,
    socio_email: Optional[str] = None,
    despachar_outbox: bool = False,
    socio_nombre: str = "",
    resolver_acto: Optional[ActoAprobadoResolver] = None,
    motivo_reversion: str = "Reversión / contramovimiento autorizado",
) -> tuple[EvaluacionCruceResult, list[RegistroAlerta]]:
    """Reevalúa umbrales tras reversión o contramovimiento preservando historial (S5-06)."""
    umbral_cfg = config or configured_threshold()
    return ThresholdAlertEngine.reevaluar_por_reversion(
        socio_id=socio_id,
        saldo_anterior=saldo_anterior,
        saldo_resultante=saldo_resultante,
        historial_alertas=historial_alertas,
        config=umbral_cfg,
        socio_email=socio_email,
        despachar_outbox=despachar_outbox,
        socio_nombre=socio_nombre,
        resolver_acto=resolver_acto,
        motivo_reversion=motivo_reversion,
    )


def reevaluate_socio_rectification(
    socio_id: int,
    saldo_anterior: Decimal,
    saldo_resultante: Decimal,
    historial_alertas: list[RegistroAlerta],
    config: Optional[UmbralConfig] = None,
    socio_email: Optional[str] = None,
    despachar_outbox: bool = False,
    socio_nombre: str = "",
    resolver_acto: Optional[ActoAprobadoResolver] = None,
    motivo_rectificacion: str = "Rectificación de saldo autorizada",
) -> tuple[EvaluacionCruceResult, list[RegistroAlerta]]:
    """Reevalúa umbrales tras rectificación de saldo preservando historial (S5-06)."""
    umbral_cfg = config or configured_threshold()
    return ThresholdAlertEngine.reevaluar_por_rectificacion(
        socio_id=socio_id,
        saldo_anterior=saldo_anterior,
        saldo_resultante=saldo_resultante,
        historial_alertas=historial_alertas,
        config=umbral_cfg,
        socio_email=socio_email,
        despachar_outbox=despachar_outbox,
        socio_nombre=socio_nombre,
        resolver_acto=resolver_acto,
        motivo_rectificacion=motivo_rectificacion,
    )
