"""The example on the landing page.

It uses the same code as the dashboard and real services and cancel guides from
the catalog. The dates count from today, so the example never looks old. Nothing
here is saved, and no real person's trial is shown.
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from guides.models import CancelGuide, Service
from guides.services import popular_services
from subscriptions.dashboard import amounts_in_words, deadline_line
from subscriptions.models import Subscription

# (service, days from today, price per month in USD)
EXAMPLES = [
    ("claude-ai", 1, "20.00"),
    ("netflix", 3, "15.49"),
    ("spotify", 6, "11.99"),
    ("youtube-premium", 10, "13.99"),
]
# This one is also in the example email and the example cancel guide.
FEATURED = "netflix"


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


def landing_context():
    trials = example_trials()
    featured = next((trial for trial in trials if trial.service.slug == FEATURED), None)
    guides = list(CancelGuide.objects.filter(service__is_active=True).select_related("service"))
    return {
        "services": popular_services(),
        "service_count": Service.objects.filter(is_active=True).count(),
        "line": deadline_line(trials),
        "line_trials": trials,
        "week_amounts": amounts_in_words([trial for trial in trials if trial.days_left < 7]),
        "featured": featured,
        "guide": next((guide for guide in guides if guide.service.slug == FEATURED), None),
        "guide_services": list({guide.service.pk: guide.service for guide in guides}.values()),
    }
