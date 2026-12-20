import json
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django import template
from django.utils import timezone
from django.utils.safestring import mark_safe

try:
    import jdatetime
except ImportError:  # pragma: no cover
    jdatetime = None

register = template.Library()

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


@register.filter
def fa_digits(value):
    if value is None:
        return ""
    return str(value).translate(PERSIAN_DIGITS)


@register.filter
def fa_num(value, decimals=0):
    if value in (None, ""):
        return "۰"
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return fa_digits(value)
    formatted = f"{number:,.{int(decimals)}f}"
    return fa_digits(formatted).replace(",", "٬").replace(".", "٫")


@register.filter
def jalali(value, fmt="%Y/%m/%d"):
    if value is None or jdatetime is None:
        return ""
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value).replace(tzinfo=None)
        converted = jdatetime.datetime.fromgregorian(datetime=value)
    else:
        converted = jdatetime.date.fromgregorian(date=value)
    result = converted.strftime(fmt)
    for english, persian in zip(
        jdatetime.date.j_months_en, jdatetime.date.j_months_fa, strict=False
    ):
        result = result.replace(english, persian)
    for english, persian in zip(
        jdatetime.date.j_weekdays_en, jdatetime.date.j_weekdays_fa, strict=False
    ):
        result = result.replace(english, persian)
    return fa_digits(result)


@register.filter
def duration(seconds):
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "۰ دقیقه"
    minutes = max(0, seconds // 60)
    if minutes < 60:
        return f"{fa_digits(minutes)} دقیقه"
    hours, minutes = divmod(minutes, 60)
    if minutes:
        return f"{fa_digits(hours)} ساعت و {fa_digits(minutes)} دقیقه"
    return f"{fa_digits(hours)} ساعت"


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    request = context.get("request")
    if not request:
        return ""
    params = request.GET.copy()
    for key, value in kwargs.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return params.urlencode()


@register.simple_tag
def page_window(current, total, around=1):
    """Page chips centred on `current`, with None marking an ellipsis gap."""
    try:
        current, total, around = int(current), int(total), int(around)
    except (TypeError, ValueError):
        return []
    if total < 1:
        return []
    pages = {1, total}
    for offset in range(-around, around + 1):
        candidate = current + offset
        if 1 <= candidate <= total:
            pages.add(candidate)
    window = []
    previous = 0
    for page in sorted(pages):
        if page - previous > 1:
            window.append(None)
        window.append(page)
        previous = page
    return window


@register.filter
def percentage(value, total):
    try:
        value, total = Decimal(str(value)), Decimal(str(total))
        if not total:
            return 0
        return round(float(value / total * 100), 1)
    except (InvalidOperation, TypeError, ValueError):
        return 0


@register.filter
def as_json_ld(value):
    """Schema.org payload for a <script type="application/ld+json"> block.

    json.dumps keeps the escaping correct for any text; the angle brackets are
    re-escaped so a description can never close the script tag early.
    """
    payload = json.dumps(value, ensure_ascii=False, default=str)
    return mark_safe(payload.replace("<", "\\u003c").replace(">", "\\u003e"))
