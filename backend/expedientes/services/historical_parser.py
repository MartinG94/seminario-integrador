"""Pure parser and deterministic metadata builder for historical expedientes (2022-2026).

This module contains no database queries or Django ORM dependencies so it can be
tested and reused as a pure transformation layer before persistence.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

CORDOBA_TZ = ZoneInfo("America/Argentina/Cordoba")

VALID_CLASIFICACIONES: frozenset[str] = frozenset(
    {
        "CD",
        "RRHH",
        "PRENSA",
        "OYE",
        "GSA",
        "RII",
        "COMPUTOS",
        "TD",
        "CR",
        "MANTENIMIENTO",
        "RC",
        "GVP",
        "GENERAL",
    }
)

VALID_CONCEPTOS: frozenset[str] = frozenset(
    {
        "CD",
        "TD",
        "GSA",
        "GVP",
        "COMP",
        "RRHH",
        "RRII",
        "PRENSA",
        "MANT",
        "EVENTOS",
        "RIFAS",
        "ASAMBLEA",
        "OTROS",
    }
)

_EXPEDIENTE_NUM_RE = re.compile(r"^\s*0*(\d+)\s*/\s*(\d{4})\s*$")
_ARTICLE_SPLIT_RE = re.compile(r"(?=Artículo\s+N[°◦º]?\s*\d+\s*:)", re.IGNORECASE)
_SOCIO_LINE_RE = re.compile(r"^(\d{3,6})\s+([^,\n]+),\s*(.+)$")
_PAREN_NUM_RE = re.compile(r"\(([+-]?\d+(?:[.,]\d+)?)\)")


@dataclass(frozen=True, slots=True)
class ParsedSocio:
    """Socio parsed from a resolution article line."""

    nro_socio: int
    apellido: str
    nombre: str


@dataclass(frozen=True, slots=True)
class ResolvedSocioEntry:
    """Resolved sanction, merit, warning, or zero-impact entry for a socio."""

    nro_socio: int
    apellido: str
    nombre: str
    puntos: Decimal
    tipo_medida: str


@dataclass(frozen=True, slots=True)
class ParsedResolution:
    """Structured representation of a parsed `se_resuelve` resolution body."""

    justified_socios: list[ParsedSocio] = field(default_factory=list)
    resolved_entries: list[ResolvedSocioEntry] = field(default_factory=list)
    primary_puntos: Decimal = Decimal("0.00")
    max_abs_puntos: Decimal = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class HistoricalExpedienteRecord:
    """Normalized historical expediente record ready for import."""

    numero_expediente: str
    raw_numero_expediente: str
    seq_num: int
    year: int
    resolucion: str
    lo_visto: str
    considerando: str
    se_resuelve: str
    parsed_resolution: ParsedResolution
    t01_row: dict[str, str] | None
    rank_in_year: int
    total_in_year: int
    created_at: datetime
    issued_at: datetime
    clasificacion: str
    concepto: str


def normalize_expediente_number(raw: str) -> tuple[str, int, int]:
    """Normalize an expediente number like '01/2022' into ('1/2022', 1, 2022)."""
    match = _EXPEDIENTE_NUM_RE.match(raw)
    if not match:
        raise ValueError(f"Invalid expediente number format: {raw!r}")
    seq_num = int(match.group(1))
    year = int(match.group(2))
    return f"{seq_num}/{year}", seq_num, year


def _parse_decimal_token(token: str) -> Decimal:
    normalized = token.strip().replace(",", ".")
    try:
        return Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric score token: {token!r}") from exc


def _classify_tipo_medida(header_text: str, puntos: Decimal) -> str:
    lower = header_text.lower()
    if (
        puntos == Decimal("-0.33")
        or "llamado de atención" in lower
        or "llamado de atencion" in lower
    ):
        return "LLAMADO_ATENCION"
    if puntos == Decimal("0.33") or "felicitación" in lower or "felicitacion" in lower:
        return "FELICITACION"
    if puntos < Decimal("0"):
        return "SANCION"
    if puntos > Decimal("0"):
        return "MERITO"
    return "SIN_IMPACTO"


def parse_se_resuelve(text: str) -> ParsedResolution:
    """Parse `se_resuelve` text into justified socios, resolved entries, and scores."""
    if not text or not text.strip():
        return ParsedResolution()

    articles = [part.strip() for part in _ARTICLE_SPLIT_RE.split(text) if part.strip()]
    justified_socios: list[ParsedSocio] = []
    resolved_entries: list[ResolvedSocioEntry] = []
    resolved_article_scores: list[Decimal] = []

    for article in articles:
        lower_article = article.lower()
        if (
            "notifíquese" in lower_article
            or "notifiquese" in lower_article
            or "publíquese" in lower_article
            or "publiquese" in lower_article
        ):
            continue

        lines = [line.strip() for line in article.splitlines() if line.strip()]
        if not lines:
            continue

        if (
            "considerar como válidos los justificativos" in lower_article
            or "considerar como validos los justificativos" in lower_article
        ):
            for line in lines:
                socio_match = _SOCIO_LINE_RE.match(line)
                if socio_match:
                    justified_socios.append(
                        ParsedSocio(
                            nro_socio=int(socio_match.group(1)),
                            apellido=socio_match.group(2).strip(),
                            nombre=socio_match.group(3).strip(),
                        )
                    )
            continue

        header_lines: list[str] = []
        socio_lines: list[re.Match[str]] = []
        in_socios = False
        for line in lines:
            socio_match = _SOCIO_LINE_RE.match(line)
            if socio_match:
                in_socios = True
                socio_lines.append(socio_match)
            elif not in_socios:
                header_lines.append(line)

        header_text = " ".join(header_lines)
        paren_matches = _PAREN_NUM_RE.findall(header_text)
        if not paren_matches:
            continue

        puntos = _parse_decimal_token(paren_matches[-1])
        tipo_medida = _classify_tipo_medida(header_text, puntos)
        resolved_article_scores.append(puntos)

        for socio_match in socio_lines:
            resolved_entries.append(
                ResolvedSocioEntry(
                    nro_socio=int(socio_match.group(1)),
                    apellido=socio_match.group(2).strip(),
                    nombre=socio_match.group(3).strip(),
                    puntos=puntos,
                    tipo_medida=tipo_medida,
                )
            )

    primary_puntos = resolved_article_scores[0] if resolved_article_scores else Decimal("0.00")
    max_abs_puntos = max(
        (abs(score) for score in resolved_article_scores),
        default=Decimal("0.00"),
    )
    return ParsedResolution(
        justified_socios=justified_socios,
        resolved_entries=resolved_entries,
        primary_puntos=primary_puntos,
        max_abs_puntos=max_abs_puntos,
    )


def _involvement_days(num_socios: int) -> int:
    if num_socios <= 1:
        return 0
    if num_socios <= 5:
        return 2
    if num_socios <= 15:
        return 4
    if num_socios <= 35:
        return 7
    return 10


def compute_historical_dates(
    year: int,
    rank_in_year: int,
    total_in_year: int,
    num_socios: int,
    max_abs_puntos: Decimal,
    numero: str,
) -> tuple[datetime, datetime]:
    """Compute deterministic `(created_at, issued_at)` timestamps within the year's window."""
    start_date = date(year, 2, 1)
    end_date = date(year, 12, 10) if year >= 2026 else date(year, 12, 20)
    span_days = (end_date - start_date).days

    ratio = (rank_in_year - 1) / max(1, total_in_year - 1)
    day_offset = round(ratio * span_days)
    created_date = start_date + timedelta(days=day_offset)

    digest = hashlib.sha256(numero.encode("utf-8")).digest()
    business_hour = 10 + (digest[2] % 9)
    business_minute = digest[3] % 60
    created_at = datetime(
        created_date.year,
        created_date.month,
        created_date.day,
        business_hour,
        business_minute,
        0,
        tzinfo=CORDOBA_TZ,
    )

    dias_vida = (
        3
        + _involvement_days(num_socios)
        + (8 if max_abs_puntos > Decimal("4") else 0)
        + (digest[0] % 4)
    )
    extra_hours = digest[1] % 8
    now_tz = datetime.now(CORDOBA_TZ)
    issued_at = min(created_at + timedelta(days=dias_vida, hours=extra_hours), now_tz)
    return created_at, issued_at


