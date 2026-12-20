from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path, re_path

from config.views import private_media_denied
from Core_Module.sitemaps import ExamSitemap, StaticViewSitemap

sitemaps = {
    "static": StaticViewSitemap,
    "exams": ExamSitemap,
}

handler403 = "config.views.handler403"
handler404 = "config.views.handler404"
handler500 = "config.views.handler500"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("Core_Module.urls")),
    path("", include("Accounts_Module.urls")),
    path("", include("Exams_Module.urls")),
    path("", include("Questions_Module.urls")),
    path("", include("Attempts_Module.urls")),
    path("", include("Classes_Module.urls")),
    path("", include("Notifications_Module.urls")),
    path("", include("AI_Module.urls")),
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="sitemap",
    ),
]

if settings.DEBUG:
    # Uploaded answers are private. Block the raw /media/uploads/ mapping even in
    # development so the only way in is the ownership-checked attempts:file view.
    urlpatterns += [re_path(r"^media/uploads/", private_media_denied)]
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
