from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from guides.models import Service
from guides.services import search_data
from subscriptions.dashboard import dashboard_context

from .decorators import staff_required
from .landing import landing_context
from .styleguide import styleguide_context


def home(request):
    """The dashboard, or the public landing page when logged out."""
    if request.user.is_authenticated:
        services = list(Service.objects.filter(is_active=True).select_related("category"))
        quick_add = {"services": services, "search_data": search_data(services)}
        context = {**dashboard_context(request.user), **quick_add}
        return render(request, "subscriptions/dashboard.html", context)
    return render(request, "core/home.html", landing_context())


@login_required
def dashboard(request):
    """Where the installed app starts. "/" would show the landing page after a log out."""
    return redirect("core:home")


def privacy(request):
    return render(request, "core/privacy.html", {"contact": settings.CONTACT_EMAIL})


def terms(request):
    return render(request, "core/terms.html", {"contact": settings.CONTACT_EMAIL})


@staff_required
def styleguide(request):
    return render(request, "core/styleguide.html", styleguide_context())
