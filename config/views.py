from django.shortcuts import render


def handler403(request, exception=None):
    return render(request, "403.html", status=403)


def handler404(request, exception=None):
    return render(request, "404.html", status=404)


def handler500(request):
    return render(request, "500.html", status=500)


def private_media_denied(request, *args, **kwargs):
    """Refuse raw /media/ URLs.

    ``django.views.defaults.permission_denied`` needs an ``exception`` argument
    and blows up with a 500 traceback page when mounted as a plain view, so the
    project's own 403 page is used instead.
    """
    return handler403(request)
