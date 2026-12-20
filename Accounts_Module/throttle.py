"""Dependency-free brute-force throttling backed by the database.

The locmem cache is not usable here: it resets on every autoreload and is not
shared across worker processes, so a database table is the leanest correct store.
"""

import hashlib
from datetime import timedelta

from django.utils import timezone

from .models import LoginAttempt

WINDOW = timedelta(minutes=10)
MAX_FAILURES = 5


def client_ip(request):
    return (request.META.get("REMOTE_ADDR") or "unknown") if request else "unknown"


def key_for(email="", ip=""):
    digest = hashlib.sha256(f"{(email or '').lower()}|{ip}".encode())
    return digest.hexdigest()


def _recent(key):
    return LoginAttempt.objects.filter(
        key_hash=key, created_at__gte=timezone.now() - WINDOW
    )


def failures(key):
    return _recent(key).count()


def retry_after(key):
    """Seconds until the oldest counted failure leaves the window."""
    oldest = _recent(key).order_by("created_at").first()
    if oldest is None:
        return 0
    remaining = oldest.created_at + WINDOW - timezone.now()
    return max(0, int(remaining.total_seconds()))


def is_blocked(key):
    return failures(key) >= MAX_FAILURES


def record(email, ip):
    LoginAttempt.objects.create(email=(email or "")[:254], key_hash=key_for(email, ip))


def reset(email, ip):
    LoginAttempt.objects.filter(key_hash=key_for(email, ip)).delete()
