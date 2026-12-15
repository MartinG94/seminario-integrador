"""Servicios analíticos de reportes e indicadores institucionales del SGD-AVEIT (SCRUM-63).

Provee:
1. ReportesService: agregaciones para tableros (T01, Reuniones, Subcomisión, Récords).
2. ReportesMetricsService: cómputo determinista de los 7 KPIs del módulo y exportación analítica.
"""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractYear
from django.utils import timezone

from core.services.system_parameters import SystemParameterService
from expedientes.models import (
    AdecuacionT01,
    ApelacionT01,
    AsientoLibroMayor,
    AsistenciaEvento,
    AtencionFelicitacion,
    CambioEstadoExpediente,
    DecisionCausalDescargo,
    DecisionCausalEnum,
    DescargoExpediente,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EstadoExpedienteEnum,
    EventoInstitucional,
    Expediente,
    SolicitudT01,
    TipoDescargoEnum,
    UrgenciaExpedienteEnum,
    detectar_medida_expediente,
)
from padron.domain import group_number_for_social_year
from padron.models import SocioEstadoHistorial
from ranking.models import PuntajeAplicado, PuntajeGeneral
from socios.models import SocialCategory, Socio, Subcomision

SUBCOMISION_COLORES: dict[str, str] = {
    "Gestión Social y Ambiental": "#28a745",
    "GSA": "#28a745",
    "Comisión Directiva": "#1a3a5f",
    "CD": "#1a3a5f",
    "Recursos Humanos": "#dc3545",
    "RRHH": "#dc3545",
    "Prensa": "#ff9800",
    "Prensa y Difusión": "#ff9800",
    "Eventos": "#9c27b0",
    "Organización y Eventos": "#9c27b0",
    "Relaciones Institucionales": "#00bcd4",
    "RII": "#00bcd4",
    "Cómputos": "#3f51b5",
    "Tribunal de Disciplina": "#009688",
    "TD": "#009688",
    "Rifas": "#795548",
    "Comisión Rifaria": "#795548",
    "Mantenimiento": "#607d8b",
    "Grupo de Viaje y Permanencia": "#673ab7",
    "GVP": "#673ab7",
    "Sin Subcomisión": "#9e9e9e",
}


