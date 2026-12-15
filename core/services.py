from email.utils import make_msgid
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from .models import SiteSettings


def make_email(subject, template, context, to, headers=None):
    """Every email of LeakGuard is made here: text and HTML from two templates with one name.

    Django adds the Date. The Message-ID uses the name of the site, because Django would take
    the name of the server, and a server's inner name looks strange to spam filters.
    """
    domain = urlsplit(settings.SITE_URL).hostname or "localhost"
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string(f"{template}.txt", context),
        from_email=SiteSettings.load().sender,
        to=[to],
        reply_to=[settings.CONTACT_EMAIL] if settings.CONTACT_EMAIL else None,
        headers={"Message-ID": make_msgid(domain=domain), **(headers or {})},
    )
    message.attach_alternative(render_to_string(f"{template}.html", context), "text/html")
    return message


def send_test_email(to_address):
    """Send one email (HTML and plain text) to prove the Gmail settings work."""
    make_email("LeakGuard test email", "core/email/test_email", {}, to_address).send()