_SUBCOMISION_KEYWORDS: tuple[tuple[tuple[str, ...], tuple[str, str]], ...] = (
    (("cómputos", "computos", "sistemas", "base de datos"), ("COMPUTOS", "COMP")),
    (
        ("recursos humanos", "rrhh", "rr.hh", "inducción", "induccion", "campaña de socios"),
        ("RRHH", "RRHH"),
    ),
    (("prensa", "difusión", "difusion", "publicidad"), ("PRENSA", "PRENSA")),
    (
        (
            "organización y eventos",
            "organizacion y eventos",
            "eventos",
            "cumpleaños",
            "aniversario",
        ),
        ("OYE", "EVENTOS"),
    ),
    (("gestión social", "gestion social", "ambiental", "gsa"), ("GSA", "GSA")),
    (("relaciones institucionales", "rrii", "rii"), ("RII", "RRII")),
    (("comisión rifaria", "comision rifaria", "rifas", "rifa"), ("CR", "RIFAS")),
    (("mantenimiento", "limpieza", "anfiteatro", "sede social"), ("MANTENIMIENTO", "MANT")),
    (("grupo viajero", "grupo de viaje", "gvp", "viaje"), ("GVP", "GVP")),
    (("revisores de cuentas", "revisor de cuentas"), ("RC", "OTROS")),
    (("tribunal de disciplina",), ("TD", "TD")),
)