class ReportesService:
    """Provee los métodos de cálculo para los tableros analíticos institucionales."""

    @classmethod
    def obtener_metricas_t01(
        cls, subcomision_id: int | None = None, anio: int | None = None
    ) -> dict[str, Any]:
        """Calcula los KPIs y distribuciones del Tablero de Gestión por T01."""
        qs = Expediente.objects.all()
        if subcomision_id:
            qs = qs.filter(socio__subcomision_id=subcomision_id)

        anios_disponibles = sorted(
            {
                y
                for y in qs.annotate(y=ExtractYear("created_at")).values_list("y", flat=True)
                if y is not None
            },
            reverse=True,
        )
        if anio is not None:
            qs = qs.filter(created_at__year=anio)

        expedientes_generados = qs.count()

        # Socios alcanzados únicos
        socios_alcanzados = qs.values("socio_id").distinct().count()

        # Puntos aprobados positivos y negativos
        pts_pos = qs.filter(puntos__gt=0).aggregate(total=Sum("puntos"))["total"] or Decimal("0.00")
        pts_neg = qs.filter(puntos__lt=0).aggregate(total=Sum("puntos"))["total"] or Decimal("0.00")

        # Tiempo de Vida Promedio del Expediente (días corridos)
        tiempo_vida_dias = cls._calcular_tiempo_vida_promedio(qs)

        # Expedientes por Clasificación (GSA, GVP, CD, etc.)
        expedientes_clasificacion = cls._calcular_distribucion_clasificacion(qs)

        # Distribución por Grupo Social (cohorte según año seleccionado)
        distribucion_grupo = cls._calcular_distribucion_grupos(qs, anio=anio)

        # Distribución de Asignación de Puntos (-10 a +6)
        distribucion_puntos = cls._calcular_distribucion_puntos(qs)

        return {
            "kpis": {
                "expedientes_generados": expedientes_generados,
                "socios_alcanzados": socios_alcanzados,
                "puntos_aprobados_positivos": float(pts_pos),
                "puntos_aprobados_negativos": float(pts_neg),
                "tiempo_vida_promedio_dias": tiempo_vida_dias,
            },
            "expedientes_por_clasificacion": expedientes_clasificacion,
            "distribucion_por_grupo": distribucion_grupo,
            "distribucion_puntos": distribucion_puntos,
            "anios_disponibles": anios_disponibles,
        }

    @classmethod
    def obtener_metricas_reuniones(
        cls, subcomision_id: int | None = None, anio: int | None = None
    ) -> dict[str, Any]:
        """Calcula los KPIs y distribuciones del Tablero de Gestión por Reuniones."""
        # Filtramos expedientes derivados de inasistencias o eventos
        qs = Expediente.objects.filter(
            Q(motivo__icontains="inasistencia")
            | Q(motivo__icontains="reunion")
            | Q(motivo__icontains="asamblea")
            | Q(motivo__icontains="guardia")
            | Q(motivo__icontains="limpieza")
        )
        if subcomision_id:
            qs = qs.filter(socio__subcomision_id=subcomision_id)

        # Categorías de eventos reales desde EventoInstitucional
        ev_qs = EventoInstitucional.objects.all()
        if subcomision_id:
            ev_qs = ev_qs.filter(subcomision_id=subcomision_id)

        exp_years = set(
            qs.annotate(anio=ExtractYear("created_at")).values_list("anio", flat=True).distinct()
        )
        ev_years = set(
            ev_qs.annotate(anio=ExtractYear("fecha_programada"))
            .values_list("anio", flat=True)
            .distinct()
        )
        anios_disponibles = sorted(
            {int(y) for y in (exp_years | ev_years) if y is not None},
            reverse=True,
        )

        if anio is not None:
            qs = qs.filter(created_at__year=anio)
            ev_qs = ev_qs.filter(fecha_programada__year=anio)

        expedientes_count = qs.count()
        socios_alcanzados = qs.values("socio_id").distinct().count()
        puntos_inasistencias = qs.filter(puntos__lt=0).aggregate(total=Sum("puntos"))[
            "total"
        ] or Decimal("0.00")

        categorias = [
            {
                "categoria": row["tipo"] or row["categoria"] or "Sin categoría",
                "cantidad": row["cantidad"],
            }
            for row in ev_qs.values("tipo", "categoria")
            .annotate(cantidad=Count("id"))
            .order_by("-cantidad")
        ]

        # Proporción de Aprobación real sobre expedientes de reuniones/inasistencias
        proporcion: list[dict[str, Any]] = []
        if expedientes_count > 0:
            aprobados_td = qs.filter(estado=EstadoExpedienteEnum.EMITIDO).count()
            en_tramite = max(0, expedientes_count - aprobados_td)
            proporcion = [
                {
                    "tipo": "Aprobado por TD",
                    "porcentaje": round((aprobados_td / expedientes_count) * 100, 1),
                    "cantidad": aprobados_td,
                },
                {
                    "tipo": "En Trámite",
                    "porcentaje": round((en_tramite / expedientes_count) * 100, 1),
                    "cantidad": en_tramite,
                },
            ]

        # Socios Únicos Alcanzados por Grupo (social_year real)
        socios_grupo = [
            {
                "grupo": (
                    str(row["socio__social_year"])
                    if row["socio__social_year"] is not None
                    else "Sin Grupo"
                ),
                "cantidad": row["cantidad"],
            }
            for row in qs.values("socio__social_year")
            .annotate(cantidad=Count("socio_id", distinct=True))
            .order_by("-cantidad")
        ]

        return {
            "kpis": {
                "expedientes_generados": expedientes_count,
                "socios_alcanzados": socios_alcanzados,
                "puntos_por_inasistencias": float(puntos_inasistencias),
            },
            "expedientes_por_categoria": categorias,
            "proporcion_aprobacion": proporcion,
            "socios_por_grupo": socios_grupo,
            "anios_disponibles": anios_disponibles,
        }

    @classmethod
    def obtener_metricas_subcomision(
        cls, subcomision_id: int, anio: int | None = None
    ) -> dict[str, Any]:
        """Calcula el balance, análisis Intra vs Inter y nómina semafórica para una subcomisión."""
        subcomision = Subcomision.objects.filter(id=subcomision_id).first()
        subcom_nombre = subcomision.name if subcomision else "Subcomisión"
        color_hex = SUBCOMISION_COLORES.get(subcom_nombre, "#28a745")

        # Expedientes donde el destinatario pertenece a esta subcomisión
        expedientes_destinatarios = (
            Expediente.objects.filter(socio__subcomision=subcomision)
            if subcomision
            else Expediente.objects.none()
        )
        anios_disponibles = sorted(
            {
                y
                for y in expedientes_destinatarios.annotate(
                    y=ExtractYear("created_at")
                ).values_list("y", flat=True)
                if y is not None
            },
            reverse=True,
        )
        if anio is not None:
            expedientes_destinatarios = expedientes_destinatarios.filter(created_at__year=anio)
        total_expedientes = expedientes_destinatarios.count()

        # Puntaje ciclo actual aplicado a socios de esta subcomisión
        puntos_ciclo = expedientes_destinatarios.aggregate(total=Sum("puntos"))["total"] or Decimal(
            "0.00"
        )

        # Distribución de Asignación de Puntos en la Subcomisión
        distribucion_subcom = cls._calcular_distribucion_puntos(expedientes_destinatarios)

        # Análisis Intra vs Inter Subcomisión real
        if total_expedientes > 0 and subcomision:
            intra_cant = expedientes_destinatarios.filter(
                solicitud_t01__solicitante__subcomision_id=subcomision.id
            ).count()
            inter_cant = total_expedientes - intra_cant
            intra_porc = round((intra_cant / total_expedientes) * 100, 1)
            inter_porc = round(100.0 - intra_porc, 1)
        else:
            intra_cant = 0
            inter_cant = 0
            intra_porc = 0.0
            inter_porc = 0.0

        intra_vs_inter = [
            {
                "tipo": "Intra-Subcomisión (Socios Propios)",
                "cantidad": intra_cant,
                "porcentaje": intra_porc,
                "color": "#28a745",
            },
            {
                "tipo": "Inter-Subcomisiones (Otras Áreas)",
                "cantidad": inter_cant,
                "porcentaje": inter_porc,
                "color": "#007bff",
            },
        ]

        # Participación real por clasificación/subcomisión involucrada
        participacion: list[dict[str, Any]] = []
        if total_expedientes > 0:
            labels_map = SystemParameterService.get_clasificaciones_map(only_active=False)
            for row in (
                expedientes_destinatarios.values("clasificacion")
                .annotate(cant=Count("id"))
                .order_by("-cant")
            ):
                code = row["clasificacion"] or "SIN_CLASIF"
                label = labels_map.get(code, code)
                participacion.append(
                    {
                        "subcomision": label,
                        "porcentaje": round((row["cant"] / total_expedientes) * 100, 1),
                        "color": SUBCOMISION_COLORES.get(
                            label, SUBCOMISION_COLORES.get(code, "#64748b")
                        ),
                    }
                )

        # Tabla de Socios con gradiente semafórico
        pts_expr = (
            Sum("expedientes__puntos", filter=Q(expedientes__created_at__year=anio))
            if anio is not None
            else Sum("expedientes__puntos")
        )
        socios_qs = (
            Socio.objects.filter(subcomision=subcomision, is_enabled=True)
            .select_related("user")
            .annotate(
                pts_ciclo=pts_expr,
            )
            .order_by("-pts_ciclo")
            if subcomision
            else Socio.objects.none()
        )

        top_socios = list(socios_qs[:15])
        socio_usernames = []
        for s in top_socios:
            try:
                socio_usernames.append(int(s.user.username))
            except (ValueError, TypeError, AttributeError):
                pass

        pg_map = {}
        if socio_usernames:
            for pg in PuntajeGeneral.objects.filter(socio_id__in=socio_usernames):
                pg_map[pg.socio_id] = float(pg.puntos)

        tabla_socios: list[dict[str, Any]] = []
        pos = 1
        for s in top_socios:
            pts_ciclo_val = float(s.pts_ciclo or Decimal("0.00"))
            try:
                uid = int(s.user.username)
                pts_totales_val = pg_map.get(uid, pts_ciclo_val)
            except Exception:
                pts_totales_val = pts_ciclo_val

            tabla_socios.append(
                {
                    "posicion": pos,
                    "numero_socio": s.numero_socio,
                    "legajo": s.legajo,
                    "apellido": s.last_name,
                    "nombre": s.first_name,
                    "grupo": str(s.social_year) if s.social_year is not None else "Sin Grupo",
                    "puntos_asignados_ciclo": pts_ciclo_val,
                    "puntos_totales": pts_totales_val,
                }
            )
            pos += 1

        return {
            "subcomision": {
                "id": subcomision.id if subcomision else subcomision_id,
                "nombre": subcom_nombre,
                "color_hex": color_hex,
            },
            "kpis": {
                "puntaje_ciclo_t01": float(puntos_ciclo),
                "total_socios": len(tabla_socios),
            },
            "distribucion_puntos": distribucion_subcom,
            "intra_vs_inter": intra_vs_inter,
            "participacion_otras_subcomisiones": participacion,
            "tabla_socios": tabla_socios,
            "anios_disponibles": anios_disponibles,
        }

    @classmethod
    def obtener_historico_y_records(cls) -> dict[str, Any]:
        """Calcula el Cuadro de Honor con el Récord Histórico y la serie anual real desde la BD.

        Incluye a todos los socios (activos e históricos/egresados) agregando el libro mayor
        inmutable (`AsientoLibroMayor`) cuando existen asientos, con fallback a `PuntajeGeneral`.
        """
        top_asientos = list(
            AsientoLibroMayor.objects.values("socio_id")
            .annotate(total=Sum("puntos"))
            .order_by("-total")[:20]
        )

        top_historico: list[dict[str, Any]] = []
        socios_by_num: dict[int, Socio] = {}

        if top_asientos:
            socio_pks = [row["socio_id"] for row in top_asientos]
            socios_by_pk = {
                s.pk: s
                for s in Socio.objects.filter(pk__in=socio_pks).select_related("subcomision")
            }
            for idx, row in enumerate(top_asientos, start=1):
                s = socios_by_pk.get(row["socio_id"])
                socio_num = (
                    s.numero_socio if s and s.numero_socio is not None else row["socio_id"]
                )
                if s is not None:
                    socios_by_num[socio_num] = s
                nombre = s.first_name if s else "—"
                apellido = s.last_name if s else f"Socio {socio_num}"
                subcom_name = s.subcomision.name if s and s.subcomision else "Sin Subcomisión"
                top_historico.append(
                    {
                        "posicion": idx,
                        "socio_numero": socio_num,
                        "nombre_completo": f"{nombre} {apellido}".strip(),
                        "apellido": apellido,
                        "nombre": nombre,
                        "subcomision": subcom_name,
                        "puntaje_historico": float(row["total"] or 0),
                        "record_destacado": idx == 1,
                    }
                )
        else:
            top_pg = list(PuntajeGeneral.objects.order_by("-puntos")[:20])
            socio_ids = [pg.socio_id for pg in top_pg]
            socios_by_num = {
                s.numero_socio: s
                for s in Socio.objects.filter(numero_socio__in=socio_ids).select_related(
                    "subcomision"
                )
            }
            for idx, pg in enumerate(top_pg, start=1):
                s = socios_by_num.get(pg.socio_id)
                nombre = s.first_name if s else "—"
                apellido = s.last_name if s else f"Socio {pg.socio_id}"
                subcom_name = s.subcomision.name if s and s.subcomision else "Sin Subcomisión"
                top_historico.append(
                    {
                        "posicion": idx,
                        "socio_numero": pg.socio_id,
                        "nombre_completo": f"{nombre} {apellido}".strip(),
                        "apellido": apellido,
                        "nombre": nombre,
                        "subcomision": subcom_name,
                        "puntaje_historico": float(pg.puntos),
                        "record_destacado": idx == 1,
                    }
                )

        if top_historico:
            socio_nums = [
                item["socio_numero"]
                for item in top_historico
                if item.get("socio_numero") is not None
            ]
            grupos_by_nro: dict[int, int] = {}
            if socio_nums:
                try:
                    for sid, gid in (
                        SocioEstadoHistorial.objects.filter(socio_id__in=socio_nums)
                        .order_by("socio_id", "-fechaHora", "-idEstadoHistorial")
                        .values_list("socio_id", "idGrupo")
                    ):
                        if sid not in grupos_by_nro and gid is not None:
                            grupos_by_nro[sid] = gid
                except Exception:
                    grupos_by_nro = {}

            for item in top_historico:
                nro = item.get("socio_numero")
                s_item = socios_by_num.get(nro) if nro is not None else None
                if nro is not None and nro in grupos_by_nro:
                    item["grupo"] = str(grupos_by_nro[nro])
                elif s_item and s_item.social_year is not None:
                    item["grupo"] = str(group_number_for_social_year(s_item.social_year))
                else:
                    item["grupo"] = "—"

        record_absoluto: dict[str, Any] | None = None
        if top_historico:
            first = top_historico[0]
            s_first = socios_by_num.get(first["socio_numero"])
            record_absoluto = {
                "socio_numero": first["socio_numero"],
                "nombre_completo": first["nombre_completo"],
                "legajo": s_first.legajo if s_first else "",
                "subcomision": first["subcomision"],
                "grupo": first.get("grupo", "—"),
                "puntaje_maximo": first["puntaje_historico"],
                "periodo": "Histórico",
                "distincion": "Récord Histórico de Puntos en la Asociación A.V.E.I.T.",
            }

        total_historico = Expediente.objects.count()
        serie_anual = [
            {"anio": r["anio"], "cantidad": r["cantidad"]}
            for r in Expediente.objects.annotate(anio=ExtractYear("created_at"))
            .values("anio")
            .annotate(cantidad=Count("id"))
            .order_by("anio")
            if r["anio"] is not None
        ]
        anios_registrados = (
            f"{serie_anual[0]['anio']} - {serie_anual[-1]['anio']}" if serie_anual else "Sin datos"
        )

        return {
            "record_absoluto": record_absoluto,
            "top_historico": top_historico,
            "kpis": {
                "total_expedientes_historicos": total_historico,
                "anios_registrados": anios_registrados,
            },
            "serie_anual": serie_anual,
            "distribucion_historica_puntos": cls._calcular_distribucion_puntos(
                Expediente.objects.all()
            ),
        }

    # --- Métodos de cálculo auxiliares ---

    @classmethod
    def _calcular_tiempo_vida_promedio(cls, qs) -> float:
        """Calcula el tiempo promedio en días corridos entre creación y resolución definitiva."""
        # Buscamos cambios de estado hacia EMITIDO
        exp_ids = qs.values_list("id", flat=True)
        cambios_emision = CambioEstadoExpediente.objects.filter(
            expediente_id__in=exp_ids,
            estado_nuevo=EstadoExpedienteEnum.EMITIDO,
        ).select_related("expediente")

        tiempos: list[float] = []
        for c in cambios_emision:
            created = c.expediente.created_at
            emitted = c.fecha_hora
            diff = (emitted - created).total_seconds() / 86400.0
            if diff >= 0:
                tiempos.append(diff)

        if tiempos:
            return round(sum(tiempos) / len(tiempos), 1)

        return 0.0

    @classmethod
    def _calcular_distribucion_clasificacion(cls, qs) -> list[dict[str, Any]]:
        """Calcula frecuencias de expedientes por clasificación / concepto institucional."""
        conteos = dict(
            qs.values("clasificacion")
            .annotate(total=Count("id"))
            .values_list("clasificacion", "total")
        )
        labels_map = SystemParameterService.get_clasificaciones_map(only_active=False)

        resultado: list[dict[str, Any]] = []
        for code, cant in conteos.items():
            if cant > 0:
                norm_code = code or "SIN_CLASIFICAR"
                label = labels_map.get(norm_code, norm_code if code else "Sin clasificar")
                resultado.append(
                    {
                        "clasificacion": norm_code,
                        "label": label,
                        "cantidad": cant,
                    }
                )

        resultado.sort(key=lambda x: x["cantidad"], reverse=True)
        return resultado

    @classmethod
    def _calcular_distribucion_grupos(cls, qs, anio: int | None = None) -> list[dict[str, Any]]:
        """Calcula la distribución real de expedientes por Grupo Social (Gxx).

        Con filtro de año proyecta los grupos respecto a ese año; sin filtro ("Todos los años")
        agrupa cada expediente según el año de su creación para mostrar todos los grupos.
        """
        total_exp = qs.count()
        if total_exp == 0:
            return []

        agrupados: Counter[str] = Counter()
        for row in (
            qs.annotate(exp_year=ExtractYear("created_at"))
            .values("socio__social_year", "exp_year")
            .annotate(cantidad=Count("id"))
        ):
            sy = row["socio__social_year"]
            if sy is None:
                label = "Sin Grupo"
            else:
                ref_year = anio if anio is not None else row["exp_year"]
                label = f"G{group_number_for_social_year(sy, reference_year=ref_year)}"
            agrupados[label] += row["cantidad"]

        return [
            {
                "grupo": label,
                "porcentaje": round((cantidad / total_exp) * 100, 1),
                "cantidad": cantidad,
            }
            for label, cantidad in agrupados.most_common()
        ]

    @classmethod
    def _calcular_distribucion_puntos(cls, qs) -> list[dict[str, Any]]:
        """Histograma de frecuencias de asignación de puntos y medidas especiales."""
        puntos_counts: Counter[float] = Counter()
        llamados_count = 0
        felicitaciones_count = 0

        for exp in qs.select_related("solicitud_t01").only(
            "id", "puntos", "titulo", "motivo", "solicitud_t01__puntaje_especial"
        ):
            medida = detectar_medida_expediente(exp)
            if medida == "LLAMADO_ATENCION":
                llamados_count += 1
                continue
            if medida == "FELICITACION":
                felicitaciones_count += 1
                continue
            if exp.puntos is not None:
                pts_dec = Decimal(str(exp.puntos)).quantize(Decimal("0.01"))
                if abs(pts_dec) == Decimal("0.25"):
                    continue
                puntos_counts[float(exp.puntos)] += 1

        if not puntos_counts and not llamados_count and not felicitaciones_count:
            return []

        resultado: list[dict[str, Any]] = []
        for pt in sorted(puntos_counts.keys()):
            if pt < 0:
                tipo = "negativo"
                label = f"{pt:g} pts"
            elif pt > 0:
                tipo = "positivo"
                label = f"+{pt:g} pts"
            else:
                tipo = "neutro"
                label = "0 pts"
            resultado.append(
                {
                    "puntaje": pt,
                    "label": label,
                    "tipo": tipo,
                    "cantidad": puntos_counts[pt],
                }
            )

        if llamados_count > 0:
            resultado.append(
                {
                    "puntaje": None,
                    "label": "Llamado de Atención",
                    "tipo": "negativo",
                    "cantidad": llamados_count,
                }
            )
        if felicitaciones_count > 0:
            resultado.append(
                {
                    "puntaje": None,
                    "label": "Felicitación",
                    "tipo": "positivo",
                    "cantidad": felicitaciones_count,
                }
            )
        return resultado


