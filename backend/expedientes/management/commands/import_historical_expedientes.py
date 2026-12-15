"""Importa expedientes, resoluciones y solicitudes T01 históricos (2022-2026)."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from expedientes.models import (
    AsientoLibroMayor,
    CambioEstadoExpediente,
    DecisionCausalDescargo,
    DecisionCausalEnum,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    ExpedienteNumberSequence,
    Resolucion,
    SolicitudT01,
    TipoAsientoLibroMayorEnum,
    TipoDescargoEnum,
)
from expedientes.services.historical_parser import (
    HistoricalExpedienteRecord,
    infer_clasificacion_and_concepto,
    infer_descriptive_titulo,
    load_historical_dataset,
)
from expedientes.services.publication_service import calcular_hash_resolucion
from expedientes.services.warning_accumulation_service import WarningAccumulationService
from padron.models import Socio as PadronSocio
from padron.models import SocioEmail, SocioEstudio
from ranking.domain.ledger import GENESIS_HASH, calcular_hash_asiento
from ranking.models import PuntajeAplicado
from socios.models import Role, Socio, Subcomision

_SOLICITANTE_NRO_RE = re.compile(r"^\s*(\d{3,6})\b")
_HISTORICAL_YEARS = (2022, 2023, 2024, 2025, 2026)

# Orden estricto de hijos a padres para borrar expedientes emitidos y sus dependencias.
_RESET_DELETE_STATEMENTS: tuple[tuple[str, str], ...] = (
    (
        "expedientes_asiento_libro_mayor",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_enmienda_resolucion",
        "DELETE FROM {t} WHERE resolucion_anterior_id IN "
        "(SELECT id FROM expedientes_resolucion WHERE expediente_id IN ({ph})) "
        "OR resolucion_nueva_id IN "
        "(SELECT id FROM expedientes_resolucion WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_resolucion",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_valoracion_t03_antecedente",
        "DELETE FROM {t} WHERE expediente_antecedente_id IN ({ph}) "
        "OR valoracion_id IN "
        "(SELECT id FROM expedientes_valoracion_t03 WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_valoracion_t03",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_decision_causal",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_descargo_version_evidencias",
        "DELETE FROM {t} WHERE descargoversion_id IN "
        "(SELECT dv.id FROM expedientes_descargo_version dv "
        "INNER JOIN expedientes_descargo d ON d.id = dv.descargo_id "
        "WHERE d.expediente_id IN ({ph}))",
    ),
    (
        "expedientes_descargo_version",
        "DELETE FROM {t} WHERE descargo_id IN "
        "(SELECT id FROM expedientes_descargo WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_auditoria_descarga",
        "DELETE FROM {t} WHERE evidencia_id IN "
        "(SELECT id FROM expedientes_evidencia_descargo WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_evidencia_descargo",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_descargo",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_apelacion_t01",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_periodo_apelacion",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_adecuacion_t01",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_integrante_composicion",
        "DELETE FROM {t} WHERE composicion_id IN "
        "(SELECT id FROM expedientes_composicion_tribunal WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_composicion_tribunal",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_apartamiento_tribunal",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_designacion_ad_hoc",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_auditoria_consulta",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_cambio_estado",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_adjunto_solicitud_t01",
        "DELETE FROM {t} WHERE solicitud_id IN "
        "(SELECT id FROM expedientes_solicitudt01 WHERE expediente_id IN ({ph}))",
    ),
    (
        "expedientes_solicitudt01",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
    (
        "expedientes_expediente_socios",
        "DELETE FROM {t} WHERE expediente_id IN ({ph})",
    ),
)


def default_data_dir() -> Path:
    """Resuelve el directorio por defecto de expedientes históricos."""
    container_path = Path("/docs/analisis-proceso-actual/Expedientes Resoluciones Historico")
    if container_path.exists():
        return container_path
    return (
        Path(settings.BASE_DIR).parent
        / "docs"
        / "analisis-proceso-actual"
        / "Expedientes Resoluciones Historico"
    )


def _extract_solicitante_nro(t01_row: dict[str, str] | None) -> int | None:
    if not t01_row:
        return None
    raw = str(t01_row.get("Solicitante") or "").strip()
    match = _SOLICITANTE_NRO_RE.match(raw)
    return int(match.group(1)) if match else None


def _parse_decimal(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    text = str(raw).strip().replace(",", ".")
    if not text:
        return None
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except Exception:
        return None


def _build_motivo(record: HistoricalExpedienteRecord) -> str:
    parts: list[str] = []
    if record.t01_row:
        for col in ("Razón", "Motivo"):
            val = str(record.t01_row.get(col) or "").strip()
            if val and val not in parts:
                parts.append(val)
    considerando = (record.considerando or "").strip()
    if considerando and considerando not in parts:
        parts.append(considerando)
    if parts:
        return "\n".join(parts)
    return (record.lo_visto or "").strip() or f"Expediente histórico {record.numero_expediente}"


def _build_titulo(record: HistoricalExpedienteRecord) -> str:
    return infer_descriptive_titulo(record)


def _resolve_t01_action_and_points(
    record: HistoricalExpedienteRecord,
) -> tuple[str, Decimal, str]:
    t01 = record.t01_row or {}
    tipo_raw = str(t01.get("Tipo") or "").strip().lower()
    razon_raw = str(t01.get("Razón") or "").strip().lower()
    raw_score = _parse_decimal(t01.get("Puntuación"))
    parsed = record.parsed_resolution
    resolved_types = {e.tipo_medida for e in parsed.resolved_entries}

    if "expulsi" in tipo_raw or "expulsi" in razon_raw:
        return (
            SolicitudT01.TipoAccion.SANCTION,
            Decimal("0.00"),
            SolicitudT01.PuntajeEspecial.EXPULSION,
        )

    if (
        "LLAMADO_ATENCION" in resolved_types
        or "llamado" in tipo_raw
        or raw_score in (Decimal("-0.25"), Decimal("-0.33"))
    ):
        return (
            SolicitudT01.TipoAccion.SANCTION,
            Decimal("-0.25"),
            SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION,
        )

    if (
        "FELICITACION" in resolved_types
        or "felicitaci" in tipo_raw
        or raw_score in (Decimal("0.25"), Decimal("0.33"))
    ):
        return (
            SolicitudT01.TipoAccion.MERIT,
            Decimal("0.25"),
            SolicitudT01.PuntajeEspecial.FELICITACION,
        )

    is_merit = any(tok in tipo_raw for tok in ("prem", "mér", "merit", "felic"))
    candidate = raw_score if raw_score is not None else parsed.primary_puntos

    if candidate == Decimal("0.00"):
        if parsed.primary_puntos != Decimal("0.00"):
            candidate = parsed.primary_puntos
        elif is_merit:
            return (
                SolicitudT01.TipoAccion.MERIT,
                Decimal("0.25"),
                SolicitudT01.PuntajeEspecial.FELICITACION,
            )
        else:
            return (
                SolicitudT01.TipoAccion.SANCTION,
                Decimal("-0.25"),
                SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION,
            )

    if is_merit or (candidate > Decimal("0.00") and "sanc" not in tipo_raw):
        pts = abs(candidate)
        if pts in (Decimal("0.25"), Decimal("0.33")):
            return (
                SolicitudT01.TipoAccion.MERIT,
                Decimal("0.25"),
                SolicitudT01.PuntajeEspecial.FELICITACION,
            )
        return (SolicitudT01.TipoAccion.MERIT, pts, SolicitudT01.PuntajeEspecial.NINGUNO)

    pts = -abs(candidate)
    if pts in (Decimal("-0.25"), Decimal("-0.33")):
        return (
            SolicitudT01.TipoAccion.SANCTION,
            Decimal("-0.25"),
            SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION,
        )
    return (SolicitudT01.TipoAccion.SANCTION, pts, SolicitudT01.PuntajeEspecial.NINGUNO)


def _asiento_tipo_for_entry(tipo_medida: str) -> str:
    if tipo_medida == "LLAMADO_ATENCION":
        return TipoAsientoLibroMayorEnum.LLAMADO_ATENCION
    if tipo_medida == "FELICITACION":
        return TipoAsientoLibroMayorEnum.FELICITACION
    return TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS


class Command(BaseCommand):
    help = "Importa expedientes, resoluciones y T01 históricos desde JSON/CSV."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--data-dir",
            type=str,
            default=str(default_data_dir()),
            help="Directorio con expedientes.json y Registro - T01.csv.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina expedientes emitidos previos y renumera los en trámite.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simula la importación dentro de una transacción con rollback.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        data_dir = Path(options["data_dir"])
        if not (data_dir / "expedientes.json").exists():
            raise CommandError(f"No se encontró expedientes.json en {data_dir}")

        reset = bool(options["reset"])
        dry_run = bool(options["dry_run"])

        records = load_historical_dataset(data_dir)
        if not records:
            self.stdout.write("Sin registros históricos para importar.")
            return

        with transaction.atomic():
            socios_by_nro, fallback_socio, system_user = self._preload_and_sync_socios(records)

            renumbered_count = 0
            deleted_count = 0
            max_2026_historical = max(
                (r.seq_num for r in records if r.year == 2026),
                default=0,
            )

            if reset:
                deleted_count = self._reset_emitted_expedientes()
                renumbered_count = self._renumber_in_progress_expedientes(max_2026_historical)

            existing_numeros: set[str] = set()
            if not reset:
                existing_numeros = set(Expediente.objects.values_list("numero", flat=True))

            last_hash_by_socio = self._preload_ledger_hashes()

            created_count = 0
            skipped_count = 0
            t01_count = 0
            descargo_count = 0
            ledger_count = 0

            for record in sorted(records, key=lambda r: (r.issued_at, r.year, r.seq_num)):
                if record.numero_expediente in existing_numeros:
                    skipped_count += 1
                    continue

                stats = self._import_record(
                    record=record,
                    socios_by_nro=socios_by_nro,
                    fallback_socio=fallback_socio,
                    system_user=system_user,
                    last_hash_by_socio=last_hash_by_socio,
                )
                created_count += 1
                t01_count += stats["t01"]
                descargo_count += stats["descargos"]
                ledger_count += stats["asientos"]

            self._update_sequences(
                records=records,
                in_progress_count=renumbered_count,
                reset=reset,
            )

            if dry_run:
                transaction.set_rollback(True)

        mode = "DRY-RUN (rollback)" if dry_run else "APLICADO"
        self.stdout.write(
            self.style.SUCCESS(
                f"[{mode}] creados={created_count}, omitidos={skipped_count}, "
                f"eliminados={deleted_count}, renumerados={renumbered_count}, "
                f"t01={t01_count}, descargos={descargo_count}, asientos={ledger_count}."
            )
        )

    def _preload_and_sync_socios(
        self, records: list[HistoricalExpedienteRecord]
    ) -> tuple[dict[int, Socio], Socio, Any]:
        UserModel = get_user_model()

        needed_nros: set[int] = set()
        name_hints: dict[int, tuple[str, str]] = {}
        for rec in records:
            for entry in rec.parsed_resolution.resolved_entries:
                needed_nros.add(entry.nro_socio)
                name_hints.setdefault(entry.nro_socio, (entry.apellido, entry.nombre))
            for js in rec.parsed_resolution.justified_socios:
                needed_nros.add(js.nro_socio)
                name_hints.setdefault(js.nro_socio, (js.apellido, js.nombre))
            sol_nro = _extract_solicitante_nro(rec.t01_row)
            if sol_nro is not None:
                needed_nros.add(sol_nro)

        subcomisiones_by_name: dict[str, Subcomision] = {
            sc.name.strip().lower(): sc for sc in Subcomision.objects.all()
        }

        existing_socios = list(Socio.objects.select_related("user", "subcomision").all())
        socios_by_nro: dict[int, Socio] = {}
        socios_by_username: dict[str, Socio] = {}
        used_legajos: set[str] = set()
        used_emails: set[str] = set()

        for socio in existing_socios:
            used_legajos.add(socio.legajo)
            used_emails.add(socio.email.lower())
            if socio.numero_socio is not None:
                socios_by_nro[socio.numero_socio] = socio
            if socio.user_id and socio.user.username:
                socios_by_username[socio.user.username] = socio

        # Backfill numero_socio on existing Socio matching user.username == str(nroSocio)
        for nro in sorted(needed_nros):
            if nro in socios_by_nro:
                continue
            matched = socios_by_username.get(str(nro))
            if matched is not None and matched.numero_socio is None:
                matched.numero_socio = nro
                matched.save(update_fields=["numero_socio"])
                socios_by_nro[nro] = matched

        missing_nros = needed_nros - set(socios_by_nro.keys())
        padron_socios: dict[int, PadronSocio] = {}
        estudios_by_nro: dict[int, int] = {}
        emails_by_nro: dict[int, str] = {}

        if missing_nros:
            for ps in PadronSocio.objects.select_related("subcomision").filter(
                nroSocio__in=missing_nros
            ):
                padron_socios[ps.nroSocio] = ps
            for est in SocioEstudio.objects.filter(socio_id__in=missing_nros).order_by(
                "compositeKey"
            ):
                if est.socio_id not in estudios_by_nro and est.nroLegajo:
                    estudios_by_nro[est.socio_id] = est.nroLegajo
            for em in SocioEmail.objects.filter(socio_id__in=missing_nros).order_by(
                "-habilitado", "-comprobado", "compositeKey"
            ):
                if em.socio_id not in emails_by_nro and em.email and "@" in em.email:
                    emails_by_nro[em.socio_id] = em.email.strip()

        users_by_username: dict[str, Any] = {
            u.username: u
            for u in UserModel.objects.filter(
                username__in=[str(n) for n in missing_nros]
            )
        }

        for nro in sorted(missing_nros):
            ps = padron_socios.get(nro)
            hint_apellido, hint_nombre = name_hints.get(nro, (f"Socio{nro}", "Histórico"))
            first_name = ((ps.nombre if ps else hint_nombre) or "Histórico")[:100]
            last_name = ((ps.apellido if ps else hint_apellido) or f"Socio{nro}")[:100]
            social_year = max(1, min(6, int(ps.anoSocial or 1))) if ps else 1

            subcomision: Subcomision | None = None
            if ps and ps.subcomision_id:
                sub_name = (ps.subcomision.nombre or "").strip()
                if sub_name:
                    subcomision = subcomisiones_by_name.get(sub_name.lower())
                    if subcomision is None:
                        subcomision, _ = Subcomision.objects.get_or_create(name=sub_name)
                        subcomisiones_by_name[sub_name.lower()] = subcomision

            legajo = self._unique_legajo(nro, estudios_by_nro.get(nro), used_legajos)
            email = self._unique_email(nro, emails_by_nro.get(nro), used_emails)

            user = users_by_username.get(str(nro))
            if user is None:
                user = UserModel(
                    username=str(nro),
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    is_active=False,
                )
                user.set_unusable_password()
                user.save()
                users_by_username[str(nro)] = user

            socio = Socio.objects.create(
                user=user,
                legajo=legajo,
                numero_socio=nro,
                first_name=first_name,
                last_name=last_name,
                email=email,
                subcomision=subcomision,
                social_year=social_year,
                role=Role.SOCIO,
                is_enabled=False,
            )
            socios_by_nro[nro] = socio

        fallback_socio = (
            Socio.objects.filter(role=Role.TD).select_related("user").order_by("id").first()
            or Socio.objects.select_related("user").order_by("id").first()
        )
        if fallback_socio is None:
            fallback_socio = next(iter(socios_by_nro.values()))
        system_user = (
            UserModel.objects.filter(socio__role=Role.TD).order_by("id").first()
            or UserModel.objects.filter(is_superuser=True).order_by("id").first()
            or fallback_socio.user
        )
        return socios_by_nro, fallback_socio, system_user

    @staticmethod
    def _unique_legajo(nro: int, raw_legajo: int | None, used_legajos: set[str]) -> str:
        candidates = []
        if raw_legajo is not None and raw_legajo > 0:
            candidates.append(str(raw_legajo)[:20])
        candidates.append(f"HIST-{nro}")
        for cand in candidates:
            if cand not in used_legajos:
                used_legajos.add(cand)
                return cand
        suffix = 1
        while True:
            cand = f"HIST-{nro}-{suffix}"[:20]
            if cand not in used_legajos:
                used_legajos.add(cand)
                return cand
            suffix += 1

    @staticmethod
    def _unique_email(nro: int, raw_email: str | None, used_emails: set[str]) -> str:
        candidates = []
        if raw_email:
            candidates.append(raw_email[:150])
        candidates.append(f"socio{nro}@historico.aveit.local")
        for cand in candidates:
            if cand.lower() not in used_emails:
                used_emails.add(cand.lower())
                return cand
        suffix = 1
        while True:
            cand = f"socio{nro}+{suffix}@historico.aveit.local"
            if cand.lower() not in used_emails:
                used_emails.add(cand.lower())
                return cand
            suffix += 1

    @staticmethod
    def _reset_emitted_expedientes() -> int:
        emitted_ids = list(
            Expediente.objects.filter(estado=EstadoExpedienteEnum.EMITIDO).values_list(
                "id", flat=True
            )
        )
        existing_tables = set(connection.introspection.table_names())

        with connection.cursor() as cursor:
            if emitted_ids and "tribunal_asistente" in existing_tables:
                cols = {
                    col.name
                    for col in connection.introspection.get_table_description(
                        cursor, "tribunal_asistente"
                    )
                }
                placeholders = ", ".join(["%s"] * len(emitted_ids))
                if "apercibimiento_generado_id" in cols:
                    cursor.execute(
                        f"UPDATE tribunal_asistente SET apercibimiento_generado_id = NULL "
                        f"WHERE apercibimiento_generado_id IN ({placeholders})",
                        emitted_ids,
                    )
                if "expediente_generado_id" in cols:
                    cursor.execute(
                        f"UPDATE tribunal_asistente SET expediente_generado_id = NULL "
                        f"WHERE expediente_generado_id IN ({placeholders})",
                        emitted_ids,
                    )

            if emitted_ids:
                placeholders = ", ".join(["%s"] * len(emitted_ids))
                for table_name, sql_tpl in _RESET_DELETE_STATEMENTS:
                    if table_name not in existing_tables:
                        continue
                    quoted_table = connection.ops.quote_name(table_name)
                    sql = sql_tpl.format(t=quoted_table, ph=placeholders)
                    param_count = sql.count("%s")
                    cursor.execute(sql, emitted_ids * (param_count // len(emitted_ids)))

            for legacy_table in (
                "atencionFelicitacion",
                "tribunal_puntajeaplicado",
                "tribunal_t02",
                "tribunal_t03",
                "tribunal_sancion",
                "tribunal_enmendado",
                "tribunal_disposicion",
                "tribunal_expediente",
            ):
                if legacy_table in existing_tables:
                    cursor.execute(f"DELETE FROM {connection.ops.quote_name(legacy_table)}")

            if emitted_ids:
                placeholders = ", ".join(["%s"] * len(emitted_ids))
                cursor.execute(
                    f"DELETE FROM expedientes_expediente WHERE id IN ({placeholders})",
                    emitted_ids,
                )

        return len(emitted_ids)

    @staticmethod
    def _renumber_in_progress_expedientes(max_2026_historical: int) -> int:
        in_progress = list(
            Expediente.objects.exclude(estado=EstadoExpedienteEnum.EMITIDO).order_by(
                "created_at", "id"
            )
        )
        if not in_progress:
            return 0

        for exp in in_progress:
            tmp_num = f"TMP-INPROG-{exp.pk}"
            Expediente.objects.filter(pk=exp.pk).update(numero=tmp_num)
            SolicitudT01.objects.filter(expediente_id=exp.pk).update(numero_expediente=tmp_num)
            Resolucion.objects.filter(expediente_id=exp.pk).update(
                numero_expediente_snapshot=tmp_num
            )

        seq = max_2026_historical
        for exp in in_progress:
            seq += 1
            new_num = f"{seq}/2026"
            Expediente.objects.filter(pk=exp.pk).update(numero=new_num)
            SolicitudT01.objects.filter(expediente_id=exp.pk).update(numero_expediente=new_num)
            Resolucion.objects.filter(expediente_id=exp.pk).update(
                numero_expediente_snapshot=new_num
            )

        return len(in_progress)

    @staticmethod
    def _preload_ledger_hashes() -> dict[int, str]:
        hashes: dict[int, str] = {}
        for socio_id, hash_tx in AsientoLibroMayor.objects.order_by(
            "socio_id", "created_at", "id"
        ).values_list("socio_id", "hash_transaccion"):
            hashes[socio_id] = hash_tx
        return hashes

    def _import_record(
        self,
        *,
        record: HistoricalExpedienteRecord,
        socios_by_nro: dict[int, Socio],
        fallback_socio: Socio,
        system_user: Any,
        last_hash_by_socio: dict[int, str],
    ) -> dict[str, int]:
        parsed = record.parsed_resolution

        involved_socios: list[Socio] = []
        seen_socio_ids: set[int] = set()
        for entry in parsed.resolved_entries:
            socio = socios_by_nro[entry.nro_socio]
            if socio.pk not in seen_socio_ids:
                seen_socio_ids.add(socio.pk)
                involved_socios.append(socio)
        for js in parsed.justified_socios:
            socio = socios_by_nro[js.nro_socio]
            if socio.pk not in seen_socio_ids:
                seen_socio_ids.add(socio.pk)
                involved_socios.append(socio)

        primary_socio = involved_socios[0] if involved_socios else fallback_socio
        if not involved_socios:
            involved_socios = [primary_socio]

        solicitante_nro = _extract_solicitante_nro(record.t01_row)
        solicitante_socio = (
            socios_by_nro.get(solicitante_nro, fallback_socio)
            if solicitante_nro is not None
            else fallback_socio
        )
        solicitante_sub_name = (
            solicitante_socio.subcomision.name if solicitante_socio.subcomision else None
        )
        clasificacion, concepto = infer_clasificacion_and_concepto(
            t01_row=record.t01_row,
            solicitante_subcomision_name=solicitante_sub_name,
            considerando=record.considerando,
            lo_visto=record.lo_visto,
        )

        medidas = sorted({e.tipo_medida for e in parsed.resolved_entries if e.tipo_medida})
        primary_puntos = parsed.primary_puntos.quantize(Decimal("0.01"))
        if (
            abs(primary_puntos) == Decimal("0.33")
            or (
                primary_puntos == Decimal("0.00")
                and any(m in ("LLAMADO_ATENCION", "FELICITACION") for m in medidas)
            )
            or (
                parsed.resolved_entries
                and parsed.resolved_entries[0].tipo_medida in ("LLAMADO_ATENCION", "FELICITACION")
            )
        ):
            expediente_puntos = Decimal("0.00")
        else:
            expediente_puntos = primary_puntos

        exp = Expediente.objects.create(
            numero=record.numero_expediente,
            titulo=_build_titulo(record),
            socio=primary_socio,
            motivo=_build_motivo(record),
            puntos=expediente_puntos,
            estado=EstadoExpedienteEnum.EMITIDO,
            clasificacion=clasificacion,
            concepto=concepto,
        )
        exp.socios.add(*involved_socios)
        Expediente.objects.filter(pk=exp.pk).update(
            created_at=record.created_at,
            updated_at=record.issued_at,
        )

        t01_created = 0
        if record.t01_row is not None:
            tipo_accion, t01_puntos, puntaje_especial = _resolve_t01_action_and_points(record)
            reglamentos = [
                str(record.t01_row.get("Reglamento Respaldante") or "").strip()
            ]
            reglamentos = [r for r in reglamentos if r]
            t01 = SolicitudT01.objects.create(
                estado=SolicitudT01.Estado.ISSUED,
                solicitante=solicitante_socio,
                destinatario_socio_id=primary_socio.pk,
                destinatarios_socios_ids=[s.pk for s in involved_socios],
                tipo_accion=tipo_accion,
                clasificacion=clasificacion,
                titulo=_build_titulo(record),
                puntos=t01_puntos,
                puntaje_especial=puntaje_especial,
                motivo=str(record.t01_row.get("Motivo") or "").strip(),
                razon=str(record.t01_row.get("Razón") or "").strip(),
                reglamentos_respaldantes=reglamentos,
                numero_expediente=record.numero_expediente,
                expediente=exp,
                issued_at=record.issued_at,
            )
            SolicitudT01.objects.filter(pk=t01.pk).update(
                created_at=record.created_at,
                updated_at=record.issued_at,
            )
            t01_created = 1

        resolucion = Resolucion(
            expediente=exp,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=record.numero_expediente,
            vistos=record.lo_visto,
            considerandos=record.considerando,
            articulos_resolutivos=record.se_resuelve,
            puntos_finales=expediente_puntos,
            medidas=medidas,
            created_by=system_user,
            issued_by=system_user,
            issued_at=record.issued_at,
        )
        resolucion.contenido_hash = calcular_hash_resolucion(resolucion)
        resolucion.save()
        Resolucion.objects.filter(pk=resolucion.pk).update(
            created_at=record.created_at,
            updated_at=record.issued_at,
        )

        cambio = CambioEstadoExpediente.objects.create(
            expediente=exp,
            estado_anterior=EstadoExpedienteEnum.CREADO,
            estado_nuevo=EstadoExpedienteEnum.EMITIDO,
            actor="IMPORTADOR_HISTORICO",
            motivo=f"Importación histórica de resolución {record.numero_expediente}.",
        )
        CambioEstadoExpediente.objects.filter(pk=cambio.pk).update(fecha_hora=record.issued_at)

        descargo_created = 0
        seen_justified: set[int] = set()
        for js in parsed.justified_socios:
            socio = socios_by_nro[js.nro_socio]
            if socio.pk in seen_justified:
                continue
            seen_justified.add(socio.pk)
            descargo = DescargoExpediente.objects.create(
                expediente=exp,
                socio=socio,
                tipo=TipoDescargoEnum.T02_CERTIFICADO,
                causal="Justificativo válido (Resolución histórica)",
                es_vigente=True,
            )
            DescargoExpediente.objects.filter(pk=descargo.pk).update(
                presentado_at=record.created_at
            )
            DecisionCausalDescargo.objects.create(
                expediente=exp,
                descargo=descargo,
                version=1,
                decision=DecisionCausalEnum.ACCEPTED,
                regla_sugerida=DecisionCausalEnum.ACCEPTED,
                se_aparta_de_regla=False,
                fundamento="Justificativo aceptado en resolución histórica.",
                descargo_snapshot={
                    "tipo": TipoDescargoEnum.T02_CERTIFICADO,
                    "causal": descargo.causal,
                },
                autor=system_user,
                autor_legajo=getattr(getattr(system_user, "socio", None), "legajo", "SISTEMA"),
                autor_rol=Role.TD,
                created_at=record.issued_at,
            )
            descargo_created += 1

        asientos_created = 0
        seen_asiento_keys: set[tuple[int, str]] = set()
        aggregated_direct_entries: dict[tuple[int, str], Decimal] = {}

        for entry in parsed.resolved_entries:
            if entry.tipo_medida in ("LLAMADO_ATENCION", "FELICITACION"):
                nro_socio = entry.nro_socio
                socio = socios_by_nro[nro_socio]
                es_llamado = entry.tipo_medida == "LLAMADO_ATENCION"
                contador_resultante, puntaje_aplicado_id, puntos_aplicados = (
                    WarningAccumulationService.apply_confirmed_measure(
                        socio=socio,
                        es_llamado=es_llamado,
                        expediente_id=exp.pk,
                        nro_socio=nro_socio,
                        actor="IMPORTADOR_HISTORICO",
                    )
                )
                if puntaje_aplicado_id is not None:
                    tipo_asiento = (
                        TipoAsientoLibroMayorEnum.CONSOLIDACION_LLAMADOS
                        if es_llamado
                        else TipoAsientoLibroMayorEnum.CONSOLIDACION_FELICITACIONES
                    )
                    puntos_asiento = puntos_aplicados
                else:
                    tipo_asiento = (
                        TipoAsientoLibroMayorEnum.LLAMADO_ATENCION
                        if es_llamado
                        else TipoAsientoLibroMayorEnum.FELICITACION
                    )
                    puntos_asiento = Decimal("0.00")

                asiento_key = (socio.pk, tipo_asiento)
                if asiento_key not in seen_asiento_keys:
                    seen_asiento_keys.add(asiento_key)
                    hash_anterior = last_hash_by_socio.get(socio.pk, GENESIS_HASH)
                    hash_tx = calcular_hash_asiento(
                        hash_anterior,
                        resolucion_id=resolucion.pk,
                        expediente_id=exp.pk,
                        socio_id=socio.pk,
                        tipo=tipo_asiento,
                        puntos=puntos_asiento,
                        contador_resultante=contador_resultante,
                        nro_socio=nro_socio,
                        puntaje_aplicado_id=puntaje_aplicado_id,
                        autor_id=system_user.pk,
                        created_at=record.issued_at,
                    )
                    AsientoLibroMayor.objects.create(
                        resolucion=resolucion,
                        expediente=exp,
                        socio=socio,
                        nro_socio=nro_socio,
                        tipo=tipo_asiento,
                        puntos=puntos_asiento,
                        contador_resultante=contador_resultante,
                        puntaje_aplicado_id=puntaje_aplicado_id,
                        autor=system_user,
                        hash_anterior=hash_anterior,
                        hash_transaccion=hash_tx,
                        created_at=record.issued_at,
                    )
                    last_hash_by_socio[socio.pk] = hash_tx
                    asientos_created += 1
            else:
                monto = Decimal(entry.puntos).quantize(Decimal("0.01"))
                if monto == Decimal("0.00"):
                    continue
                tipo_asiento = _asiento_tipo_for_entry(entry.tipo_medida)
                key = (entry.nro_socio, tipo_asiento)
                aggregated_direct_entries[key] = (
                    aggregated_direct_entries.get(key, Decimal("0.00")) + monto
                )

        for (nro_socio, tipo_asiento), total_puntos in aggregated_direct_entries.items():
            total_puntos = total_puntos.quantize(Decimal("0.01"))
            if total_puntos == Decimal("0.00"):
                continue
            socio = socios_by_nro[nro_socio]
            asiento_key = (socio.pk, tipo_asiento)
            if asiento_key in seen_asiento_keys:
                continue
            seen_asiento_keys.add(asiento_key)
            movimiento = PuntajeAplicado.registrar_movimiento(
                nro_socio=nro_socio,
                puntos=total_puntos,
                expediente_id=exp.pk,
            )
            hash_anterior = last_hash_by_socio.get(socio.pk, GENESIS_HASH)
            hash_tx = calcular_hash_asiento(
                hash_anterior,
                resolucion_id=resolucion.pk,
                expediente_id=exp.pk,
                socio_id=socio.pk,
                tipo=tipo_asiento,
                puntos=total_puntos,
                contador_resultante=None,
                nro_socio=nro_socio,
                puntaje_aplicado_id=movimiento.pk,
                autor_id=system_user.pk,
                created_at=record.issued_at,
            )
            AsientoLibroMayor.objects.create(
                resolucion=resolucion,
                expediente=exp,
                socio=socio,
                nro_socio=nro_socio,
                tipo=tipo_asiento,
                puntos=total_puntos,
                contador_resultante=None,
                puntaje_aplicado_id=movimiento.pk,
                autor=system_user,
                hash_anterior=hash_anterior,
                hash_transaccion=hash_tx,
                created_at=record.issued_at,
            )
            last_hash_by_socio[socio.pk] = hash_tx
            asientos_created += 1

        return {
            "t01": t01_created,
            "descargos": descargo_created,
            "asientos": asientos_created,
        }

    @staticmethod
    def _update_sequences(
        *,
        records: list[HistoricalExpedienteRecord],
        in_progress_count: int,
        reset: bool,
    ) -> None:
        max_by_year: dict[int, int] = {y: 0 for y in _HISTORICAL_YEARS}
        for rec in records:
            if rec.year in max_by_year and rec.seq_num > max_by_year[rec.year]:
                max_by_year[rec.year] = rec.seq_num

        if reset:
            max_by_year[2026] += in_progress_count
        else:
            for seq_obj in ExpedienteNumberSequence.objects.filter(year__in=_HISTORICAL_YEARS):
                if seq_obj.last_value > max_by_year[seq_obj.year]:
                    max_by_year[seq_obj.year] = seq_obj.last_value

        for year in _HISTORICAL_YEARS:
            ExpedienteNumberSequence.objects.update_or_create(
                year=year,
                defaults={"last_value": max_by_year[year]},
            )
