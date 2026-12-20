"""Reproduces the real production settings (config.settings.prod) against the
isolated benchmark DB / static root, to verify production-only behaviour."""

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

os.environ.setdefault("DJANGO_SECRET_KEY", "bench-" + "x" * 60)
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver")
os.environ.setdefault("DJANGO_SECURE_SSL_REDIRECT", "0")

from config.settings.prod import *  # noqa: F401,F403,E402

BENCH_DIR = PROJECT_DIR / "benchmark"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BENCH_DIR / "bench.sqlite3"),
        "OPTIONS": {"timeout": 20},
    }
}
MEDIA_ROOT = str(BENCH_DIR / "bench_media")
STATIC_ROOT = str(BENCH_DIR / "prod_staticfiles")
AI_ENABLED = False
AI_API_KEY = ""
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
SECURE_SSL_REDIRECT = False
