"""Verifies the production static-files pipeline (P0-1 regression).

Runs `collectstatic` with the real `config.settings.prod` (ManifestStaticFilesStorage)
and renders the public pages, asserting no 500 / no missing-manifest errors.
"""

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import prod_check_settings  # noqa: E402,F401  (sets prod env + bench paths)
import django  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "benchmark.prod_check_settings")
django.setup()

from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402
from django.conf import settings  # noqa: E402

print("staticfiles backend:", settings.STORAGES["staticfiles"]["BACKEND"])
call_command("collectstatic", interactive=False, verbosity=0)

client = Client()
pages = ["/", "/exams/", "/login/", "/register/", "/forgot-password/", "/site.webmanifest"]
failed = 0
for url in pages:
    try:
        resp = client.get(url)
        body = b"".join(resp.streaming_content) if resp.streaming else resp.content
        marker = b'data-static="/static/"' in body or b"data-static='/static/'" in body
        print(f"{url:22s} -> {resp.status_code}  bytes={len(body)}  data-static={marker}")
        if resp.status_code != 200:
            failed += 1
    except Exception as exc:  # noqa: BLE001
        failed += 1
        print(f"{url:22s} -> ERROR {type(exc).__name__}: {exc}")

# Confirm manifest is actually used (hashed file names in rendered HTML).
html = client.get("/").content.decode("utf-8", "replace")
import re

hashed = re.findall(r'/static/[^"\']+\.[0-9a-f]{12}\.(?:css|js|woff2?|png|svg|jpg|webp)', html)
print("hashed static references on home:", len(hashed))
if not hashed:
    failed += 1
    print("ERROR: no hashed static references found")

sys.exit(1 if failed else 0)
