"""Production settings. Every secret comes from the environment."""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env_bool

#: Placeholders copied from ``.env.example`` or generated as insecure.
INSECURE_SECRET_KEYS = {
    "dev-only-change-me-ario-exam",
    "django-insecure-change-me",
    "change-me",
}

_secret_key = os.environ.get("DJANGO_SECRET_KEY", "")
if (
    not _secret_key
    or _secret_key in INSECURE_SECRET_KEYS
    or _secret_key.startswith("django-insecure-")
    or len(_secret_key) < 50
):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a long random value in production "
        "(at least 50 characters; never reuse the .env.example placeholder)."
    )

if not os.environ.get("DJANGO_ALLOWED_HOSTS"):
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must be set in production "
        "(comma-separated hostnames, e.g. ario.site,www.ario.site)."
    )

DEBUG = False

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Hashed static names give permanent cacheability. Requires `collectstatic`
# before the first request; set DJANGO_STATIC_MANIFEST=0 to opt out.
if env_bool("DJANGO_STATIC_MANIFEST", True):
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
        },
    }

# WhiteNoise serves the collected static files straight from the WSGI app with
# compression and correct cache headers: hashed (manifest) names get
# `max-age=315360000, immutable`, everything else gets WHITENOISE_MAX_AGE.
# This keeps static delivery fast even when no reverse proxy sits in front.
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(2, "whitenoise.middleware.WhiteNoiseMiddleware")
WHITENOISE_MAX_AGE = 86400
