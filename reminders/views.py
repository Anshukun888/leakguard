from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import push, services
from .devices import add_device, remove_device
from .forms import ReminderSettingsForm
from .models import WorkerHeartbeat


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
    context = {"form": form, **alerts_context(request.user)}
    return render(request, "reminders/settings.html", context)


def alerts_context(user):
    """For the "Phone alerts" part of the settings page."""
    devices = list(user.push_devices.all())
    return {
        "devices": devices,
        "push_key": settings.VAPID_PUBLIC_KEY if push.is_set_up() else "",
        "firefox_note": any(push.is_firefox(device) for device in devices)
        and WorkerHeartbeat.load().firefox_blocked_at is not None,
    }


@login_required
@require_http_methods(["GET", "POST"])
def turn_off(request):
    """Linked from every email. GET shows the confirmation page; only POST changes anything."""
    if request.method == "POST":
        services.turn_off_all(request.user)
        messages.success(request, "All reminders turned off.")
        return redirect("reminders:settings")
    return render(request, "reminders/turn_off.html")


# --- Phone alerts ------------------------------------------------------------


def back_to_alerts():
    return redirect(reverse("reminders:settings") + "#phone-alerts")


@login_required
@require_POST
def push_subscribe(request):
    """push.js sends the browser's push address after the person allowed notifications."""
    data = request.POST
    try:
        add_device(
            request.user,
            endpoint=data.get("endpoint", ""),
            p256dh=data.get("p256dh", ""),
            auth=data.get("auth", ""),
            user_agent=request.headers.get("User-Agent", ""),
            hint=data.get("hint", ""),
        )
    except ValidationError as error:
        return JsonResponse({"ok": False, "message": error.message}, status=400)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def push_remove(request, pk):
    device = get_object_or_404(request.user.push_devices, pk=pk)
    name = device.name
    remove_device(device)
    messages.success(request, f"{name} removed. It gets no more alerts.")
    return back_to_alerts()


@login_required
@require_POST
def push_test(request):
    worked, problems = push.send_test(request.user) if push.is_set_up() else (0, [])
    if worked:
        devices = "1 device" if worked == 1 else f"{worked} devices"
        messages.success(request, f"Test alert sent to {devices}.")
    if problems:
        names = ", ".join(problems)
        messages.error(request, f"We could not reach {names}. Your emails are not affected.")
    if not worked and not problems:
        messages.error(request, "Turn on phone alerts on a device first.")
    return back_to_alerts()


@login_required
@never_cache
@require_GET
def push_token(request):
    """For "Remind me later" on an alert, which has no page to take the CSRF token from."""
    return JsonResponse({"token": get_token(request)})
