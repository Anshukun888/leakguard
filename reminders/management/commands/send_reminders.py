import time

from django.core.management.base import BaseCommand

from reminders import sending

SECONDS_BETWEEN_CHECKS = 30


class Command(BaseCommand):
    help = "Send reminder emails when they are due. Checks every 30 seconds until Ctrl+C."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Check one time, then stop")

    def handle(self, *args, **options):
        if options["once"]:
            sending.send_due_reminders(self.stdout.write)
            return

        sending.save_heartbeat(last_error="")  # forget problems from an earlier run
        try:
            while True:
                self.check()
                time.sleep(SECONDS_BETWEEN_CHECKS)
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")

    def check(self):
        """One pass. A problem is reported, and the next pass tries again."""
        try:
            sending.send_due_reminders(self.stdout.write)
        except Exception as error:
            self.stderr.write(f"Check failed, trying again in 30 seconds: {error}")
            try:
                sending.save_heartbeat(last_error=str(error))
            except Exception:
                pass  # the database itself is the problem; it is already printed above
