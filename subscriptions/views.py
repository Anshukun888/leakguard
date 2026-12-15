from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from guides.models import Service
from guides.services import picker_context
from reminders.models import Reminder
from reminders.services import preview_reminders, settings_for, upcoming_reminders

from . import services
from .dashboard import active_trials, dashboard_context, decided_items, load_items, regular_items
from .forms import form_class_for
from .ics import build_ics, calendar_file_name
from .lifecycle import snooze
from .models import Subscription
from .month import month_context, read_month
from .quick_add import parse_line

# Quick add passes these to the add form in the address.
QUICK_ADD_FIELDS = ["trial_end_at", "price", "currency", "billing_cycle"]


def get_own(request, pk):
    """The subscription, or a 404 page if it belongs to someone else."""
    return get_object_or_404(
        Subscription.objects.select_related("service"), pk=pk, user=request.user
    )


# The parts of the dashboard that change after an action. Each has its own template.
PARTS = ["hero", "line", "decisions", "trials", "reminders", "money"]


def answer(request, text, success=True, page="core:home", **page_args):
    """After an action: a message and a page, or JSON when ui.js sent the form.

    The JSON has the new HTML of each dashboard part, so nothing else has to reload.
    """
    if request.headers.get("Accept") == "application/json":
        context = dashboard_context(request.user)
        parts = {
            name: render_to_string(f"subscriptions/parts/{name}.html", context, request)
            for name in PARTS
        }
        return JsonResponse({"message": text, "success": success, "parts": parts})
    messages.add_message(request, messages.SUCCESS if success else messages.ERROR, text)
    return redirect(page, **page_args)


def page_after(request, pk):
    """Back to the dashboard if the button was there, or else to the item's own page."""
    if request.POST.get("from") == "dashboard":
        return {"page": "core:home"}
    return {"page": "subscriptions:detail", "pk": pk}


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
        emailed = services.send_notice(subscription, Reminder.Type.ADDED)
        messages.success(request, f"{what} added.{emailed}")
        return redirect("subscriptions:detail", pk=subscription.pk)
    date_name = "trial_end_at" if kind == "trial" else "next_charge_date"
    context = {
        "kind": kind,
        "form": form,
        "subscription": subscription,
        "from_quick_add": from_quick_add,
        **preview_context(subscription, form[date_name].value()),
    }
    return render(request, "subscriptions/add_form.html", context)


def preview_context(subscription, value):
    """When we would send reminders for the date in the add form. An unfinished date gives none."""
    name = "trial_end_at" if subscription.is_trial else "next_charge_date"
    field = forms.DateTimeField() if subscription.is_trial else forms.DateField()
    try:
        day = field.to_python(value)
    except forms.ValidationError:
        day = None
    if day and not 2000 <= day.year <= 2100:
        day = None  # a year that is still being typed, such as 0002
    setattr(subscription, name, day)
    return {
        "subscription": subscription,
        "kind": subscription.kind,
        "has_date": day is not None,
        "planned": preview_reminders(subscription) if day else [],
        "reminders_on": settings_for(subscription.user).is_on,
    }


@login_required
@require_GET
def preview(request):
    """The "We will remind you on" panel next to the add form. Saves nothing."""
    kind = "regular" if request.GET.get("kind") == "regular" else "trial"
    subscription = Subscription(user=request.user, kind=kind)
    context = preview_context(subscription, request.GET.get("date", ""))
    return render(request, "subscriptions/_preview.html", context)


@login_required
@require_GET
def item_list(request, kind):
    """The Trials and Subscriptions pages. ?show=decided lists what is over."""
    items = load_items(request.user)
    of_kind = [item for item in items if item.kind == kind]
    decided = decided_items(of_kind)
    context = {
        "kind": kind,
        "show_decided": request.GET.get("show") == "decided",
        "active": active_trials(items) if kind == "trial" else regular_items(items),
        "unanswered": [item for item in of_kind if item.needs_answer],
        "decided": decided,
    }
    return render(request, "subscriptions/list.html", context)


