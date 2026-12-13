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
from django.db.models import (
    Count,
    DateTimeField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    Subquery,
    Sum,
)
from django.db.models.functions import Coalesce, TruncDay, TruncMonth, TruncWeek
from django.utils import timezone
from django.utils.formats import date_format

from accounts.models import User
from core.choices import Category as CategoryChoice
from core.templatetags.money import money
from feedback.services import safe_cell
from guides.models import Category, Service
from reminders.models import Reminder
from subscriptions.models import Subscription

from .models import LoginDay

# Weeks and months start at midnight in Kathmandu, whatever time zone the admin chose.
ZONE = ZoneInfo(settings.TIME_ZONE)
ONE_DAY = timedelta(days=1)
WEEKS = MONTHS = 12
TOP_SERVICES = 8
DONUT_PARTS = 5  # more colours than this are hard to tell apart, so the rest is "Other"
MOST_SPARK_DAYS = 62  # a longer period gets one point per month

# What the buttons above the numbers choose: text, number of days, what it is compared with
RANGES = {
    "today": ("Today", 1, "yesterday"),
    "7d": ("7 days", 7, "previous 7 days"),
    "30d": ("30 days", 30, "previous 30 days"),
    "12m": ("12 months", 365, "previous 12 months"),
}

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
    range: str  # a key of RANGES, or "" for dates the admin picked
    unit: str  # one bar in the charts: "week" or "month"
    heading: str
    numbers: Days  # for everything that is one total
    compared_with: str
    charts: Days  # for the bars, always long enough to see a change
    sparks: Days
    spark_unit: str


def bucket_start(day, unit):
    """The day itself, the Sunday on or before it, or the first of its month."""
    if unit == "month":
        return day.replace(day=1)
    return day - timedelta(days=day.isoweekday() % 7) if unit == "week" else day


def bucket_starts(days, unit):
    """The first day of every day, week or month in this time."""
    starts = []
    start = bucket_start(days.first, unit)
    while start <= days.last:
        starts.append(start)
        a_bit_later = start + timedelta(days={"day": 1, "week": 7, "month": 31}[unit])
        start = bucket_start(a_bit_later, unit)
    return starts


