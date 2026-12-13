from smtplib import SMTPAuthenticationError, SMTPException

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.services import send_test_email


class Command(BaseCommand):
    help = "Send a test email to check the Gmail settings in .env."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="Address that receives the email")

    def handle(self, *args, **options):
        if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
            raise CommandError("Set EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env first.")
        try:
            send_test_email(options["to"])
        except SMTPAuthenticationError:
            raise CommandError(
                "Gmail rejected the login. EMAIL_HOST_PASSWORD must be an app password, "
                "not your normal Gmail password."
            )
        except (SMTPException, OSError) as error:
            raise CommandError(f"The email was not sent: {error}")
        self.stdout.write(self.style.SUCCESS(f"Test email sent to {options['to']}"))
