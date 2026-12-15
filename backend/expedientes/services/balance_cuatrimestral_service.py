"""Servicio de generación del Balance Cuatrimestral de Auditoría Interna (Art. 137 / SCRUM-124)."""

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Sum

from expedientes.models import AsientoLibroMayor
from padron.models import SocioEstadoHistorial
from socios.models import Socio, Subcomision

TZ_BUENOS_AIRES = ZoneInfo("America/Argentina/Buenos_Aires")
ZERO = Decimal("0.00")


def _q2(value: Decimal | int | float | None) -> float:
    if value is None:
        return 0.0
    return float(Decimal(str(value)).quantize(Decimal("0.01")))


class BalanceCuatrimestralService:
    """Genera el Balance Cuatrimestral oficial desde el libro mayor inmutable."""

    @classmethod
    def rango_cuatrimestre(cls, anio: int, cuatrimestre: int) -> tuple[datetime, datetime]:
        """Valida año y cuatrimestre (1 o 2) en America/Argentina/Buenos_Aires."""
        if cuatrimestre not in (1, 2):
            raise ValueError("El cuatrimestre debe ser 1 (Ene-Jun) o 2 (Jul-Dic).")
        if anio < 2000 or anio > 2100:
            raise ValueError("El año debe estar comprendido entre 2000 y 2100.")

        if cuatrimestre == 1:
            inicio = datetime(anio, 1, 1, 0, 0, 0, tzinfo=TZ_BUENOS_AIRES)
            fin = datetime(anio, 6, 30, 23, 59, 59, 999999, tzinfo=TZ_BUENOS_AIRES)
        else:
            inicio = datetime(anio, 7, 1, 0, 0, 0, tzinfo=TZ_BUENOS_AIRES)
            fin = datetime(anio, 12, 31, 23, 59, 59, 999999, tzinfo=TZ_BUENOS_AIRES)
        return inicio, fin

    @classmethod
    def generar(
        cls,
        anio: int,
        cuatrimestre: int,
        subcomision_id: int | None = None,
    ) -> dict[str, Any]:
        """Genera el balance cuatrimestral determinista con KPIs, desgloses, nómina y SHA-256."""
        inicio, fin = cls.rango_cuatrimestre(anio, cuatrimestre)

        socios_qs = Socio.objects.filter(is_enabled=True).select_related("subcomision")
        subcomision_filtro: Subcomision | None = None
        if subcomision_id is not None:
            subcomision_filtro = Subcomision.objects.filter(id=subcomision_id).first()
            socios_qs = socios_qs.filter(subcomision_id=subcomision_id)

        socios = list(socios_qs.order_by("last_name", "first_name", "numero_socio", "id"))
        socio_ids = [s.id for s in socios]
        socio_nros = [s.numero_socio for s in socios if s.numero_socio is not None]
        grupos_by_nro: dict[int, int] = {}
        if socio_nros:
            try:
                for sid, gid in (
                    SocioEstadoHistorial.objects.filter(socio_id__in=socio_nros)
                    .order_by("socio_id", "-fechaHora", "-idEstadoHistorial")
                    .values_list("socio_id", "idGrupo")
                ):
                    if sid not in grupos_by_nro and gid is not None:
                        grupos_by_nro[sid] = gid
            except Exception:
                grupos_by_nro = {}

        # Movimientos del período desde el libro mayor inmutable
        asientos_periodo_qs = AsientoLibroMayor.objects.filter(
            created_at__gte=inicio,
            created_at__lte=fin,
        )
        if subcomision_id is not None:
            asientos_periodo_qs = asientos_periodo_qs.filter(socio_id__in=socio_ids)

        pos_por_socio: dict[int, Decimal] = defaultdict(lambda: ZERO)
        neg_por_socio: dict[int, Decimal] = defaultdict(lambda: ZERO)
        socios_con_movimientos: set[int] = set()
        total_asientos = 0

        for asiento in asientos_periodo_qs.values("socio_id", "puntos").iterator():
            sid = asiento["socio_id"]
            pts = Decimal(str(asiento["puntos"] or 0))
            total_asientos += 1
            socios_con_movimientos.add(sid)
            if pts > ZERO:
                pos_por_socio[sid] += pts
            elif pts < ZERO:
                neg_por_socio[sid] += pts

        # Saldos acumulados hasta el fin del período
        acum_qs = AsientoLibroMayor.objects.filter(created_at__lte=fin)
        if subcomision_id is not None:
            acum_qs = acum_qs.filter(socio_id__in=socio_ids)

        acumulado_por_socio: dict[int, Decimal] = {
            row["socio_id"]: Decimal(str(row["total"] or 0))
            for row in acum_qs.values("socio_id").annotate(total=Sum("puntos"))
        }

        nomina_socios: list[dict[str, Any]] = []
        sub_agg: dict[tuple[int | None, str], dict[str, Any]] = {}
        grupo_agg: dict[str, dict[str, Any]] = {}

        total_pos = ZERO
        total_neg = ZERO
        total_acum = ZERO
        total_junior = 0
        total_senior = 0
        saldo_junior = ZERO
        saldo_senior = ZERO

        for socio in socios:
            sid = socio.id
            p_pos = pos_por_socio[sid]
            p_neg = neg_por_socio[sid]
            s_per = p_pos + p_neg
            s_acum = acumulado_por_socio.get(sid, ZERO)

            is_junior = (socio.social_year or 0) < 3
            categoria = "PASIVO" if is_junior else "ACTIVO"
            categoria_display = "Junior" if is_junior else "Senior"
            if socio.numero_socio is not None and socio.numero_socio in grupos_by_nro:
                grupo = f"G{grupos_by_nro[socio.numero_socio]}"
            elif socio.social_year is not None:
                grupo = str(socio.social_year)
            else:
                grupo = "Sin Grupo"
            sub_id = socio.subcomision_id
            sub_nombre = socio.subcomision.name if socio.subcomision else "Sin Subcomisión"

            total_pos += p_pos
            total_neg += p_neg
            total_acum += s_acum
            if is_junior:
                total_junior += 1
                saldo_junior += s_acum
            else:
                total_senior += 1
                saldo_senior += s_acum

            nomina_socios.append(
                {
                    "socio_id": sid,
                    "numero_socio": socio.numero_socio,
                    "apellido": socio.last_name,
                    "nombre": socio.first_name,
                    "grupo": grupo,
                    "categoria": categoria,
                    "categoria_display": categoria_display,
                    "subcomision": sub_nombre,
                    "subcomision_id": sub_id,
                    "puntos_positivos": _q2(p_pos),
                    "puntos_negativos": _q2(p_neg),
                    "saldo_periodo": _q2(s_per),
                    "saldo_acumulado": _q2(s_acum),
                }
            )

            sub_key = (sub_id, sub_nombre)
            if sub_key not in sub_agg:
                sub_agg[sub_key] = {
                    "subcomision_id": sub_id,
                    "subcomision_nombre": sub_nombre,
                    "total_socios": 0,
                    "puntos_positivos": ZERO,
                    "puntos_negativos": ZERO,
                    "saldo_periodo": ZERO,
                    "saldo_acumulado": ZERO,
                    "junior": {
                        "total_socios": 0,
                        "puntos_positivos": ZERO,
                        "puntos_negativos": ZERO,
                        "saldo_periodo": ZERO,
                        "saldo_acumulado": ZERO,
                    },
                    "senior": {
                        "total_socios": 0,
                        "puntos_positivos": ZERO,
                        "puntos_negativos": ZERO,
                        "saldo_periodo": ZERO,
                        "saldo_acumulado": ZERO,
                    },
                }

            sub_entry = sub_agg[sub_key]
            sub_entry["total_socios"] += 1
            sub_entry["puntos_positivos"] += p_pos
            sub_entry["puntos_negativos"] += p_neg
            sub_entry["saldo_periodo"] += s_per
            sub_entry["saldo_acumulado"] += s_acum

            cat_key = "junior" if is_junior else "senior"
            sub_entry[cat_key]["total_socios"] += 1
            sub_entry[cat_key]["puntos_positivos"] += p_pos
            sub_entry[cat_key]["puntos_negativos"] += p_neg
            sub_entry[cat_key]["saldo_periodo"] += s_per
            sub_entry[cat_key]["saldo_acumulado"] += s_acum

            if grupo not in grupo_agg:
                grupo_agg[grupo] = {
                    "grupo": grupo,
                    "total_socios": 0,
                    "puntos_positivos": ZERO,
                    "puntos_negativos": ZERO,
                    "saldo_periodo": ZERO,
                    "saldo_acumulado": ZERO,
                }
            g_entry = grupo_agg[grupo]
            g_entry["total_socios"] += 1
            g_entry["puntos_positivos"] += p_pos
            g_entry["puntos_negativos"] += p_neg
            g_entry["saldo_periodo"] += s_per
            g_entry["saldo_acumulado"] += s_acum

        desglose_subcomisiones: list[dict[str, Any]] = []
        for entry in sorted(sub_agg.values(), key=lambda x: x["subcomision_nombre"]):
            desglose_subcomisiones.append(
                {
                    "subcomision_id": entry["subcomision_id"],
                    "subcomision_nombre": entry["subcomision_nombre"],
                    "total_socios": entry["total_socios"],
                    "puntos_positivos": _q2(entry["puntos_positivos"]),
                    "puntos_negativos": _q2(entry["puntos_negativos"]),
                    "saldo_periodo": _q2(entry["saldo_periodo"]),
                    "saldo_acumulado": _q2(entry["saldo_acumulado"]),
                    "junior": {
                        "total_socios": entry["junior"]["total_socios"],
                        "puntos_positivos": _q2(entry["junior"]["puntos_positivos"]),
                        "puntos_negativos": _q2(entry["junior"]["puntos_negativos"]),
                        "saldo_periodo": _q2(entry["junior"]["saldo_periodo"]),
                        "saldo_acumulado": _q2(entry["junior"]["saldo_acumulado"]),
                    },
                    "senior": {
                        "total_socios": entry["senior"]["total_socios"],
                        "puntos_positivos": _q2(entry["senior"]["puntos_positivos"]),
                        "puntos_negativos": _q2(entry["senior"]["puntos_negativos"]),
                        "saldo_periodo": _q2(entry["senior"]["saldo_periodo"]),
                        "saldo_acumulado": _q2(entry["senior"]["saldo_acumulado"]),
                    },
                }
            )

        desglose_grupos: list[dict[str, Any]] = [
            {
                "grupo": g["grupo"],
                "total_socios": g["total_socios"],
                "puntos_positivos": _q2(g["puntos_positivos"]),
                "puntos_negativos": _q2(g["puntos_negativos"]),
                "saldo_periodo": _q2(g["saldo_periodo"]),
                "saldo_acumulado": _q2(g["saldo_acumulado"]),
            }
            for g in sorted(grupo_agg.values(), key=lambda x: x["grupo"])
        ]

        periodo_label = (
            f"{anio} · 1.º Cuatrimestre (Ene-Jun)"
            if cuatrimestre == 1
            else f"{anio} · 2.º Cuatrimestre (Jul-Dic)"
        )

        payload_determinista: dict[str, Any] = {
            "periodo": {
                "anio": anio,
                "cuatrimestre": cuatrimestre,
                "label": periodo_label,
                "fecha_inicio": inicio.date().isoformat(),
                "fecha_fin": fin.date().isoformat(),
                "timezone": "America/Argentina/Buenos_Aires",
            },
            "filtros": {
                "subcomision_id": subcomision_id,
                "subcomision_nombre": (
                    subcomision_filtro.name if subcomision_filtro else "Todas las Subcomisiones"
                ),
            },
            "kpis": {
                "total_socios": len(nomina_socios),
                "socios_con_movimientos": len(socios_con_movimientos),
                "total_asientos": total_asientos,
                "puntos_positivos": _q2(total_pos),
                "puntos_negativos": _q2(total_neg),
                "saldo_periodo": _q2(total_pos + total_neg),
                "saldo_acumulado": _q2(total_acum),
                "total_junior": total_junior,
                "total_senior": total_senior,
                "saldo_junior": _q2(saldo_junior),
                "saldo_senior": _q2(saldo_senior),
            },
            "desglose_subcomisiones": desglose_subcomisiones,
            "desglose_grupos": desglose_grupos,
            "nomina_socios": nomina_socios,
        }

        canonical = json.dumps(
            payload_determinista,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        sha256_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        payload_determinista["sha256_hash"] = sha256_hash
        return payload_determinista
