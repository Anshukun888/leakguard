"""Everything the dashboard shows. The number of queries does not grow with the items."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from core.choices import BillingCycle
from core.templatetags.money import money
from guides.services import popular_services
from reminders import push
from reminders.models import Reminder
from reminders.services import settings_for

from .deadline import deadline
from .lifecycle import catch_up
from .models import Subscription

LINE_DAYS = 30
DECIDE_WITHIN_DAYS = 3
MAX_REMINDERS = 5
MAX_CATEGORIES = 4  # more than this becomes "Other"
EXAMPLE_SERVICES = 3
CENT = Decimal("0.01")

State = Subscription.State


def load_items(user):
    """All trials and subscriptions of one user, brought up to date."""
    items = Subscription.objects.filter(user=user).select_related("service__category")
    items = list(items.prefetch_related("service__cancel_guides"))
    for item in items:
        item.user = user  # already loaded, so no query per item
        catch_up(item)
    return items


def active_trials(items):
    trials = [item for item in items if item.is_trial and item.state == State.ACTIVE]
    return sorted(trials, key=lambda item: item.trial_end_at)


def regular_items(items):
    regular = [item for item in items if not item.is_trial and item.is_tracked]
    return sorted(regular, key=lambda item: item.next_charge_date)


def decided_items(items):
    """Trials and subscriptions that are over, the latest decision first."""
    decided = [item for item in items if not item.is_tracked and not item.needs_answer]
    return sorted(decided, key=lambda item: item.decision_at or item.updated_at, reverse=True)


def dashboard_context(user):
    items = load_items(user)
    trials = active_trials(items)
    regular = regular_items(items)
    line = deadline(trials, LINE_DAYS)
    this_week = [trial for trial in trials if trial.days_left < line["week_days"]]
    waiting = [
        trial for trial in trials if trial.days_left <= DECIDE_WITHIN_DAYS and not trial.is_snoozed
    ]
    unanswered = [item for item in items if item.needs_answer]
    totals = regular_totals(regular)
    settings = settings_for(user)
    return {
        "greeting": greeting(),
        "has_items": bool(items),
        "popular": [] if items else popular_services(EXAMPLE_SERVICES),
        "trials": trials,
        "line": line,
        "week_count": len(this_week),
        "week_sums": sums_by_currency(this_week),
        "next_trial": trials[0] if trials else None,
        "unanswered": unanswered,
        "decisions": waiting,
        "waiting_count": len(unanswered) + len(waiting),
        "protection": protection(items),
        "regular": regular,
        "totals": totals,
        "categories": spending_by_category(regular, totals),
        "avoided": sums_by_currency(avoided_items(items)),
        "reminders_on": settings.is_on,
        "offer_alerts": push.is_set_up() and not settings.push_enabled,
        "reminders": Reminder.objects.filter(
            user=user, status=Reminder.Status.PENDING, remind_at__gt=timezone.now()
        ).select_related("subscription__service")[:MAX_REMINDERS],
    }


def greeting():
    hour = timezone.localtime().hour
    if hour < 12:
        return "Good morning"
    return "Good afternoon" if hour < 17 else "Good evening"


def protection(items):
    """How many trials on the deadline line have a decision. Kept trials count as well."""
    today = timezone.localdate()
    last_day = today + timedelta(days=LINE_DAYS)
    ending = [
        item
        for item in items
        if item.trial_end_at and today <= timezone.localtime(item.trial_end_at).date() < last_day
    ]
    done = sum(item.state != State.ACTIVE for item in ending)
    return {"done": done, "total": len(ending), "open": len(ending) - done}


def avoided_items(items):
    """Trials that were cancelled before they could cost money."""
    return [
        item
        for item in items
        if item.is_trial
        and item.state == State.CANCELLED
        and item.cancelled_at
        and item.cancelled_at < item.trial_end_at
    ]


# --- Money -------------------------------------------------------------------


def sums_by_currency(items):
    """For example [("USD", 26.98), ("NPR", 650)]. Currencies are never added together."""
    sums = defaultdict(Decimal)
    for item in items:
        sums[item.currency] += item.price
    return list(sums.items())


def amounts_in_words(items):
    """For example "$26.98 and Rs 650"."""
    texts = [money(amount, currency) for currency, amount in sums_by_currency(items)]
    if len(texts) < 2:
        return "".join(texts)
    return f"{', '.join(texts[:-1])} and {texts[-1]}"


def monthly_price(item):
    return item.price / 12 if item.billing_cycle == BillingCycle.YEARLY else item.price


def regular_totals(regular):
    """Monthly and yearly cost per currency. The currency with the most items is first."""
    groups = defaultdict(list)
    for item in regular:
        groups[item.currency].append(monthly_price(item))
    return [
        {
            "currency": currency,
            "monthly": sum(prices).quantize(CENT),
            "yearly": (sum(prices) * 12).quantize(CENT),
        }
        for currency, prices in sorted(groups.items(), key=lambda pair: -len(pair[1]))
    ]


def spending_by_category(regular, totals):
    """What the donut shows: cost per month in the main currency, the largest first."""
    if not totals:
        return None
    currency = totals[0]["currency"]
    groups = defaultdict(Decimal)
    for item in regular:
        if item.currency == currency:
            groups[item.category_name] += monthly_price(item)
    other = groups.pop("Other", Decimal(0))
    parts = sorted(groups.items(), key=lambda pair: -pair[1])
    other += sum(amount for _, amount in parts[MAX_CATEGORIES:])
    parts = parts[:MAX_CATEGORIES]
    if other:
        parts.append(("Other", other))
    total = sum(amount for _, amount in parts)
    return {
        "currency": currency,
        "total": total.quantize(CENT),
        "parts": [
            {"name": name, "amount": amount.quantize(CENT), "percent": float(100 * amount / total)}
            for name, amount in parts
        ],
    }
