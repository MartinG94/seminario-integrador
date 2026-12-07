"""Comando para analizar, aplicar y revertir reconciliación de puntajes legados (SCRUM-126)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ranking.reconciliation_service import LegacyReconciliationService


def _render_markdown(mode: str, payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Reporte de Reconciliación de Datos Legados (SCRUM-126)",
        "",
        f"- **Modo:** `{mode}`",
        f"- **Fecha UTC:** `{timezone.now().isoformat()}`",
    ]
    if "sha256_hash" in payload:
        lines.append(f"- **SHA-256 Análisis:** `{payload['sha256_hash']}`")
    if "analysis_sha256" in payload:
        lines.append(f"- **SHA-256 Análisis:** `{payload['analysis_sha256']}`")
    if "batch_id" in payload:
        lines.append(f"- **Batch ID:** `{payload['batch_id']}`")

    lines.append("")
    if "summary" in payload:
        summary = payload["summary"]
        lines.extend(
            [
                "## Resumen de Análisis",
                "",
                "| Métrica | Valor |",
                "|---|---:|",
                f"| Socios en padrón | {summary['total_socios_padron']} |",
                f"| Socios en libro mayor | {summary['total_ledger_socios']} |",
                f"| Filas en caché legado | {summary['total_cache_rows']} |",
                f"| Discrepancias detectadas | {summary['discrepancy_count']} |",
                f"| Filas faltantes en caché | {summary['missing_cache_count']} |",
                f"| Duplicados en caché | {summary['duplicate_cache_count']} |",
                f"| Duplicados en libro mayor | {summary['duplicate_ledger_count']} |",
                f"| Ajuste neto requerido | {summary['total_adjustment_net']} |",
                "",
            ]
        )

    if "applied_count" in payload:
        lines.extend(
            [
                "## Resultado de Aplicación",
                "",
                f"- **Ya aplicado previamente:** `{payload.get('already_applied', False)}`",
                f"- **Asientos insertados:** `{payload['applied_count']}`",
                "",
            ]
        )

    if "reverted_count" in payload:
        lines.extend(
            [
                "## Resultado de Reversión",
                "",
                f"- **Ya revertido previamente:** `{payload.get('already_rolled_back', False)}`",
                f"- **Contra-asientos emitidos:** `{payload['reverted_count']}`",
                "",
            ]
        )

    return "\n".join(lines)


class Command(BaseCommand):
    help = (
        "Analiza, reconcilia (idempotente, solo inserción) o revierte lotes de "
        "discrepancias entre el libro mayor (PuntajeAplicado) y el caché legado (PuntajeGeneral)."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Ejecuta solo el análisis sin modificar datos (modo por defecto).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Inserta ajustes faltantes en PuntajeAplicado para igualar el caché legado.",
        )
        parser.add_argument(
            "--rollback-batch",
            type=str,
            default=None,
            metavar="UUID",
            help="Emite contra-asientos compensatorios inmutables para el batch_id indicado.",
        )
        parser.add_argument(
            "--output-json",
            type=str,
            default=None,
            help="Ruta de salida opcional para guardar el reporte en formato JSON.",
        )
        parser.add_argument(
            "--output-md",
            type=str,
            default=None,
            help="Ruta de salida opcional para guardar el reporte en formato Markdown.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        apply_flag = bool(options.get("apply"))
        rollback_batch = options.get("rollback_batch")
        dry_run_flag = bool(options.get("dry_run"))

        if apply_flag and rollback_batch:
            raise CommandError("No se puede usar --apply y --rollback-batch simultáneamente.")
        if dry_run_flag and (apply_flag or rollback_batch):
            raise CommandError("No se puede combinar --dry-run con --apply o --rollback-batch.")

        try:
            if rollback_batch:
                mode = "rollback"
                result = LegacyReconciliationService.rollback(rollback_batch)
            elif apply_flag:
                mode = "apply"
                result = LegacyReconciliationService.apply()
            else:
                mode = "dry-run"
                result = LegacyReconciliationService.analyze()
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        output_json = options.get("output_json")
        if output_json:
            json_path = Path(output_json)
            json_path.parent.mkdir(parents=True, exist_ok=True)
            json_path.write_text(
                json.dumps(result, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        output_md = options.get("output_md")
        if output_md:
            md_path = Path(output_md)
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(_render_markdown(mode, result), encoding="utf-8")

        if mode == "dry-run":
            summary = result["summary"]
            self.stdout.write(
                self.style.SUCCESS(
                    f"[DRY-RUN] discrepancias={summary['discrepancy_count']}, "
                    f"faltantes_cache={summary['missing_cache_count']}, "
                    f"duplicados_cache={summary['duplicate_cache_count']}, "
                    f"duplicados_ledger={summary['duplicate_ledger_count']}, "
                    f"sha256={result['sha256_hash']}"
                )
            )
        elif mode == "apply":
            self.stdout.write(
                self.style.SUCCESS(
                    f"[APPLY] batch_id={result['batch_id']}, "
                    f"applied_count={result['applied_count']}, "
                    f"already_applied={result['already_applied']}"
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"[ROLLBACK] batch_id={result['batch_id']}, "
                    f"reverted_count={result['reverted_count']}, "
                    f"already_rolled_back={result['already_rolled_back']}"
                )
            )
