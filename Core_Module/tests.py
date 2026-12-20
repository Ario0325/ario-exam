"""Guards that hold without a browser: sprite wiring, CSS promises, dialog labels."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from Accounts_Module.models import User
from config.views import private_media_denied

ROOT = Path(settings.BASE_DIR)
TEMPLATES = sorted((ROOT / "templates").rglob("*.html"))
STYLESHEETS = sorted((ROOT / "static" / "css").glob("*.css"))
SCRIPTS = sorted((ROOT / "static" / "js").glob("*.js"))
MODULE_PY = sorted(
    path
    for module in ROOT.glob("*_Module")
    for path in module.glob("*.py")
    if path.name != "tests.py"
)


def sprite_ids():
    svg = (ROOT / "static" / "img" / "icons.svg").read_text(encoding="utf-8")
    return set(re.findall(r'<symbol id="([^"]+)"', svg))


def referenced_icons():
    found = set()
    for path in TEMPLATES:
        found |= set(re.findall(r"#(i-[a-z0-9-]+)", path.read_text(encoding="utf-8")))
    for path in MODULE_PY:
        found |= set(re.findall(r'"(i-[a-z0-9-]+)"', path.read_text(encoding="utf-8")))
    for path in SCRIPTS:
        text = path.read_text(encoding="utf-8")
        found |= {f"i-{name}" for name in re.findall(r"icon\('([a-z0-9-]+)'\)", text)}
        found |= set(re.findall(r"#(i-[a-z0-9-]+)", text))
    return found


class IconSpriteTests(SimpleTestCase):
    def test_every_referenced_symbol_is_defined(self):
        missing = sorted(referenced_icons() - sprite_ids())
        self.assertEqual(missing, [])


class StylesheetPromiseTests(SimpleTestCase):
    def test_notification_actions_are_never_hidden(self):
        pattern = re.compile(r"([^{}]*notif-actions[^{}]*)\{([^{}]*)\}")
        for path in STYLESHEETS:
            css = path.read_text(encoding="utf-8")
            for selectors, body in pattern.findall(css):
                self.assertNotIn("display: none", body, f"{path.name}: {selectors}")
                self.assertNotIn("display:none", body, f"{path.name}: {selectors}")

    def test_each_stylesheet_reduces_motion_exactly_once(self):
        for path in STYLESHEETS:
            css = path.read_text(encoding="utf-8")
            self.assertEqual(
                css.count("@media (prefers-reduced-motion"),
                1,
                f"{path.name} should keep its reduced-motion rules in one block",
            )

    def test_no_template_ships_a_dead_anchor(self):
        for path in TEMPLATES:
            self.assertNotIn('href="#"', path.read_text(encoding="utf-8"), str(path))


class PrivateMediaGuardTests(SimpleTestCase):
    factory = RequestFactory()

    def test_raw_upload_url_gets_the_project_403_and_not_a_traceback(self):
        # DEBUG mounts this view directly on /media/uploads/, so it has to work
        # without the ``exception`` argument Django passes to real handlers.
        request = self.factory.get("/media/uploads/attempts/1/secret.png")
        request.user = AnonymousUser()
        response = private_media_denied(request)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b"Traceback", response.content)


class DialogMarkupTests(TestCase):
    def test_every_dialog_is_named_by_a_title_that_exists(self):
        user = User.objects.create_user(
            email="dialog@test.local",
            password="StrongPass1404!",
            full_name="کاربر گفت‌وگو",
            role=User.Role.STUDENT,
        )
        self.client.force_login(user)
        html = self.client.get(reverse("accounts:settings")).content.decode("utf-8")
        dialogs = re.findall(r"<dialog\b[^>]*>", html)
        self.assertTrue(dialogs, "the settings page is expected to own a dialog")
        for tag in dialogs:
            match = re.search(r'aria-labelledby="([^"]+)"', tag)
            self.assertIsNotNone(match, tag)
            self.assertIn(f'id="{match.group(1)}"', html, tag)
