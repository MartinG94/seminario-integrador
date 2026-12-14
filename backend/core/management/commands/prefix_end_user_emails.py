"""Comando idempotente para prefijar con '3' los correos de usuarios finales en BD."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from core.domain.email_shield import ensure_prefixed_end_user_email
from notifications.models import EmailOutbox, EmailOutboxStatus
from socios.models import Socio

UserModel = get_user_model()


def _disambiguate_socio_email(candidate: str, socio_pk: int, max_length: int = 150) -> str:
    """Genera una variante única prefijada con '3' cuando existe colisión en socios_socio."""
    local, sep, domain = candidate.partition("@")
    suffix = f"+{socio_pk}"
    if sep:
        max_local = max(1, max_length - len(suffix) - 1 - len(domain))
        return f"{local[:max_local]}{suffix}@{domain}"
    return f"{candidate[: max_length - len(suffix)]}{suffix}"


def _prefix_outbox_recipient_list(
    recipients: Any,
    *,
    protected_emails: frozenset[str],
) -> tuple[Any, bool]:
    """Prefija entradas de usuarios finales en listas JSON `to`/`cc` del Outbox."""
    if not isinstance(recipients, list):
        return recipients, False

    changed = False
    updated: list[Any] = []
    for entry in recipients:
        if not isinstance(entry, str):
            updated.append(entry)
            continue
        primary = entry.split(",")[0].strip()
        if primary.lower().endswith("@example.org"):
            updated.append(entry)
            continue
        new_entry = ensure_prefixed_end_user_email(
            entry,
            protected_emails=protected_emails,
            max_length=254,
        )
        if new_entry != entry:
            changed = True
        updated.append(new_entry)
    return updated, changed


class Command(BaseCommand):
    """Prefija con '3' correos de socios, auth_user, socio_email y Outbox PENDING."""

    help = "Prefija con '3' todos los correos de usuarios finales en BD (idempotente)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simula los cambios dentro de una transacción revertida sin persistir en BD.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        dry_run: bool = bool(options.get("dry_run"))
        stats = {
            "socios_updated": 0,
            "socios_conflicts_resolved": 0,
            "users_updated": 0,
            "legacy_updated": 0,
            "outbox_updated": 0,
        }

        with transaction.atomic():
            stats["socios_updated"], stats["socios_conflicts_resolved"] = self._prefix_socios()
            stats["users_updated"] = self._prefix_auth_users()
            stats["legacy_updated"] = self._prefix_legacy_socio_email()
            stats["outbox_updated"] = self._prefix_pending_outbox()

            if dry_run:
                transaction.set_rollback(True)

        prefix = "[DRY-RUN] " if dry_run else ""
        self.stdout.write(
            f"{prefix}prefix_end_user_emails: "
            f"socios={stats['socios_updated']} (conflictos={stats['socios_conflicts_resolved']}), "
            f"auth_user={stats['users_updated']}, "
            f"socio_email={stats['legacy_updated']}, "
            f"outbox_pending={stats['outbox_updated']}"
        )

    def _prefix_socios(self) -> tuple[int, int]:
        used_emails: dict[str, int] = {
            email.lower(): pk for pk, email in Socio.objects.values_list("pk", "email") if email
        }
        updated = 0
        conflicts_resolved = 0

        for socio in Socio.objects.order_by("pk").only("pk", "email"):
            if not socio.email:
                continue
            candidate = ensure_prefixed_end_user_email(socio.email, max_length=150)
            if candidate == socio.email:
                continue

            owner_pk = used_emails.get(candidate.lower())
            if owner_pk is not None and owner_pk != socio.pk:
                candidate = _disambiguate_socio_email(candidate, socio.pk, max_length=150)
                while used_emails.get(candidate.lower()) not in (None, socio.pk):
                    candidate = _disambiguate_socio_email(candidate, socio.pk, max_length=150)
                conflicts_resolved += 1

            old_lower = socio.email.lower()
            if used_emails.get(old_lower) == socio.pk:
                del used_emails[old_lower]
            used_emails[candidate.lower()] = socio.pk

            Socio.objects.filter(pk=socio.pk).update(email=candidate)
            updated += 1

        return updated, conflicts_resolved

    def _prefix_auth_users(self) -> int:
        updated = 0
        for user in UserModel.objects.order_by("pk").only("pk", "email"):
            if not user.email:
                continue
            new_email = ensure_prefixed_end_user_email(user.email, max_length=254)
            if new_email != user.email:
                UserModel.objects.filter(pk=user.pk).update(email=new_email)
                updated += 1
        return updated

    def _prefix_legacy_socio_email(self) -> int:
        tables = set(connection.introspection.table_names())
        if "socio_email" not in tables:
            return 0

        q = connection.ops.quote_name
        updated = 0
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {q('compositeKey')}, {q('email')} FROM {q('socio_email')}")
            rows = cursor.fetchall()
            for composite_key, raw_email in rows:
                if not raw_email:
                    continue
                new_email = ensure_prefixed_end_user_email(raw_email, max_length=45)[:45]
                if new_email != raw_email:
                    cursor.execute(
                        f"UPDATE {q('socio_email')} SET {q('email')} = %s "
                        f"WHERE {q('compositeKey')} = %s",
                        [new_email, composite_key],
                    )
                    updated += 1
        return updated

    def _prefix_pending_outbox(self) -> int:
        extra_protected = frozenset(
            addr.strip().lower()
            for addr in (
                getattr(settings, "CD_EMAIL", ""),
                getattr(settings, "COMISION_DIRECTIVA_EMAIL", ""),
                getattr(settings, "TRIBUNAL_EMAIL", ""),
            )
            if addr and addr.strip()
        )
        updated = 0
        pending_qs = EmailOutbox.objects.filter(status=EmailOutboxStatus.PENDING).order_by("pk")
        for msg in pending_qs:
            new_to, to_changed = _prefix_outbox_recipient_list(
                msg.to, protected_emails=extra_protected
            )
            new_cc, cc_changed = _prefix_outbox_recipient_list(
                msg.cc, protected_emails=extra_protected
            )
            if to_changed or cc_changed:
                msg.to = new_to
                msg.cc = new_cc
                msg.save(update_fields=["to", "cc"])
                updated += 1
        return updated
