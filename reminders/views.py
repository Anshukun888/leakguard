from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from . import services
from .forms import ReminderSettingsForm


@login_required
@require_http_methods(["GET", "POST"])
def settings_page(request):
    form = ReminderSettingsForm(
        request.POST or None, instance=services.settings_for(request.user)
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            services.reschedule_all(request.user)
        messages.success(request, "Changes saved.")
        return redirect("reminders:settings")
    return render(request, "reminders/settings.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def turn_off(request):
    """Linked from every email. GET shows the confirmation page; only POST changes anything."""
    if request.method == "POST":
        services.turn_off_all(request.user)
        messages.success(request, "All reminders turned off.")
        return redirect("reminders:settings")
    return render(request, "reminders/turn_off.html")
