"""Pruebas unitarias de compatibilidad PostgreSQL (Supabase), WhiteNoise y S3 Storage."""

import importlib
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest
from django.conf import settings as django_settings
from django.core.files.base import ContentFile

from core.storage import SupabaseRestStorage
from ranking.management.commands.load_legacy_schema import Command as LoadLegacyCommand


class TestPostgreSQLSettings:
    """Valida la configuración de producción en core/settings.py."""

    def test_whitenoise_and_proxy_ssl_headers_configured(self) -> None:
        middleware = list(django_settings.MIDDLEWARE)
        sec_idx = middleware.index("django.middleware.security.SecurityMiddleware")
        wn_idx = middleware.index("whitenoise.middleware.WhiteNoiseMiddleware")
        assert wn_idx == sec_idx + 1
        assert django_settings.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
        assert (
            django_settings.STORAGES["staticfiles"]["BACKEND"]
            == "whitenoise.storage.CompressedStaticFilesStorage"
        )
        assert (
            django_settings.STORAGES["default"]["BACKEND"]
            == "django.core.files.storage.FileSystemStorage"
        )
        assert django_settings.MEDIA_URL == "/media/"
        assert django_settings.MEDIA_ROOT == django_settings.BASE_DIR / "media"

    def test_database_url_and_s3_storage_env_loading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("USE_SQLITE", "False")
        monkeypatch.setenv(
            "DATABASE_URL",
            "postgresql://postgres.ref:secret@aws-0-sa-east-1.pooler.supabase.com:6543/postgres",
        )
        monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", ".vercel.app,localhost")
        monkeypatch.setenv("DJANGO_CSRF_TRUSTED_ORIGINS", "https://sgd-aveit.vercel.app")
        monkeypatch.setenv("VERCEL_URL", "sgd-aveit-preview.vercel.app")
        monkeypatch.setenv("AWS_STORAGE_BUCKET_NAME", "sgd-aveit-adjuntos")
        monkeypatch.setenv(
            "AWS_S3_ENDPOINT_URL", "https://example.supabase.co/storage/v1/s3"
        )
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")

        # Recargar core.settings en un módulo aislado sin mutar django.conf.settings
        spec = importlib.util.spec_from_file_location(
            "_test_pg_settings_isolated",
            Path(django_settings.BASE_DIR) / "core" / "settings.py",
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_test_pg_settings_isolated"] = mod
        try:
            spec.loader.exec_module(mod)
            db = mod.DATABASES["default"]
            assert db["ENGINE"] == "django.db.backends.postgresql"
            assert db["CONN_MAX_AGE"] == 0
            assert db["DISABLE_SERVER_SIDE_CURSORS"] is True
            assert db["OPTIONS"].get("sslmode") == "require"
            assert ".vercel.app" in mod.ALLOWED_HOSTS
            assert "sgd-aveit-preview.vercel.app" in mod.ALLOWED_HOSTS
            assert mod.CSRF_TRUSTED_ORIGINS == [
                "https://sgd-aveit.vercel.app",
                "https://sgd-aveit-preview.vercel.app",
            ]
            assert mod.STORAGES["default"]["BACKEND"] == "storages.backends.s3.S3Storage"
            assert mod.AWS_S3_ADDRESSING_STYLE == "path"
            assert mod.AWS_DEFAULT_ACL is None
            assert mod.AWS_QUERYSTRING_AUTH is True
        finally:
            sys.modules.pop("_test_pg_settings_isolated", None)

    def test_postgres_url_fallback_when_database_url_absent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("USE_SQLITE", "False")
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setenv(
            "POSTGRES_URL",
            "postgresql://postgres.ref:secret@aws-0-sa-east-1.pooler.supabase.com:6543/postgres",
        )
        spec = importlib.util.spec_from_file_location(
            "_test_pg_url_fallback",
            Path(django_settings.BASE_DIR) / "core" / "settings.py",
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_test_pg_url_fallback"] = mod
        try:
            spec.loader.exec_module(mod)
            assert mod.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
            assert mod.DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] is True
        finally:
            sys.modules.pop("_test_pg_url_fallback", None)


class TestLegacySchemaPostgresTranslation:
    """Verifica que load_legacy_schema traduzca el esquema legado a DDL/DML válido de PostgreSQL."""

    def test_translates_legacy_schema_without_mysql_artifacts(self) -> None:
        schema_path = (
            Path(django_settings.BASE_DIR).parent
            / "docs"
            / "analisis-proceso-actual"
            / "sistema-actual"
            / "sistema_actual_legado_schema.sql"
        )
        raw_sql = schema_path.read_text(encoding="utf-8")
        cmd = LoadLegacyCommand()
        stmts, identity_cols = cmd._adapt_mysql_to_postgresql(raw_sql, clean=False)

        assert len(stmts) > 40
        assert ("socio_lista", "nroSocio") in identity_cols
        assert ("socio_tiposubcomision", "codSubcomision") in identity_cols

        for stmt in stmts:
            assert "`" not in stmt, f"Backtick residual en PostgreSQL: {stmt[:120]}"
            assert "ENGINE=InnoDB" not in stmt
            assert "AUTO_INCREMENT" not in stmt.upper()
            assert "ON DUPLICATE KEY" not in stmt.upper()
            assert "TINYINT" not in stmt.upper()

        socio_lista_ddl = next(s for s in stmts if 'CREATE TABLE IF NOT EXISTS "socio_lista"' in s)
        assert '"nroSocio" INTEGER GENERATED BY DEFAULT AS IDENTITY NOT NULL' in socio_lista_ddl
        assert '"ingresante" BOOLEAN NOT NULL DEFAULT FALSE' in socio_lista_ddl
        assert '"forzarCambioClave" BOOLEAN NOT NULL DEFAULT FALSE' in socio_lista_ddl

        socio_insert = next(s for s in stmts if 'INSERT INTO "socio_lista"' in s)
        assert "FALSE" in socio_insert
        assert "ON CONFLICT DO NOTHING" in socio_insert

    def test_migration_0012_and_0019_emit_valid_postgres_ddl(self) -> None:
        mig_0012 = importlib.import_module(
            "expedientes.migrations.0012_reuniones_asistencias_y_apercibimientos"
        )
        mig_0019 = importlib.import_module(
            "expedientes.migrations.0019_reglamento_abm_auditoria_seed"
        )

        executed: list[str] = []
        fake_cursor = MagicMock()
        fake_cursor.execute.side_effect = lambda sql, *a, **kw: executed.append(sql)
        fake_cursor.fetchone.return_value = (0,)
        fake_cursor.__enter__.return_value = fake_cursor

        fake_conn = MagicMock()
        fake_conn.vendor = "postgresql"
        fake_conn.cursor.return_value = fake_cursor

        fake_editor = MagicMock()
        fake_editor.connection = fake_conn

        mig_0012.create_tables_if_not_exists(MagicMock(), fake_editor)
        mig_0019.ensure_tables_and_columns(MagicMock(), fake_editor)

        assert len(executed) >= 12
        for sql in executed:
            assert "`" not in sql, f"Backtick encontrado en DDL PostgreSQL: {sql[:100]}"
            assert "ENGINE=InnoDB" not in sql
            assert "AUTO_INCREMENT" not in sql.upper()
            assert "PRAGMA" not in sql.upper()
            assert "ON DUPLICATE KEY" not in sql.upper()


class TestSupabaseRestStorage:
    """Verifica el backend SupabaseRestStorage y su selección en settings.py."""

    def test_settings_selects_supabase_rest_storage_when_s3_keys_absent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("USE_SQLITE", "True")
        monkeypatch.setenv("AWS_STORAGE_BUCKET_NAME", "adjuntos")
        monkeypatch.setenv(
            "AWS_S3_ENDPOINT_URL", "https://projref.supabase.co/storage/v1/s3"
        )
        monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
        monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
        monkeypatch.setenv("SUPABASE_URL", "https://projref.supabase.co")
        monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test_key")
        monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "adjuntos")

        spec = importlib.util.spec_from_file_location(
            "_test_supabase_rest_settings",
            Path(django_settings.BASE_DIR) / "core" / "settings.py",
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_test_supabase_rest_settings"] = mod
        try:
            spec.loader.exec_module(mod)
            assert mod.STORAGES["default"]["BACKEND"] == "core.storage.SupabaseRestStorage"
            assert mod.SUPABASE_STORAGE_BUCKET == "adjuntos"
        finally:
            sys.modules.pop("_test_supabase_rest_settings", None)

    def test_save_open_exists_delete_and_signed_url(self) -> None:
        storage = SupabaseRestStorage(
            base_url="https://projref.supabase.co",
            api_key="sb_secret_test",
            bucket="adjuntos",
            signed_url_ttl=3600,
        )

        # 1. _save
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.read.return_value = b'{"Key": "adjuntos/t01/doc.pdf"}'
        with patch("core.storage.urlopen", return_value=mock_resp) as mock_open:
            saved = storage._save("t01/doc.pdf", ContentFile(b"%PDF-1.4"))
            assert saved == "t01/doc.pdf"
            req = mock_open.call_args.args[0]
            assert req.get_method() == "POST"
            assert req.full_url == "https://projref.supabase.co/storage/v1/object/adjuntos/t01/doc.pdf"
            assert req.get_header("Apikey") == "sb_secret_test"
            assert req.get_header("Authorization") == "Bearer sb_secret_test"
            assert req.get_header("X-upsert") == "true"
            assert req.get_header("Content-type") == "application/pdf"
            assert req.data == b"%PDF-1.4"

        # 2. _open
        mock_open_resp = MagicMock()
        mock_open_resp.__enter__.return_value = mock_open_resp
        mock_open_resp.read.return_value = b"%PDF-1.4"
        with patch("core.storage.urlopen", return_value=mock_open_resp) as mock_open:
            f = storage._open("t01/doc.pdf")
            assert f.read() == b"%PDF-1.4"
            req = mock_open.call_args.args[0]
            assert req.get_method() == "GET"

        # 3. exists (200 -> True, 404 -> False)
        with patch("core.storage.urlopen", return_value=mock_resp) as mock_open:
            assert storage.exists("t01/doc.pdf") is True
            assert mock_open.call_args.args[0].get_method() == "HEAD"

        not_found = HTTPError(
            url="https://projref.supabase.co/storage/v1/object/adjuntos/missing.pdf",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=None,
        )
        with patch("core.storage.urlopen", side_effect=not_found):
            assert storage.exists("missing.pdf") is False

        # 4. delete
        with patch("core.storage.urlopen", return_value=mock_resp) as mock_open:
            storage.delete("t01/doc.pdf")
            assert mock_open.call_args.args[0].get_method() == "DELETE"

        # 5. url (signed URL)
        mock_sign_resp = MagicMock()
        mock_sign_resp.__enter__.return_value = mock_sign_resp
        mock_sign_resp.read.return_value = json.dumps(
            {"signedURL": "/object/sign/adjuntos/t01/doc.pdf?token=abc123"}
        ).encode("utf-8")
        with patch("core.storage.urlopen", return_value=mock_sign_resp) as mock_open:
            signed = storage.url("t01/doc.pdf")
            assert (
                signed
                == "https://projref.supabase.co/storage/v1/object/sign/adjuntos/t01/doc.pdf?token=abc123"
            )
            req = mock_open.call_args.args[0]
            assert req.get_method() == "POST"
            assert req.full_url == (
                "https://projref.supabase.co/storage/v1/object/sign/adjuntos/t01/doc.pdf"
            )
            assert json.loads(req.data.decode("utf-8")) == {"expiresIn": 3600}
