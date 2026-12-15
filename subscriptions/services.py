from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.models import SiteSettings
from guides.models import Service
from reminders import sending
from reminders.models import EmailLog, Reminder
from reminders.services import add_notice, schedule_reminders, settings_for

from .lifecycle import turn_into_regular
from .models import Subscription

# Adding and changing items again and again must not fill an inbox or use up Gmail's limit.
MOST_EMAILS_PER_HOUR = 30


def new_subscription(user, kind, service_slug="", custom_name=None):
    """An unsaved subscription for the add form, or None if nothing is picked yet.

    custom_name is None when the user has not chosen manual entry. It is an empty
    string when they chose it without typing a name in the search box.
    """
    service = Service.objects.filter(slug=service_slug, is_active=True).first()
    site = SiteSettings.load()
    if service:
        price, currency = service.typical_price, service.currency or site.default_currency
        if currency not in site.allowed_currencies:
            price, currency = None, site.default_currency  # the price was in the other currency
        return Subscription(
            user=user,
            kind=kind,
            service=service,
            price=price,
            currency=currency,
            billing_cycle=service.default_cycle,
        )
    if custom_name is not None:
        return Subscription(
            user=user,
            kind=kind,
            custom_name=custom_name.strip()[:80],
            currency=site.default_currency,
        )
    return None


@transaction.atomic
def save_form(form):
    """Save the add or edit form and bring the reminders up to date."""
    subscription = form.save()
    if subscription.needs_answer and not subscription.end_has_passed:
        # It ended by itself, and the user now says it ends later.
        subscription.state = Subscription.State.ACTIVE
        subscription.save()
    schedule_reminders(subscription)
    return subscription


def send_notice(subscription, notice):
    """Email the user now about what they just did. Returns a sentence for the page.

    If Gmail fails, the email stays in the queue and the worker tries again. Do
    not call this inside a transaction: Gmail can take some seconds, and the
    database must not be locked while we wait.
    """
    deleted = notice == Reminder.Type.DELETED
    is_over = deleted or notice == Reminder.Type.STOPPED
    settings = settings_for(subscription.user)
    if not settings.email_enabled or subscription.mute_reminders:
        return ""
    if not subscription.is_tracked and not is_over:
        return ""
    an_hour_ago = timezone.now() - timedelta(hours=1)
    emails = EmailLog.objects.filter(channel=EmailLog.Channel.EMAIL, created_at__gt=an_hour_ago)
    if emails.filter(user=subscription.user).count() >= MOST_EMAILS_PER_HOUR:
        return " You got many emails in the last hour, so we did not email you about this."
    reminder = add_notice(subscription, notice)
    if sending.send_due_reminders(lambda line: None, is_worker=False, only=reminder.pk):
        what = "a confirmation" if is_over else "the reminder dates"
        return f" We emailed {what} to {settings.address}."
    if deleted:
        return f" The email to {settings.address} could not be sent."
    return f" The email to {settings.address} did not go out yet. We will try again."


def delete_with_notice(subscription):
    """The email goes first, because deleting removes everything it needs."""
    text = send_notice(subscription, Reminder.Type.DELETED)
    subscription.delete()  # its reminders are deleted with it
    return text

@transaction.atomic
def set_muted(subscription, muted):
    subscription.mute_reminders = muted
    subscription.save()
    schedule_reminders(subscription)


@transaction.atomic
def mark_state(subscription, state):
    """Record what the user decided. Returns False if they had already chosen this state."""
    if subscription.state == state and not subscription.needs_answer:
        return False
    now = timezone.now()
    subscription.state = state
    subscription.decision_at = now
    subscription.cancelled_at = now if state == Subscription.State.CANCELLED else None
    if state == Subscription.State.KEPT:
        turn_into_regular(subscription)
    subscription.save()
    # This stops the old reminders. A kept item also gets a renewal reminder.
    schedule_reminders(subscription)
    return True