@login_required
@require_GET
def month(request):
    first = read_month(request.GET.get("month", ""))
    return render(request, "subscriptions/month.html", month_context(request.user, first))


@login_required
@require_GET
def quick_add(request):
    """Read the typed line and open the add form with the answers filled in. Saves nothing."""
    text = request.GET.get("text", "").strip()
    if not text:
        return redirect("subscriptions:add_trial")
    picked = Service.objects.filter(slug=request.GET.get("service", ""), is_active=True).first()
    found = parse_line(text, picked)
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
        "settings": settings,
        "reminders_on": settings.is_on,
    }
    return render(request, "subscriptions/detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    subscription = get_own(request, pk)
    name = subscription.display_name  # the form may change it before the page is drawn
    old_date = subscription.charge_date
    form = form_class_for(subscription.kind)(request.POST or None, instance=subscription)
    if request.method == "POST" and form.is_valid():
        services.save_form(form)
        emailed = ""
        if subscription.charge_date != old_date:
            emailed = services.send_notice(subscription, Reminder.Type.CHANGED)
        messages.success(request, f"Changes saved.{emailed}")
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
        emailed = services.delete_with_notice(subscription)
        messages.success(request, f"{name} deleted.{emailed}")
        return redirect("core:home")
    return render(request, "subscriptions/delete.html", {"subscription": subscription})


@login_required
@require_POST
def set_state(request, pk):
    subscription = get_own(request, pk)
    state = request.POST.get("state")
    if state in subscription.possible_decisions:
        changed = services.mark_state(subscription, state)
        label = subscription.get_state_display().lower()
        text = f"{subscription.display_name} marked as {label}."
        if state == Subscription.State.KEPT:
            text += " It is now a regular subscription."
        elif changed:
            text += services.send_notice(subscription, Reminder.Type.STOPPED)
        return answer(request, text, **page_after(request, pk))
    text = "Choose one of the buttons on this page."
    return answer(request, text, success=False, **page_after(request, pk))


@login_required
@require_POST
def set_mute(request, pk):
    subscription = get_own(request, pk)
    muted = request.POST.get("mute") == "on"
    services.set_muted(subscription, muted)
    name = subscription.display_name
    text = f"Reminders for {name} turned {'off' if muted else 'on'}."
    return answer(request, text, **page_after(request, pk))


@login_required
@require_POST
def snooze_reminder(request, pk):
    """The "Remind me later" button on the dashboard."""
    subscription = get_own(request, pk)
    if not subscription.is_trial or not subscription.is_tracked:
        raise Http404
    name = subscription.display_name
    if subscription.mute_reminders or not settings_for(request.user).is_on:
        text = f"Reminders for {name} are off. Turn them on first."
        return answer(request, text, success=False, page="subscriptions:detail", pk=pk)
    remind_at = snooze(subscription)
    if remind_at:
        when = date_format(timezone.localtime(remind_at), "D j M, g:i A")
        return answer(request, f"Reminder snoozed until {when}.")
    text = f"{name} ends too soon for another reminder. Decide now."
    return answer(request, text, success=False)


@login_required
@require_GET
def cancel_guide(request, pk):
    subscription = get_own(request, pk)
    return render(request, "subscriptions/cancel_guide.html", {"subscription": subscription})


@login_required
@require_GET
def calendar_file(request, pk):
    subscription = get_own(request, pk)
    if not subscription.is_trial:
        # For example from an old email, after "Keep it".
        name = subscription.display_name
        text = f"{name} is a regular subscription, so it has no trial end to put in a calendar."
        messages.info(request, text)
        return redirect("subscriptions:detail", pk=pk)
    file_name = calendar_file_name(subscription)
    return HttpResponse(
        build_ics(subscription),
        content_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )
