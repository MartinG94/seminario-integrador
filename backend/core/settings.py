"""
Django settings for the SGD-AVEIT backend (Spec 001 — Walking Skeleton).

Configuration values that vary between environments (secrets, database
credentials, debug flag) are read from environment variables / a local
`.env` file, never hardcoded. See `.env.example` for the expected keys.
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Cargar variables desde .env si existe (en la raíz del proyecto o en backend)
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = (
    os.getenv("DJANGO_SECRET_KEY")
    or "django-insecure-sgd-aveit-dev-secret-key-replace-in-production-2026"
)

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in ("true", "1", "t")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend,testserver").split(
        ","
    )
    if host.strip()
]
_vercel_url = os.getenv("VERCEL_URL", "").strip()
if _vercel_url and _vercel_url not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_vercel_url)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if _vercel_url:
    _vercel_origin = f"https://{_vercel_url}"
    if _vercel_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_vercel_origin)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Application definition
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Dependencias de terceros
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    # Módulos del núcleo
    "core",
    "accounts",
    "socios",
    # Módulos funcionales
    "padron",
    "ranking",
    "notifications",
    "expedientes",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"
ASGI_APPLICATION = "core.asgi.application"

# Database — PostgreSQL (Supabase via DATABASE_URL), MySQL 8.0 o SQLite para dev/tests
USE_SQLITE = os.getenv("USE_SQLITE", "False").lower() in ("true", "1", "t")
DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()
if (
    not USE_SQLITE
    and __name__ != "<run_path>"
    and ("pytest" in sys.modules or any("pytest" in arg for arg in sys.argv))
):
    if (
        not DATABASE_URL
        and os.getenv("DATABASE_HOST") is None
        and os.getenv("MYSQL_HOST") is None
    ):
        USE_SQLITE = True

if USE_SQLITE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("SQLITE_DATABASE_NAME", "db.sqlite3"),
        }
    }
elif DATABASE_URL:
    _db_ssl_require = os.getenv("DB_SSL_REQUIRE", "True").lower() in ("true", "1", "t")
    _db_config = dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=int(os.getenv("DB_CONN_MAX_AGE", "0")),
        ssl_require=_db_ssl_require,
    )
    _db_config["DISABLE_SERVER_SIDE_CURSORS"] = True
    DATABASES = {"default": _db_config}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.getenv("DATABASE_NAME", os.getenv("MYSQL_DATABASE", "aveit_tribunal_dev")),
            "USER": os.getenv("DATABASE_USER", os.getenv("MYSQL_USER", "aveit_dev")),
            "PASSWORD": os.getenv(
                "DATABASE_PASSWORD", os.getenv("MYSQL_PASSWORD", "aveit_dev_password_2026")
            ),
            "HOST": os.getenv("DATABASE_HOST", os.getenv("MYSQL_HOST", "db")),
            "PORT": os.getenv("DATABASE_PORT", os.getenv("MYSQL_PORT", "3306")),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
                "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "60")),
                "read_timeout": int(os.getenv("DB_READ_TIMEOUT", "60")),
            },
            "TEST": {
                "NAME": os.getenv("TEST_DATABASE_NAME"),
            },
        }
    }

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# PBKDF2 (Django default, first in the list) satisfies RNF-04 without adding
# a third-party hashing dependency (Argon2 would require `argon2-cffi`).
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# Internationalization
LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True

# Static & Media files (WhiteNoise + Supabase S3 Storage con fallback local)
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_STORAGE_BUCKET_NAME = os.getenv("AWS_STORAGE_BUCKET_NAME", "")
AWS_S3_ENDPOINT_URL = os.getenv("AWS_S3_ENDPOINT_URL", "")
AWS_S3_REGION_NAME = os.getenv("AWS_S3_REGION_NAME", "us-east-1")
AWS_S3_ADDRESSING_STYLE = "path"
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "adjuntos").strip() or "adjuntos"

_USE_S3_STORAGE = bool(
    AWS_STORAGE_BUCKET_NAME
    and AWS_S3_ENDPOINT_URL
    and AWS_ACCESS_KEY_ID
    and AWS_SECRET_ACCESS_KEY
)
_USE_SUPABASE_REST_STORAGE = bool(
    not _USE_S3_STORAGE and SUPABASE_URL and SUPABASE_SECRET_KEY
)

if _USE_S3_STORAGE:
    _DEFAULT_STORAGE_BACKEND = "storages.backends.s3.S3Storage"
elif _USE_SUPABASE_REST_STORAGE:
    _DEFAULT_STORAGE_BACKEND = "core.storage.SupabaseRestStorage"
else:
    _DEFAULT_STORAGE_BACKEND = "django.core.files.storage.FileSystemStorage"

STORAGES = {
    "default": {
        "BACKEND": _DEFAULT_STORAGE_BACKEND,
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("accounts.authentication.SocioJWTAuthentication",),
    # Deny by default (CA3): every endpoint must opt in to anonymous access
    # explicitly instead of opting out of authentication.
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "EXCEPTION_HANDLER": "core.pagination.problem_details_exception_handler",
}

# SimpleJWT Configuration
# RNF-04 / CA4: la sesión tiene duración limitada y un token vencido no da
# acceso a ningún recurso protegido.
JWT_SECRET = os.getenv("JWT_SIGNING_KEY") or SECRET_KEY
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.getenv("JWT_ACCESS_TOKEN_LIFETIME_MINUTES") or "60")
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=int(os.getenv("JWT_REFRESH_TOKEN_LIFETIME_DAYS") or "7")
    ),
    "SIGNING_KEY": JWT_SECRET,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# CORS Configuration
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:4200,http://127.0.0.1:4200",
    ).split(",")
    if origin.strip()
]

# LOGGING: a dedicated, non-propagating "security" logger is the audit trail
# required by CA4. Handlers/formatters here must never be given the raw
# request body, password fields or full tokens — only the event name, the
# username/legajo, the outcome and a timestamp (see accounts.audit, added in
# the RBAC task).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "audit": {
            "format": "%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "audit",
        },
    },
    "loggers": {
        "security": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# --- Notificaciones & Servicio de Correo (Outbox Resiliente) ---
FRONTEND_URL = os.getenv("FRONTEND_URL") or "http://localhost:4200"
_RUNNING_PYTEST = "pytest" in sys.modules or any("pytest" in arg for arg in sys.argv)
AUTO_DISPATCH_OPENING_EMAIL = (
    False
    if _RUNNING_PYTEST
    else os.getenv("AUTO_DISPATCH_OPENING_EMAIL", "False").lower() in ("true", "1", "t")
)
INTERNAL_SERVICE_KEY = os.getenv("INTERNAL_SERVICE_KEY", "aveit-internal-service-secret-2026")
EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "False").lower() in ("true", "1", "t")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "5"))
DEFAULT_FROM_EMAIL = (
    "sistema@example.org"
    if _RUNNING_PYTEST
    else os.getenv("DEFAULT_FROM_EMAIL", "aveitsistema@gmail.com")
)
EMAIL_BCC_INSTITUCIONAL = os.getenv("EMAIL_BCC_INSTITUCIONAL", "")
CD_EMAIL = "cd@example.org" if _RUNNING_PYTEST else os.getenv("CD_EMAIL", "cd@example.org")
# Destinatario de los avisos de Tribunal Ad-Hoc / convocatoria a Asamblea (Art. 95, S4-04).
COMISION_DIRECTIVA_EMAIL = (
    CD_EMAIL if _RUNNING_PYTEST else os.getenv("COMISION_DIRECTIVA_EMAIL", CD_EMAIL)
)
# Casilla del Tribunal que recibe la constancia de cada apelación de T01 (PB-02).
TRIBUNAL_EMAIL = (
    "tribunal@example.org"
    if _RUNNING_PYTEST
    else os.getenv("TRIBUNAL_EMAIL", "tribunal@example.org")
)

# Google OAuth2 Credentials (para integración con Gmail API / XOAUTH2)
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REFRESH_TOKEN = os.getenv("GOOGLE_REFRESH_TOKEN", "")
