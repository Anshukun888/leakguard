"""The numbers on the analytics page. Every one is a count or a total.

The database does the counting (Count, Sum, TruncWeek, TruncMonth). Nothing here
returns a row about one person. Admin accounts are never counted as users.
"""

import csv
from codecs import BOM_UTF8
from datetime import date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, DateTimeField, Exists, ExpressionWrapper, F, OuterRef, Q, Sum
from django.db.models.functions import Coalesce, TruncMonth, TruncWeek
from django.utils import timezone
from django.utils.formats import date_format

from accounts.models import User
from core.choices import Category as CategoryChoice
from core.templatetags.money import money
from feedback.services import safe_cell
from guides.models import Category
from reminders.models import Reminder
from subscriptions.models import Subscription

from .models import LoginDay

# Weeks and months start at midnight in Kathmandu, whatever time zone the admin chose.
ZONE = ZoneInfo(settings.TIME_ZONE)
ONE_DAY = timedelta(days=1)
WEEKS = MONTHS = 12
TOP_SERVICES = 10

State = Subscription.State
Type = Reminder.Type
Status = Reminder.Status
# The emails before a trial ends. Emails that confirm a click ("Item added") are not reminders.
WARNINGS = [Type.TRIAL_3D, Type.TRIAL_1D, Type.TRIAL_DAY_OF, Type.SNOOZE]


# --- Dates -------------------------------------------------------------------


def midnight(day):
    return datetime.combine(day, time(0), tzinfo=ZONE)


class Days(NamedTuple):
    """From the start of the first day to the end of the last day."""

    first: date
    last: date

    def before(self):
        """The same number of days, just before these."""
        length = self.last - self.first + ONE_DAY
        return Days(self.first - length, self.last - length)

    def contain(self, field):
        """For filter(): the time in this field is on one of these days."""
        end = midnight(self.last + ONE_DAY)
        return Q(**{f"{field}__gte": midnight(self.first), f"{field}__lt": end})

    def __str__(self):
        first, last = (date_format(day, "j M Y") for day in self)
        return first if first == last else f"{first} to {last}"


class Period(NamedTuple):
    monthly: bool
    heading: str
    numbers: Days  # for the numbers at the top
    compared_with: str
    charts: Days


def bucket_start(day, monthly):
    """The first day of the month, or the Sunday on or before this day."""
    if monthly:
        return day.replace(day=1)
    return day - timedelta(days=day.isoweekday() % 7)


def bucket_starts(period):
    """The first day of every week or month in the charts."""
    starts = []
    start = bucket_start(period.charts.first, period.monthly)
    while start <= period.charts.last:
        starts.append(start)
        a_bit_later = start + timedelta(days=31 if period.monthly else 7)
        start = bucket_start(a_bit_later, period.monthly)
    return starts