def last_months(today):
    """This month and the 11 before it."""
    month = today.year * 12 + today.month - 1 - (MONTHS - 1)
    return Days(date(month // 12, month % 12 + 1, 1), today)


def choose_period(monthly=False, chosen="7d", start=None, end=None):
    """One of the RANGES, or the dates the admin picked."""
    unit = "month" if monthly else "week"
    today = timezone.localdate(timezone=ZONE)
    if start and end:
        days = Days(start, end)
        length = (end - start).days + 1
        before = "the day before" if length == 1 else f"previous {length} days"
        spark_unit = "day" if length <= MOST_SPARK_DAYS else "month"
        return Period("", unit, "Chosen dates", days, before, days, days, spark_unit)
    text, length, before = RANGES[chosen]
    numbers = Days(today - timedelta(days=length - 1), today)
    weeks = 52 if chosen == "12m" else WEEKS
    this_week = bucket_start(today, "week")
    charts = last_months(today) if monthly else Days(this_week - timedelta(weeks=weeks - 1), today)
    if chosen == "12m":
        sparks, spark_unit = last_months(today), "month"
    else:  # one day is not a line, so "Today" shows the week that led to it
        sparks, spark_unit = Days(today - timedelta(days=max(length, 7) - 1), today), "day"
    heading = text if chosen == "today" else f"Last {text}"
    return Period(chosen, unit, heading, numbers, before, charts, sparks, spark_unit)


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


def per_bucket(rows, field, days, unit, **counts):
    """One dict of counts for each day, week or month, also for the empty ones."""
    shift = timedelta(0)
    if unit == "week":
        # Django's weeks start on Monday. Moved one day on, our Sunday is a Monday.
        shift = ONE_DAY
        moved = ExpressionWrapper(F(field) + shift, output_field=DateTimeField())
        bucket = TruncWeek(moved, tzinfo=ZONE)
    else:
        bucket = (TruncMonth if unit == "month" else TruncDay)(field, tzinfo=ZONE)
    found = {}
    for row in rows.annotate(bucket=bucket).values("bucket").annotate(**counts):
        found[row["bucket"].date() - shift] = row
    empty = dict.fromkeys(counts, 0)
    return [found.get(start, empty) for start in bucket_starts(days, unit)]


def active_people(days):
    """The days people logged in. LoginDay has one row per person and day."""
    return LoginDay.objects.filter(user__is_staff=False, day__range=days).order_by()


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
    ended = ended_trials(days).aggregate(total=Count("pk"), **OUTCOMES)
    return {
        "new_users": users["new"],
        "total_users": users["total"],
        "active_users": active_people(days).aggregate(people=Count("user", distinct=True))["people"],
        "added": trials().filter(days.contain("created_at")).count(),
        "ended": ended["total"],
        "cancelled": ended["cancelled"],
        "kept": ended["kept"],
        "undecided": ended["undecided"],
        **reminders(days).aggregate(**DELIVERY),
    }


class Comparison:
    """The numbers of a period, and of the same number of days before it."""

    def __init__(self, period):
        self.period = period
        self.now = count_everything(period.numbers)
        self.before = count_everything(period.numbers.before())

    def count(self, key):
        now, before = self.now[key], self.before[key]
        return f"{now:,}", change_in_count(now, before), now - before

    def share(self, key):
        """How many of the trials that ended, as a percentage."""
        return self.rate(key, "ended")

    def rate(self, key, *whole):
        now, before = (
            percent(numbers[key], sum(numbers[part] for part in whole))
            for numbers in (self.now, self.before)
        )
        step = 0 if now is None or before is None else now - before
        return None if now is None else f"{now}%", change_in_percent(now, before), step

    def versus(self, change):
        return f"{change} vs {self.period.compared_with}" if change else "Nothing to compare"


def summary(numbers):
    """Every number in words, for the CSV file: [(label, value, change), ...]"""

    def count(label, key):
        value, change, _ = numbers.count(key)
        return label, value, numbers.versus(change)

    def outcome(label, key):
        share, change, _ = numbers.share(key)
        value = f"{numbers.now[key]:,} ({share})" if share else "No trial ended"
        return label, value, numbers.versus(change)

    rate, change, _ = numbers.rate("sent", "sent", "failed")
    return [
        count("New users", "new_users"),
        count("Total users", "total_users"),
        count("Active users", "active_users"),
        count("Trials added", "added"),
        outcome("Cancelled before charge", "cancelled"),
        outcome("Kept on purpose", "kept"),
        outcome("Ended with no decision", "undecided"),
        count("Reminders sent", "sent"),
        ("Delivery rate", rate or "Nothing sent", numbers.versus(change)),
        count("Failed reminders", "failed"),
    ]


def spark_values(period):
    """One list of numbers for the little line in each tile."""
    days, unit = period.sparks, period.spark_unit

    def counts(rows, field):
        rows = per_bucket(rows.filter(days.contain(field)), field, days, unit, n=Count("pk"))
        return [row["n"] for row in rows]

    def rates(rows, key, *whole):
        """Days without anything to count have no rate, so the line skips them."""
        shares = [percent(row[key], sum(row[part] for part in whole)) for row in rows]
        return [share for share in shares if share is not None]

    # A day is a plain date, so it needs no time zone.
    bucket = TruncMonth("day") if unit == "month" else F("day")
    logins = active_people(days).annotate(bucket=bucket).values_list("bucket")
    logins = dict(logins.annotate(people=Count("user", distinct=True)))
    ended = per_bucket(ended_trials(days), "trial_end_at", days, unit, **OUTCOMES)
    delivery = per_bucket(reminders(days), "when", days, unit, **DELIVERY)
    return {
        "new_users": counts(people(), "created_at"),
        "active_users": [logins.get(start, 0) for start in bucket_starts(days, unit)],
        "added": counts(trials(), "created_at"),
        "cancelled": rates(ended, "cancelled", *OUTCOMES),
        "rate": rates(delivery, "sent", *DELIVERY),
        "failed": [row["failed"] for row in delivery],
    }


def tiles(numbers):
    """The six numbers at the top of the page."""
    sparks = spark_values(numbers.period)
    now = numbers.now

    def tile(label, key, number, note="", more_is_good=True):
        value, change, step = number
        status = "quiet" if not step else "safe" if (step > 0) == more_is_good else "due"
        return {
            "label": label,
            "value": value or "–",
            "note": note,
            "change": change.lstrip("+-").replace("point", "pt"),
            "arrow": "arrow-up" if step > 0 else "arrow-down" if step < 0 else "",
            "status": status,
            "spark": sparks[key],
        }

    asked = f"{now['cancelled']:,} of {now['ended']:,} that ended" if now["ended"] else "No trial ended"
    emails = now["sent"] + now["failed"]
    sent = f"{now['sent']:,} of {emails:,} sent" if emails else "Nothing sent"
    return [
        tile("New users", "new_users", numbers.count("new_users"), f"{now['total_users']:,} in total"),
        tile("Active users", "active_users", numbers.count("active_users"), "Logged in at least once"),
        tile("Trials added", "added", numbers.count("added")),
        tile("Cancelled before charge", "cancelled", numbers.share("cancelled"), asked),
        tile("Reminder delivery", "rate", numbers.rate("sent", "sent", "failed"), sent),
        tile("Failed reminders", "failed", numbers.count("failed"), more_is_good=False),
    ]


# --- Charts ------------------------------------------------------------------


def make_chart(key, title, unit_text, period, bars, line, note=""):
    """Bars over time with a line above them. The drawing, its table and the CSV file use this.

    bars: [(name, numbers)], line: (name, numbers, sign)
    """
    monthly = period.unit == "month"
    starts = bucket_starts(period.charts, period.unit)
    labels = [date_format(day, "M Y" if monthly else "j M") for day in starts]
    long = [date_format(day, "F Y" if monthly else "j M Y") for day in starts]
    name, values, sign = line
    texts = ["" if value is None else f"{value}{sign}" for value in values]
    numbers = [values for _, values in bars]
    return {
        "key": key,
        "script_id": f"chart-{key}",
        "title": title,
        "note": note,
        "columns": ["Month" if monthly else "Week starting on Sunday", *(n for n, _ in bars), name],
        "rows": list(zip(labels, *numbers, texts, strict=True)),
        "is_empty": not any(any(values) for values in numbers),
        # static/js/analytics.js reads this part.
        "drawing": {
            "labels": labels,
            "titles": long if monthly else [f"Week of {day}" for day in long],
            "unit": unit_text,
            "bars": [{"label": name, "data": values} for name, values in bars],
            "line": {"label": name, "data": values, "sign": sign},
        },
    }


def time_charts(period):
    """Users, outcomes and reminders, per week or month."""
    days, unit = period.charts, period.unit

    def column(rows, key):
        return [row[key] for row in rows]

    new_people = people().filter(days.contain("created_at"))
    joined = column(per_bucket(new_people, "created_at", days, unit, people=Count("pk")), "people")
    total = people().filter(created_at__lt=midnight(days.first)).count()
    totals = []
    for number in joined:
        total += number
        totals.append(total)

    ended = per_bucket(ended_trials(days), "trial_end_at", days, unit, **OUTCOMES)
    success = [percent(row["cancelled"], sum(row[key] for key in OUTCOMES)) for row in ended]

    delivery = per_bucket(reminders(days), "when", days, unit, **DELIVERY)
    sent, failed = column(delivery, "sent"), column(delivery, "failed")
    rates = [percent(good, good + bad) for good, bad in zip(sent, failed, strict=True)]

    return {
        "users": make_chart(
            "users",
            "Users growth",
            "New users",
            period,
            [("New users", joined)],
            ("Total users", totals, ""),
            f"New users per {unit}, and the total above",
        ),
        "outcomes": make_chart(
            "outcomes",
            "Trials decided before the charge",
            "Trials that ended",
            period,
            [
                ("Cancelled", column(ended, "cancelled")),
                ("Kept", column(ended, "kept")),
                ("No decision", column(ended, "undecided")),
            ],
            ("Success rate", success, "%"),
            "Success is a trial cancelled in time, so nothing was charged by surprise",
        ),
        "reminders": make_chart(
            "reminders",
            "Reminder delivery",
            "Reminders",
            period,
            [("Sent", sent), ("Failed", failed)],
            ("Delivery rate", rates, "%"),
            "Emails that only confirm a click are not counted",
        ),
    }


def trials_added(period):
    """(week or month, number), only for the CSV file."""
    days, unit = period.charts, period.unit
    rows = trials().filter(days.contain("created_at"))
    numbers = per_bucket(rows, "created_at", days, unit, trials=Count("pk"))
    labels = [date_format(day, "M Y" if unit == "month" else "j M") for day in bucket_starts(days, unit)]
    return [(label, row["trials"]) for label, row in zip(labels, numbers, strict=True)]


def top_services(days):
    """[{"service", "trials", "share"}]. Names that people typed themselves are not in it."""
    rows = (
        trials()
        .filter(days.contain("created_at"), service__isnull=False)
        .values_list("service")
        .annotate(number=Count("pk"))
        .order_by("-number", "service__name")[:TOP_SERVICES]
    )
    numbers = dict(rows)
    services = Service.objects.in_bulk(numbers)
    most = max(numbers.values(), default=1)
    return [
        {"service": services[pk], "trials": number, "share": round(100 * number / most)}
        for pk, number in numbers.items()
    ]


def trials_by_category(days):
    """[(category, number)], the largest first."""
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
    return sorted(totals.items(), key=lambda row: -row[1])


def category_parts(categories):
    """For the donut: the largest categories, with the small ones together as Other."""
    total = sum(number for _, number in categories)
    named = [row for row in categories if row[0] != "Other"]
    if len(categories) > DONUT_PARTS or len(named) < len(categories):
        named = named[: DONUT_PARTS - 1]
    rest = total - sum(number for _, number in named)
    rows = [*named, ("Other", rest)] if rest else named
    parts = [{"name": n, "amount": a, "percent": 100 * a / total} for n, a in rows]
    return {"total": total, "parts": parts, "currency": ""}


def warned_trials(days):
    """Trials that got at least one reminder, with the time of the first one in this period."""
    warnings = Reminder.objects.filter(
        days.contain("sent_at"),
        subscription=OuterRef("pk"),
        type__in=WARNINGS,
        status=Status.SENT,
    )
    first = Subquery(warnings.order_by("sent_at").values("sent_at")[:1])
    return trials().filter(Exists(warnings)).annotate(warned_at=first)


def money_warned_about(days):
    """The prices of the trials that got at least one reminder, added up per currency."""
    rows = (
        warned_trials(days)
        .values("currency")
        .annotate(total=Sum("price"), trials=Count("pk"))
        .order_by("-trials", "currency")
    )
    return [{**row, "text": money(row["total"], row["currency"])} for row in rows]


def money_by_month(today):
    """{currency: [{"label", "text", "share"}]} for the small bars, the last 12 months."""
    days = last_months(today)
    months = bucket_starts(days, "month")
    rows = (
        warned_trials(days)
        .annotate(month=TruncMonth("warned_at", tzinfo=ZONE))
        .values_list("currency", "month")
        .annotate(total=Sum("price"))
    )
    found = {}
    for currency, month, total in rows:
        found.setdefault(currency, {})[month.date()] = total
    result = {}
    for currency, totals in found.items():
        most = max(totals.values())
        result[currency] = [
            {
                "label": date_format(month, "M Y"),
                "text": money(totals.get(month, 0), currency),
                "share": round(100 * totals.get(month, 0) / most) if most else 0,
            }
            for month in months
        ]
    return result


# --- The page and the CSV file -----------------------------------------------


def page_numbers(period):
    numbers = Comparison(period)
    days = period.numbers
    categories = trials_by_category(days)
    return {
        "period": period,
        "numbers": numbers,
        "charts": time_charts(period),
        "services": top_services(days),
        "categories": categories,
        "money": money_warned_about(days),
    }


def page_context(period):
    """What the page shows: the numbers above, plus the parts that are only for looking at."""
    page = page_numbers(period)
    months = money_by_month(timezone.localdate(timezone=ZONE))
    money = [{**row, "months": months.get(row["currency"], [])} for row in page["money"]]
    return {
        **page,
        "tiles": tiles(page["numbers"]),
        "donut": category_parts(page["categories"]),
        "money": money,
        "money_table": [
            (month["label"], [row["months"][index]["text"] for row in money if row["months"]])
            for index, month in enumerate(money[0]["months"] if money else [])
        ],
    }


def csv_change(text):
    """Excel reads a cell that starts with + or - as a formula, so write it in words."""
    if text.startswith("+"):
        return f"up {text[1:]}"
    return f"down {text[1:]}" if text.startswith("-") else text


def write_csv(file, period):
    """The numbers of the page: first the ones at the top, then every chart as a table."""
    page = page_numbers(period)
    file.write(BOM_UTF8.decode())  # tells Excel the file is UTF-8
    writer = csv.writer(file)

    def table(title, days, columns, rows):
        writer.writerow([])
        writer.writerow([f"{title}: {days}"])
        writer.writerow(columns)
        for label, *values in rows:
            writer.writerow([safe_cell(label), *values])

    writer.writerow([f"{period.heading}: {period.numbers}"])
    writer.writerow(["Number", "Value", "Change"])
    for label, value, change in summary(page["numbers"]):
        writer.writerow([label, value, csv_change(change)])
    for chart in page["charts"].values():
        table(chart["title"], period.charts, chart["columns"], chart["rows"])
    table("Trials added", period.charts, ["Start", "Trials"], trials_added(period))
    services = [(row["service"].name, row["trials"]) for row in page["services"]]
    table(f"Top {TOP_SERVICES} services", period.numbers, ["Service", "Trials added"], services)
    table("Trials by category", period.numbers, ["Category", "Trials added"], page["categories"])
    money_rows = [(row["currency"], f"{row['total']:.2f}", row["trials"]) for row in page["money"]]
    title = "Money people were warned about before a charge"
    table(title, period.numbers, ["Currency", "Total", "Trials"], money_rows)
