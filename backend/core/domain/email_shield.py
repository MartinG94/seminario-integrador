"""Utilidades puras de blindaje de correos para evitar envíos accidentales a socios reales."""

from __future__ import annotations

from collections.abc import Iterable

from django.conf import settings

ALWAYS_PROTECTED_EMAILS: frozenset[str] = frozenset({"aveitsistema@gmail.com"})
LEGACY_INVALID_DOMAIN = "@invalid.aveit.local"


def _normalize_email_items(raw_items: Iterable[str]) -> set[str]:
    """Normaliza una colección de correos (posiblemente separados por coma) a minúsculas."""
    normalized: set[str] = set()
    for item in raw_items:
        if not item:
            continue
        for part in str(item).split(","):
            cleaned = part.strip().lower()
            if cleaned:
                normalized.add(cleaned)
    return normalized


def get_protected_system_emails(
    extra_protected: Iterable[str] = (),
) -> frozenset[str]:
    """Retorna el conjunto en minúsculas de correos del sistema que nunca deben prefijarse."""
    candidates: list[str] = [
        *ALWAYS_PROTECTED_EMAILS,
        getattr(settings, "DEFAULT_FROM_EMAIL", "") or "",
        getattr(settings, "EMAIL_HOST_USER", "") or "",
        getattr(settings, "EMAIL_BCC_INSTITUCIONAL", "") or "",
        *extra_protected,
    ]
    return frozenset(_normalize_email_items(candidates))


def ensure_prefixed_end_user_email(
    raw_email: str,
    *,
    protected_emails: set[str] | frozenset[str] = frozenset(),
    max_length: int = 150,
) -> str:
    """Extrae el correo principal y lo prefija con '3' salvo exclusiones o si ya está prefijado."""
    primary = (raw_email or "").split(",")[0].strip()
    if not primary:
        return ""

    primary_lower = primary.lower()
    effective_protected = get_protected_system_emails(protected_emails)
    if (
        primary_lower in effective_protected
        or primary_lower.endswith(LEGACY_INVALID_DOMAIN)
        or primary.startswith("3")
    ):
        return primary

    return f"3{primary}"[:max_length]
