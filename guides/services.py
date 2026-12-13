import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from django.db import transaction

from core.choices import Category

from .models import CancelGuide, Service

DATA_DIR = Path(__file__).resolve().parent / "data"

# Just above 0.8, because "black" scores exactly 0.8 against "slack".
FUZZY_CUTOFF = 0.82


# --- Seeding -----------------------------------------------------------------


def read_json(file_name):
    return json.loads((DATA_DIR / file_name).read_text(encoding="utf-8"))


@transaction.atomic
def seed_services():
    """Load services and cancel guides. Safe to run again at any time.

    Running it again refreshes the details from services.json. It keeps what an
    admin controls: hidden services, the sort order, and any existing guide.
    """
    services = read_json("services.json")
    for position, details in enumerate(services, start=1):
        Service.objects.update_or_create(
            slug=details["slug"],
            defaults=details,
            create_defaults={**details, "sort_order": position * 10},
        )

    guides = read_json("cancel_guides.json")
    for guide in guides:
        service = Service.objects.get(slug=guide["service"])
        if not service.cancel_guides.exists():
            CancelGuide.objects.create(
                service=service,
                steps="\n".join(guide["steps"]),
                official_url=guide["official_url"],
                last_verified=guide.get("last_verified"),  # missing = nobody checked
            )
    return len(services), len(guides)


# --- Matching typed text to a service ----------------------------------------


def normalise(text):
    """'  Disney+ ' becomes 'disney'."""
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def best_match(scores):
    """The service with the highest score, or None if there is none or it is a tie."""
    if not scores:
        return None
    top = max(scores.values())
    winners = [service for service, score in scores.items() if score == top]
    return winners[0] if len(winners) == 1 else None


def match_service(text):
    """Find the service someone means by `text`, or None if it is not clear.

    Three tries, strictest first:
    1. the text is exactly a name or alias ("gpt")
    2. the text contains a name or alias as whole words ("Spotify family plan");
       the longest one wins
    3. the text is a close spelling of a name or alias ("netflx")
    """
    text = normalise(text)
    if not text:
        return None

    exact, contained, similar = {}, {}, {}
    for service in Service.objects.filter(is_active=True):
        for term in map(normalise, service.search_terms):
            if term == text:
                exact[service] = 1
            if len(term) >= 3 and f" {term} " in f" {text} ":
                contained[service] = max(contained.get(service, 0), len(term))
            score = SequenceMatcher(None, text, term).ratio()
            if score >= FUZZY_CUTOFF:
                similar[service] = max(similar.get(service, 0), score)

    for scores in (exact, contained, similar):
        if scores:
            return best_match(scores)
    return None


# --- Service picker ----------------------------------------------------------


def popular_services(count=8):
    """The first services in the order the admin chose."""
    return list(Service.objects.filter(is_active=True)[:count])


def picker_context(chosen_slug="", custom_name=""):
    """Everything templates/guides/_service_picker.html needs."""
    services = list(Service.objects.filter(is_active=True))
    used = {service.category for service in services}
    return {
        "services": services,
        "categories": [(value, label) for value, label in Category.choices if value in used],
        "search_data": [
            {"slug": s.slug, "category": s.category, "terms": s.search_terms} for s in services
        ],
        "chosen": next((s for s in services if s.slug == chosen_slug), None),
        "custom_name": custom_name.strip()[:80],
    }
