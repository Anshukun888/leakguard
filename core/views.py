from django.shortcuts import render

from subscriptions.services import lists_for_home

from .decorators import staff_required

COLOURS = [
    ("ink", "Main text, primary buttons, navbar text, deadline line"),
    ("paper", "Page background"),
    ("surface", "Panels, forms, the deadline strip"),
    ("rule", "Borders and dividers"),
    ("muted", "Secondary text and form field borders"),
    ("safe", "More than 7 days left"),
    ("soon", "2 to 7 days left"),
    ("due", "1 day or less, or charge today"),
]


def home(request):
    """Simple start page. Phase 5 adds the dashboard, Phase 7 the landing page."""
    context = lists_for_home(request.user) if request.user.is_authenticated else {}
    return render(request, "core/home.html", context)


def privacy(request):
    return render(request, "core/privacy.html")


@staff_required
def styleguide(request):
    return render(request, "core/styleguide.html", {"colours": COLOURS})
