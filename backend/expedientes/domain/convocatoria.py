"""Dominio puro de convocatoria de eventos institucionales (SCRUM-86, RF-29 a RF-38).

No depende de Django ni del ORM: recibe candidatos en memoria y lee el grupo vigente
de cada socio a través de `GroupMembershipPort` sin fallback a `Socio.social_year`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Protocol

from expedientes.domain.tribunal_composition import social_year_for_group

VALID_GROUP_SOCIAL_YEARS: Final[frozenset[int]] = frozenset(range(1, 8))
ACTIVE_INSTITUTIONAL_SOCIAL_YEARS: Final[frozenset[int]] = frozenset((3, 4, 5, 6))
_GROUP_TOKEN_PATTERN: Final = re.compile(r"^[gG]?([1-9]\d*)$")


class ConvocatoriaValidationError(ValueError):
    """Error de dominio cuando el criterio, grupos o nómina final son inválidos."""


class GroupMembershipPort(Protocol):
    """Puerto de lectura del último número de grupo (`idGrupo`) por `Socio.id`."""

    def group_by_socio_id(self, socio_ids: Iterable[int]) -> dict[int, int | None]: ...


class InMemoryGroupMembershipAdapter:
    """Adaptador en memoria para tests unitarios y de integración."""

    def __init__(self, groups: dict[int, int | None]) -> None:
        self._groups = dict(groups)

    def group_by_socio_id(self, socio_ids: Iterable[int]) -> dict[int, int | None]:
        return {sid: self._groups.get(sid) for sid in socio_ids}


@dataclass(frozen=True)
class SocioCandidate:
    socio_id: int
    is_enabled: bool
    subcomision_id: int | None = None


@dataclass(frozen=True)
class ConvocatoriaResult:
    socio_ids: tuple[int, ...]
    omitidos_sin_grupo: int = 0


def parse_group_numbers(raw: str | None) -> list[int]:
    """Normaliza una lista de grupos separados por comas (ej. '58, g59, G58' -> [58, 59])."""
    if raw is None or not str(raw).strip():
        raise ConvocatoriaValidationError(
            "Indicá al menos un número de grupo (por ejemplo: 58, 59)."
        )

    result: list[int] = []
    seen: set[int] = set()
    for part in str(raw).split(","):
        token = part.strip()
        if not token:
            raise ConvocatoriaValidationError(
                "Hay un grupo vacío en la lista. Escribí los números separados por comas."
            )
        match = _GROUP_TOKEN_PATTERN.match(token)
        if not match:
            raise ConvocatoriaValidationError(
                f"'{token}' no es un número de grupo válido (ejemplo: 58 o G58)."
            )
        number = int(match.group(1))
        if number not in seen:
            seen.add(number)
            result.append(number)
    return result


def resolve_convocados_domain(
    *,
    candidates: Iterable[SocioCandidate],
    group_port: GroupMembershipPort,
    current_year: int,
    tipo: str | None = None,
    modo_convocatoria: str | None = None,
    grupo_convocado: str | None = None,
    subcomision_id: int | None = None,
    socios_ids: Iterable[int] | None = None,
    excluidos_ids: Iterable[int] | None = None,
    allow_empty: bool = False,
) -> ConvocatoriaResult:
    """Resuelve la nómina final de socios convocados aplicando un único criterio y exclusiones."""
    enabled = [c for c in candidates if c.is_enabled]
    excluidos = set(excluidos_ids or ())
    omitidos_sin_grupo = 0

    if tipo == "INSTITUCIONAL":
        groups = group_port.group_by_socio_id([c.socio_id for c in enabled])
        selected: list[int] = []
        for candidate in enabled:
            group_num = groups.get(candidate.socio_id)
            if group_num is None:
                omitidos_sin_grupo += 1
                continue
            if social_year_for_group(group_num, current_year) in ACTIVE_INSTITUTIONAL_SOCIAL_YEARS:
                selected.append(candidate.socio_id)
    elif modo_convocatoria == "ESTADO_SOCIAL":
        raise ConvocatoriaValidationError(
            "El criterio de convocatoria por estado social ya no está disponible."
        )
    elif modo_convocatoria == "GRUPO":
        group_numbers = parse_group_numbers(grupo_convocado)
        for group_num in group_numbers:
            if social_year_for_group(group_num, current_year) not in VALID_GROUP_SOCIAL_YEARS:
                raise ConvocatoriaValidationError(
                    f"El grupo G{group_num} no existe o no tiene socios habilitados."
                )

        groups = group_port.group_by_socio_id([c.socio_id for c in enabled])
        members_by_group: dict[int, list[int]] = {n: [] for n in group_numbers}
        for candidate in enabled:
            group_num = groups.get(candidate.socio_id)
            if group_num is None:
                omitidos_sin_grupo += 1
                continue
            if group_num in members_by_group:
                members_by_group[group_num].append(candidate.socio_id)

        for group_num in group_numbers:
            if not members_by_group[group_num]:
                raise ConvocatoriaValidationError(
                    f"El grupo G{group_num} no existe o no tiene socios habilitados."
                )

        target_groups = set(group_numbers)
        selected = [c.socio_id for c in enabled if groups.get(c.socio_id) in target_groups]
    elif modo_convocatoria == "SUBCOMISION":
        if subcomision_id is None:
            raise ConvocatoriaValidationError("Seleccioná una subcomisión para convocar.")
        selected = [c.socio_id for c in enabled if c.subcomision_id == subcomision_id]
    elif modo_convocatoria == "PERSONALIZADA":
        requested = set(socios_ids or ())
        selected = [c.socio_id for c in enabled if c.socio_id in requested]
    else:
        raise ConvocatoriaValidationError(
            "Indicá un criterio de convocatoria válido: por grupo, por subcomisión o personalizada."
        )

    final_ids = tuple(sid for sid in selected if sid not in excluidos)
    if not allow_empty and not final_ids:
        raise ConvocatoriaValidationError("La nómina de convocados no puede quedar vacía.")

    return ConvocatoriaResult(socio_ids=final_ids, omitidos_sin_grupo=omitidos_sin_grupo)
