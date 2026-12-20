"""Isolated settings for the benchmark/load-test harness.

Nothing here touches the real ``db.sqlite3``, ``media/`` or the AI provider:

* the database is a throw-away copy at ``benchmark/bench.sqlite3``;
* uploaded media and collected static files live under ``benchmark/``;
* AI is hard-disabled (no key, no network calls, zero token usage).

Two profiles are supported through ``BENCH_PROFILE``:

* ``prodlike`` (default): ``DEBUG=False``, WhiteNoise compressed+manifest static
  files (what a real deployment would look like behind a WSGI server);
* ``dev``: ``DEBUG=True`` (what ``manage.py runserver`` does locally).
"""

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from config.settings.base import *  # noqa: F401,F403,E402
from config.settings.base import BASE_DIR  # noqa: E402

BENCH_DIR = PROJECT_DIR / "benchmark"
BENCH_PROFILE = os.environ.get("BENCH_PROFILE", "prodlike").strip().lower()

DEBUG = BENCH_PROFILE == "dev"

ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]

BENCH_DB_BACKEND = os.environ.get("BENCH_DB_BACKEND", "sqlite").strip().lower()
if BENCH_DB_BACKEND in {"postgres", "postgresql"}:
    # Same PostgreSQL server as production; a throw-away ``ario_bench`` database.
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("BENCH_DB_NAME", "ario_bench"),
            "USER": os.environ.get("BENCH_DB_USER", "ario"),
            "PASSWORD": os.environ.get("BENCH_DB_PASSWORD") or os.environ.get("ARIO_DB_PASSWORD", ""),
            "HOST": os.environ.get("BENCH_DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("BENCH_DB_PORT", "5432"),
            "CONN_MAX_AGE": int(os.environ.get("BENCH_DB_CONN_MAX_AGE", "30")),
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(BENCH_DIR / "bench.sqlite3"),
            "OPTIONS": {"timeout": 20},
        }
    }

MEDIA_ROOT = str(BENCH_DIR / "bench_media")
STATIC_ROOT = str(BENCH_DIR / "staticfiles")

# --- AI: completely disabled. Never spend the user's tokens while benchmarking.
AI_ENABLED = False
AI_API_KEY = ""
AI_BASE_URL = "http://127.0.0.1:9/ai-disabled"
AI_MAX_RETRIES = 0
AI_TIMEOUT = 1

# Console e-mail backend is already the base default; keep it explicit.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Same hostnames the benchmark servers bind to.
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8020",
    "http://127.0.0.1:8021",
    "http://127.0.0.1:8022",
    "http://127.0.0.1:8030",
]

if DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
else:
    MIDDLEWARE = [
        "django.middleware.gzip.GZipMiddleware",
        "django.middleware.security.SecurityMiddleware",
        "whitenoise.middleware.WhiteNoiseMiddleware",
        *MIDDLEWARE[1:],
    ]
    # The real prod profile: manifest-hashed static files (P0-1 is fixed) served
    # by WhiteNoise with compression and far-future caching for hashed names.
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        },
    }
    WHITENOISE_MAX_AGE = 86400

# Quieter logs for load tests (errors still go to stderr).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("BENCH_LOG_LEVEL", "WARNING")},
}

# --- Optional SQLite tuning used ONLY by the benchmark scenarios -------------
# BENCH_SQLITE_TUNED=1  -> per-connection PRAGMA synchronous=NORMAL + busy_timeout
# BENCH_TX_MODE=IMMEDIATE -> Django 5.1+ SQLite transaction_mode (BEGIN IMMEDIATE)
if env_bool("BENCH_SQLITE_TUNED", False) and BENCH_DB_BACKEND == "sqlite":
    if env("BENCH_TX_MODE"):
        DATABASES["default"]["OPTIONS"]["transaction_mode"] = env("BENCH_TX_MODE").upper()

    from django.db.backends.signals import connection_created

    def _bench_sqlite_pragmas(sender, connection, **kwargs):
        if connection.vendor == "sqlite":
            with connection.cursor() as cursor:
                cursor.execute("PRAGMA busy_timeout=20000")
                cursor.execute("PRAGMA synchronous=NORMAL")

    connection_created.connect(_bench_sqlite_pragmas, weak=False, dispatch_uid="bench_sqlite_pragmas")