def _match_keywords(text: str) -> tuple[str, str] | None:
    lower = text.lower()
    for keywords, pair in _SUBCOMISION_KEYWORDS:
        if any(kw in lower for kw in keywords):
            return pair
    if "asamblea" in lower:
        return ("GENERAL", "ASAMBLEA")
    if (
        "comisión directiva" in lower
        or "comision directiva" in lower
        or "reunión de autoridades" in lower
        or "reunion de autoridades" in lower
        or re.search(r"\bcds?\b", lower)
    ):
        return ("CD", "CD")
    if re.search(r"\btd\b", lower):
        return ("TD", "TD")
    if re.search(r"\boye\b", lower):
        return ("OYE", "EVENTOS")
    if re.search(r"\bcr\b", lower):
        return ("CR", "RIFAS")
    if re.search(r"\bcomp\b", lower):
        return ("COMPUTOS", "COMP")
    if re.search(r"\bmant\b", lower):
        return ("MANTENIMIENTO", "MANT")
    if re.search(r"\brc\b", lower):
        return ("RC", "OTROS")
    return None


def infer_clasificacion_and_concepto(
    t01_row: dict[str, str] | None,
    solicitante_subcomision_name: str | None,
    considerando: str,
    lo_visto: str,
) -> tuple[str, str]:
    """Infer valid `(ClasificacionExpedienteEnum, ConceptoExpedienteEnum)` values."""
    if solicitante_subcomision_name:
        matched = _match_keywords(solicitante_subcomision_name)
        if matched is not None:
            return matched

    if t01_row:
        t01_text = " ".join(
            str(t01_row.get(col, "") or "")
            for col in ("Razón", "Motivo", "Reglamento Respaldante", "Tipo")
        )
        matched = _match_keywords(t01_text)
        if matched is not None:
            return matched

    body_text = f"{considerando or ''} {lo_visto or ''}"
    matched = _match_keywords(body_text)
    if matched is not None:
        return matched

    return ("GENERAL", "OTROS")


def load_historical_dataset(data_dir: Path) -> list[HistoricalExpedienteRecord]:
    """Load `expedientes.json` and `Registro - T01.csv`, match, sort, and enrich records."""
    json_path = data_dir / "expedientes.json"
    csv_path = data_dir / "Registro - T01.csv"

    with json_path.open("r", encoding="utf-8") as json_file:
        raw_expedientes: list[dict[str, str]] = json.load(json_file)

    t01_by_numero: dict[str, dict[str, str]] = {}
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            for row in reader:
                raw_num = (row.get("Nº de Expediente") or "").strip()
                if not raw_num:
                    continue
                norm_num, _, _ = normalize_expediente_number(raw_num)
                t01_by_numero[norm_num] = dict(row)

    staged: list[tuple[int, int, str, dict[str, str]]] = []
    for entry in raw_expedientes:
        raw_num = str(entry["numero_expediente"])
        norm_num, seq_num, year = normalize_expediente_number(raw_num)
        staged.append((year, seq_num, norm_num, entry))

    staged.sort(key=lambda item: (item[0], item[1]))

    totals_by_year: dict[int, int] = {}
    for year, _, _, _ in staged:
        totals_by_year[year] = totals_by_year.get(year, 0) + 1

    ranks_by_year: dict[int, int] = {}
    records: list[HistoricalExpedienteRecord] = []

    for year, seq_num, norm_num, entry in staged:
        rank_in_year = ranks_by_year.get(year, 0) + 1
        ranks_by_year[year] = rank_in_year
        total_in_year = totals_by_year[year]

        lo_visto = str(entry.get("lo_visto") or "")
        considerando = str(entry.get("considerando") or "")
        se_resuelve = str(entry.get("se_resuelve") or "")
        resolucion = str(entry.get("resolucion") or entry["numero_expediente"])

        parsed = parse_se_resuelve(se_resuelve)
        num_socios = len(parsed.resolved_entries) + len(parsed.justified_socios)
        created_at, issued_at = compute_historical_dates(
            year=year,
            rank_in_year=rank_in_year,
            total_in_year=total_in_year,
            num_socios=num_socios,
            max_abs_puntos=parsed.max_abs_puntos,
            numero=norm_num,
        )

        t01_row = t01_by_numero.get(norm_num)
        clasificacion, concepto = infer_clasificacion_and_concepto(
            t01_row=t01_row,
            solicitante_subcomision_name=None,
            considerando=considerando,
            lo_visto=lo_visto,
        )

        records.append(
            HistoricalExpedienteRecord(
                numero_expediente=norm_num,
                raw_numero_expediente=str(entry["numero_expediente"]),
                seq_num=seq_num,
                year=year,
                resolucion=resolucion,
                lo_visto=lo_visto,
                considerando=considerando,
                se_resuelve=se_resuelve,
                parsed_resolution=parsed,
                t01_row=t01_row,
                rank_in_year=rank_in_year,
                total_in_year=total_in_year,
                created_at=created_at,
                issued_at=issued_at,
                clasificacion=clasificacion,
                concepto=concepto,
            )
        )

    return records
