from datetime import timedelta

from django.core.management.base import BaseCommand

from Attempts_Module.services import expire_overdue_attempts
from Exams_Module.models import Exam


class Command(BaseCommand):
    help = (
        "Expire in-progress attempts whose deadline passed more than the grace "
        "window ago. Run it manually or from cron / Task Scheduler; the grace "
        "window keeps the teacher's deadline-extension rescue available."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--grace-hours",
            type=int,
            default=24,
            help=(
                "How long past the deadline an attempt may stay rescuable "
                "(default: 24)."
            ),
        )
        parser.add_argument(
            "--exam",
            help="Limit the sweep to one exam slug.",
        )

    def handle(self, *args, **options):
        grace_hours = max(0, options["grace_hours"])
        exam = None
        if options.get("exam"):
            exam = Exam.objects.filter(slug=options["exam"]).first()
            if exam is None:
                self.stderr.write(f"No exam found with slug {options['exam']!r}.")
                return
        expired = expire_overdue_attempts(
            exam=exam, grace=timedelta(hours=grace_hours)
        )
        self.stdout.write(
            f"Expired {expired} overdue attempt(s) (grace: {grace_hours} hour(s))."
        )
