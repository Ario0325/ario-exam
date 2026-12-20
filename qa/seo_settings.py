"""Isolated SEO audit settings: DEBUG=False on the QA database copy."""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from qa.settings import *  # noqa: F401,F403,E402

DEBUG = False
ALLOWED_HOSTS = ["*"]
