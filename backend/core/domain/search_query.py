"""Utilidades puras para normalizar y acotar parámetros de búsqueda de texto."""

from __future__ import annotations

MAX_SEARCH_QUERY_LENGTH: int = 100
MAX_SAFE_INT_DIGITS: int = 9


def sanitize_search_query(
    value: str | None,
    max_length: int = MAX_SEARCH_QUERY_LENGTH,
) -> str:
    """Recorta espacios laterales y trunca el término de búsqueda a ``max_length``."""
    if not value:
        return ""
    cleaned = value.strip()
    if not cleaned:
        return ""
    return cleaned[:max_length]


def parse_safe_positive_int(value: str) -> int | None:
    """Convierte ``value`` a entero positivo seguro para columnas INT de SQL.

    Exige dígitos ASCII: ``str.isdigit()`` también acepta caracteres como "²" que
    ``int()`` no convierte.
    """
    cleaned = value.strip()
    if not (cleaned.isascii() and cleaned.isdigit()) or len(cleaned) > MAX_SAFE_INT_DIGITS:
        return None
    return int(cleaned)
