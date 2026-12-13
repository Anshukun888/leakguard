"""Everything the dashboard shows. The number of queries does not grow with the items."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from core.choices import BillingCycle
from core.templatetags.money import money
from guides.services import popular_services
from reminders.models import Reminder
from reminders.services import settings_for

from .lifecycle import catch_up
from .models import Subscription

LINE_DAYS = 14
DECIDE_WITHIN_DAYS = 3
CHART_BARS = 6
CENT = Decimal("0.01")


def dashboard_context(user):
    items = list(Subscription.objects.filter(user=user).select_related("service"))
    for item in items:
        item.user = user  # already loaded, so no query per item
        catch_up(item)

    trials = [i for i in items if i.is_trial and i.state == Subscription.State.ACTIVE]
    trials.sort(key=lambda item: item.trial_end_at)
    regular = [i for i in items if not i.is_trial and i.is_tracked]
    regular.sort(key=lambda item: item.next_charge_date)
    this_week = [i for i in trials if i.days_left < 7]
    totals = regular_totals(regular)
    reminders = Reminder.objects.filter(user=user).select_related("subscription__service")

    return {
        "has_items": bool(items),
        "popular": [] if items else popular_services(),
        "week_count": len(this_week),
        "week_amounts": amounts_in_words(this_week),
        "unanswered": [i for i in items if i.needs_answer],
        "decisions": [i for i in trials if i.days_left <= DECIDE_WITHIN_DAYS],
        "trials": [i for i in trials if i.days_left > DECIDE_WITHIN_DAYS],
        "line": deadline_line(trials),
        "line_trials": [i for i in trials if i.days_left < LINE_DAYS],
        "regular": regular,
        "totals": totals,
        "chart": chart_data(regular, totals),
        "decided": [i for i in items if not i.is_tracked and not i.needs_answer],
        "emails_on": settings_for(user).email_enabled,
        "next_reminder": reminders.filter(
            status=Reminder.Status.PENDING, remind_at__gt=timezone.now()
        ).first(),
        "last_sent": reminders.filter(status=Reminder.Status.SENT).order_by("-sent_at").first(),
    }


def amounts_in_words(items):
    """For example "$26.98 and Rs 650". Currencies are never added together."""
    sums = defaultdict(Decimal)
    for item in items:
        sums[item.currency] += item.price
    texts = [money(amount, currency) for currency, amount in sums.items()]
    if len(texts) < 2:
        return "".join(texts)
    return f"{', '.join(texts[:-1])} and {texts[-1]}"


def deadline_line(trials):
    today = timezone.localdate()
    return [
        {
            "date": today + timedelta(days=offset),
            "trials": [item for item in trials if item.days_left == offset],
        }
        for offset in range(LINE_DAYS)
    ]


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


def chart_data(regular, totals):
    """Bars for the main currency. One bar would compare nothing, so it needs two."""
    if not totals:
        return None
    currency = totals[0]["currency"]
    items = [item for item in regular if item.currency == currency]
    if len(items) < 2:
        return None
    items = sorted(items, key=monthly_price, reverse=True)[:CHART_BARS]
    return {
        "currency": currency,
        "names": [item.display_name for item in items],
        "amounts": [float(monthly_price(item).quantize(CENT)) for item in items],
        "labels": [money(monthly_price(item), currency) for item in items],
    }
