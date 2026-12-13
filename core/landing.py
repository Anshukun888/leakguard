"""The made-up trials on the landing page.

They are real services and real cancel guides from the catalog, with dates that
count from today, so the page never looks old. Nothing here is saved, and no
real person's trial is shown.
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from guides.models import CancelGuide, Service
from guides.services import popular_services
from subscriptions.deadline import deadline
from subscriptions.models import Subscription

# (service, days from today, price per month in USD)
EXAMPLES = [
    ("spotify", 3, "11.99"),
    ("netflix", 6, "15.49"),
    ("chatgpt-plus", 8, "20.00"),
    ("canva-pro", 10, "15.00"),
]
LINE_DAYS = 14
# The moving picture at the top starts some days ago, so "today" can walk to today.
SCENE_PAST_DAYS = 3
SCENE_LANES = [0, 1, 0, 1]  # how high each flag is
SCENE_LANES_PHONE = [2, 0, 1, 0]
SAVED_STEPS = 5


def example_trials():
    """Trials that are never saved. A service that an admin has hidden is left out."""
    services = Service.objects.filter(is_active=True).in_bulk(
        [slug for slug, _, _ in EXAMPLES], field_name="slug"
    )
    today = timezone.localdate()
    return [
        Subscription(
            service=services[slug],
            price=Decimal(price),
            currency="USD",
            trial_end_at=timezone.make_aware(
                datetime.combine(today + timedelta(days=days), time(21))
            ),
        )
        for slug, days, price in EXAMPLES
        if slug in services
    ]


def scene(trials):
    """The picture at the top: the first trial is cancelled, and its price is saved."""
    first_day = timezone.localdate() - timedelta(days=SCENE_PAST_DAYS)
    lanes = zip(trials, SCENE_LANES, SCENE_LANES_PHONE)
    return {
        "days": [first_day + timedelta(days=day) for day in range(LINE_DAYS)],
        "today": SCENE_PAST_DAYS,
        "flags": [
            {
                "trial": trial,
                "day": trial.days_left + SCENE_PAST_DAYS,
                "lane": lane,
                "lane_phone": lane_phone,
                "flipped": trial.days_left + SCENE_PAST_DAYS > LINE_DAYS - 3,
            }
            for trial, lane, lane_phone in lanes
        ],
        "cancelled": trials[0],
        "saved": [trials[0].price * step / SAVED_STEPS for step in range(SAVED_STEPS + 1)],
    }


def landing_context():
    trials = example_trials()
    guides = {
        guide.service.slug: guide
        for guide in CancelGuide.objects.filter(service__is_active=True).select_related("service")
    }
    # The trial that the three steps and the cancel guide follow
    example = next((trial for trial in trials if trial.service.slug == "netflix"), None)
    example = example or (trials[0] if trials else None)
    return {
        "scene": scene(trials) if trials else None,
        "line": deadline(trials, LINE_DAYS),
        "example": example,
        "guide": guides.get(example.service.slug) if example else None,
        "services": popular_services(),
        "service_count": Service.objects.filter(is_active=True).count(),
    }
