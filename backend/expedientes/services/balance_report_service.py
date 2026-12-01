"""Cálculo verificable del balance cuatrimestral a una fecha de corte."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from django.utils import timezone

from expedientes.models import AsientoLibroMayor
from ranking.domain.ledger import GENESIS_HASH, calcular_hash_asiento
from ranking.models import PuntajeAplicado
from socios.models import SocialCategory, Socio

CENTAVO = Decimal("0.01")


class BalancePeriodError(ValueError):
    """El año o cuatrimestre solicitado no corresponde al calendario institucional."""


class BalanceLedgerNotReconciledError(Exception):
    """No se puede emitir un balance verificable con el libro mayor inconsistente."""

    def __init__(self, *, missing: int, duplicated: int, mismatched: int, orphaned: int):
        self.missing = missing
        self.duplicated = duplicated
        self.mismatched = mismatched
        self.orphaned = orphaned
        super().__init__(
            "El libro mayor no está reconciliado. "
            f"Omitidos: {missing}; duplicados: {duplicated}; "
            f"discrepantes: {mismatched}; referencias huérfanas: {orphaned}."
        )


@dataclass(frozen=True)
class BalancePeriod:
    year: int
    cuatrimestre: int
    start_date: date
    end_date: date
    cutoff: datetime


def resolve_balance_period(year: int | str, cuatrimestre: int | str) -> BalancePeriod:
    """Resuelve los dos períodos institucionales ya usados por Reportes."""
    try:
        numeric_year = int(year)
        numeric_quarter = int(cuatrimestre)
    except (TypeError, ValueError) as exc:
        raise BalancePeriodError("Año y cuatrimestre deben ser valores numéricos.") from exc

    if numeric_year < 2000 or numeric_year > 9999:
        raise BalancePeriodError("El año del balance está fuera del rango permitido.")
    if numeric_quarter == 1:
        start_date = date(numeric_year, 3, 1)
        end_date = date(numeric_year, 6, 30)
    elif numeric_quarter == 2:
        start_date = date(numeric_year, 8, 1)
        end_date = date(numeric_year, 11, 30)
    else:
        raise BalancePeriodError("El cuatrimestre debe ser 1 o 2.")

    cutoff = timezone.make_aware(datetime.combine(end_date, time.max))
    return BalancePeriod(
        year=numeric_year,
        cuatrimestre=numeric_quarter,
        start_date=start_date,
        end_date=end_date,
        cutoff=cutoff,
    )


def _validate_ledger_reconciliation() -> list[dict[str, Any]]:
    """Verifica que cada movimiento legacy tenga un asiento coincidente y cadena válida."""
    movements = {
        movement_id: {
            "numero_socio": socio_id,
            "points": Decimal(str(points)).quantize(CENTAVO),
        }
        for movement_id, socio_id, points in PuntajeAplicado.objects.values_list(
            "idPuntajeAplicado", "socio_id", "puntajeAplicado"
        )
    }
    entries = list(
        AsientoLibroMayor.objects.order_by("socio_id", "created_at", "id").values(
            "id",
            "resolucion_id",
            "expediente_id",
            "socio_id",
            "nro_socio",
            "tipo",
            "puntos",
            "contador_resultante",
            "puntaje_aplicado_id",
            "autor_id",
            "hash_anterior",
            "hash_transaccion",
            "created_at",
        )
    )
    entries_by_movement: dict[int, list[dict[str, Any]]] = defaultdict(list)
    previous_hash_by_member: dict[int, str] = {}
    hash_mismatches = 0

    for entry in entries:
        movement_id = entry["puntaje_aplicado_id"]
        if movement_id is not None:
            entries_by_movement[movement_id].append(entry)
        expected_previous = previous_hash_by_member.get(entry["socio_id"], GENESIS_HASH)
        expected_hash = calcular_hash_asiento(
            expected_previous,
            resolucion_id=entry["resolucion_id"],
            expediente_id=entry["expediente_id"],
            socio_id=entry["socio_id"],
            tipo=entry["tipo"],
            puntos=entry["puntos"],
            contador_resultante=entry["contador_resultante"],
            nro_socio=entry["nro_socio"],
            puntaje_aplicado_id=movement_id,
            autor_id=entry["autor_id"],
            created_at=entry["created_at"],
        )
        if (
            entry["hash_anterior"] != expected_previous
            or entry["hash_transaccion"] != expected_hash
        ):
            hash_mismatches += 1
        previous_hash_by_member[entry["socio_id"]] = entry["hash_transaccion"]

    missing = 0
    duplicated = 0
    mismatched = hash_mismatches
    for movement_id, movement in movements.items():
        matches = entries_by_movement.get(movement_id, [])
        if not matches:
            missing += 1
        elif len(matches) > 1:
            duplicated += len(matches) - 1
        for entry in matches:
            if (
                entry["nro_socio"] != movement["numero_socio"]
                or Decimal(str(entry["puntos"])).quantize(CENTAVO) != movement["points"]
            ):
                mismatched += 1

    orphaned = sum(1 for movement_id in entries_by_movement if movement_id not in movements)
    orphaned += sum(
        1
        for entry in entries
        if entry["puntaje_aplicado_id"] is None
        and Decimal(str(entry["puntos"])).quantize(CENTAVO) != Decimal("0.00")
    )
    if missing or duplicated or mismatched or orphaned:
        raise BalanceLedgerNotReconciledError(
            missing=missing,
            duplicated=duplicated,
            mismatched=mismatched,
            orphaned=orphaned,
        )
    return entries


def _empty_category() -> dict[str, Any]:
    return {
        "total_socios": 0,
        "saldo_neto": Decimal("0.00"),
        "alerta_preventiva": 0,
        "riesgo_estatutario": 0,
    }


def build_balance_report(
    *, year: int | str, cuatrimestre: int | str, generated_at: datetime | None = None
) -> dict[str, Any]:
    """Calcula el saldo acumulado hasta el cierre y agrupa por padrón vigente al generar."""
    period = resolve_balance_period(year, cuatrimestre)
    entries = _validate_ledger_reconciliation()
    as_of_entries = [entry for entry in entries if entry["created_at"] <= period.cutoff]

    member_balances: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for entry in as_of_entries:
        member_balances[entry["socio_id"]] += Decimal(str(entry["puntos"])).quantize(CENTAVO)

    members = list(Socio.objects.select_related("subcomision").all())
    member_by_id = {member.pk: member for member in members}
    missing_members = sum(1 for member_id in member_balances if member_id not in member_by_id)
    if missing_members:
        raise BalanceLedgerNotReconciledError(
            missing=0, duplicated=0, mismatched=missing_members, orphaned=0
        )

    summary: dict[str, dict[str, Any]] = {}
    total_positive = Decimal("0.00")
    total_negative = Decimal("0.00")
    total_alerts = 0
    total_risk = 0

    for member in members:
        subcommittee_id = member.subcomision_id
        subcommittee_name = member.subcomision.name if member.subcomision else "Sin Subcomisión"
        key = str(subcommittee_id) if subcommittee_id is not None else "none"
        row = summary.setdefault(
            key,
            {
                "subcomision_id": subcommittee_id,
                "subcomision_nombre": subcommittee_name,
                "total_socios": 0,
                "puntos_positivos": Decimal("0.00"),
                "puntos_negativos": Decimal("0.00"),
                "saldo_neto": Decimal("0.00"),
                "socios_alerta_preventiva": 0,
                "socios_riesgo_estatutario": 0,
                "desglose_categorias": {"pasivo": _empty_category(), "activo": _empty_category()},
            },
        )
        balance = member_balances.get(member.pk, Decimal("0.00")).quantize(CENTAVO)
        row["total_socios"] += 1
        row["saldo_neto"] += balance
        total_positive += max(balance, Decimal("0.00"))
        total_negative += min(balance, Decimal("0.00"))
        category_key = (
            "pasivo"
            if member.category == SocialCategory.PASSIVE or member.social_year < 4
            else "activo"
        )
        category = row["desglose_categorias"][category_key]
        category["total_socios"] += 1
        category["saldo_neto"] += balance
        is_risk = balance <= Decimal("-10.00")
        is_alert = balance <= Decimal("-7.00") and not is_risk
        if is_alert:
            row["socios_alerta_preventiva"] += 1
            category["alerta_preventiva"] += 1
            total_alerts += 1
        if is_risk:
            row["socios_riesgo_estatutario"] += 1
            category["riesgo_estatutario"] += 1
            total_risk += 1

    ordered_rows = sorted(summary.values(), key=lambda row: row["subcomision_nombre"].casefold())
    for row in ordered_rows:
        for key in ("puntos_positivos", "puntos_negativos", "saldo_neto"):
            row[key] = row[key].quantize(CENTAVO)
        for category in row["desglose_categorias"].values():
            category["saldo_neto"] = category["saldo_neto"].quantize(CENTAVO)

    generated = generated_at or timezone.now()
    if timezone.is_aware(generated):
        generated = timezone.localtime(generated)

    return {
        "filtros_aplicados": {
            "anio": period.year,
            "cuatrimestre": str(period.cuatrimestre),
            "fecha_desde": period.start_date.isoformat(),
            "fecha_hasta": period.end_date.isoformat(),
        },
        "generado_en": generated.isoformat(),
        "agrupacion_vigente_al": generated.date().isoformat(),
        "fuente": "AsientoLibroMayor reconciliado con PuntajeAplicado",
        "kpis_resumen": {
            "puntos_y_riesgo": {
                "puntos_positivos": total_positive.quantize(CENTAVO),
                "puntos_negativos": total_negative.quantize(CENTAVO),
                "saldo_neto": (total_positive + total_negative).quantize(CENTAVO),
                "socios_alerta_preventiva": total_alerts,
                "socios_riesgo_estatutario": total_risk,
            }
        },
        "balance_subcomisiones_y_categorias": ordered_rows,
    }
