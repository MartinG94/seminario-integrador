"""Pruebas unitarias e integración para reconciliación de datos legados (SCRUM-126)."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Sum

from core.models import SystemParameterChange
from padron.models import Socio as LegacySocio
from ranking.models import PuntajeAplicado, PuntajeGeneral
from ranking.reconciliation_service import LegacyReconciliationService
from tests.legacy_schema import create_legacy_record

pytestmark = pytest.mark.django_db


def _seed_legacy_socio(
    nro_socio: int, apellido: str = "Socio", nombre: str = "Test"
) -> LegacySocio:
    return create_legacy_record(
        LegacySocio,
        nroSocio=nro_socio,
        apellido=apellido,
        nombre=nombre,
        anoSocial=3,
    )


class TestLegacyReconciliationService:
    def test_analyze_detects_discrepancies_missing_cache_duplicates_and_hash(self):
        s1 = _seed_legacy_socio(91001, "Uno")
        s2 = _seed_legacy_socio(91002, "Dos")
        _seed_legacy_socio(91003, "Tres")  # sin cache ni movimientos

        # s1: cache 10.00, ledger 4.00 => ajuste +6.00
        create_legacy_record(PuntajeGeneral, socio_id=s1.nroSocio, puntos=Decimal("10.00"))
        PuntajeAplicado.registrar_movimiento(
            nro_socio=s1.nroSocio, puntos=Decimal("4.00"), expediente_id=101
        )

        # s2: cache -2.00, ledger 0.00 (con duplicado en expediente 102) => ajuste -2.00
        create_legacy_record(PuntajeGeneral, socio_id=s2.nroSocio, puntos=Decimal("-2.00"))
        PuntajeAplicado.registrar_movimiento(
            nro_socio=s2.nroSocio, puntos=Decimal("1.00"), expediente_id=102
        )
        PuntajeAplicado.registrar_movimiento(
            nro_socio=s2.nroSocio, puntos=Decimal("1.00"), expediente_id=102
        )
        # s2 ledger ahora suma 2.00, cache -2.00 => ajuste -4.00

        analysis_1 = LegacyReconciliationService.analyze()
        analysis_2 = LegacyReconciliationService.analyze()

        assert analysis_1["sha256_hash"] == analysis_2["sha256_hash"]
        assert len(analysis_1["sha256_hash"]) == 64

        disc_by_socio = {d["nro_socio"]: d for d in analysis_1["discrepancies"]}
        assert disc_by_socio[91001]["adjustment"] == "6.00"
        assert disc_by_socio[91002]["adjustment"] == "-4.00"

        missing_ids = {m["nro_socio"] for m in analysis_1["missing_cache_rows"]}
        assert 91003 in missing_ids

        ledger_dups = analysis_1["duplicates"]["ledger_duplicates"]
        assert any(
            d["nro_socio"] == 91002 and d["expediente_id"] == 102 and d["count"] == 2
            for d in ledger_dups
        )

    def test_apply_is_idempotent_and_append_only(self):
        s1 = _seed_legacy_socio(91011, "Uno")
        s2 = _seed_legacy_socio(91012, "Dos")
        create_legacy_record(PuntajeGeneral, socio_id=s1.nroSocio, puntos=Decimal("5.50"))
        create_legacy_record(PuntajeGeneral, socio_id=s2.nroSocio, puntos=Decimal("-3.00"))
        orig = PuntajeAplicado.registrar_movimiento(
            nro_socio=s1.nroSocio, puntos=Decimal("2.00"), expediente_id=201
        )
        initial_count = PuntajeAplicado.objects.count()

        batch_id = str(uuid.uuid4())
        res1 = LegacyReconciliationService.apply(batch_id=batch_id)
        assert res1["already_applied"] is False
        assert res1["applied_count"] == 2
        assert PuntajeAplicado.objects.count() == initial_count + 2

        # El asiento original permanece intacto (cero UPDATE/DELETE)
        orig.refresh_from_db()
        assert orig.puntajeAplicado == Decimal("2.00")

        # La suma del libro mayor coincide exactamente con el caché legado
        sum_s1 = PuntajeAplicado.objects.filter(socio_id=s1.nroSocio).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        sum_s2 = PuntajeAplicado.objects.filter(socio_id=s2.nroSocio).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert sum_s1 == Decimal("5.50")
        assert sum_s2 == Decimal("-3.00")

        # Auditoría registrada en SystemParameterChange
        audit = SystemParameterChange.objects.get(key=f"reconcile:{batch_id}")
        assert audit.value["applied_count"] == 2
        assert len(audit.value["entries"]) == 2

        # Idempotencia por mismo batch_id
        res2 = LegacyReconciliationService.apply(batch_id=batch_id)
        assert res2["already_applied"] is True
        assert res2["applied_count"] == 0
        assert PuntajeAplicado.objects.count() == initial_count + 2

        # Idempotencia en una nueva ejecución sin batch_id (0 discrepancias)
        res3 = LegacyReconciliationService.apply()
        assert res3["already_applied"] is False
        assert res3["applied_count"] == 0
        assert PuntajeAplicado.objects.count() == initial_count + 2

    def test_rollback_emits_compensating_entries_without_deleting(self):
        s1 = _seed_legacy_socio(91021, "Reversible")
        create_legacy_record(PuntajeGeneral, socio_id=s1.nroSocio, puntos=Decimal("7.50"))
        PuntajeAplicado.registrar_movimiento(
            nro_socio=s1.nroSocio, puntos=Decimal("1.50"), expediente_id=301
        )

        apply_res = LegacyReconciliationService.apply()
        batch_id = apply_res["batch_id"]
        count_after_apply = PuntajeAplicado.objects.count()

        rb_res = LegacyReconciliationService.rollback(batch_id)
        assert rb_res["already_rolled_back"] is False
        assert rb_res["reverted_count"] == 1
        assert rb_res["entries"][0]["monto"] == "-6.00"
        # Cero DELETE: solo se agrega el contra-asiento
        assert PuntajeAplicado.objects.count() == count_after_apply + 1

        # Saldo vuelve al valor previo a la reconciliación
        sum_s1 = PuntajeAplicado.objects.filter(socio_id=s1.nroSocio).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert sum_s1 == Decimal("1.50")

        # Rollback repetido es idempotente
        rb_res_2 = LegacyReconciliationService.rollback(batch_id)
        assert rb_res_2["already_rolled_back"] is True
        assert rb_res_2["reverted_count"] == 0
        assert PuntajeAplicado.objects.count() == count_after_apply + 1

    def test_rollback_unknown_batch_raises(self):
        with pytest.raises(ValueError, match="no encontrado"):
            LegacyReconciliationService.rollback(str(uuid.uuid4()))


class TestReconcileLegacyDataCommand:
    def test_dry_run_default_and_outputs(self, tmp_path):
        s1 = _seed_legacy_socio(91031, "CmdDry")
        create_legacy_record(PuntajeGeneral, socio_id=s1.nroSocio, puntos=Decimal("4.00"))
        count_before = PuntajeAplicado.objects.count()

        json_out = tmp_path / "report.json"
        md_out = tmp_path / "report.md"
        stdout = StringIO()

        call_command(
            "reconcile_legacy_data",
            output_json=str(json_out),
            output_md=str(md_out),
            stdout=stdout,
        )

        assert "[DRY-RUN]" in stdout.getvalue()
        assert PuntajeAplicado.objects.count() == count_before

        parsed = json.loads(json_out.read_text(encoding="utf-8"))
        assert parsed["summary"]["discrepancy_count"] >= 1
        assert len(parsed["sha256_hash"]) == 64

        md_text = md_out.read_text(encoding="utf-8")
        assert "Reporte de Reconciliación de Datos Legados" in md_text
        assert parsed["sha256_hash"] in md_text

    def test_apply_and_rollback_command_flow(self, tmp_path):
        s1 = _seed_legacy_socio(91041, "CmdApply")
        create_legacy_record(PuntajeGeneral, socio_id=s1.nroSocio, puntos=Decimal("9.00"))

        apply_json = tmp_path / "apply.json"
        call_command("reconcile_legacy_data", "--apply", output_json=str(apply_json))
        apply_data = json.loads(apply_json.read_text(encoding="utf-8"))
        batch_id = apply_data["batch_id"]
        assert apply_data["applied_count"] >= 1

        sum_after_apply = PuntajeAplicado.objects.filter(socio_id=s1.nroSocio).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert sum_after_apply == Decimal("9.00")

        rb_md = tmp_path / "rollback.md"
        call_command(
            "reconcile_legacy_data",
            "--rollback-batch",
            batch_id,
            output_md=str(rb_md),
        )
        assert "Resultado de Reversión" in rb_md.read_text(encoding="utf-8")

        sum_after_rb = PuntajeAplicado.objects.filter(socio_id=s1.nroSocio).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert sum_after_rb == Decimal("0.00")

    def test_mutually_exclusive_flags_raise_command_error(self):
        with pytest.raises(CommandError):
            call_command(
                "reconcile_legacy_data",
                "--apply",
                "--rollback-batch",
                str(uuid.uuid4()),
            )
