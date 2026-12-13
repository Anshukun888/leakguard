from django.core.management.base import BaseCommand, CommandError
from django.utils.formats import date_format

from core import demo


class Command(BaseCommand):
    help = "Create the demo accounts and data. Two emails go out 2 and 4 minutes after the demo time."
    action = staticmethod(demo.seed_demo)  # reset_demo.py changes this

    def add_arguments(self, parser):
        parser.add_argument(
            "--demo-time", required=True, help='Kathmandu time, for example "2026-03-10 11:00"'
        )

    def handle(self, *args, **options):
        try:
            demo_time, user = self.action(options["demo_time"])
        except demo.DemoError as error:
            raise CommandError(str(error))
        first = date_format(demo_time + demo.FIRST_EMAIL_AFTER, "g:i A")
        second = date_format(demo_time + demo.SECOND_EMAIL_AFTER, "g:i A")
        self.stdout.write(
            self.style.SUCCESS(f"Demo ready for {date_format(demo_time, 'l j F Y, g:i A')}.")
        )
        self.stdout.write(f"Emails to {user.email}: {first} (Netflix) and {second} (Canva Pro).")
        self.stdout.write("Keep send_reminders running in a second terminal.")
