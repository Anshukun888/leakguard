from django.core.management.base import BaseCommand

from adminpanel import demo_history


class Command(BaseCommand):
    help = "Adds 12 months of made-up users and trials for the analytics page, or removes them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear", action="store_true", help="Delete the demo users and add nothing."
        )

    def handle(self, *args, **options):
        if options["clear"]:
            self.stdout.write(f"Deleted {demo_history.clear()} demo users and their data.")
            return
        people, trials, reminders = demo_history.seed()
        self.stdout.write(f"Added {people} demo users, {trials} trials and {reminders} reminders.")
        self.stdout.write(f"Their emails end in @{demo_history.DOMAIN}. Remove them with --clear.")
