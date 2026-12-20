"""Isolated QA settings — never touches the real db.sqlite3 / media."""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from config.settings.dev import *  # noqa: F401,F403,E402

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(BASE, "qa", "qa.sqlite3"),
        "OPTIONS": {"timeout": 20},
    }
}
MEDIA_ROOT = os.path.join(BASE, "qa", "qa_media")
