import json
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import TemplateView

from Core_Module.mixins import TeacherRequiredMixin
from Exams_Module.models import Exam

from .csv_import import MAX_ROWS, decode_csv, parse_csv, template_csv
from .models import Question, QuestionTemplate
from .payloads import QUESTION_TYPES, build_payload, to_builder_question

BANK_PAGE_SIZE = 20
PICKER_PAGE_SIZE = 8
IMPORT_LIMIT = 50
CSV_MAX_BYTES = 1024 * 1024


def _templates(teacher):
    return QuestionTemplate.objects.filter(teacher=teacher)


def _filtered(request):
    items = _templates(request.user)
    query = (request.GET.get("q") or "").strip()
    type_value = (request.GET.get("type") or "").strip()
    if query:
        items = items.filter(Q(stem__icontains=query) | Q(topic__icontains=query))
    if type_value in QUESTION_TYPES:
        items = items.filter(type=type_value)
    else:
        type_value = ""
    return items, query, type_value


def _json_body(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _clean_text(value):
    return value.strip() if isinstance(value, str) else ""


def _points(value, default=5):
    """Clamp untrusted ``points`` to 1..100 without ever raising."""
    if isinstance(value, bool) or value in (None, ""):
        return default
    try:
        number = int(float(str(value).replace("٫", ".").replace(",", "")))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(1, min(100, number))


class QuestionBankView(TeacherRequiredMixin, TemplateView):
    template_name = "questions/bank.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        items, query, type_value = _filtered(self.request)
        counts = {
            row["type"]: row["count"]
            for row in _templates(self.request.user)
            .values("type")
            .annotate(count=Count("id"))
        }
        page = Paginator(items, BANK_PAGE_SIZE).get_page(self.request.GET.get("page"))
        import_report = self.request.session.pop("csv_import_report", None)
        context.update(
            {
                "page_obj": page,
                "items": page.object_list,
                "query": query,
                "type_value": type_value,
                "total": _templates(self.request.user).count(),
                "csv_max_rows": MAX_ROWS,
                "import_report": import_report,
                "type_chips": [
                    {"value": value, "label": label, "count": counts.get(value, 0)}
                    for value, label in Question.Type.choices
                ],
                "meta": {
                    "title": "بانک سؤال | آریو",
                    "description": "بانک سؤال شخصی معلم: ذخیره، جست‌وجو و استفادهٔ دوباره از سؤال‌ها.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class QuestionCSVTemplateView(TeacherRequiredMixin, View):
    """Download a ready-to-fill CSV template that Excel opens correctly."""

    def get(self, request):
        response = HttpResponse(template_csv(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="ario-questions-template.csv"'
        )
        return response


class QuestionCSVImportView(TeacherRequiredMixin, View):
    """Bulk-add bank questions from an Excel-compatible CSV file."""

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            messages.error(request, "فایلی برای بارگذاری انتخاب نشده است.")
            return redirect("questions:bank")
        if upload.size > CSV_MAX_BYTES:
            messages.error(request, "حجم فایل بیش از حد مجاز است (حداکثر ۱ مگابایت).")
            return redirect("questions:bank")
        valid, errors = parse_csv(decode_csv(upload.read()))
        created = 0
        if valid:
            with transaction.atomic():
                for item in valid:
                    raw = item["raw"]
                    QuestionTemplate.objects.create(
                        teacher=request.user,
                        type=raw["type"],
                        stem=raw["stem"],
                        topic=raw.get("topic", ""),
                        points=raw.get("points", 5),
                        payload=item["payload"],
                        answer_key=item["answer_key"],
                        explanation=raw.get("explanation", ""),
                    )
                    created += 1
        request.session["csv_import_report"] = {
            "created": created,
            "failed": len(errors),
            "errors": errors[:20],
        }
        if created and not errors:
            messages.success(
                request,
                f"{created} سؤال از فایل CSV با موفقیت به بانک سؤال اضافه شد.",
            )
        elif created:
            messages.warning(
                request,
                f"{created} سؤال اضافه شد اما {len(errors)} ردیف خطا داشت؛ جزئیات را پایین ببین.",
            )
        else:
            messages.error(
                request,
                "هیچ سؤالی اضافه نشد؛ فایل را با قالب نمونه مقایسه کن و دوباره بارگذاری کن.",
            )
        return redirect("questions:bank")


class TemplateSaveView(TeacherRequiredMixin, View):
    """Create or update one template from a complete builder question."""

    def post(self, request):
        payload = _json_body(request)
        if payload is None:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        raw = payload.get("question")
        if not isinstance(raw, dict):
            return JsonResponse(
                {"ok": False, "error": "سؤال معتبر نیست."}, status=400
            )

        stem = _clean_text(raw.get("stem"))
        if not stem:
            return JsonResponse(
                {"ok": False, "error": "برای ذخیره در بانک، متن سؤال را کامل کنید."},
                status=400,
            )
        try:
            question_payload, answer_key = build_payload(raw)
        except ValidationError as error:
            message = error.messages[0] if error.messages else str(error)
            return JsonResponse({"ok": False, "error": message}, status=400)

        template_id = payload.get("template_id")
        template = None
        if template_id not in (None, ""):
            if isinstance(template_id, bool):
                return JsonResponse(
                    {"ok": False, "error": "شناسه‌ی الگو معتبر نیست."}, status=400
                )
            try:
                template_id = int(template_id)
            except (TypeError, ValueError):
                return JsonResponse(
                    {"ok": False, "error": "شناسه‌ی الگو معتبر نیست."}, status=400
                )
            template = get_object_or_404(
                QuestionTemplate, pk=template_id, teacher=request.user
            )

        fields = {
            "type": raw.get("type"),
            "stem": stem,
            "topic": _clean_text(raw.get("topic"))[:120],
            "points": _points(raw.get("points")),
            "payload": question_payload,
            "answer_key": answer_key,
            "explanation": _clean_text(raw.get("explanation")),
        }
        if template is None:
            template = QuestionTemplate.objects.create(
                teacher=request.user, **fields
            )
            updated = False
        else:
            for key, value in fields.items():
                setattr(template, key, value)
            template.save()
            updated = True

        return JsonResponse(
            {
                "ok": True,
                "id": template.pk,
                "updated": updated,
                "label": template.stem[:60],
            }
        )


class TemplateDeleteView(TeacherRequiredMixin, View):
    def post(self, request, pk):
        template = get_object_or_404(QuestionTemplate, pk=pk, teacher=request.user)
        title = template.stem[:60]
        template.delete()
        messages.success(
            request,
            f"الگوی «{title}» از بانک حذف شد؛ آزمون‌ها و کارنامه‌ها دست‌نخورده ماندند.",
        )
        return redirect("questions:bank")


class TemplatePickerView(TeacherRequiredMixin, View):
    """Paginated template summaries for the builder picker — never keys."""

    def get(self, request):
        items, query, type_value = _filtered(request)
        page = Paginator(items, PICKER_PAGE_SIZE).get_page(request.GET.get("page"))
        return JsonResponse(
            {
                "ok": True,
                "page": page.number,
                "total": page.paginator.count,
                "has_next": page.has_next(),
                "items": [
                    {
                        "id": template.pk,
                        "type": template.type,
                        "type_label": template.get_type_display(),
                        "stem": template.stem,
                        "topic": template.topic,
                        "points": template.points,
                    }
                    for template in page.object_list
                ],
            }
        )


class TemplateImportView(TeacherRequiredMixin, View):
    """Copy chosen templates into builder questions, rejecting all-or-nothing."""

    def post(self, request):
        payload = _json_body(request)
        if payload is None:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        ids = payload.get("ids")
        if not isinstance(ids, list) or not ids:
            return JsonResponse(
                {"ok": False, "error": "حداقل یک سؤال از بانک انتخاب کنید."}, status=400
            )
        if len(ids) > IMPORT_LIMIT:
            return JsonResponse(
                {
                    "ok": False,
                    "error": f"در هر بار حداکثر {IMPORT_LIMIT} سؤال را می‌توان افزود.",
                },
                status=400,
            )
        try:
            clean_ids = [int(value) for value in ids]
        except (TypeError, ValueError):
            return JsonResponse(
                {"ok": False, "error": "فهرست سؤال‌ها معتبر نیست."}, status=400
            )
        if len(set(clean_ids)) != len(clean_ids):
            return JsonResponse(
                {"ok": False, "error": "هر سؤال را فقط یک بار انتخاب کنید."}, status=400
            )

        templates = {
            template.pk: template for template in _templates(request.user).filter(
                pk__in=clean_ids
            )
        }
        if len(templates) != len(clean_ids):
            return JsonResponse(
                {
                    "ok": False,
                    "error": "یکی از سؤال‌های انتخابی در بانک شما نیست؛ صفحه را تازه کنید.",
                },
                status=400,
            )

        exam_id = payload.get("exam_id")
        if exam_id not in (None, ""):
            try:
                exam = Exam.objects.get(pk=int(exam_id), teacher=request.user)
            except (TypeError, ValueError, Exam.DoesNotExist):
                return JsonResponse(
                    {"ok": False, "error": "آزمون یافت نشد."}, status=404
                )
            if exam.has_attempts:
                return JsonResponse(
                    {
                        "ok": False,
                        "error": "پس از اولین تلاش، ساختار سؤال‌های آزمون قفل است؛ "
                        "برای تغییر، آزمون تازه بسازید.",
                    },
                    status=400,
                )

        questions = []
        for template_id in clean_ids:
            template = templates[template_id]
            data = to_builder_question(template, client_id=uuid.uuid4().hex)
            data["templateId"] = template.pk
            questions.append(data)
        return JsonResponse({"ok": True, "questions": questions})
