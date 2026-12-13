from django.shortcuts import render

from subscriptions.dashboard import dashboard_context

from .decorators import staff_required
from .landing import landing_context
from .styleguide import styleguide_context


def home(request):
    """The dashboard, or the public landing page when logged out."""
    if request.user.is_authenticated:
        return render(request, "subscriptions/dashboard.html", dashboard_context(request.user))
    return render(request, "core/home.html", landing_context())


def privacy(request):
    return render(request, "core/privacy.html")


@staff_required
def styleguide(request):
    return render(request, "core/styleguide.html", styleguide_context())
