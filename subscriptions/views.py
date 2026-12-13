from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from guides.services import picker_context
from reminders.services import settings_for, upcoming_reminders

from . import services
from .forms import form_class_for
from .ics import build_ics
from .lifecycle import snooze
from .models import Subscription
from .quick_add import parse_line

# Quick add passes these to the add form in the address.
QUICK_ADD_FIELDS = ["trial_end_at", "price", "currency", "billing_cycle"]


def get_own(request, pk):
    """The subscription, or a 404 page if it belongs to someone else."""
    return get_object_or_404(
        Subscription.objects.select_related("service"), pk=pk, user=request.user
    )


@login_required
@require_http_methods(["GET", "POST"])
def add(request, kind):
    """Step 1 shows the picker. Its tiles add ?service= or ?custom= for step 2, the form."""
    subscription = services.new_subscription(
        request.user, kind, request.GET.get("service", ""), request.GET.get("custom")
    )
    if subscription is None:
        return render(
            request, "subscriptions/add_pick.html", {"kind": kind, **picker_context()}
        )

    from_quick_add = "quick" in request.GET
    initial = {}
    if from_quick_add:
        initial = {name: request.GET[name] for name in QUICK_ADD_FIELDS if name in request.GET}
    form = form_class_for(kind)(request.POST or None, instance=subscription, initial=initial)
    if request.method == "POST" and form.is_valid():
        subscription = services.save_form(form)
        what = "Trial" if subscription.is_trial else "Subscription"
        text = f"{what} added."
        settings = settings_for(request.user)
        if subscription.is_trial and settings.email_enabled:
            if services.send_new_trial_email(subscription):
                text += f" We emailed the reminder dates to {settings.address}."
            else:
                text += f" The email to {settings.address} did not go out yet. We will try again."
        messages.success(request, text)
        return redirect("subscriptions:detail", pk=subscription.pk)
    context = {
        "kind": kind,
        "form": form,
        "subscription": subscription,
        "from_quick_add": from_quick_add,
    }
    return render(request, "subscriptions/add_form.html", context)


@login_required
@require_GET
def quick_add(request):
    """Read the typed line and open the add form with the answers filled in. Saves nothing."""
    text = request.GET.get("text", "").strip()
    if not text:
        return redirect("subscriptions:add_trial")
    found = parse_line(text)
    answers = {"quick": 1}
    if found.service_slug:
        answers["service"] = found.service_slug
    else:
        answers["custom"] = found.name
    if found.end:
        answers["trial_end_at"] = found.end.strftime("%Y-%m-%dT%H:%M")
    if found.price:
        answers["price"] = found.price
    if found.currency:
        answers["currency"] = found.currency
    if found.cycle:
        answers["billing_cycle"] = found.cycle
    return redirect(f"{reverse('subscriptions:add_trial')}?{urlencode(answers)}")


@login_required
@require_GET
def detail(request, pk):
    subscription = get_own(request, pk)
    settings = settings_for(request.user)
    context = {
        "subscription": subscription,
        "what": "trial" if subscription.is_trial else "subscription",
        "reminders": upcoming_reminders(subscription),
        "emails_on": settings.email_enabled,
        "address": settings.address,
    }
    return render(request, "subscriptions/detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    subscription = get_own(request, pk)
    name = subscription.display_name  # the form may change it before the page is drawn
    form = form_class_for(subscription.kind)(request.POST or None, instance=subscription)
    if request.method == "POST" and form.is_valid():
        services.save_form(form)
        messages.success(request, "Changes saved.")
        return redirect("subscriptions:detail", pk=pk)
    context = {"form": form, "subscription": subscription, "name": name}
    return render(request, "subscriptions/edit.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def delete(request, pk):
    """GET shows the confirmation page; only POST deletes."""
    subscription = get_own(request, pk)
    if request.method == "POST":
        name = subscription.display_name
        subscription.delete()  # its reminders are deleted with it
        messages.success(request, f"{name} deleted.")
        return redirect("core:home")
    return render(request, "subscriptions/delete.html", {"subscription": subscription})


@login_required
@require_POST
def set_state(request, pk):
    subscription = get_own(request, pk)
    state = request.POST.get("state")
    if state in subscription.possible_decisions:
        services.mark_state(subscription, state)
        label = subscription.get_state_display().lower()
        text = f"{subscription.display_name} marked as {label}."
        if state == Subscription.State.KEPT:
            text += " It is now a regular subscription."
        messages.success(request, text)
    else:
        messages.error(request, "Choose one of the buttons on this page.")
    if request.POST.get("from") == "dashboard":
        return redirect("core:home")
    return redirect("subscriptions:detail", pk=pk)


@login_required
@require_POST
def set_mute(request, pk):
    subscription = get_own(request, pk)
    muted = request.POST.get("mute") == "on"
    services.set_muted(subscription, muted)
    name = subscription.display_name
    messages.success(request, f"Reminders for {name} turned {'off' if muted else 'on'}.")
    return redirect("subscriptions:detail", pk=pk)


@login_required
@require_POST
def snooze_reminder(request, pk):
    """The "Remind me later" button on the dashboard."""
    subscription = get_own(request, pk)
    if not subscription.is_trial or not subscription.is_tracked:
        raise Http404
    name = subscription.display_name
    if subscription.mute_reminders or not settings_for(request.user).email_enabled:
        messages.error(request, f"Reminders for {name} are off. Turn them on first.")
        return redirect("subscriptions:detail", pk=pk)
    remind_at = snooze(subscription)
    if remind_at:
        when = date_format(timezone.localtime(remind_at), "D j M, g:i A")
        messages.success(request, f"Reminder snoozed until {when}.")
    else:
        messages.error(request, f"{name} ends too soon for another reminder. Decide now.")
    return redirect("core:home")


@login_required
@require_GET
def cancel_guide(request, pk):
    subscription = get_own(request, pk)
    guide = subscription.service.cancel_guides.first() if subscription.service else None
    context = {"subscription": subscription, "guide": guide}
    return render(request, "subscriptions/cancel_guide.html", context)


@login_required
@require_GET
def calendar_file(request, pk):
    subscription = get_own(request, pk)
    if not subscription.is_trial:
        raise Http404
    file_name = f"{slugify(subscription.display_name) or 'leakguard'}-trial.ics"
    return HttpResponse(
        build_ics(subscription),
        content_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )
