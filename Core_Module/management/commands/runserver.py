"""Development ``runserver`` that stops browsers from caching static files.

Django's stock dev static handler sends no cache headers at all, so Chrome
falls back to heuristic caching and keeps serving old CSS/JS after an edit.
This command wraps the static handler and marks every static response
``no-store``. Together with the mtime-busting URLs in ``config.settings.dev``
a plain reload (F5) always shows the latest assets — no Ctrl+F5 needed.

Production is unaffected: with ``DEBUG=False`` (and no ``--insecure``) the
plain WSGI application is returned and static files are served by the web
server from the manifest-hashed ``collectstatic`` output.
"""

from django.conf import settings
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.contrib.staticfiles.management.commands.runserver import (
    Command as StaticFilesRunserverCommand,
)
from django.core.management.commands.runserver import Command as BaseRunserverCommand


class NoCacheStaticFilesHandler(StaticFilesHandler):
    """Static files handler whose responses must never be cached by the browser."""

    def serve(self, request):
        response = super().serve(request)
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response["Pragma"] = "no-cache"
        response["Expires"] = "0"
        return response


class Command(StaticFilesRunserverCommand):
    def get_handler(self, *args, **options):
        handler = BaseRunserverCommand.get_handler(self, *args, **options)
        if options["use_static_handler"] and (
            settings.DEBUG or options["insecure_serving"]
        ):
            return NoCacheStaticFilesHandler(handler)
        return handler
