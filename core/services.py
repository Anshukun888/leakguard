from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_test_email(to_address):
    """Send one email (HTML and plain text) to prove the Gmail settings work."""
    message = EmailMultiAlternatives(
        subject="LeakGuard test email",
        body=render_to_string("core/email/test_email.txt"),
        to=[to_address],
    )
    message.attach_alternative(render_to_string("core/email/test_email.html"), "text/html")
    message.send()
