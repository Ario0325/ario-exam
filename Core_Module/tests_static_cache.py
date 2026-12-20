"""Guards for the dev-only cache busting that removes the need for Ctrl+F5."""

import os

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import get_commands
from django.template import Context, Template
from django.test import RequestFactory, SimpleTestCase, override_settings

from config.settings.dev import FreshStaticFilesStorage
from Core_Module.management.commands.runserver import (
    Command as DevRunserverCommand,
)
from Core_Module.management.commands.runserver import NoCacheStaticFilesHandler


class FreshStaticFilesStorageTests(SimpleTestCase):
    def test_url_is_versioned_with_file_mtime_while_debugging(self):
        with override_settings(DEBUG=True):
            url = FreshStaticFilesStorage().url("css/studio.css")
        absolute = finders.find("css/studio.css")
        self.assertIsNotNone(absolute)
        stamp = int(os.path.getmtime(absolute))
        self.assertEqual(url, f"{settings.STATIC_URL}css/studio.css?v={stamp}")

    def test_url_stays_plain_outside_debug(self):
        with override_settings(DEBUG=False):
            url = FreshStaticFilesStorage().url("css/studio.css")
        self.assertEqual(url, f"{settings.STATIC_URL}css/studio.css")

    def test_unknown_asset_keeps_plain_url(self):
        with override_settings(DEBUG=True):
            url = FreshStaticFilesStorage().url("css/does-not-exist.css")
        self.assertEqual(url, f"{settings.STATIC_URL}css/does-not-exist.css")

    def test_template_static_tag_emits_versioned_url(self):
        with override_settings(DEBUG=True):
            rendered = Template(
                "{% load static %}{% static 'css/studio.css' %}"
            ).render(Context())
        self.assertRegex(rendered, r"^/static/css/studio\.css\?v=\d+$")


class NoCacheStaticFilesHandlerTests(SimpleTestCase):
    def test_static_responses_forbid_browser_caching(self):
        handler = NoCacheStaticFilesHandler(lambda environ, start_response: None)
        request = RequestFactory().get("/static/css/studio.css")
        response = handler.serve(request)
        try:
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response["Pragma"], "no-cache")
            self.assertEqual(response["Expires"], "0")
        finally:
            response.close()


class DevRunserverCommandTests(SimpleTestCase):
    def test_project_runserver_command_takes_precedence(self):
        self.assertEqual(get_commands()["runserver"], "Core_Module")

    def test_static_handler_is_wrapped_and_can_be_disabled(self):
        command = DevRunserverCommand()
        with override_settings(DEBUG=True):
            wrapped = command.get_handler(use_static_handler=True, insecure_serving=False)
            plain = command.get_handler(use_static_handler=False, insecure_serving=False)
        self.assertIsInstance(wrapped, NoCacheStaticFilesHandler)
        self.assertNotIsInstance(plain, NoCacheStaticFilesHandler)

    def test_insecure_serving_without_debug_still_skips_browser_cache(self):
        command = DevRunserverCommand()
        with override_settings(DEBUG=False):
            handler = command.get_handler(use_static_handler=True, insecure_serving=True)
        self.assertIsInstance(handler, NoCacheStaticFilesHandler)
