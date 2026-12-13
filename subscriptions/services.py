from django.db import transaction
from django.utils import timezone

from guides.models import Service
from reminders import sending
from reminders.models import Reminder
from reminders.services import confirm_new_trial, schedule_reminders

from .lifecycle import turn_into_regular
from .models import Subscription


def new_subscription(user, kind, service_slug="", custom_name=None):
    """An unsaved subscription for the add form, or None if nothing is picked yet.

    custom_name is None when the user has not chosen manual entry. It is an empty
    string when they chose it without typing a name in the search box.
    """
    service = Service.objects.filter(slug=service_slug, is_active=True).first()
    if service:
        return Subscription(
            user=user,
            kind=kind,
            service=service,
            price=service.typical_price,
            currency=service.currency or Subscription.currency.field.default,
            billing_cycle=service.default_cycle,
        )
    if custom_name is not None:
        return Subscription(user=user, kind=kind, custom_name=custom_name.strip()[:80])
    return None


@transaction.atomic
def save_form(form):
    """Save the add or edit form and bring the reminders up to date."""
    is_new = form.instance.pk is None
    subscription = form.save()
    if subscription.needs_answer and not subscription.end_has_passed:
        # It ended by itself, and the user now says it ends later.
        subscription.state = Subscription.State.ACTIVE
        subscription.save()
    schedule_reminders(subscription)
    if is_new and subscription.is_trial:
        confirm_new_trial(subscription)
    return subscription


def send_new_trial_email(subscription):
    """Send the "trial added" email now, without waiting for the worker.

    Returns False if it could not be sent. It then stays in the queue and the
    worker tries again. Not inside a transaction: Gmail can take some seconds,
    and the database must not be locked while we wait.
    """
    waiting = subscription.reminders.filter(
        type=Reminder.Type.TRIAL_ADDED, status=Reminder.Status.PENDING
    ).first()
    if waiting is None:
        return False
    return sending.send_due_reminders(lambda line: None, is_worker=False, only=waiting.pk) == 1


@transaction.atomic
def set_muted(subscription, muted):
    subscription.mute_reminders = muted
    subscription.save()
    schedule_reminders(subscription)


@transaction.atomic
def mark_state(subscription, state):
    """Record what the user decided. Choosing the same state again changes nothing."""
    if subscription.state == state and not subscription.needs_answer:
        return
    now = timezone.now()
    subscription.state = state
    subscription.decision_at = now
    subscription.cancelled_at = now if state == Subscription.State.CANCELLED else None
    if state == Subscription.State.KEPT:
        turn_into_regular(subscription)
    subscription.save()
    # This stops the old reminders. A kept item also gets a renewal reminder.
    schedule_reminders(subscription)
