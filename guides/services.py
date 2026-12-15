import json
from pathlib import Path

from django.db import transaction
from django.db.models import Q

from core import choices

from .models import CancelGuide, Category, Service
from .search import RULES, fold, ranked, spellings

DATA_DIR = Path(__file__).resolve().parent / "data"


# --- Seeding -----------------------------------------------------------------


def read_json(file_name):
    return json.loads((DATA_DIR / file_name).read_text(encoding="utf-8"))


def seeded_category(slug):
    """The category for a slug in services.json, created if it is missing.

    It is also found by name, because an admin may have changed the slug.
    """
    name = choices.Category(slug).label
    found = Category.objects.filter(Q(slug=slug) | Q(name__iexact=name)).first()
    return found or Category.objects.create(
        slug=slug, name=name, sort_order=(choices.Category.values.index(slug) + 1) * 10
    )


@transaction.atomic
def seed_services():
    """Load services and cancel guides. Safe to run again at any time.

    Running it again refreshes the details from services.json. It keeps what an
    admin controls: hidden services, the sort order, uploaded logos, and any
    existing guide.
    """
    services = read_json("services.json")
    for position, details in enumerate(services, start=1):
        details["category"] = seeded_category(details["category"])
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


def match_service(text, services=None):
    """The service someone means by `text`, or None if it is not clear.

    First the same search as in the picker: its best result, unless two fit equally well.
    Then a longer text that has a name or alias in it ("Spotify family plan"); the
    longest one wins.
    """
    words = fold(text)
    if not words:
        return None
    if services is None:
        services = Service.objects.filter(is_active=True)
    services = list(services)

    found = ranked(text, services)
    if found:
        best, service = found[0]
        return None if len(found) > 1 and found[1][0] == best else service

    sentence, lengths = f" {' '.join(words)} ", {}
    for service in services:
        for term in (service.name, *service.alias_list):
            term = " ".join(fold(term))
            if len(term) >= 3 and f" {term} " in sentence:
                lengths[service] = max(lengths.get(service, 0), len(term))
    longest = [service for service in lengths if lengths[service] == max(lengths.values())]
    return longest[0] if len(longest) == 1 else None


def is_in_catalog(name, services):
    """True if this is a name or alias of a service, however it is written."""
    typed = "".join(fold(name))
    return any(
        typed == "".join(words)
        for service in services
        for term in (service.name, *service.alias_list)
        for words in spellings(term)
    )


# --- Service picker ----------------------------------------------------------


def popular_services(count=8):
    """The first services in the order the admin chose."""
    return list(Service.objects.filter(is_active=True)[:count])


def search_data(services):
    """What static/js/service-search.js needs, put on the page with json_script."""
    return {
        "rules": RULES,
        "services": [
            {
                "slug": service.slug,
                "name": service.name,
                "aliases": service.alias_list,
                "category": service.category.slug,
            }
            for service in services
        ],
    }


def picker_context(chosen_slug="", custom_name=""):
    """Everything templates/guides/_service_picker.html needs."""
    services = list(Service.objects.filter(is_active=True).select_related("category"))
    used = {service.category for service in services}
    categories = sorted(used, key=lambda category: (category.sort_order, category.name))
    return {
        "services": services,
        "categories": [(category.slug, category.name) for category in categories],
        "search_data": search_data(services),
        "chosen": next((s for s in services if s.slug == chosen_slug), None),
        "custom_name": custom_name.strip()[:80],
    }
