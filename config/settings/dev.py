"""Local development settings."""

import os

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage

from .base import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

INTERNAL_IPS = ["127.0.0.1"]


class FreshStaticFilesStorage(StaticFilesStorage):
    """Version static URLs with the file's modification time while developing.

    Browsers cache CSS/JS/images on their own when a response has no cache
    headers, which used to force a hard reload (Ctrl+F5) after every edit.
    A changing ``?v=<mtime>`` query makes each edited file a brand-new URL, so
    a normal reload always fetches the latest styles and scripts. Outside
    DEBUG (tests, production) URLs stay untouched.
    """

    def url(self, name):
        url = super().url(name)
        if not settings.DEBUG:
            return url
        absolute = finders.find(name)
        if not absolute:
            return url
        try:
            stamp = int(os.path.getmtime(absolute))
        except OSError:
            return url
        return f"{url}?v={stamp}"


STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "config.settings.dev.FreshStaticFilesStorage"},
}
