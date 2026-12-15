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
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.verify import ask_for_address

from . import push, services, unsubscribe as codes
from .devices import add_device, remove_device
from .forms import ReminderSettingsForm
from .models import WorkerHeartbeat


@login_required
@require_http_methods(["GET", "POST"])
def settings_page(request):
    row = services.settings_for(request.user)
    old_address = row.reminder_email
    form = ReminderSettingsForm(request.POST or None, instance=row)
    if request.method == "POST" and form.is_valid():
        new_address = form.cleaned_data["reminder_email"]
        known = {"", old_address.lower(), request.user.email}
        must_confirm = new_address.lower() not in known
        if must_confirm:
            row.reminder_email = old_address  # it changes with the link in the email
        with transaction.atomic():
            form.save()
            services.reschedule_all(request.user)
        messages.success(request, "Changes saved.")
        if must_confirm:
            ask_for_address(request, "reminders", new_address)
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
    """For someone who is logged in. GET shows the confirmation page; only POST changes anything."""
    if request.method == "POST":
        services.turn_off_all(request.user)
        messages.success(request, "All reminders turned off.")
        return redirect("reminders:settings")
    return render(request, "reminders/turn_off.html")


@csrf_exempt  # Gmail's "Unsubscribe" button sends a POST without a token. The code protects it.
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def unsubscribe(request, code):
    """Linked from every reminder email, and works without a login.

    Mail scanners open links, so only POST changes anything. The pages are the same for a
    wrong code, so they say nothing about who has an account.
    """
    if request.method == "POST":
        codes.use_code(code)
    return render(request, "reminders/unsubscribe.html", {"done": request.method == "POST"})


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
