from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from guides.services import picker_context

from . import services
from .forms import form_class_for
from .models import Subscription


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

    form = form_class_for(kind)(request.POST or None, instance=subscription)
    if request.method == "POST" and form.is_valid():
        subscription = form.save()
        what = "Trial" if subscription.is_trial else "Subscription"
        messages.success(request, f"{what} added.")
        return redirect("subscriptions:detail", pk=subscription.pk)
    context = {"kind": kind, "form": form, "subscription": subscription}
    return render(request, "subscriptions/add_form.html", context)


@login_required
@require_GET
def detail(request, pk):
    return render(request, "subscriptions/detail.html", {"subscription": get_own(request, pk)})


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    subscription = get_own(request, pk)
    name = subscription.display_name  # the form may change it before the page is drawn
    form = form_class_for(subscription.kind)(request.POST or None, instance=subscription)
    if request.method == "POST" and form.is_valid():
        form.save()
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
        subscription.delete()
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
        messages.success(request, f"{subscription.display_name} marked as {label}.")
    else:
        messages.error(request, "Choose one of the buttons on this page.")
    return redirect("subscriptions:detail", pk=pk)
