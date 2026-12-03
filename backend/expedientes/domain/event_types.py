"""Catálogo de tipos de reunión y actividad del Reglamento Interno 2026 (SCRUM-86).

Dominio puro: no depende de Django ni de la base de datos.
- Reuniones (RF-11, RI Art. 101 y 85.c, Estatuto Art. 42-44): 6 tipos, sin «Plenario».
- Actividades (RF-12, RI Art. 16-31): 7 tipos.
- Compatibilidad histórica (RF-17, S-4): conserva etiquetas legibles para tipos previos.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Final

from core.domain.system_parameters import (
    PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    PUNTAJE_FALTA_ACTIVIDAD_MANTENIMIENTO_GENERAL,
    PUNTAJE_FALTA_ASAMBLEA_EXTRAORDINARIA,
    PUNTAJE_FALTA_ASAMBLEA_ORDINARIA,
    PUNTAJE_FALTA_REUNION_ESPECIAL,
    PUNTAJE_FALTA_REUNION_GRUPO,
    PUNTAJE_FALTA_REUNION_INSTITUCIONAL,
    PUNTAJE_FALTA_REUNION_SUBCOMISION,
)

REUNION_SUBTIPO_LABELS: Final[dict[str, str]] = {
    "INSTITUCIONAL": "Reunión Institucional",
    "DE_GRUPO": "Reunión de Grupo",
    "DE_SUBCOMISION": "Reunión de Subcomisión",
    "ESPECIAL": "Reunión Especial",
    "ASAMBLEA_ORDINARIA": "Asamblea General Ordinaria",
    "ASAMBLEA_EXTRAORDINARIA": "Asamblea General Extraordinaria",
}

ACTIVIDAD_SUBTIPO_LABELS: Final[dict[str, str]] = {
    "LIMPIEZA_GENERAL": "Limpieza de baños, cocina, anfiteatro y aula",
    "LIMPIEZA_SUBCOMISIONES": "Limpieza de subcomisiones",
    "LIMPIEZA_SALA_REUNIONES": "Limpieza de sala de reuniones",
    "LIMPIEZA_EVENTOS_ESPECIALES": "Limpieza por eventos especiales",
    "MANTENIMIENTO_PATIO_JARDIN": "Mantenimiento del patio interno y jardín",
    "MANTENIMIENTO_GENERAL": "Mantenimiento general",
    "OTRA_ACTIVIDAD": "Otra actividad de Subcomisión o asignada por la CD",
}

LEGACY_REUNION_SUBTIPO_LABELS: Final[dict[str, str]] = {
    "ORDINARIA": "Reunión Ordinaria (histórica)",
    "EXTRAORDINARIA": "Reunión Extraordinaria (histórica)",
    "ASAMBLEA": "Asamblea General (histórica)",
    "PLENARIO": "Plenario Directivo (histórico)",
}

LEGACY_ACTIVIDAD_SUBTIPO_LABELS: Final[dict[str, str]] = {
    "MANTENIMIENTO": "Mantenimiento y Reparaciones (histórica)",
    "VOLUNTARIADO": "Voluntariado Institucional (histórica)",
    "JORNADA": "Jornada de Trabajo (histórica)",
    "EVENTO_SOCIAL": "Evento Social / Beneficio (histórica)",
    "GUARDIA": "Guardia Técnica (histórica)",
}

LEGACY_SUBTIPO_LABELS: Final[dict[str, str]] = {
    **LEGACY_REUNION_SUBTIPO_LABELS,
    **LEGACY_ACTIVIDAD_SUBTIPO_LABELS,
}

ALL_SUBTIPO_LABELS: Final[dict[str, str]] = {
    **REUNION_SUBTIPO_LABELS,
    **ACTIVIDAD_SUBTIPO_LABELS,
    **LEGACY_SUBTIPO_LABELS,
}

# Mapa exclusivo de los tipos vigentes del RI hacia el catálogo de parámetros (RF-13, RF-14).
# Los tipos históricos con puntos_sancion=None conservan la regla de spec 005 CA3 / S-4.
SUBTIPO_TO_PARAMETER_KEY: Final[dict[str, str]] = {
    "INSTITUCIONAL": PUNTAJE_FALTA_REUNION_INSTITUCIONAL,
    "DE_GRUPO": PUNTAJE_FALTA_REUNION_GRUPO,
    "DE_SUBCOMISION": PUNTAJE_FALTA_REUNION_SUBCOMISION,
    "ESPECIAL": PUNTAJE_FALTA_REUNION_ESPECIAL,
    "ASAMBLEA_ORDINARIA": PUNTAJE_FALTA_ASAMBLEA_ORDINARIA,
    "ASAMBLEA_EXTRAORDINARIA": PUNTAJE_FALTA_ASAMBLEA_EXTRAORDINARIA,
    "MANTENIMIENTO_GENERAL": PUNTAJE_FALTA_ACTIVIDAD_MANTENIMIENTO_GENERAL,
    "LIMPIEZA_GENERAL": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    "LIMPIEZA_SUBCOMISIONES": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    "LIMPIEZA_SALA_REUNIONES": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    "LIMPIEZA_EVENTOS_ESPECIALES": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    "MANTENIMIENTO_PATIO_JARDIN": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
    "OTRA_ACTIVIDAD": PUNTAJE_FALTA_ACTIVIDAD_DEFAULT,
}


def get_subtipo_label(tipo: str) -> str:
    """Devuelve la etiqueta legible de un subtipo vigente o histórico (RF-17)."""
    return ALL_SUBTIPO_LABELS.get(tipo, tipo)


def is_valid_subtipo_for_categoria(
    categoria: str, tipo: str, *, allow_legacy: bool = False
) -> bool:
    """Valida coherencia entre categoría y subtipo (RF-11, RF-12, RF-17)."""
    if categoria == "REUNION":
        if tipo in REUNION_SUBTIPO_LABELS:
            return True
        return allow_legacy and tipo in LEGACY_REUNION_SUBTIPO_LABELS
    if categoria == "ACTIVIDAD":
        if tipo in ACTIVIDAD_SUBTIPO_LABELS:
            return True
        return allow_legacy and tipo in LEGACY_ACTIVIDAD_SUBTIPO_LABELS
    return False


def validate_activity_penalty_points(raw: Decimal | int | float | str | None) -> Decimal:
    """Valida que el puntaje de una actividad sea estrictamente negativo (RF-16)."""
    if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ValueError("El puntaje de una actividad debe ser un número negativo.")
    try:
        value = Decimal(str(raw).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("El puntaje de una actividad debe ser un número negativo.") from exc
    if not value.is_finite() or value >= Decimal("0"):
        raise ValueError("El puntaje de una actividad debe ser un número negativo (menor a 0).")
    return value
