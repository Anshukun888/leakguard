from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.models import User
from core.decorators import staff_required
from reminders.models import EmailLog

from . import services
from .forms import EmailLogFilterForm

ROWS_PER_PAGE = 50


def get_page(request, rows):
    """One page of rows, and the current filters for the links to the other pages."""
    filters = request.GET.copy()
    filters.pop("page", None)
    return {
        "page": Paginator(rows, ROWS_PER_PAGE).get_page(request.GET.get("page")),
        "filters": filters.urlencode(),
    }


def get_normal_user(pk):
    """Staff accounts give a 404, so staff cannot lock each other out from these pages."""
    return get_object_or_404(User, pk=pk, is_staff=False)


@staff_required
@require_GET
def overview(request):
    return render(request, "adminpanel/overview.html", services.overview_context())


@staff_required
@require_POST
def send_now(request):
    worked, text = services.send_now(request.user)
    (messages.success if worked else messages.error)(request, text)
    return redirect("adminpanel:overview")


@staff_required
@require_POST
def retry(request, pk):
    if services.retry_reminder(request.user, pk):
        messages.success(request, f"Reminder {pk} is queued again. It goes out at the next check.")
    else:
        messages.error(
            request, f"Reminder {pk} cannot be retried. It is not failed, or it is too late."
        )
    return redirect("adminpanel:overview")


@staff_required
@require_GET
def email_log(request):
    form = EmailLogFilterForm(request.GET)
    context = {"form": form, **get_page(request, form.apply(EmailLog.objects.all()))}
    return render(request, "adminpanel/email_log.html", context)


@staff_required
@require_GET
def users(request):
    search = request.GET.get("q", "").strip()
    found = User.objects.filter(email__icontains=search)
    context = {"search": search, **get_page(request, found)}
    return render(request, "adminpanel/users.html", context)


@staff_required
@require_POST
def suspend(request, pk):
    user = get_normal_user(pk)
    services.set_suspended(request.user, user, True)
    messages.success(request, f"{user.email} suspended.")
    return redirect("adminpanel:users")


@staff_required
@require_POST
def reactivate(request, pk):
    user = get_normal_user(pk)
    services.set_suspended(request.user, user, False)
    messages.success(request, f"{user.email} reactivated.")
    return redirect("adminpanel:users")


@staff_required
@require_http_methods(["GET", "POST"])
def delete_user(request, pk):
    """GET shows the confirmation page; only POST deletes."""
    user = get_normal_user(pk)
    if request.method == "POST":
        services.delete_user(request.user, user)
        messages.success(request, f"{user.email} deleted.")
        return redirect("adminpanel:users")
    # Not named "user": the templates use that for the person who is logged in.
    return render(request, "adminpanel/delete_user.html", {"account": user})
