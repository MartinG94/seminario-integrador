"""Pruebas unitarias y de integración para el blindaje de correos con prefijo '3'."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import override_settings

from core.domain.email_shield import ensure_prefixed_end_user_email
from core.management.commands.import_socios_y_puntos import Command as ImportCommand
from core.services.padron_access_sync_service import sync_padron_access
from notifications.models import EmailOutbox, EmailOutboxStatus
from socios.models import Socio, Subcomision

UserModel = get_user_model()


class TestEnsurePrefixedEndUserEmail:
    """Pruebas unitarias del helper puro ensure_prefixed_end_user_email."""

    def test_prefixes_regular_email_and_is_idempotent(self) -> None:
        first = ensure_prefixed_end_user_email("socio@gmail.com")
        second = ensure_prefixed_end_user_email(first)
        assert first == "3socio@gmail.com"
        assert second == "3socio@gmail.com"

    def test_extracts_primary_from_comma_separated_multi_email(self) -> None:
        result = ensure_prefixed_end_user_email("  primero@gmail.com , segundo@hotmail.com ")
        assert result == "3primero@gmail.com"

    def test_respects_varchar_45_cap(self) -> None:
        long_email = "nombre.muy.largo.para.tabla.legacy@example.com"
        result = ensure_prefixed_end_user_email(long_email, max_length=45)
        assert result.startswith("3")
        assert len(result) == 45

    def test_protects_aveit_sistema_and_settings_emails(self) -> None:
        assert ensure_prefixed_end_user_email("aveitsistema@gmail.com") == "aveitsistema@gmail.com"
        assert ensure_prefixed_end_user_email("AVEITSISTEMA@GMAIL.COM") == "AVEITSISTEMA@GMAIL.COM"
        with override_settings(
            DEFAULT_FROM_EMAIL="from@aveit.org",
            EMAIL_HOST_USER="smtp@aveit.org",
            EMAIL_BCC_INSTITUCIONAL="bcc@aveit.org",
        ):
            assert ensure_prefixed_end_user_email("from@aveit.org") == "from@aveit.org"
            assert ensure_prefixed_end_user_email("smtp@aveit.org") == "smtp@aveit.org"
            assert ensure_prefixed_end_user_email("bcc@aveit.org") == "bcc@aveit.org"

    def test_protects_invalid_legacy_and_empty(self) -> None:
        assert ensure_prefixed_end_user_email("") == ""
        assert ensure_prefixed_end_user_email("   ") == ""
        assert (
            ensure_prefixed_end_user_email("disabled+99@invalid.aveit.local")
            == "disabled+99@invalid.aveit.local"
        )


@pytest.mark.django_db
class TestSyncAndImportEmailPrefixing:
    """Verifica prefijado y sincronización de auth_user.email en servicios e importadores."""

    def test_padron_sync_updates_stale_auth_user_email(self, tmp_path: Path) -> None:
        sub = Subcomision.objects.create(name="Cómputos")
        user = UserModel.objects.create_user(
            username="12001",
            email="stale@gmail.com",
            password="pass",
        )
        socio = Socio.objects.create(
            user=user,
            legajo="99001",
            numero_socio=12001,
            first_name="Ana",
            last_name="Gomez",
            email="stale@gmail.com",
            subcomision=sub,
            social_year=2,
        )

        seniors_csv = tmp_path / "SeniorsActivos.csv"
        seniors_csv.write_text(
            "AVEIT\n\nNúmero Socio,Apellido,Nombre,SubComision,Grupo,Ingresante,Legajo,Email\n",
            encoding="utf-8",
        )
        juniors_csv = tmp_path / "JuniorsPasivos.csv"
        juniors_csv.write_text(
            "AVEIT\n\n"
            "Número Socio,Apellido,Nombre,SubComision,Grupo,Ingresante,Legajo,Email\n"
            '12001,Gomez,Ana,Cómputos,62,No,99001,"nueva@gmail.com, extra@gmail.com"\n',
            encoding="utf-8",
        )

        with patch("core.services.padron_access_sync_service._sync_legacy_tables", return_value=0):
            sync_padron_access(csv_dir=tmp_path, reference_year=2026)

        socio.refresh_from_db()
        user.refresh_from_db()
        assert socio.email == "3nueva@gmail.com"
        assert user.email == "3nueva@gmail.com"

    def test_import_ensure_django_socio_updates_existing_user_email(self) -> None:
        user = UserModel.objects.create_user(
            username="11779",
            email="dgs1760@gmail.com",
            password="pass",
        )
        cmd = ImportCommand()
        socio = cmd._ensure_django_socio(
            11779,
            {
                "apellido": "Sanchez",
                "nombre": "Diego",
                "subcom_id": 6,
                "subcom_nombre": "Gestión Social y Ambiental",
                "ano_social": 6,
                "legajo": "87414",
                "email": "dgs1760@gmail.com",
            },
        )
        user.refresh_from_db()
        assert socio.email == "3dgs1760@gmail.com"
        assert user.email == "3dgs1760@gmail.com"


@pytest.mark.django_db
class TestPrefixEndUserEmailsCommand:
    """Pruebas del comando prefix_end_user_emails (--dry-run, conflictos, Outbox y legacy)."""

    def test_dry_run_makes_no_changes_and_apply_is_idempotent(self) -> None:
        sub = Subcomision.objects.create(name="Prensa")
        u_socio = UserModel.objects.create_user(
            username="5001", email="uno@gmail.com", password="pass"
        )
        socio_1 = Socio.objects.create(
            user=u_socio,
            legajo="50001",
            numero_socio=5001,
            first_name="Uno",
            last_name="Test",
            email="uno@gmail.com",
            subcomision=sub,
            social_year=3,
        )
        # Conflicto potencial: socio_2 ya tiene "3dos@gmail.com" y socio_3 tiene "dos@gmail.com"
        u2 = UserModel.objects.create_user(username="5002", email="3dos@gmail.com", password="pass")
        Socio.objects.create(
            user=u2,
            legajo="50002",
            numero_socio=5002,
            first_name="Dos",
            last_name="Test",
            email="3dos@gmail.com",
            subcomision=sub,
            social_year=3,
        )
        u3 = UserModel.objects.create_user(username="5003", email="dos@gmail.com", password="pass")
        socio_3 = Socio.objects.create(
            user=u3,
            legajo="50003",
            numero_socio=5003,
            first_name="Tres",
            last_name="Test",
            email="dos@gmail.com",
            subcomision=sub,
            social_year=3,
        )
        # Usuario de sistema protegido
        u_sys = UserModel.objects.create_user(
            username="sysadmin", email="aveitsistema@gmail.com", password="pass"
        )

        # Outbox PENDING y SENT
        outbox_pending = EmailOutbox.objects.create(
            to=["real@gmail.com", "cd@example.org", "aveitsistema@gmail.com"],
            cc=["copia@hotmail.com, otra@hotmail.com", "tribunal@example.org"],
            bcc=["oculto@gmail.com"],
            subject="Asunto",
            body_text="Cuerpo",
            status=EmailOutboxStatus.PENDING,
        )
        outbox_sent = EmailOutbox.objects.create(
            to=["enviado@gmail.com"],
            cc=[],
            bcc=[],
            subject="Enviado",
            body_text="Cuerpo",
            status=EmailOutboxStatus.SENT,
        )

        # Tabla legacy socio_email temporal si no existe (ej. SQLite)
        with connection.cursor() as cursor:
            existing_tables = connection.introspection.table_names()
            created_table = "socio_email" not in existing_tables
            if created_table:
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS socio_email ("
                    "compositeKey INTEGER PRIMARY KEY, "
                    "nroSocio INTEGER NOT NULL, "
                    "idEmail INTEGER NOT NULL, "
                    "email VARCHAR(45) NOT NULL, "
                    "comprobado INTEGER NOT NULL DEFAULT 1, "
                    "habilitado INTEGER NOT NULL DEFAULT 1)"
                )
            cursor.execute(
                "INSERT INTO socio_email (compositeKey, nroSocio, idEmail, email) "
                "VALUES (99500100, 5001, 0, 'correo.largo.de.prueba.legacy@gmail.com')"
            )

        try:
            call_command("prefix_end_user_emails", "--dry-run")

            socio_1.refresh_from_db()
            u_socio.refresh_from_db()
            outbox_pending.refresh_from_db()
            assert socio_1.email == "uno@gmail.com"
            assert u_socio.email == "uno@gmail.com"
            assert outbox_pending.to[0] == "real@gmail.com"

            # Ejecución real
            call_command("prefix_end_user_emails")

            socio_1.refresh_from_db()
            socio_3.refresh_from_db()
            u_socio.refresh_from_db()
            u3.refresh_from_db()
            u_sys.refresh_from_db()
            outbox_pending.refresh_from_db()
            outbox_sent.refresh_from_db()

            assert socio_1.email == "3uno@gmail.com"
            assert u_socio.email == "3uno@gmail.com"
            assert socio_3.email.startswith("3dos+")
            assert socio_3.email.endswith("@gmail.com")
            assert u3.email == "3dos@gmail.com"
            assert u_sys.email == "aveitsistema@gmail.com"

            assert outbox_pending.to == [
                "3real@gmail.com",
                "cd@example.org",
                "aveitsistema@gmail.com",
            ]
            assert outbox_pending.cc == ["3copia@hotmail.com", "tribunal@example.org"]
            assert outbox_pending.bcc == ["oculto@gmail.com"]
            assert outbox_sent.to == ["enviado@gmail.com"]

            with connection.cursor() as cursor:
                cursor.execute("SELECT email FROM socio_email WHERE compositeKey = 99500100")
                legacy_val = cursor.fetchone()[0]
            assert legacy_val.startswith("3")
            assert len(legacy_val) <= 45

            # Segunda ejecución: idempotente
            call_command("prefix_end_user_emails")
            socio_3.refresh_from_db()
            assert socio_3.email.startswith("3dos+")
        finally:
            with connection.cursor() as cursor:
                if created_table:
                    cursor.execute("DROP TABLE IF EXISTS socio_email")
                else:
                    cursor.execute("DELETE FROM socio_email WHERE compositeKey = 99500100")
