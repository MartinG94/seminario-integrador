"""Tests unitarios puros para el dominio de convocatoria (SCRUM-86, TS5-86.5)."""

from __future__ import annotations

import pytest

from expedientes.domain.convocatoria import (
    ConvocatoriaValidationError,
    InMemoryGroupMembershipAdapter,
    SocioCandidate,
    parse_group_numbers,
    resolve_convocados_domain,
)


def test_parse_group_numbers_normalizes_spaces_prefix_and_duplicates() -> None:
    assert parse_group_numbers(" 58, g59, G58 , 61 ") == [58, 59, 61]
    assert parse_group_numbers("G62") == [62]


@pytest.mark.parametrize("raw", [None, "", "   ", "abc", "58, , 59", "G-1", "G0"])
def test_parse_group_numbers_rejects_empty_or_malformed(raw: str | None) -> None:
    with pytest.raises(ConvocatoriaValidationError):
        parse_group_numbers(raw)


def test_resolve_by_group_includes_pasivos_and_rejects_missing_group_without_fallback() -> None:
    # Año 2026: G63=1.º, G62=2.º, G61=3.º, G58=6.º
    candidates = [
        SocioCandidate(socio_id=1, is_enabled=True),
        SocioCandidate(socio_id=2, is_enabled=True),
        SocioCandidate(socio_id=3, is_enabled=True),
        SocioCandidate(socio_id=4, is_enabled=False),  # deshabilitado
        SocioCandidate(socio_id=5, is_enabled=True),  # sin grupo en historial
    ]
    adapter = InMemoryGroupMembershipAdapter({1: 63, 2: 62, 3: 58, 4: 63, 5: None})

    result = resolve_convocados_domain(
        candidates=candidates,
        group_port=adapter,
        current_year=2026,
        modo_convocatoria="GRUPO",
        grupo_convocado="G63, 62",
    )
    assert result.socio_ids == (1, 2)
    assert result.omitidos_sin_grupo == 1

    # Grupo fuera de rango (G99) rechaza sin convocar a todo el padrón (RF-32)
    with pytest.raises(ConvocatoriaValidationError, match="G99"):
        resolve_convocados_domain(
            candidates=candidates,
            group_port=adapter,
            current_year=2026,
            modo_convocatoria="GRUPO",
            grupo_convocado="58, 99",
        )

    # Grupo válido en rango (G60 = 4.º año) pero sin socios habilitados también rechaza (RF-32)
    with pytest.raises(ConvocatoriaValidationError, match="G60"):
        resolve_convocados_domain(
            candidates=candidates,
            group_port=adapter,
            current_year=2026,
            modo_convocatoria="GRUPO",
            grupo_convocado="G60",
        )


def test_institucional_selects_only_active_social_years_3_to_6_and_reports_omitted() -> None:
    # Año 2026: G63=1.º, G62=2.º, G61=3.º, G60=4.º, G59=5.º, G58=6.º, G57=7.º
    candidates = [
        SocioCandidate(socio_id=1, is_enabled=True),  # G63 (1.º - pasivo)
        SocioCandidate(socio_id=2, is_enabled=True),  # G62 (2.º - pasivo)
        SocioCandidate(socio_id=3, is_enabled=True),  # G61 (3.º - activo)
        SocioCandidate(socio_id=4, is_enabled=True),  # G60 (4.º - activo)
        SocioCandidate(socio_id=5, is_enabled=True),  # G59 (5.º - activo)
        SocioCandidate(socio_id=6, is_enabled=True),  # G58 (6.º - activo)
        SocioCandidate(socio_id=7, is_enabled=True),  # G57 (7.º - exviajero)
        SocioCandidate(socio_id=8, is_enabled=False),  # G60 deshabilitado
        SocioCandidate(socio_id=9, is_enabled=True),  # sin grupo
    ]
    adapter = InMemoryGroupMembershipAdapter(
        {1: 63, 2: 62, 3: 61, 4: 60, 5: 59, 6: 58, 7: 57, 8: 60, 9: None}
    )

    result = resolve_convocados_domain(
        candidates=candidates,
        group_port=adapter,
        current_year=2026,
        tipo="INSTITUCIONAL",
        excluidos_ids=[4],
    )
    assert result.socio_ids == (3, 5, 6)
    assert result.omitidos_sin_grupo == 1


def test_rejects_estado_social_and_empty_roster_after_exclusions() -> None:
    candidates = [
        SocioCandidate(socio_id=10, is_enabled=True, subcomision_id=2),
        SocioCandidate(socio_id=11, is_enabled=True, subcomision_id=2),
    ]
    adapter = InMemoryGroupMembershipAdapter({10: 60, 11: 60})

    with pytest.raises(ConvocatoriaValidationError, match="estado social"):
        resolve_convocados_domain(
            candidates=candidates,
            group_port=adapter,
            current_year=2026,
            modo_convocatoria="ESTADO_SOCIAL",
        )

    sub_result = resolve_convocados_domain(
        candidates=candidates,
        group_port=adapter,
        current_year=2026,
        modo_convocatoria="SUBCOMISION",
        subcomision_id=2,
        excluidos_ids=[10],
    )
    assert sub_result.socio_ids == (11,)

    with pytest.raises(ConvocatoriaValidationError, match="vacía"):
        resolve_convocados_domain(
            candidates=candidates,
            group_port=adapter,
            current_year=2026,
            modo_convocatoria="SUBCOMISION",
            subcomision_id=2,
            excluidos_ids=[10, 11],
        )
