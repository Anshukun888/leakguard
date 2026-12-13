"""Realistic data for the live demo. The seed_demo and reset_demo commands use this."""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from guides.models import Service
from guides.services import seed_services
from reminders.models import EmailLog, Reminder, ReminderSettings
from reminders.services import make_key, schedule_reminders, settings_for
from subscriptions.models import Subscription

FIRST_EMAIL_AFTER = timedelta(minutes=2)
SECOND_EMAIL_AFTER = timedelta(minutes=4)
LATEST_DEMO_TIME = time(23, 30)

# service, price, currency, days from the demo until the trial ends.
# None of these gets a reminder before or on the demo day, so the two demo
# emails are the only ones that arrive.
OTHER_TRIALS = [
    ("chatgpt-plus", "20.00", "USD", 5),
    ("youtube-premium", "13.99", "USD", 8),
    ("adobe-creative-cloud", "59.99", "USD", 11),
]


class DemoError(Exception):
    """Something the person running the command can fix."""


# --- Checking the input ------------------------------------------------------


def read_demo_time(text):
    """"2026-03-10 11:00" as a time in TIME_ZONE (Kathmandu)."""
    try:
        demo_time = timezone.make_aware(datetime.strptime(text.strip(), "%Y-%m-%d %H:%M"))
    except ValueError:
        raise DemoError('Write the demo time as "YYYY-MM-DD HH:MM", for example "2026-03-10 11:00".')
    if demo_time + FIRST_EMAIL_AFTER <= timezone.now():
        raise DemoError("The demo time is in the past. Pick a time from now on.")
    if demo_time.time() > LATEST_DEMO_TIME:
        raise DemoError("Pick a demo time before 11:30 PM, so a trial can still end that day.")
    return demo_time


def check_env():
    names = ["DEMO_ADMIN_EMAIL", "DEMO_ADMIN_PASSWORD", "DEMO_USER_EMAIL", "DEMO_USER_PASSWORD"]
    missing = [name for name in names if not getattr(settings, name)]
    if missing:
        raise DemoError(f"Fill in these lines in .env first: {', '.join(missing)}.")
    if settings.DEMO_ADMIN_EMAIL.lower() == settings.DEMO_USER_EMAIL.lower():
        raise DemoError("DEMO_ADMIN_EMAIL and DEMO_USER_EMAIL must be two different addresses.")


# --- Accounts ----------------------------------------------------------------


def demo_account(email, password, is_admin):
    """Create the account, or bring an existing one back to what .env says."""
    user = User.objects.filter(email=email.lower()).first() or User(email=email)
    user.set_password(password)
    user.is_staff = user.is_superuser = is_admin
    user.is_active = True
    user.is_suspended = False
    user.save()
    settings_for(user)
    return user


# --- Trials and subscriptions ------------------------------------------------


def add_item(user, slug="", **fields):
    service = Service.objects.get(slug=slug) if slug else None
    item = Subscription(user=user, service=service, **fields)
    item.full_clean()
    item.save()
    schedule_reminders(item)
    return item


def set_demo_reminder(trial, reminder_type, remind_at):
    """Make this the trial's first email, at exactly this time instead of at 8:00."""
    trial.reminders.filter(remind_at__lt=remind_at).delete()
    Reminder.objects.update_or_create(
        dedupe_key=make_key(trial, reminder_type, trial.trial_end_at),
        defaults={
            "subscription": trial,
            "user": trial.user,
            "type": reminder_type,
            "remind_at": remind_at,
            "deadline_at": trial.trial_end_at,
        },
    )


def add_demo_items(user, demo_time):
    trial_a = add_item(
        user,
        "netflix",
        kind="trial",
        price="15.49",
        currency="USD",
        trial_end_at=demo_time + timedelta(days=3),
    )
    set_demo_reminder(trial_a, Reminder.Type.TRIAL_3D, demo_time + FIRST_EMAIL_AFTER)

    end_of_day = demo_time.replace(hour=23, minute=59)
    trial_b = add_item(
        user,
        "canva-pro",
        kind="trial",
        price="650",
        currency="NPR",
        trial_end_at=min(demo_time + timedelta(hours=2), end_of_day),
    )
    set_demo_reminder(trial_b, Reminder.Type.TRIAL_DAY_OF, demo_time + SECOND_EMAIL_AFTER)

    for slug, price, currency, days in OTHER_TRIALS:
        add_item(
            user,
            slug,
            kind="trial",
            price=price,
            currency=currency,
            trial_end_at=demo_time + timedelta(days=days),
        )

    demo_day = demo_time.date()
    add_item(
        user,
        "google-one",
        kind="regular",
        price="1.99",
        currency="USD",
        next_charge_date=demo_day + timedelta(days=12),
    )
    add_item(
        user,
        custom_name="Home internet",
        custom_category="other",
        kind="regular",
        price="1500",
        currency="NPR",
        next_charge_date=demo_day + timedelta(days=20),
    )


# --- The two commands --------------------------------------------------------


@transaction.atomic
def seed_demo(demo_time_text):
    """Create the demo accounts and data. Returns (demo time, demo user)."""
    check_env()
    demo_time = read_demo_time(demo_time_text)
    seed_services()
    demo_account(settings.DEMO_ADMIN_EMAIL, settings.DEMO_ADMIN_PASSWORD, is_admin=True)
    user = demo_account(settings.DEMO_USER_EMAIL, settings.DEMO_USER_PASSWORD, is_admin=False)
    if user.subscriptions.exists():
        raise DemoError("The demo user already has data. Run reset_demo to start again.")
    add_demo_items(user, demo_time)
    return demo_time, user


@transaction.atomic
def reset_demo(demo_time_text):
    """Delete what the two demo accounts have, then seed again. Nobody else is touched."""
    check_env()
    emails = [settings.DEMO_ADMIN_EMAIL.lower(), settings.DEMO_USER_EMAIL.lower()]
    users = User.objects.filter(email__in=emails)
    Subscription.objects.filter(user__in=users).delete()  # their reminders go with them
    EmailLog.objects.filter(user__in=users).delete()
    ReminderSettings.objects.filter(user__in=users).delete()  # back to the defaults
    return seed_demo(demo_time_text)
