"""Servicio de reconciliación idempotente entre el libro mayor y el caché legado (SCRUM-126)."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from core.models import SystemParameterChange
from padron.models import Socio as LegacySocio
from ranking.models import PuntajeAplicado, PuntajeGeneral

PRECISION = Decimal("0.01")


def _quantize(value: Decimal | str | int | float | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(PRECISION)


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class LegacyReconciliationService:
    """Analiza, reconcilia y revierte ajustes entre `PuntajeAplicado` y `PuntajeGeneral`.

    Cumple estrictamente la Regla Innegociable 3: cero `UPDATE` y cero `DELETE`
    sobre `PuntajeAplicado`; todo ajuste o reversión se registra como un nuevo
    asiento mediante `PuntajeAplicado.registrar_movimiento`.
    """

    @staticmethod
    def analyze() -> dict[str, Any]:
        """Compara el saldo del libro mayor (`PuntajeAplicado`) vs caché (`PuntajeGeneral`)."""
        padron_ids = set(LegacySocio.objects.values_list("nroSocio", flat=True))

        ledger_rows = PuntajeAplicado.objects.values("socio_id").annotate(
            total=Sum("puntajeAplicado"),
            movimientos=Count("idPuntajeAplicado"),
        )
        ledger_map: dict[int, Decimal] = {
            int(row["socio_id"]): _quantize(row["total"]) for row in ledger_rows
        }

        cache_rows = list(
            PuntajeGeneral.objects.order_by("idPuntajeGeneral").values(
                "idPuntajeGeneral", "socio_id", "puntos"
            )
        )
        cache_grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for row in cache_rows:
            cache_grouped[int(row["socio_id"])].append(row)

        cache_map: dict[int, Decimal] = {}
        cache_duplicates: list[dict[str, Any]] = []
        for socio_id in sorted(cache_grouped):
            rows = cache_grouped[socio_id]
            cache_map[socio_id] = _quantize(rows[0]["puntos"])
            if len(rows) > 1:
                cache_duplicates.append(
                    {
                        "nro_socio": socio_id,
                        "count": len(rows),
                        "ids": [int(r["idPuntajeGeneral"]) for r in rows],
                    }
                )

        ledger_duplicate_rows = (
            PuntajeAplicado.objects.filter(expediente_id__isnull=False)
            .values("socio_id", "expediente_id", "puntajeAplicado")
            .annotate(cnt=Count("idPuntajeAplicado"))
            .filter(cnt__gt=1)
            .order_by("socio_id", "expediente_id")
        )
        ledger_duplicates = [
            {
                "nro_socio": int(row["socio_id"]),
                "expediente_id": int(row["expediente_id"]),
                "puntajeAplicado": f"{_quantize(row['puntajeAplicado']):.2f}",
                "count": int(row["cnt"]),
            }
            for row in ledger_duplicate_rows
        ]

        all_socio_ids = sorted(padron_ids | set(ledger_map.keys()) | set(cache_map.keys()))

        discrepancies: list[dict[str, Any]] = []
        missing_cache_rows: list[dict[str, Any]] = []
        total_adjustment_net = Decimal("0.00")

        for nro_socio in all_socio_ids:
            in_padron = nro_socio in padron_ids
            ledger_sum = ledger_map.get(nro_socio, Decimal("0.00"))
            cache_puntos = cache_map.get(nro_socio)

            if cache_puntos is None:
                if in_padron or nro_socio in ledger_map:
                    missing_cache_rows.append(
                        {
                            "nro_socio": nro_socio,
                            "in_padron": in_padron,
                            "ledger_sum": f"{ledger_sum:.2f}",
                        }
                    )
                continue

            diff = (cache_puntos - ledger_sum).quantize(PRECISION)
            if diff != Decimal("0.00"):
                total_adjustment_net = (total_adjustment_net + diff).quantize(PRECISION)
                discrepancies.append(
                    {
                        "nro_socio": nro_socio,
                        "in_padron": in_padron,
                        "ledger_sum": f"{ledger_sum:.2f}",
                        "cache_puntos": f"{cache_puntos:.2f}",
                        "adjustment": f"{diff:.2f}",
                    }
                )

        summary = {
            "total_socios_padron": len(padron_ids),
            "total_ledger_socios": len(ledger_map),
            "total_cache_rows": len(cache_rows),
            "discrepancy_count": len(discrepancies),
            "missing_cache_count": len(missing_cache_rows),
            "duplicate_cache_count": len(cache_duplicates),
            "duplicate_ledger_count": len(ledger_duplicates),
            "total_adjustment_net": f"{total_adjustment_net:.2f}",
        }
        duplicates = {
            "cache_duplicates": cache_duplicates,
            "ledger_duplicates": ledger_duplicates,
        }
        sha256_hash = _canonical_sha256(
            {
                "summary": summary,
                "discrepancies": discrepancies,
                "missing_cache_rows": missing_cache_rows,
                "duplicates": duplicates,
            }
        )

        return {
            "summary": summary,
            "discrepancies": discrepancies,
            "missing_cache_rows": missing_cache_rows,
            "duplicates": duplicates,
            "sha256_hash": sha256_hash,
        }

    @classmethod
    def apply(
        cls,
        batch_id: str | uuid.UUID | None = None,
        *,
        author: Any = None,
    ) -> dict[str, Any]:
        """Inserta ajustes faltantes en `PuntajeAplicado` (idempotente, cero UPDATE/DELETE)."""
        batch_uuid = str(uuid.UUID(str(batch_id))) if batch_id is not None else str(uuid.uuid4())
        batch_key = f"reconcile:{batch_uuid}"

        existing = SystemParameterChange.objects.filter(key=batch_key).order_by("-id").first()
        if existing is not None:
            return {
                "batch_id": batch_uuid,
                "already_applied": True,
                "applied_count": 0,
                "entries": [],
                "skipped_orphans": [],
                "analysis_sha256": existing.value.get("analysis_sha256", ""),
            }

        with transaction.atomic():
            analysis = cls.analyze()
            entries: list[dict[str, Any]] = []
            skipped_orphans: list[dict[str, Any]] = []

            for disc in analysis["discrepancies"]:
                if not disc["in_padron"]:
                    skipped_orphans.append(disc)
                    continue
                monto = _quantize(disc["adjustment"])
                movimiento = PuntajeAplicado.registrar_movimiento(
                    nro_socio=disc["nro_socio"],
                    puntos=monto,
                    expediente_id=None,
                )
                entries.append(
                    {
                        "nro_socio": disc["nro_socio"],
                        "monto": f"{monto:.2f}",
                        "puntaje_aplicado_id": movimiento.idPuntajeAplicado,
                    }
                )

            audit_payload = {
                "batch_id": batch_uuid,
                "applied_at": timezone.now().isoformat(),
                "analysis_sha256": analysis["sha256_hash"],
                "applied_count": len(entries),
                "entries": entries,
                "skipped_orphans": skipped_orphans,
            }
            SystemParameterChange.objects.create(
                key=batch_key,
                value=audit_payload,
                previous_value=None,
                author=author,
            )

        return {
            "batch_id": batch_uuid,
            "already_applied": False,
            "applied_count": len(entries),
            "entries": entries,
            "skipped_orphans": skipped_orphans,
            "analysis_sha256": analysis["sha256_hash"],
        }

    @classmethod
    def rollback(
        cls,
        batch_id: str | uuid.UUID,
        *,
        author: Any = None,
    ) -> dict[str, Any]:
        """Emite contra-asientos compensatorios (-monto) sin eliminar filas de `PuntajeAplicado`."""
        batch_uuid = str(uuid.UUID(str(batch_id)))
        batch_key = f"reconcile:{batch_uuid}"
        rollback_key = f"reconcile_rb:{batch_uuid}"

        batch_record = SystemParameterChange.objects.filter(key=batch_key).order_by("-id").first()
        if batch_record is None:
            raise ValueError(f"Lote de reconciliación no encontrado: {batch_uuid}")

        existing_rb = SystemParameterChange.objects.filter(key=rollback_key).order_by("-id").first()
        if existing_rb is not None:
            return {
                "batch_id": batch_uuid,
                "already_rolled_back": True,
                "reverted_count": 0,
                "entries": [],
            }

        with transaction.atomic():
            reverted_entries: list[dict[str, Any]] = []
            for entry in batch_record.value.get("entries", []):
                counter_monto = -_quantize(entry["monto"])
                movimiento = PuntajeAplicado.registrar_movimiento(
                    nro_socio=int(entry["nro_socio"]),
                    puntos=counter_monto,
                    expediente_id=None,
                )
                reverted_entries.append(
                    {
                        "nro_socio": int(entry["nro_socio"]),
                        "monto": f"{counter_monto:.2f}",
                        "puntaje_aplicado_id": movimiento.idPuntajeAplicado,
                        "reverts_puntaje_aplicado_id": entry["puntaje_aplicado_id"],
                    }
                )

            SystemParameterChange.objects.create(
                key=rollback_key,
                value={
                    "batch_id": batch_uuid,
                    "rolled_back_at": timezone.now().isoformat(),
                    "reverted_count": len(reverted_entries),
                    "entries": reverted_entries,
                },
                previous_value=batch_record.value,
                author=author,
            )

        return {
            "batch_id": batch_uuid,
            "already_rolled_back": False,
            "reverted_count": len(reverted_entries),
            "entries": reverted_entries,
        }
