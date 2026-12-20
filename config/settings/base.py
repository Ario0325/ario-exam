"""Base settings shared by every environment."""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _load_dotenv(path):
    """Load ``KEY=VALUE`` lines from a local ``.env`` file without extra deps.

    Existing environment variables always win, so a shell export overrides the
    file. Lines starting with ``#`` and blank lines are ignored; a single pair
    of surrounding quotes is stripped.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=None):
    value = os.environ.get(name)
    if not value:
        return list(default or [])
    return [item.strip() for item in value.split(",") if item.strip()]


def env_int(name, default):
    """Read an integer from the environment; fall back safely on bad input."""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def env_float(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-change-me-ario-exam")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", [])
SITE_URL = env("ARIO_SITE_URL", "https://arioexam.ir").rstrip("/")

INSTALLED_APPS = [
    # Core_Module sits first so its dev-only `runserver` override takes
    # precedence over django.contrib.staticfiles (an app can only override a
    # management command of an app listed after it). Core_Module has no
    # concrete models or templates, so the order changes nothing else.
    "Core_Module.apps.CoreConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "Accounts_Module.apps.AccountsConfig",
    "Exams_Module.apps.ExamsConfig",
    "Questions_Module.apps.QuestionsConfig",
    "Attempts_Module.apps.AttemptsConfig",
    "Classes_Module.apps.ClassesConfig",
    "Notifications_Module.apps.NotificationsConfig",
    "AI_Module.apps.AIConfig",
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.csrf",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "Core_Module.context_processors.ario",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Local default: SQLite, zero setup. Set ARIO_DB_BACKEND=postgres to switch
# to PostgreSQL (requires `pip install "psycopg[binary]"`) without code changes.
if env("ARIO_DB_BACKEND", "sqlite").strip().lower() in {"postgres", "postgresql"}:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("ARIO_DB_NAME", "ario_exam"),
            "USER": env("ARIO_DB_USER", "ario"),
            "PASSWORD": env("ARIO_DB_PASSWORD", ""),
            "HOST": env("ARIO_DB_HOST", "127.0.0.1"),
            "PORT": env("ARIO_DB_PORT", "5432"),
            "CONN_MAX_AGE": 30,
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": {"timeout": 20},
        }
    }

AUTH_USER_MODEL = "Accounts_Module.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
# Tests that upload an answer file would otherwise pile leftovers into the real
# media folder, so the test runner writes them to a throwaway directory.
MEDIA_ROOT = BASE_DIR / ("_test_media" if "test" in sys.argv else "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "attempts:student_dashboard"
LOGOUT_REDIRECT_URL = "core:home"

# Password-reset links stay valid for one hour instead of Django's three days.
PASSWORD_RESET_TIMEOUT = 60 * 60

EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", "آریو <no-reply@arioexam.ir>")

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# --- هوش مصنوعی (FreeModel — سازگار با OpenAI) ---
# کلید فقط در محیط/‌.env نگه داشته می‌شود و هرگز در کد یا قالب نمی‌آید.
AI_ENABLED = env_bool("AI_ENABLED", True)
AI_API_KEY = env("AI_API_KEY") or env("FREEMODEL_API_KEY", "")
AI_BASE_URL = env("AI_BASE_URL", "https://freemodel.in/v1").rstrip("/")
AI_MODEL = env("AI_MODEL", "deepseek-v4.1-flash-1017")
AI_TIMEOUT = env_int("AI_TIMEOUT", 90)
AI_MAX_RETRIES = env_int("AI_MAX_RETRIES", 2)
AI_RETRY_MAX_WAIT = env_float("AI_RETRY_MAX_WAIT", 12.0)
AI_RATE_LIMIT_CALLS = env_int("AI_RATE_LIMIT_CALLS", 30)
AI_RATE_LIMIT_WINDOW_MINUTES = env_int("AI_RATE_LIMIT_WINDOW_MINUTES", 10)
AI_DAILY_TOKEN_LIMIT = env_int("AI_DAILY_TOKEN_LIMIT", 300_000)
AI_GRADE_BATCH_SIZE = env_int("AI_GRADE_BATCH_SIZE", 6)
AI_GRADE_ANSWER_MAX_CHARS = env_int("AI_GRADE_ANSWER_MAX_CHARS", 1500)
AI_LOW_CONFIDENCE = env_int("AI_LOW_CONFIDENCE", 60)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
