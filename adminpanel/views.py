"""Analytics, reminder health, email log, feedback, settings and audit log.

Users are in views_users.py. Services, categories and guides are in views_catalog.py.
"""

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.decorators import staff_required
from core.models import SiteSettings
from feedback.models import Feedback
from reminders.models import EmailLog

from . import analytics, services
from .forms import AnalyticsForm, AuditFilterForm, EmailLogFilterForm, FeedbackFilterForm, SiteSettingsForm
from .models import AuditLog
from .pages import delete_page, form_page, list_page


@staff_required
@require_GET
def analytics_page(request):
    form = AnalyticsForm(request.GET)
    dates = {name: request.GET[name] for name in ("start", "end") if request.GET.get(name)}
    context = {
        **analytics.page_numbers(form.period()),
        "form": form,
        "attention": services.attention(),
        "dates": urlencode(dates),  # Weekly and Monthly keep the dates
    }
    return render(request, "adminpanel/analytics.html", context)


@staff_required
@require_GET
def analytics_export(request):
    """The same address as the page, plus export/. So it has the same dates."""
    period = AnalyticsForm(request.GET).period()
    response = HttpResponse(
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="leakguard-analytics.csv"'},
    )
    analytics.write_csv(response, period)
    return response


# --- Reminder health and email log -------------------------------------------


@staff_required
@require_GET
def reminders(request):
    return render(request, "adminpanel/reminders.html", services.health_context())


@staff_required
@require_POST
def send_now(request):
    try:
        messages.success(request, services.send_now(request.user))
    except services.ActionError as error:
        messages.error(request, str(error))
    return redirect("adminpanel:reminders")


@staff_required
@require_POST
def retry(request, pk):
    try:
        services.retry_reminder(request.user, pk)
    except services.ActionError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Reminder {pk} is queued again. It goes out at the next check.")
    # The email log has this button too. It sends its own address, so the filters stay.
    next_page = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_page, allowed_hosts={request.get_host()}):
        return redirect(next_page)
    return redirect("adminpanel:reminders")


@staff_required
@require_POST
def retry_all(request):
    queued = services.retry_all(request.user)
    if queued:
        number = services.count_of(queued, "reminder")
        messages.success(request, f"{number} queued again. They go out at the next check.")
    else:
        messages.error(request, "No failed reminder can still arrive in time.")
    return redirect("adminpanel:reminders")


@staff_required
@require_GET
def email_log(request):
    rows = EmailLog.objects.select_related("reminder")
    form = EmailLogFilterForm(request.GET)
    return list_page(request, "email_log.html", rows, form, prepare=services.email_rows)


# --- Feedback ----------------------------------------------------------------


@staff_required
@require_GET
def feedback_list(request):
    return list_page(
        request,
        "feedback.html",
        Feedback.objects.all(),
        FeedbackFilterForm(request.GET),
        stats=services.feedback_stats(),
    )


@staff_required
@require_POST
def feedback_review(request, pk):
    services.mark_reviewed(request.user, get_object_or_404(Feedback, pk=pk))
    messages.success(request, "Feedback marked as reviewed.")
    return redirect("adminpanel:feedback")


@staff_required
@require_http_methods(["GET", "POST"])
def feedback_delete(request, pk):
    return delete_page(
        request,
        get_object_or_404(Feedback, pk=pk),
        heading=f"Delete feedback {pk}?",
        text="The rating no longer counts in the average. You cannot undo this.",
        button="Delete feedback",
        done="Feedback deleted.",
        back="adminpanel:feedback",
    )


# --- Settings and audit log --------------------------------------------------


@staff_required
@require_http_methods(["GET", "POST"])
def settings(request):
    return form_page(
        request,
        SiteSettingsForm(request.POST or None, instance=SiteSettings.load()),
        heading="Settings",
        done="Settings saved.",
        back="adminpanel:settings",
        hide_back=True,
    )


@staff_required
@require_GET
def audit_log(request):
    rows = AuditLog.objects.select_related("admin")
    return list_page(request, "audit_log.html", rows, AuditFilterForm(request.GET))
