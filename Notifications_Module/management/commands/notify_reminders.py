from django.core.management.base import BaseCommand

from Notifications_Module.services import send_deadline_reminders


class Command(BaseCommand):
    help = (
        "Send in-app reminders for exams closing soon. "
        "Schedule it with cron or Windows Task Scheduler, e.g. every hour."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Look-ahead window in hours (default: 24).",
        )

    def handle(self, *args, **options):
        hours = max(1, options["hours"])
        delivered = send_deadline_reminders(hours=hours)
        self.stdout.write(
            f"Reminder scan finished: {delivered} notification(s) sent "
            f"for exams closing in the next {hours} hour(s)."
        )