class ReportesMetricsService:
    """Motor analítico de cálculo puro para el tablero de control institucional."""

    @classmethod
    def resolve_date_range(
        cls,
        anio: int | str | None = None,
        cuatrimestre: str | None = None,
        fecha_desde: str | date | datetime | None = None,
        fecha_hasta: str | date | datetime | None = None,
    ) -> tuple[datetime | None, datetime | None]:
        """Resuelve el rango temporal (desde, hasta) consciente de timezone."""
        desde_dt: datetime | None = None
        hasta_dt: datetime | None = None

        if fecha_desde:
            if isinstance(fecha_desde, str):
                parsed = datetime.fromisoformat(fecha_desde)
            elif isinstance(fecha_desde, datetime):
                parsed = fecha_desde
            elif isinstance(fecha_desde, date):
                parsed = datetime.combine(fecha_desde, datetime.min.time())
            else:
                parsed = None

            if parsed:
                if timezone.is_naive(parsed):
                    desde_dt = timezone.make_aware(
                        datetime.combine(parsed.date(), datetime.min.time())
                    )
                else:
                    desde_dt = parsed

        if fecha_hasta:
            if isinstance(fecha_hasta, str):
                parsed = datetime.fromisoformat(fecha_hasta)
            elif isinstance(fecha_hasta, datetime):
                parsed = fecha_hasta
            elif isinstance(fecha_hasta, date):
                parsed = datetime.combine(fecha_hasta, datetime.max.time())
            else:
                parsed = None

            if parsed:
                if timezone.is_naive(parsed):
                    hasta_dt = timezone.make_aware(
                        datetime.combine(parsed.date(), datetime.max.time())
                    )
                else:
                    hasta_dt = parsed

        # Si no se definieron fechas explícitas pero sí año y/o cuatrimestre
        if not desde_dt and not hasta_dt:
            y = int(anio) if anio else None
            c = str(cuatrimestre).strip().lower() if cuatrimestre else None

            if c in ("1", "primer", "primero"):
                effective_year = y or timezone.now().year
                desde_dt = timezone.make_aware(datetime(effective_year, 3, 1, 0, 0, 0))
                hasta_dt = timezone.make_aware(datetime(effective_year, 6, 30, 23, 59, 59, 999999))
            elif c in ("2", "segundo"):
                effective_year = y or timezone.now().year
                desde_dt = timezone.make_aware(datetime(effective_year, 8, 1, 0, 0, 0))
                hasta_dt = timezone.make_aware(datetime(effective_year, 11, 30, 23, 59, 59, 999999))
            elif c == "anual" or y is not None:
                effective_year = y or timezone.now().year
                desde_dt = timezone.make_aware(datetime(effective_year, 1, 1, 0, 0, 0))
                hasta_dt = timezone.make_aware(datetime(effective_year, 12, 31, 23, 59, 59, 999999))

        return desde_dt, hasta_dt

    @classmethod
    def get_origin_subcomision(cls, expediente: Expediente) -> Subcomision | None:
        """Determina la subcomisión de origen de un expediente disciplinario."""
        # 1. Por SolicitudT01 vinculada
        if hasattr(expediente, "solicitud_t01") and expediente.solicitud_t01:
            solicitante = expediente.solicitud_t01.solicitante
            if solicitante and solicitante.subcomision:
                return solicitante.subcomision

        # 2. Por AsistenciaEvento de origen (lee del prefetch en memoria para evitar N+1)
        asistencias = (
            list(expediente.asistencias_origen.all())
            if hasattr(expediente, "asistencias_origen")
            else []
        )
        asistencia = asistencias[0] if asistencias else None
        if asistencia and asistencia.evento:
            if asistencia.evento.subcomision:
                return asistencia.evento.subcomision
            if asistencia.evento.convocante and asistencia.evento.convocante.subcomision:
                return asistencia.evento.convocante.subcomision

        # 3. Fallback a la subcomisión del socio imputado
        if expediente.socio and expediente.socio.subcomision:
            return expediente.socio.subcomision

        return None

    @classmethod
    def calculate_resumen(
        cls,
        *,
        anio: int | str | None = None,
        cuatrimestre: str | None = None,
        fecha_desde: str | date | datetime | None = None,
        fecha_hasta: str | date | datetime | None = None,
        subcomision_id: int | str | None = None,
        concepto: str | None = None,
    ) -> dict[str, Any]:
        """Calcula el estado analítico completo del SGD-AVEIT conforme a los filtros provistos."""
        desde_dt, hasta_dt = cls.resolve_date_range(
            anio=anio,
            cuatrimestre=cuatrimestre,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
        )

        sub_id_int: int | None = None
        if subcomision_id not in (None, "", "null"):
            try:
                sub_id_int = int(subcomision_id)
            except (ValueError, TypeError):
                sub_id_int = None

        # 1. Base QuerySet de Expedientes
        exp_qs = Expediente.objects.select_related(
            "socio__subcomision",
            "solicitud_t01__solicitante__subcomision",
        ).prefetch_related(
            "socios__subcomision",
            "cambios_estado",
            "asistencias_origen__evento__subcomision",
            "asistencias_origen__evento__convocante__subcomision",
        )

        if desde_dt:
            exp_qs = exp_qs.filter(created_at__gte=desde_dt)
        if hasta_dt:
            exp_qs = exp_qs.filter(created_at__lte=hasta_dt)

        if concepto:
            concepto_clean = str(concepto).strip()
            if concepto_clean == "SIN_CLASIFICAR":
                exp_qs = exp_qs.filter(Q(clasificacion__isnull=True) | Q(clasificacion=""))
            else:
                exp_qs = exp_qs.filter(clasificacion__iexact=concepto_clean)

        if sub_id_int:
            exp_qs = exp_qs.filter(
                Q(solicitud_t01__solicitante__subcomision_id=sub_id_int)
                | Q(asistencias_origen__evento__subcomision_id=sub_id_int)
                | Q(socio__subcomision_id=sub_id_int)
                | Q(socios__subcomision_id=sub_id_int)
            ).distinct()

        expedientes_list = list(exp_qs)
        exp_ids = [e.id for e in expedientes_list]

        # 2. KPI-01: Tiempo de Vida Promedio (días corridos en expedientes emitidos)
        emitidos_evaluados = [
            e for e in expedientes_list if e.estado == EstadoExpedienteEnum.EMITIDO
        ]
        total_emitidos_evaluados = len(emitidos_evaluados)
        dias_acumulados = 0.0

        for exp in emitidos_evaluados:
            cambio_emitido = next(
                (
                    c
                    for c in exp.cambios_estado.all()
                    if c.estado_nuevo == EstadoExpedienteEnum.EMITIDO
                ),
                None,
            )
            fecha_emision = cambio_emitido.fecha_hora if cambio_emitido else exp.updated_at
            if fecha_emision and exp.created_at:
                delta_dias = max(0.0, (fecha_emision - exp.created_at).total_seconds() / 86400.0)
                dias_acumulados += delta_dias

        tiempo_vida_promedio_dias = (
            round(dias_acumulados / total_emitidos_evaluados, 1)
            if total_emitidos_evaluados > 0
            else 0.0
        )

        # Totales generales de expedientes
        total_expedientes = len(expedientes_list)
        emitidos_count = total_emitidos_evaluados
        en_tramite_count = total_expedientes - emitidos_count
        sanciones_count = sum(1 for e in expedientes_list if e.puntos < 0)
        meritos_count = sum(1 for e in expedientes_list if e.puntos > 0)
        sin_clasificar_count = sum(1 for e in expedientes_list if not e.clasificacion)

        # 3. KPI-04: Backlog Activo por Urgencia y Estado
        abiertos = [e for e in expedientes_list if e.estado != EstadoExpedienteEnum.EMITIDO]
        total_abiertos = len(abiertos)
        backlog_urgencia = {
            "total_abiertos": total_abiertos,
            "baja": sum(1 for e in abiertos if e.urgencia == UrgenciaExpedienteEnum.BAJA),
            "normal": sum(1 for e in abiertos if e.urgencia == UrgenciaExpedienteEnum.NORMAL),
            "urgente": sum(1 for e in abiertos if e.urgencia == UrgenciaExpedienteEnum.URGENTE),
            "por_estado": {
                EstadoExpedienteEnum.CREADO.value: sum(
                    1 for e in abiertos if e.estado == EstadoExpedienteEnum.CREADO
                ),
                EstadoExpedienteEnum.JUSTIFICANDO.value: sum(
                    1 for e in abiertos if e.estado == EstadoExpedienteEnum.JUSTIFICANDO
                ),
                EstadoExpedienteEnum.REVISION_RESOLUCION.value: sum(
                    1 for e in abiertos if e.estado == EstadoExpedienteEnum.REVISION_RESOLUCION
                ),
                EstadoExpedienteEnum.ESPERA_RESOLUCION.value: sum(
                    1 for e in abiertos if e.estado == EstadoExpedienteEnum.ESPERA_RESOLUCION
                ),
                EstadoExpedienteEnum.PENDIENTE_CORREOS.value: sum(
                    1 for e in abiertos if e.estado == EstadoExpedienteEnum.PENDIENTE_CORREOS
                ),
            },
        }

        # 4. KPI-05: Descargos y Apelaciones
        total_imputaciones = 0
        for exp in expedientes_list:
            soc_ids = {exp.socio_id}
            for s in exp.socios.all():
                soc_ids.add(s.id)
            total_imputaciones += len(soc_ids)

        descargos_qs = DescargoExpediente.objects.filter(expediente_id__in=exp_ids, es_vigente=True)
        descargos_t02 = descargos_qs.filter(tipo=TipoDescargoEnum.T02_CERTIFICADO).count()
        descargos_t03 = descargos_qs.filter(tipo=TipoDescargoEnum.T03_EXTRAORDINARIO).count()
        total_descargos = descargos_t02 + descargos_t03
        tasa_presentacion_pct = (
            round((total_descargos / total_imputaciones) * 100, 1)
            if total_imputaciones > 0
            else 0.0
        )

        decisiones_qs = DecisionCausalDescargo.objects.filter(expediente_id__in=exp_ids)
        decisiones_t02_aceptadas = decisiones_qs.filter(
            decision=DecisionCausalEnum.ACCEPTED
        ).count()
        decisiones_t02_rechazadas = decisiones_qs.filter(
            decision=DecisionCausalEnum.REJECTED
        ).count()
        decisiones_t02_total = decisiones_t02_aceptadas + decisiones_t02_rechazadas
        tasa_aceptacion_t02_pct = (
            round((decisiones_t02_aceptadas / decisiones_t02_total) * 100, 1)
            if decisiones_t02_total > 0
            else 0.0
        )

        apelaciones_t01 = ApelacionT01.objects.filter(expediente_id__in=exp_ids).count()
        adecuaciones_t01 = AdecuacionT01.objects.filter(expediente_id__in=exp_ids).count()

        descargos_resumen = {
            "total_imputaciones": total_imputaciones,
            "total_descargos": total_descargos,
            "descargos_t02": descargos_t02,
            "descargos_t03": descargos_t03,
            "tasa_presentacion_pct": tasa_presentacion_pct,
            "decisiones_t02_total": decisiones_t02_total,
            "decisiones_t02_aceptadas": decisiones_t02_aceptadas,
            "decisiones_t02_rechazadas": decisiones_t02_rechazadas,
            "tasa_aceptacion_t02_pct": tasa_aceptacion_t02_pct,
            "apelaciones_t01": apelaciones_t01,
            "adecuaciones_t01": adecuaciones_t01,
        }

        # 5. KPI-06: Balance de Puntos, Regla 3:1 y Socios en Riesgo
        saldos_por_socio: dict[int, Decimal] = {}
        try:
            for row in (
                PuntajeAplicado.objects.values("socio_id")
                .annotate(total=Sum("puntajeAplicado"))
                .iterator()
            ):
                saldos_por_socio[row["socio_id"]] = Decimal(str(row["total"] or 0))
        except Exception:
            pass

        socios_base_qs = Socio.objects.filter(is_enabled=True).select_related("subcomision")
        if sub_id_int:
            socios_base_qs = socios_base_qs.filter(subcomision_id=sub_id_int)

        socios_alerta_preventiva = 0
        socios_riesgo_estatutario = 0

        puntos_pos_sum = Decimal("0.00")
        puntos_neg_sum = Decimal("0.00")

        # Balance de puntos filtrado por subcomisión si aplica
        try:
            pa_filter_qs = PuntajeAplicado.objects.all()
            if sub_id_int:
                pa_filter_qs = pa_filter_qs.filter(socio_id__in=socios_base_qs.values("id"))
            p_pos = pa_filter_qs.filter(puntajeAplicado__gt=0).aggregate(s=Sum("puntajeAplicado"))[
                "s"
            ] or Decimal("0.00")
            p_neg = pa_filter_qs.filter(puntajeAplicado__lt=0).aggregate(s=Sum("puntajeAplicado"))[
                "s"
            ] or Decimal("0.00")
            puntos_pos_sum = Decimal(str(p_pos))
            puntos_neg_sum = Decimal(str(p_neg))
        except Exception:
            pass

        saldo_neto_total = puntos_pos_sum + puntos_neg_sum

        for s in socios_base_qs:
            s_saldo = saldos_por_socio.get(s.id, Decimal("0.00"))
            if s_saldo <= Decimal("-10.0"):
                socios_riesgo_estatutario += 1
            elif s_saldo <= Decimal("-7.0"):
                socios_alerta_preventiva += 1

        at_qs = AtencionFelicitacion.objects.all()
        if sub_id_int:
            at_qs = at_qs.filter(socio__subcomision_id=sub_id_int)
        llamados_atencion_total = at_qs.aggregate(s=Sum("llamadosAtencion"))["s"] or 0
        felicitaciones_total = at_qs.aggregate(s=Sum("felicitaciones"))["s"] or 0

        puntos_y_riesgo = {
            "puntos_positivos": float(puntos_pos_sum),
            "puntos_negativos": float(puntos_neg_sum),
            "saldo_neto": float(saldo_neto_total),
            "llamados_atencion_total": llamados_atencion_total,
            "felicitaciones_total": felicitaciones_total,
            "socios_alerta_preventiva": socios_alerta_preventiva,
            "socios_riesgo_estatutario": socios_riesgo_estatutario,
        }

        # 6. KPI-07: Asistencia y Validez de Eventos
        evt_qs = EventoInstitucional.objects.all()
        if desde_dt:
            evt_qs = evt_qs.filter(fecha_programada__gte=desde_dt)
        if hasta_dt:
            evt_qs = evt_qs.filter(fecha_programada__lte=hasta_dt)
        if sub_id_int:
            evt_qs = evt_qs.filter(
                Q(subcomision_id=sub_id_int) | Q(convocante__subcomision_id=sub_id_int)
            )

        total_eventos = evt_qs.count()
        eventos_finalizados = evt_qs.filter(estado=EstadoEventoEnum.FINALIZADO).count()
        eventos_no_sancionables = evt_qs.filter(es_sancionable=False).count()
        pct_no_sancionables = (
            round((eventos_no_sancionables / total_eventos) * 100, 1) if total_eventos > 0 else 0.0
        )

        asist_qs = AsistenciaEvento.objects.filter(evento__in=evt_qs)
        total_convocatorias = asist_qs.count()
        total_presentes = asist_qs.filter(
            estado_asistencia__in=[
                EstadoAsistenciaEventoEnum.PRESENTE,
                EstadoAsistenciaEventoEnum.TARDE_LEVE,
                EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE,
                EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
            ]
        ).count()
        tasa_asistencia_pct = (
            round((total_presentes / total_convocatorias) * 100, 1)
            if total_convocatorias > 0
            else 0.0
        )

        eventos_resumen = {
            "total_eventos": total_eventos,
            "eventos_finalizados": eventos_finalizados,
            "total_convocatorias": total_convocatorias,
            "total_presentes": total_presentes,
            "tasa_asistencia_pct": tasa_asistencia_pct,
            "eventos_no_sancionables": eventos_no_sancionables,
            "pct_no_sancionables": pct_no_sancionables,
        }

        # 7. KPI-03: Subcomisiones Intra vs. Inter y Desglose por Concepto
        expedientes_by_subcomision: dict[int, list[Expediente]] = {}
        for e in expedientes_list:
            origin_sub = cls.get_origin_subcomision(e)
            if origin_sub is not None:
                expedientes_by_subcomision.setdefault(origin_sub.id, []).append(e)

        subcomisiones_qs = Subcomision.objects.all().order_by("name")
        pedidos_por_subcomision = []

        for sub in subcomisiones_qs:
            # Expedientes originados por esta subcomisión
            expedientes_sub = expedientes_by_subcomision.get(sub.id, [])
            total_exp_sub = len(expedientes_sub)

            expedientes_intra = 0
            expedientes_inter = 0
            imputaciones_intra = 0
            imputaciones_inter = 0
            desglose_concepto: dict[str, int] = {}

            for exp in expedientes_sub:
                soc_implicados = {exp.socio}
                for s in exp.socios.all():
                    soc_implicados.add(s)

                tiene_intra = False
                tiene_inter = False

                for s in soc_implicados:
                    if s.subcomision_id == sub.id:
                        tiene_intra = True
                        imputaciones_intra += 1
                    else:
                        tiene_inter = True
                        imputaciones_inter += 1

                if tiene_intra:
                    expedientes_intra += 1
                if tiene_inter:
                    expedientes_inter += 1

                c_code = exp.clasificacion or "SIN_CLASIFICAR"
                desglose_concepto[c_code] = desglose_concepto.get(c_code, 0) + 1

            pedidos_por_subcomision.append(
                {
                    "subcomision_id": sub.id,
                    "subcomision_nombre": sub.name,
                    "total_expedientes": total_exp_sub,
                    "expedientes_intra": expedientes_intra,
                    "expedientes_inter": expedientes_inter,
                    "imputaciones_intra": imputaciones_intra,
                    "imputaciones_inter": imputaciones_inter,
                    "desglose_por_concepto": desglose_concepto,
                }
            )

        # Agrupación completa por Clasificación / Concepto del TD
        labels_map = SystemParameterService.get_clasificaciones_map(only_active=False)
        ordered_codes = list(labels_map.keys())
        for e in expedientes_list:
            if (
                e.clasificacion
                and e.clasificacion not in labels_map
                and e.clasificacion not in ordered_codes
            ):
                ordered_codes.append(e.clasificacion)

        agrupacion_por_concepto = []
        for choice_val in ordered_codes:
            choice_label = labels_map.get(choice_val, choice_val)
            c_exp = [e for e in expedientes_list if e.clasificacion == choice_val]
            agrupacion_por_concepto.append(
                {
                    "concepto": choice_val,
                    "nombre": choice_label,
                    "total": len(c_exp),
                    "sanciones": sum(1 for e in c_exp if e.puntos < 0),
                    "meritos": sum(1 for e in c_exp if e.puntos > 0),
                    "en_tramite": sum(1 for e in c_exp if e.estado != EstadoExpedienteEnum.EMITIDO),
                    "emitidos": sum(1 for e in c_exp if e.estado == EstadoExpedienteEnum.EMITIDO),
                }
            )

        # Fila para casos pendientes de clasificar
        c_sin_clasificar = [e for e in expedientes_list if not e.clasificacion]
        agrupacion_por_concepto.append(
            {
                "concepto": "SIN_CLASIFICAR",
                "nombre": "Sin clasificar por el TD",
                "total": len(c_sin_clasificar),
                "sanciones": sum(1 for e in c_sin_clasificar if e.puntos < 0),
                "meritos": sum(1 for e in c_sin_clasificar if e.puntos > 0),
                "en_tramite": sum(
                    1 for e in c_sin_clasificar if e.estado != EstadoExpedienteEnum.EMITIDO
                ),
                "emitidos": sum(
                    1 for e in c_sin_clasificar if e.estado == EstadoExpedienteEnum.EMITIDO
                ),
            }
        )

        # 8. KPI-02: Pedidos por Autoridad
        authorities_map: dict[int, dict[str, Any]] = {}

        # Solicitudes T01
        sol_qs = SolicitudT01.objects.select_related("solicitante__subcomision", "expediente")
        if desde_dt:
            sol_qs = sol_qs.filter(created_at__gte=desde_dt)
        if hasta_dt:
            sol_qs = sol_qs.filter(created_at__lte=hasta_dt)
        if sub_id_int:
            sol_qs = sol_qs.filter(solicitante__subcomision_id=sub_id_int)

        for sol in sol_qs:
            aut_soc = sol.solicitante
            if not aut_soc:
                continue
            if aut_soc.id not in authorities_map:
                authorities_map[aut_soc.id] = {
                    "socio_id": aut_soc.id,
                    "nombre_completo": f"{aut_soc.last_name}, {aut_soc.first_name}",
                    "legajo": aut_soc.legajo,
                    "subcomision": aut_soc.subcomision.name
                    if aut_soc.subcomision
                    else "Sin Subcomisión",
                    "rol_display": aut_soc.get_role_display(),
                    "total_pedidos": 0,
                    "sanciones": 0,
                    "meritos": 0,
                    "en_tramite": 0,
                    "emitidos": 0,
                }
            auth = authorities_map[aut_soc.id]
            auth["total_pedidos"] += 1
            if sol.tipo_accion == SolicitudT01.TipoAccion.SANCTION:
                auth["sanciones"] += 1
            elif sol.tipo_accion == SolicitudT01.TipoAccion.MERIT:
                auth["meritos"] += 1

            if sol.expediente and sol.expediente.estado == EstadoExpedienteEnum.EMITIDO:
                auth["emitidos"] += 1
            else:
                auth["en_tramite"] += 1

        # Eventos convocados
        for evt in evt_qs.select_related("convocante__subcomision"):
            aut_soc = evt.convocante
            if not aut_soc:
                continue
            if aut_soc.id not in authorities_map:
                authorities_map[aut_soc.id] = {
                    "socio_id": aut_soc.id,
                    "nombre_completo": f"{aut_soc.last_name}, {aut_soc.first_name}",
                    "legajo": aut_soc.legajo,
                    "subcomision": aut_soc.subcomision.name
                    if aut_soc.subcomision
                    else "Sin Subcomisión",
                    "rol_display": aut_soc.get_role_display(),
                    "total_pedidos": 0,
                    "sanciones": 0,
                    "meritos": 0,
                    "en_tramite": 0,
                    "emitidos": 0,
                }
            auth = authorities_map[aut_soc.id]
            auth["total_pedidos"] += 1
            auth["sanciones"] += 1  # Convocatorias obligatorias
            if evt.estado == EstadoEventoEnum.FINALIZADO:
                auth["emitidos"] += 1
            else:
                auth["en_tramite"] += 1

        pedidos_por_autoridad = list(authorities_map.values())
        for auth in pedidos_por_autoridad:
            tot = auth["total_pedidos"]
            auth["tasa_emision_pct"] = round((auth["emitidos"] / tot) * 100, 1) if tot > 0 else 0.0

        pedidos_por_autoridad.sort(key=lambda a: a["total_pedidos"], reverse=True)

        # 9. Balance por Subcomisión y Categoría Social (Pasivo vs Activo)
        balance_subcomisiones_y_categorias = []
        for sub in subcomisiones_qs:
            socios_sub = Socio.objects.filter(subcomision=sub, is_enabled=True)
            total_socios_sub = socios_sub.count()

            p_pos_sub = Decimal("0.00")
            p_neg_sub = Decimal("0.00")
            try:
                p_pos_sub = Decimal(
                    str(
                        PuntajeAplicado.objects.filter(
                            socio_id__in=socios_sub.values("id"), puntajeAplicado__gt=0
                        ).aggregate(s=Sum("puntajeAplicado"))["s"]
                        or 0
                    )
                )
                p_neg_sub = Decimal(
                    str(
                        PuntajeAplicado.objects.filter(
                            socio_id__in=socios_sub.values("id"), puntajeAplicado__lt=0
                        ).aggregate(s=Sum("puntajeAplicado"))["s"]
                        or 0
                    )
                )
            except Exception:
                pass

            saldo_neto_sub = p_pos_sub + p_neg_sub

            alerta_sub = 0
            riesgo_sub = 0

            # Desglose de categorías Pasivo vs Activo
            pasivos_count = 0
            pasivos_alerta = 0
            pasivos_riesgo = 0
            pasivos_saldo = Decimal("0.00")

            activos_count = 0
            activos_alerta = 0
            activos_riesgo = 0
            activos_saldo = Decimal("0.00")

            for s in socios_sub:
                s_saldo = saldos_por_socio.get(s.id, Decimal("0.00"))
                is_alerta = s_saldo <= Decimal("-7.0") and s_saldo > Decimal("-10.0")
                is_riesgo = s_saldo <= Decimal("-10.0")

                if is_alerta:
                    alerta_sub += 1
                if is_riesgo:
                    riesgo_sub += 1

                if s.category == SocialCategory.PASSIVE or s.social_year < 3:
                    pasivos_count += 1
                    pasivos_saldo += s_saldo
                    if is_alerta:
                        pasivos_alerta += 1
                    if is_riesgo:
                        pasivos_riesgo += 1
                else:
                    activos_count += 1
                    activos_saldo += s_saldo
                    if is_alerta:
                        activos_alerta += 1
                    if is_riesgo:
                        activos_riesgo += 1

            balance_subcomisiones_y_categorias.append(
                {
                    "subcomision_id": sub.id,
                    "subcomision_nombre": sub.name,
                    "total_socios": total_socios_sub,
                    "puntos_positivos": float(p_pos_sub),
                    "puntos_negativos": float(p_neg_sub),
                    "saldo_neto": float(saldo_neto_sub),
                    "socios_alerta_preventiva": alerta_sub,
                    "socios_riesgo_estatutario": riesgo_sub,
                    "desglose_categorias": {
                        "pasivo": {
                            "total_socios": pasivos_count,
                            "saldo_neto": float(pasivos_saldo),
                            "alerta_preventiva": pasivos_alerta,
                            "riesgo_estatutario": pasivos_riesgo,
                        },
                        "activo": {
                            "total_socios": activos_count,
                            "saldo_neto": float(activos_saldo),
                            "alerta_preventiva": activos_alerta,
                            "riesgo_estatutario": activos_riesgo,
                        },
                    },
                }
            )

        # 10. Catálogos auxiliares
        catalogo_conceptos = [
            {"codigo": item["codigo"], "nombre": item["etiqueta"]}
            for item in SystemParameterService.get_clasificaciones()
        ]
        catalogo_subcomisiones = [{"id": sub.id, "nombre": sub.name} for sub in subcomisiones_qs]

        return {
            "filtros_aplicados": {
                "anio": int(anio) if anio else None,
                "cuatrimestre": str(cuatrimestre) if cuatrimestre else None,
                "fecha_desde": desde_dt.date().isoformat() if desde_dt else None,
                "fecha_hasta": hasta_dt.date().isoformat() if hasta_dt else None,
                "subcomision_id": sub_id_int,
                "concepto": str(concepto).strip() if concepto else None,
            },
            "kpis_resumen": {
                "tiempo_vida_promedio_dias": tiempo_vida_promedio_dias,
                "total_emitidos_evaluados": total_emitidos_evaluados,
                "total_expedientes": total_expedientes,
                "en_tramite": en_tramite_count,
                "emitidos": emitidos_count,
                "sanciones": sanciones_count,
                "meritos": meritos_count,
                "sin_clasificar_concepto": sin_clasificar_count,
                "backlog_urgencia": backlog_urgencia,
                "descargos_resumen": descargos_resumen,
                "puntos_y_riesgo": puntos_y_riesgo,
                "eventos_resumen": eventos_resumen,
            },
            "pedidos_por_subcomision": pedidos_por_subcomision,
            "agrupacion_por_concepto": agrupacion_por_concepto,
            "pedidos_por_autoridad": pedidos_por_autoridad,
            "balance_subcomisiones_y_categorias": balance_subcomisiones_y_categorias,
            "catalogo_conceptos": catalogo_conceptos,
            "catalogo_subcomisiones": catalogo_subcomisiones,
        }
