"""A year of made-up activity, so the analytics page has something to show in the demo.

Every account ends in @demo.leakguard.local, which is not a real address. Nothing here
can cause an email: the accounts have reminders turned off, every trial is muted and no
reminder is left waiting.
"""

from datetime import datetime, time, timedelta
from decimal import Decimal
from random import Random

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from guides.models import Service
from guides.services import seed_services
from reminders.models import EmailLog, Reminder, ReminderSettings
from reminders.services import make_key
from subscriptions.lifecycle import next_renewal
from subscriptions.models import Subscription

from .analytics import ZONE
from .models import LoginDay

DOMAIN = "demo.leakguard.local"
USERS = 60
DAYS = 365
FAILED_SHARE = 0.03
ERROR = "TimeoutError: timed out"

State = Subscription.State
Type = Reminder.Type

# service: how often people pick it, and the price after the trial
SERVICES = {
    "netflix": (12, "15.49", "USD"),
    "spotify": (11, "11.99", "USD"),
    "chatgpt-plus": (10, "20.00", "USD"),
    "canva-pro": (9, "650", "NPR"),
    "youtube-premium": (8, "13.99", "USD"),
    "adobe-creative-cloud": (6, "59.99", "USD"),
    "amazon-prime": (5, "14.99", "USD"),
    "github-copilot": (4, "10.00", "USD"),
    "figma": (3, "15.00", "USD"),
    "google-one": (3, "130", "INR"),
    "midjourney": (2, "10.00", "USD"),
    "disney-plus": (2, "9.99", "EUR"),
}
OWN_NAMES = [("Headspace", "other"), ("Gym app", "other"), ("Design course", "learning")]


def demo_users():
    return User.objects.filter(email__endswith=f"@{DOMAIN}")


@transaction.atomic
def clear():
    """Delete the demo people. Their trials, reminders and logs go with them."""
    count = demo_users().count()
    demo_users().delete()
    return count


@transaction.atomic
def seed():
    """Replace any older demo history. Returns (people, trials, reminders)."""
    clear()
    if not Service.objects.exists():
        seed_services()
    rng = Random(2026)  # the same numbers every time
    now = timezone.now()
    people = add_people(rng, now)
    trials = add_trials(rng, now, people)
    reminders = add_reminders(rng, now, trials)
    add_logins(rng, now, people, trials)
    return len(people), len(trials), len(reminders)


def random_time(rng, start, end):
    return start + (end - start) * rng.random()


def save_times(model, rows, *fields):
    """Django fills in created_at itself when it adds a row, so set the old dates after."""
    model.objects.bulk_update(rows, fields, batch_size=200)


def add_people(rng, now):
    no_password = make_password(None)  # nobody can log in to these accounts
    joined = []
    people = []
    for number in range(1, USERS + 1):
        days_ago = DAYS * rng.random() ** 1.4  # more people in the later months
        joined.append(now - timedelta(days=days_ago, minutes=5))
        people.append(User(email=f"person{number:02}@{DOMAIN}", password=no_password))
    people = User.objects.bulk_create(people)
    for person, created_at in zip(people, joined, strict=True):
        person.created_at = person.date_joined = created_at
    save_times(User, people, "created_at", "date_joined")
    ReminderSettings.objects.bulk_create(
        ReminderSettings(user=person, email_enabled=False) for person in people
    )
    return people


def add_trials(rng, now, people):
    services = {service.slug: service for service in Service.objects.filter(slug__in=SERVICES)}
    slugs = list(services)
    weights = [SERVICES[slug][0] for slug in slugs]
    times, trials = [], []
    for person in people:
        for _ in range(rng.randint(3, 9)):
            created_at = random_time(rng, person.created_at, now)
            end = created_at + timedelta(days=rng.choice([7, 7, 14, 30, 30]))
            trial = Subscription(
                user=person, kind="trial", trial_end_at=end, mute_reminders=True
            )
            if slugs and rng.random() > 0.07:
                slug = rng.choices(slugs, weights)[0]
                trial.service = services[slug]
                _, price, trial.currency = SERVICES[slug]
            else:
                trial.custom_name, trial.custom_category = rng.choice(OWN_NAMES)
                price = "9.99"
            trial.price = Decimal(price)
            if end < now:
                decide(rng, trial, created_at, now)
            times.append(created_at)
            trials.append(trial)
    trials = Subscription.objects.bulk_create(trials)
    for trial, created_at in zip(trials, times, strict=True):
        trial.created_at = created_at
    save_times(Subscription, trials, "created_at")
    return trials