def choose_period(monthly=False, start=None, end=None):
    """The last 12 weeks or months, or the dates the admin picked."""
    if start and end:
        days = Days(start, end)
        length = (end - start).days + 1
        before = "the day before" if length == 1 else f"the {length} days before"
        return Period(monthly, "Chosen dates", days, before, days)
    today = timezone.localdate(timezone=ZONE)
    if monthly:
        month = today.year * 12 + today.month - 1 - (MONTHS - 1)  # 11 months ago
        charts = Days(date(month // 12, month % 12 + 1, 1), today)
        numbers = Days(today - timedelta(days=29), today)
        return Period(True, "Last 30 days", numbers, "the month before", charts)
    this_week = bucket_start(today, monthly=False)
    charts = Days(this_week - timedelta(weeks=WEEKS - 1), today)
    numbers = Days(today - timedelta(days=6), today)
    return Period(False, "Last 7 days", numbers, "the week before", charts)


# --- What is counted ---------------------------------------------------------


def people():
    return User.objects.filter(is_staff=False).order_by()


def trials():
    """A kept trial becomes a regular subscription, but it keeps its trial end date."""
    return Subscription.objects.filter(trial_end_at__isnull=False).order_by()


def ended_trials(days):
    """Only trials that are over, so the three outcomes always add up to all of them."""
    return trials().filter(days.contain("trial_end_at"), trial_end_at__lte=timezone.now())


def reminders(days):
    rows = Reminder.objects.filter(type__in=[*WARNINGS, Type.RENEWAL]).order_by()
    # A failed reminder has no sent time, so it counts on the day it was due.
    return rows.annotate(when=Coalesce("sent_at", "remind_at")).filter(days.contain("when"))


CANCELLED = Q(state=State.CANCELLED, cancelled_at__lt=F("trial_end_at"))
KEPT = ~CANCELLED & Q(kind=Subscription.Kind.REGULAR)
OUTCOMES = {
    "cancelled": Count("pk", filter=CANCELLED),
    "kept": Count("pk", filter=KEPT),
    "undecided": Count("pk", filter=~CANCELLED & ~KEPT),
}
DELIVERY = {
    "sent": Count("pk", filter=Q(status=Status.SENT)),
    "failed": Count("pk", filter=Q(status=Status.FAILED)),
}


def per_bucket(rows, field, period, **counts):
    """One dict of counts for each week or month, also for the empty ones."""
    if period.monthly:
        bucket = TruncMonth(field, tzinfo=ZONE)
        shift = timedelta(0)
    else:
        # Django's weeks start on Monday. Moved one day on, our Sunday is a Monday.
        shift = ONE_DAY
        moved = ExpressionWrapper(F(field) + shift, output_field=DateTimeField())
        bucket = TruncWeek(moved, tzinfo=ZONE)
    found = {}
    for row in rows.annotate(bucket=bucket).values("bucket").annotate(**counts):
        found[row["bucket"].date() - shift] = row
    empty = dict.fromkeys(counts, 0)
    return [found.get(start, empty) for start in bucket_starts(period)]


# --- The numbers at the top, with a comparison -------------------------------


def percent(part, whole):
    """A whole number, or None when there is nothing to divide by."""
    return round(100 * part / whole) if whole else None


def change_in_count(now, before):
    if now == before:
        return "No change"
    if before == 0:
        return "Up from 0"
    return f"{percent(now - before, before):+}%"


def change_in_percent(now, before):
    """From 40% to 50% is 10 points, not 10%."""
    if now is None or before is None:
        return ""
    if now == before:
        return "No change"
    points = now - before
    return f"{points:+} point{'' if abs(points) == 1 else 's'}"


def count_everything(days):
    users = people().aggregate(
        new=Count("pk", filter=days.contain("created_at")),
        total=Count("pk", filter=Q(created_at__lt=midnight(days.last + ONE_DAY))),
    )
    logins = LoginDay.objects.filter(user__is_staff=False, day__range=days).order_by()
    ended = ended_trials(days).aggregate(total=Count("pk"), **OUTCOMES)
    return {
        "new_users": users["new"],
        "total_users": users["total"],
        "active_users": logins.aggregate(people=Count("user", distinct=True))["people"],
        "added": trials().filter(days.contain("created_at")).count(),
        "ended": ended["total"],
        "cancelled": ended["cancelled"],
        "kept": ended["kept"],
        "undecided": ended["undecided"],
        **reminders(days).aggregate(**DELIVERY),
    }


def summary(period):
    """[(group, [{"label", "value", "change", "short_change"}, ...]), ...]"""
    now, before = count_everything(period.numbers), count_everything(period.numbers.before())

    def row(label, value, change):
        short = change or "Nothing to compare"  # the page says once what it is compared with
        change = f"{change} vs {period.compared_with}" if change else short
        return {"label": label, "value": value, "change": change, "short_change": short}

    def count(label, key):
        return row(label, f"{now[key]:,}", change_in_count(now[key], before[key]))

    def outcome(label, key):
        share, old_share = (percent(numbers[key], numbers["ended"]) for numbers in (now, before))
        value = "No trial ended" if share is None else f"{now[key]:,} ({share}%)"
        return row(label, value, change_in_percent(share, old_share))

    rate, old_rate = (percent(n["sent"], n["sent"] + n["failed"]) for n in (now, before))
    rate_text = "Nothing sent" if rate is None else f"{rate}%"
    return [
        (
            "Users",
            [
                count("New users", "new_users"),
                count("Total users", "total_users"),
                count("Active users", "active_users"),
            ],
        ),
        (
            "Trials",
            [
                count("Trials added", "added"),
                outcome("Cancelled before charge", "cancelled"),
                outcome("Kept on purpose", "kept"),
                outcome("Ended with no decision", "undecided"),
            ],
        ),
        (
            "Reminders",
            [
                count("Reminders sent", "sent"),
                row("Delivery rate", rate_text, change_in_percent(rate, old_rate)),
                count("Failed reminders", "failed"),
            ],
        ),
    ]


# --- Charts ------------------------------------------------------------------


def make_chart(key, title, axis, unit, labels, bars, note="", **options):
    """One chart. The drawing, its table and the CSV file all use this.

    bars: [(name, colour, numbers)]. The colour is a --lg- variable without its start.
    """
    numbers = [values for _, _, values in bars]
    return {
        "script_id": f"chart-{key}",
        "title": title,
        "note": note,
        "columns": [axis, *(name for name, _, _ in bars)],
        "rows": list(zip(labels, *numbers, strict=True)),
        "is_empty": not any(any(values) for values in numbers),
        # static/js/analytics.js reads this part.
        "drawing": {
            "labels": labels,
            "axis": axis,
            "unit": unit,
            "bars": [
                {"label": name, "colour": colour, "data": values} for name, colour, values in bars
            ],
            **options,
        },
    }


def add_line(chart, name, values, sign=""):
    """A line over the bars. It has its own axis on the right."""
    chart["drawing"]["line"] = {"label": name, "data": values, "sign": sign}
    chart["columns"].append(name)
    texts = ["" if value is None else f"{value}{sign}" for value in values]
    chart["rows"] = [(*row, text) for row, text in zip(chart["rows"], texts, strict=True)]


def time_charts(period):
    days = period.charts
    word = "month" if period.monthly else "week"
    axis = "Month" if period.monthly else "Week starting on Sunday"
    labels = [date_format(day, "M Y" if period.monthly else "j M") for day in bucket_starts(period)]

    def column(rows, key):
        return [row[key] for row in rows]

    ended = per_bucket(ended_trials(days), "trial_end_at", period, **OUTCOMES)
    outcomes = make_chart(
        "outcomes",
        f"What happened to trials, per {word}",
        axis,
        "Trials that ended",
        labels,
        [
            ("Cancelled before charge", "safe", column(ended, "cancelled")),
            ("Kept on purpose", "ink", column(ended, "kept")),
            ("Ended with no decision", "due", column(ended, "undecided")),
        ],
        f"A trial counts in the {word} it ended. Green is the goal: cancelled in time, "
        "so nothing was charged by surprise.",
        stacked=True,
    )

    new_people = people().filter(days.contain("created_at"))
    joined = column(per_bucket(new_people, "created_at", period, people=Count("pk")), "people")
    users = make_chart(
        "users", f"New users per {word}", axis, "New users", labels, [("New users", "ink", joined)]
    )
    total = people().filter(created_at__lt=midnight(days.first)).count()
    totals = []
    for number in joined:
        total += number
        totals.append(total)
    add_line(users, "Total users", totals)

    new_trials = trials().filter(days.contain("created_at"))
    added = column(per_bucket(new_trials, "created_at", period, trials=Count("pk")), "trials")
    trials_added = make_chart(
        "trials", f"Trials added per {word}", axis, "Trials", labels,
        [("Trials added", "ink", added)],
    )

    delivery = per_bucket(reminders(days), "when", period, **DELIVERY)
    sent, failed = column(delivery, "sent"), column(delivery, "failed")
    emails = make_chart(
        "reminders", f"Reminders per {word}", axis, "Reminders", labels,
        [("Sent", "ink", sent), ("Failed", "due", failed)],
        "Emails that confirm a click, such as \"Item added\", are not counted.",
    )
    rates = [percent(good, good + bad) for good, bad in zip(sent, failed, strict=True)]
    add_line(emails, "Delivery rate", rates, sign="%")
    return [outcomes, users, trials_added, emails]


def ranked_chart(key, title, axis, rows, note):
    """A horizontal bar for every (name, number)."""
    labels, numbers = [name for name, _ in rows], [number for _, number in rows]
    bars = [("Trials added", "ink", numbers)]
    return make_chart(key, title, axis, "Trials added", labels, bars, note, horizontal=True)


def top_services(days):
    rows = (
        trials()
        .filter(days.contain("created_at"), service__isnull=False)
        .values_list("service__name")
        .annotate(number=Count("pk"))
        .order_by("-number", "service__name")[:TOP_SERVICES]
    )
    note = "Names that people typed themselves are not listed here."
    return ranked_chart("services", f"Top {TOP_SERVICES} services", "Service", list(rows), note)


def trials_by_category(days):
    rows = (
        trials()
        .filter(days.contain("created_at"))
        # A service links to its category. A typed name has only the category's slug.
        .values_list(Coalesce("service__category__slug", "custom_category"))
        .annotate(number=Count("pk"))
        .order_by("-number")
    )
    names = {**dict(CategoryChoice.choices), **dict(Category.objects.values_list("slug", "name"))}
    totals = {}
    for slug, number in rows:
        name = names.get(slug, "Other")
        totals[name] = totals.get(name, 0) + number
    ranked = sorted(totals.items(), key=lambda row: -row[1])
    return ranked_chart("categories", "Trials by category", "Category", ranked, "")


def money_warned_about(days):
    """The prices of the trials that got at least one reminder, added up per currency."""
    warnings = Reminder.objects.filter(
        days.contain("sent_at"),
        subscription=OuterRef("pk"),
        type__in=WARNINGS,
        status=Status.SENT,
    )
    rows = (
        trials()
        .filter(Exists(warnings))
        .values("currency")
        .annotate(total=Sum("price"), trials=Count("pk"))
        .order_by("-trials", "currency")
    )
    return [{**row, "text": money(row["total"], row["currency"])} for row in rows]


# --- The page and the CSV file -----------------------------------------------


def page_numbers(period):
    outcomes, *others = time_charts(period)
    days = period.charts
    return {
        "period": period,
        "summary": summary(period),
        "outcomes": outcomes,
        "charts": [*others, top_services(days), trials_by_category(days)],
        "money": money_warned_about(days),
    }


def csv_change(text):
    """Excel reads a cell that starts with + or - as a formula, so write it in words."""
    if text.startswith("+"):
        return f"up {text[1:]}"
    return f"down {text[1:]}" if text.startswith("-") else text


def write_csv(file, period):
    """The numbers of the page: first the ones at the top, then every chart as a table."""
    numbers = page_numbers(period)
    file.write(BOM_UTF8.decode())  # tells Excel the file is UTF-8
    writer = csv.writer(file)
    writer.writerow([f"{period.heading}: {period.numbers}"])
    writer.writerow(["Number", "Value", "Change"])
    for _, rows in numbers["summary"]:
        for row in rows:
            writer.writerow([row["label"], row["value"], csv_change(row["change"])])
    for chart in [numbers["outcomes"], *numbers["charts"]]:
        writer.writerow([])
        writer.writerow([f"{chart['title']}: {period.charts}"])
        writer.writerow(chart["columns"])
        for label, *values in chart["rows"]:
            writer.writerow([safe_cell(label), *values])
    writer.writerow([])
    writer.writerow([f"Money people were warned about before a charge: {period.charts}"])
    writer.writerow(["Currency", "Total", "Trials"])
    for row in numbers["money"]:
        writer.writerow([row["currency"], f"{row['total']:.2f}", row["trials"]])
