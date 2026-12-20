from urllib.parse import urlparse

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from Exams_Module.selectors import published_exams


class ArioSitemap(Sitemap):
    """Build sitemap URLs from the canonical SITE_URL, not the request host.

    This keeps the sitemap on the canonical domain even when the site is
    reached through www, an IP address, or a local development host.
    """

    def get_domain(self, site=None):
        parsed = urlparse(settings.SITE_URL)
        return parsed.netloc or settings.SITE_URL

    def get_protocol(self, protocol=None):
        return urlparse(settings.SITE_URL).scheme or "https"


class StaticViewSitemap(ArioSitemap):
    priority = 0.8
    changefreq = "weekly"

    def items(self):
        return ["core:home", "exams:list", "attempts:verify"]

    def location(self, item):
        return reverse(item)


class ExamSitemap(ArioSitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return published_exams().order_by("-published_at")

    def lastmod(self, obj):
        return obj.updated_at
