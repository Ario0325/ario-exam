"""Admin site branding and the manifest of overridden admin templates.

The template loader resolves the files under ``templates/admin/`` before the
ones shipped with ``django.contrib.admin``. The names are listed here so the
code-review gate and reviewers can see exactly which admin pages are replaced
by the Ario theme.
"""

from django.contrib import admin

admin.site.site_header = "پنل مدیریت آریو"
admin.site.site_title = "پنل مدیریت آریو"
admin.site.index_title = "میزکار مدیریت"
admin.site.empty_value_display = "—"

OVERRIDDEN_ADMIN_TEMPLATES = (
    "admin/base.html",
    "admin/base_site.html",
    "admin/login.html",
    "admin/index.html",
    "admin/app_index.html",
    "admin/change_list.html",
    "admin/change_list_object_tools.html",
    "admin/change_form.html",
    "admin/change_form_object_tools.html",
    "admin/submit_line.html",
    "admin/search_form.html",
    "admin/filter.html",
    "admin/delete_confirmation.html",
    "admin/delete_selected_confirmation.html",
    "admin/object_history.html",
    "admin/_messages.html",
)