def decide(rng, trial, created_at, now):
    """Cancelled in time, kept, or forgotten. Fewer people forget as the year goes on."""
    end = trial.trial_end_at
    age = (now - end) / timedelta(days=DAYS)  # 1 is a year ago, 0 is now
    forgotten = 0.15 + 0.25 * age
    answer = rng.choices(
        [State.CANCELLED, State.KEPT, State.ENDED], [0.77 - forgotten, 0.23, forgotten]
    )[0]
    trial.state = answer
    if answer == State.ENDED:
        return  # no decision
    trial.decision_at = random_time(rng, created_at + (end - created_at) / 2, end)
    if answer == State.CANCELLED:
        trial.cancelled_at = trial.decision_at
        return
    # The same as "Keep it" on the site: the trial becomes a regular subscription.
    first_charge = end.astimezone(ZONE).date()
    trial.kind = Subscription.Kind.REGULAR
    trial.renewal_day = first_charge.day
    trial.next_charge_date = next_renewal(
        first_charge, trial.billing_cycle, first_charge.day, now.astimezone(ZONE).date()
    )


def add_reminders(rng, now, trials):
    """What the worker would have sent: 3 days before, 1 day before and on the last day."""
    reminders = []
    for trial in trials:
        last_day = trial.trial_end_at.astimezone(ZONE).date()
        stop = trial.decision_at or trial.trial_end_at
        for kind, days in ((Type.TRIAL_3D, 3), (Type.TRIAL_1D, 1), (Type.TRIAL_DAY_OF, 0)):
            due = datetime.combine(last_day - timedelta(days=days), time(8), tzinfo=ZONE)
            if not trial.created_at < due < min(stop, now):
                continue
            # Only old ones fail, so "Retry" never tries to email these people.
            failed = trial.trial_end_at < now and rng.random() < FAILED_SHARE
            reminders.append(
                Reminder(
                    subscription=trial,
                    user=trial.user,
                    type=kind,
                    remind_at=due,
                    deadline_at=trial.trial_end_at,
                    dedupe_key=make_key(trial, kind, trial.trial_end_at),
                    status=Reminder.Status.FAILED if failed else Reminder.Status.SENT,
                    attempts=3 if failed else 1,
                    last_error=ERROR if failed else "",
                    sent_at=None if failed else due + timedelta(seconds=rng.randint(1, 30)),
                )
            )
    reminders = Reminder.objects.bulk_create(reminders)
    add_email_logs(reminders)
    return reminders


def add_email_logs(reminders):
    when = {Type.TRIAL_3D: "in 3 days", Type.TRIAL_1D: "tomorrow", Type.TRIAL_DAY_OF: "today"}
    times, logs = [], []
    for reminder in reminders:
        name = reminder.subscription.display_name
        failed = reminder.status == Reminder.Status.FAILED
        for attempt in range(1, reminder.attempts + 1):
            times.append((reminder.sent_at or reminder.remind_at) + timedelta(minutes=attempt - 1))
            logs.append(
                EmailLog(
                    user=reminder.user,
                    reminder=reminder,
                    subject=f"Your {name} trial ends {when[reminder.type]} (LeakGuard)",
                    to_address=reminder.user.email,
                    status=EmailLog.Status.FAILED if failed else EmailLog.Status.SENT,
                    error=reminder.last_error,
                    attempt_number=attempt,
                )
            )
    logs = EmailLog.objects.bulk_create(logs)
    for log, created_at in zip(logs, times, strict=True):
        log.created_at = created_at
    save_times(EmailLog, logs, "created_at")


def add_logins(rng, now, people, trials):
    """People log in when they join, add a trial or decide, and sometimes in between."""
    logins = {person: {person.created_at} for person in people}
    for trial in trials:
        logins[trial.user].add(trial.created_at)
        if trial.decision_at:
            logins[trial.user].add(trial.decision_at)
    for person, times in logins.items():
        times.update(random_time(rng, person.created_at, now) for _ in range(rng.randint(0, 6)))
        person.last_login = max(times)
    save_times(User, people, "last_login")
    LoginDay.objects.bulk_create(
        LoginDay(user=person, day=day)
        for person, times in logins.items()
        for day in {moment.astimezone(ZONE).date() for moment in times}
    )
