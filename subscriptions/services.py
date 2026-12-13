from django.db import transaction
from django.utils import timezone

from guides.models import Service
from reminders.services import cancel_pending, schedule_reminders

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
    subscription = form.save()
    schedule_reminders(subscription)
    return subscription


@transaction.atomic
def set_muted(subscription, muted):
    subscription.mute_reminders = muted
    subscription.save()
    schedule_reminders(subscription)


@transaction.atomic
def mark_state(subscription, state):
    """Record what the user decided. Choosing the same state again changes nothing."""
    if subscription.state == state:
        return
    now = timezone.now()
    subscription.state = state
    subscription.decision_at = now
    subscription.cancelled_at = now if state == Subscription.State.CANCELLED else None
    subscription.save()
    cancel_pending(subscription)


def lists_for_home(user):
    """A user's items in the three groups shown on the start page."""
    items = list(Subscription.objects.filter(user=user).select_related("service"))
    active = [item for item in items if item.state == Subscription.State.ACTIVE]
    return {
        "trials": sorted(
            (item for item in active if item.is_trial), key=lambda item: item.trial_end_at
        ),
        "regular": sorted(
            (item for item in active if not item.is_trial),
            key=lambda item: item.next_charge_date,
        ),
        "decided": [item for item in items if item.state != Subscription.State.ACTIVE],
    }
