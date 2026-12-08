"""Reglas puras del ciclo de vida efectivo de los eventos institucionales (SCRUM-86)."""

from __future__ import annotations

from datetime import datetime
from typing import Final

ESTADO_CREADO: Final = "CREADO"
ESTADO_NOTIFICADO: Final = "NOTIFICADO"
ESTADO_EN_CURSO: Final = "EN_CURSO"
ESTADO_ABIERTO: Final = "ABIERTO"
ESTADO_FINALIZADO: Final = "FINALIZADO"
ESTADO_ANULADO: Final = "ANULADO"

_TERMINAL_OR_DRAFT_STATES: Final[frozenset[str]] = frozenset(
    {ESTADO_CREADO, ESTADO_FINALIZADO, ESTADO_ANULADO}
)


def effective_state(
    estado_persistido: str,
    fecha_programada: datetime,
    fecha_fin: datetime | None,
    now: datetime,
) -> str:
    """Calcula el estado efectivo en tiempo real sin auto-anular borradores (B4, PR-1).

    - CREADO, FINALIZADO y ANULADO se devuelven sin cambios.
    - NOTIFICADO pasa a ABIERTO («Falta hora de fin») cuando ya comenzó sin fecha_fin,
      o a EN_CURSO cuando ya comenzó y tiene fecha_fin (incluso si fecha_fin <= now,
      porque solo pasa a FINALIZADO al cerrar la asistencia).
    - ABIERTO mantiene ABIERTO si fecha_fin es None, o pasa a EN_CURSO si tiene fecha_fin.
    """
    if estado_persistido in _TERMINAL_OR_DRAFT_STATES:
        return estado_persistido

    if estado_persistido == ESTADO_ABIERTO:
        return ESTADO_EN_CURSO if fecha_fin is not None else ESTADO_ABIERTO

    if estado_persistido == ESTADO_NOTIFICADO and fecha_programada <= now:
        return ESTADO_ABIERTO if fecha_fin is None else ESTADO_EN_CURSO

    return estado_persistido
