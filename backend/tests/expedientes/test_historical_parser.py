"""Unit tests for the pure historical expedientes parser."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from expedientes.models import ClasificacionExpedienteEnum, ConceptoExpedienteEnum
from expedientes.services.historical_parser import (
    CORDOBA_TZ,
    ParsedResolution,
    compute_historical_dates,
    infer_clasificacion_and_concepto,
    load_historical_dataset,
    normalize_expediente_number,
    parse_se_resuelve,
)


class TestNormalizeExpedienteNumber:
    def test_strips_leading_zeros_and_returns_tuple(self) -> None:
        assert normalize_expediente_number("01/2022") == ("1/2022", 1, 2022)
        assert normalize_expediente_number("007/2025") == ("7/2025", 7, 2025)
        assert normalize_expediente_number("120/2024") == ("120/2024", 120, 2024)

    def test_handles_surrounding_whitespace(self) -> None:
        assert normalize_expediente_number("  09 / 2023 ") == ("9/2023", 9, 2023)

    @pytest.mark.parametrize("bad_value", ["", "abc", "12-2022", "1/22", "/2022"])
    def test_invalid_format_raises_value_error(self, bad_value: str) -> None:
        with pytest.raises(ValueError, match="Invalid expediente number"):
            normalize_expediente_number(bad_value)


class TestParseSeResuelve:
    def test_parses_sanction_justified_and_ignores_notifiquese(self) -> None:
        text = (
            "Artículo N◦ 1: Sancionar con 2 puntos negativos (-2.0) a los socios que no han "
            "presentado\nninguna justificación o descargo válido:\n"
            "11280 Yacuzzi, Milagros Noelia\n"
            "9938 Cuarta, Franco\n"
            "Artículo N◦ 2: Considerar como válidos los justificativos de los siguientes socios:\n"
            "11127 Rossi, Pablo Sebastian\n"
            "Artículo N◦ 3: Notifíquese a la Comisión Directiva y al socio mencionado "
            "anteriormente,\npublíquese y archívese.-"
        )
        parsed = parse_se_resuelve(text)
        assert isinstance(parsed, ParsedResolution)
        assert len(parsed.resolved_entries) == 2
        assert parsed.resolved_entries[0].nro_socio == 11280
        assert parsed.resolved_entries[0].apellido == "Yacuzzi"
        assert parsed.resolved_entries[0].nombre == "Milagros Noelia"
        assert parsed.resolved_entries[0].puntos == Decimal("-2.0")
        assert parsed.resolved_entries[0].tipo_medida == "SANCION"
        assert parsed.resolved_entries[1].nro_socio == 9938

        assert len(parsed.justified_socios) == 1
        assert parsed.justified_socios[0].nro_socio == 11127
        assert parsed.justified_socios[0].apellido == "Rossi"
        assert parsed.justified_socios[0].nombre == "Pablo Sebastian"

        assert parsed.primary_puntos == Decimal("-2.0")
        assert parsed.max_abs_puntos == Decimal("2.0")

    def test_parses_llamado_atencion_using_last_parenthesized_number(self) -> None:
        text = (
            "Artículo N° 1: Sancionar con un (1) llamado de atención (-0.33) a los socios que "
            "no han\npresentado ninguna justificación o descargo válido:\n"
            "10582 Cruzado, Mawra\n"
            "Artículo N° 2: Notifíquese y archívese.-"
        )
        parsed = parse_se_resuelve(text)
        assert len(parsed.resolved_entries) == 1
        entry = parsed.resolved_entries[0]
        assert entry.puntos == Decimal("-0.33")
        assert entry.tipo_medida == "LLAMADO_ATENCION"
        assert parsed.primary_puntos == Decimal("-0.33")
        assert parsed.max_abs_puntos == Decimal("0.33")

    def test_parses_felicitacion_merito_and_sin_impacto(self) -> None:
        felicitacion_text = (
            "Artículo N◦ 1: Premiar con una (1) felicitación (0.33) a los siguientes socios:\n"
            "10626 Nieva, Facundo"
        )
        fel = parse_se_resuelve(felicitacion_text)
        assert fel.resolved_entries[0].tipo_medida == "FELICITACION"
        assert fel.resolved_entries[0].puntos == Decimal("0.33")

        merito_text = (
            "Artículo N◦ 1: Premiar con 1,5 puntos positivos (1,5) a los siguientes socios:\n"
            "10514 Pavan, Leonel Ricardo"
        )
        mer = parse_se_resuelve(merito_text)
        assert mer.resolved_entries[0].tipo_medida == "MERITO"
        assert mer.resolved_entries[0].puntos == Decimal("1.5")

        zero_text = (
            "Artículo N◦ 1: Sancionar con cero puntos (0.0) a los socios:\n"
            "10951 Luque, Julian Marcelo"
        )
        zero = parse_se_resuelve(zero_text)
        assert zero.resolved_entries[0].tipo_medida == "SIN_IMPACTO"
        assert zero.resolved_entries[0].puntos == Decimal("0.0")

    def test_empty_resolved_article_with_justified_socios(self) -> None:
        text = (
            "Artículo N◦ 1: Sancionar con 0,5 puntos negativos (-0.5) a los socios que no han "
            "presentado\nninguna justificación o descargo válido:\n"
            "Artículo N◦ 2: Considerar como válidos los justificativos de los siguientes socios:\n"
            "10982 Listello, Julieta Anahi\n"
            "Artículo N◦ 3: Notifíquese y publíquese.-"
        )
        parsed = parse_se_resuelve(text)
        assert parsed.resolved_entries == []
        assert len(parsed.justified_socios) == 1
        assert parsed.primary_puntos == Decimal("-0.5")
        assert parsed.max_abs_puntos == Decimal("0.5")

    def test_empty_text_returns_defaults(self) -> None:
        parsed = parse_se_resuelve("")
        assert parsed.justified_socios == []
        assert parsed.resolved_entries == []
        assert parsed.primary_puntos == Decimal("0.00")
        assert parsed.max_abs_puntos == Decimal("0.00")


class TestComputeHistoricalDates:
    def test_window_and_business_hours_for_2022_to_2025(self) -> None:
        created_start, issued_start = compute_historical_dates(
            year=2022,
            rank_in_year=1,
            total_in_year=249,
            num_socios=1,
            max_abs_puntos=Decimal("1.0"),
            numero="1/2022",
        )
        created_end, _ = compute_historical_dates(
            year=2022,
            rank_in_year=249,
            total_in_year=249,
            num_socios=1,
            max_abs_puntos=Decimal("1.0"),
            numero="249/2022",
        )
        assert created_start.tzinfo == CORDOBA_TZ
        assert issued_start.tzinfo == CORDOBA_TZ
        assert created_start.date().isoformat() == "2022-02-01"
        assert created_end.date().isoformat() == "2022-12-20"
        assert 10 <= created_start.hour <= 18
        assert 0 <= created_start.minute <= 59
        assert issued_start > created_start

    def test_window_for_2026_ends_dec_10_and_caps_at_now(self) -> None:
        created_end, issued_end = compute_historical_dates(
            year=2026,
            rank_in_year=100,
            total_in_year=100,
            num_socios=40,
            max_abs_puntos=Decimal("5.0"),
            numero="100/2026",
        )
        assert created_end.date().isoformat() == "2026-12-10"
        assert issued_end <= datetime.now(CORDOBA_TZ)

    def test_high_points_and_involvement_increase_lifespan(self) -> None:
        c_low, i_low = compute_historical_dates(
            year=2023,
            rank_in_year=5,
            total_in_year=10,
            num_socios=1,
            max_abs_puntos=Decimal("2.0"),
            numero="5/2023",
        )
        c_high, i_high = compute_historical_dates(
            year=2023,
            rank_in_year=5,
            total_in_year=10,
            num_socios=40,
            max_abs_puntos=Decimal("5.0"),
            numero="5/2023",
        )
        assert c_low == c_high
        assert (i_high - c_high).days - (i_low - c_low).days == 18

    def test_single_item_in_year_does_not_divide_by_zero(self) -> None:
        created_at, issued_at = compute_historical_dates(
            year=2024,
            rank_in_year=1,
            total_in_year=1,
            num_socios=2,
            max_abs_puntos=Decimal("1.0"),
            numero="1/2024",
        )
        assert created_at.date().isoformat() == "2024-02-01"
        assert issued_at > created_at


class TestInferClasificacionAndConcepto:
    def test_subcomision_takes_precedence_and_returns_valid_enums(self) -> None:
        clasif, conc = infer_clasificacion_and_concepto(
            t01_row={"Razón": "Asamblea Ordinaria", "Motivo": "", "Reglamento Respaldante": ""},
            solicitante_subcomision_name="Subcomisión de Cómputos",
            considerando="",
            lo_visto="",
        )
        assert (clasif, conc) == ("COMPUTOS", "COMP")
        assert clasif in ClasificacionExpedienteEnum.values
        assert conc in ConceptoExpedienteEnum.values

    def test_infers_from_t01_row(self) -> None:
        clasif, conc = infer_clasificacion_and_concepto(
            t01_row={
                "Razón": "Buen desempeño como autoridades de la Subcomisión de Rifas",
                "Motivo": "",
                "Reglamento Respaldante": "",
                "Tipo": "Premiación",
            },
            solicitante_subcomision_name=None,
            considerando="",
            lo_visto="",
        )
        assert (clasif, conc) == ("CR", "RIFAS")
        assert clasif in ClasificacionExpedienteEnum.values
        assert conc in ConceptoExpedienteEnum.values

    def test_infers_asamblea_and_cd_from_considerando(self) -> None:
        c1, k1 = infer_clasificacion_and_concepto(
            t01_row=None,
            solicitante_subcomision_name=None,
            considerando="Ausencia a la Asamblea Ordinaria.",
            lo_visto="",
        )
        assert (c1, k1) == ("GENERAL", "ASAMBLEA")

        c2, k2 = infer_clasificacion_and_concepto(
            t01_row=None,
            solicitante_subcomision_name=None,
            considerando="Llegada tarde a Reunión de Autoridades.",
            lo_visto="",
        )
        assert (c2, k2) == ("CD", "CD")

    def test_fallback_returns_general_otros(self) -> None:
        clasif, conc = infer_clasificacion_and_concepto(
            t01_row=None,
            solicitante_subcomision_name=None,
            considerando="Texto genérico sin área específica.",
            lo_visto="Reglamento interno.",
        )
        assert (clasif, conc) == ("GENERAL", "OTROS")
        assert clasif in ClasificacionExpedienteEnum.values
        assert conc in ConceptoExpedienteEnum.values


class TestLoadHistoricalDataset:
    def test_loads_matches_sorts_and_computes_ranks(self, tmp_path: Path) -> None:
        expedientes_data = [
            {
                "numero_expediente": "10/2023",
                "resolucion": "10/2023",
                "lo_visto": "Reglamento",
                "considerando": "Ausencia a Asamblea Ordinaria",
                "se_resuelve": (
                    "Artículo N◦ 1: Sancionar con 2 puntos negativos (-2.0) a los socios:\n"
                    "10001 Perez, Juan\n"
                    "Artículo N◦ 2: Notifíquese y archívese.-"
                ),
            },
            {
                "numero_expediente": "02/2022",
                "resolucion": "02/2022",
                "lo_visto": "Reglamento",
                "considerando": "Premio",
                "se_resuelve": (
                    "Artículo N◦ 1: Premiar con 0,5 puntos positivos (0.5) a los socios:\n"
                    "10002 Gomez, Ana"
                ),
            },
            {
                "numero_expediente": "01/2022",
                "resolucion": "01/2022",
                "lo_visto": "Reglamento",
                "considerando": "Falta a Reunión de Autoridades",
                "se_resuelve": (
                    "Artículo N◦ 1: Sancionar con un (1) llamado de atención (-0.33) "
                    "a los socios:\n"
                    "10003 Diaz, Luis"
                ),
            },
        ]
        (tmp_path / "expedientes.json").write_text(
            json.dumps(expedientes_data, ensure_ascii=False),
            encoding="utf-8",
        )

        with (tmp_path / "Registro - T01.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "Nº de Expediente",
                    "Expediente",
                    "Año",
                    "Razón",
                    "Reglamento Respaldante",
                    "Solicitante",
                    "Puntuación",
                    "Tipo",
                    "Graduación",
                    "Motivo",
                ],
            )
            writer.writeheader()
            writer.writerow(
                {
                    "Nº de Expediente": "2/2022",
                    "Expediente": "2",
                    "Año": "2022",
                    "Razón": "Buen desempeño en Subcomisión de Cómputos",
                    "Reglamento Respaldante": "A.83",
                    "Solicitante": "10960 - Dana",
                    "Puntuación": "0,5",
                    "Tipo": "Premiación",
                    "Graduación": "Baja",
                    "Motivo": "",
                }
            )

        records = load_historical_dataset(tmp_path)
        assert [r.numero_expediente for r in records] == ["1/2022", "2/2022", "10/2023"]

        r0, r1, r2 = records
        assert (r0.rank_in_year, r0.total_in_year) == (1, 2)
        assert (r1.rank_in_year, r1.total_in_year) == (2, 2)
        assert (r2.rank_in_year, r2.total_in_year) == (1, 1)

        assert r0.t01_row is None
        assert (r0.clasificacion, r0.concepto) == ("CD", "CD")

        assert r1.t01_row is not None
        assert (r1.clasificacion, r1.concepto) == ("COMPUTOS", "COMP")

        assert r2.parsed_resolution.primary_puntos == Decimal("-2.0")
        assert (r2.clasificacion, r2.concepto) == ("GENERAL", "ASAMBLEA")
