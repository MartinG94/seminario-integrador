from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from expedientes.services import balance_report_service as service
from ranking.domain.ledger import GENESIS_HASH, calcular_hash_asiento
from socios.models import SocialCategory


@pytest.mark.django_db
def test_balance_uses_cutoff_cumulative_ledger_and_current_roster(make_socio, monkeypatch):
    member = make_socio(legajo="balance-report-1", social_year=2, numero_socio=96001)
    cutoff = timezone.make_aware(datetime(2026, 6, 30, 23, 59, 59))
    later = timezone.make_aware(datetime(2026, 7, 1, 0, 0, 1))
    monkeypatch.setattr(
        service,
        "_validate_ledger_reconciliation",
        lambda: [
            {"socio_id": member.pk, "puntos": Decimal("-2.00"), "created_at": cutoff},
            {"socio_id": member.pk, "puntos": Decimal("0.50"), "created_at": cutoff},
            {"socio_id": member.pk, "puntos": Decimal("9.00"), "created_at": later},
        ],
    )

    report = service.build_balance_report(
        year=2026,
        cuatrimestre=1,
        generated_at=timezone.make_aware(datetime(2026, 7, 2, 12)),
    )

    assert report["filtros_aplicados"] == {
        "anio": 2026,
        "cuatrimestre": "1",
        "fecha_desde": "2026-03-01",
        "fecha_hasta": "2026-06-30",
    }
    assert report["kpis_resumen"]["puntos_y_riesgo"]["saldo_neto"] == Decimal("-1.50")
    row = report["balance_subcomisiones_y_categorias"][0]
    assert row["desglose_categorias"]["pasivo"]["total_socios"] == 1
    assert row["desglose_categorias"]["pasivo"]["saldo_neto"] == Decimal("-1.50")
    assert row["desglose_categorias"]["activo"]["total_socios"] == 0
    assert report["agrupacion_vigente_al"] == "2026-07-02"
    assert member.category == SocialCategory.PASSIVE


@pytest.mark.django_db
def test_balance_rejects_unreconciled_historical_ledger(monkeypatch):
    def fail_closed():
        raise service.BalanceLedgerNotReconciledError(
            missing=1, duplicated=0, mismatched=0, orphaned=0
        )

    monkeypatch.setattr(service, "_validate_ledger_reconciliation", fail_closed)

    with pytest.raises(service.BalanceLedgerNotReconciledError) as error:
        service.build_balance_report(year=2026, cuatrimestre=1)

    assert error.value.missing == 1


@pytest.mark.parametrize(
    ("year", "quarter", "start", "end"),
    [
        (2026, 1, "2026-03-01", "2026-06-30"),
        (2026, 2, "2026-08-01", "2026-11-30"),
    ],
)
def test_balance_period_uses_institutional_quadrimesters(year, quarter, start, end):
    period = service.resolve_balance_period(year, quarter)

    assert period.start_date.isoformat() == start
    assert period.end_date.isoformat() == end


def test_balance_period_rejects_unsupported_quarter():
    with pytest.raises(service.BalancePeriodError):
        service.resolve_balance_period(2026, 3)


def test_reconciliation_accepts_matching_ledger_entry_and_hash(monkeypatch):
    created_at = timezone.make_aware(datetime(2026, 4, 3, 12))
    entry = {
        "id": 1,
        "resolucion_id": 2,
        "expediente_id": 3,
        "socio_id": 4,
        "nro_socio": 96004,
        "tipo": "PUNTOS_DIRECTOS",
        "puntos": Decimal("-1.00"),
        "contador_resultante": None,
        "puntaje_aplicado_id": 5,
        "autor_id": None,
        "hash_anterior": GENESIS_HASH,
        "created_at": created_at,
    }
    entry["hash_transaccion"] = calcular_hash_asiento(
        GENESIS_HASH,
        resolucion_id=entry["resolucion_id"],
        expediente_id=entry["expediente_id"],
        socio_id=entry["socio_id"],
        tipo=entry["tipo"],
        puntos=entry["puntos"],
        contador_resultante=entry["contador_resultante"],
        nro_socio=entry["nro_socio"],
        puntaje_aplicado_id=entry["puntaje_aplicado_id"],
        autor_id=entry["autor_id"],
        created_at=entry["created_at"],
    )
    monkeypatch.setattr(
        service.PuntajeAplicado.objects,
        "values_list",
        lambda *fields: [(5, 96004, Decimal("-1.00"))],
    )
    monkeypatch.setattr(
        service.AsientoLibroMayor.objects,
        "order_by",
        lambda *fields: SimpleNamespace(values=lambda *keys: [entry]),
    )

    assert service._validate_ledger_reconciliation() == [entry]


def test_reconciliation_rejects_legacy_movement_without_ledger_entry(monkeypatch):
    monkeypatch.setattr(
        service.PuntajeAplicado.objects,
        "values_list",
        lambda *fields: [(5, 96004, Decimal("-1.00"))],
    )
    monkeypatch.setattr(
        service.AsientoLibroMayor.objects,
        "order_by",
        lambda *fields: SimpleNamespace(values=lambda *keys: []),
    )

    with pytest.raises(service.BalanceLedgerNotReconciledError) as error:
        service._validate_ledger_reconciliation()

    assert error.value.missing == 1
