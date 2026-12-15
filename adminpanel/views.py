"""Analytics, reminder health, email log, feedback, settings and audit log.

Users are in views_users.py. Services, categories and guides are in views_catalog.py.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.decorators import staff_required
from core.models import SiteSettings
from feedback.models import Feedback
from reminders.models import EmailLog

from . import analytics, services
from .audit import record
from .backup import database_copy
from .forms import AnalyticsForm, AuditFilterForm, EmailLogFilterForm, FeedbackFilterForm, SiteSettingsForm
from .models import AuditLog
from .pages import delete_page, form_page, in_panel, list_page, ticked


# The parts of the overview that change with the period: {id on the page: template}
PERIOD_PARTS = {
    "range": "adminpanel/overview/_range.html",
    "controls": "adminpanel/overview/_controls.html",
    "numbers": "adminpanel/overview/_numbers.html",
}


def period_context(request):
    form = AnalyticsForm(request.GET)
    period = form.period()
    view = "monthly" if period.unit == "month" else "weekly"
    dates = {name: request.GET[name] for name in ("start", "end") if request.GET.get(name)}
    chosen = dates or {"range": period.range}
    return {
        **analytics.page_context(period),
        "form": form,
        # (text, address, is this the one that is on now)
        "ranges": [
            (text, urlencode({"range": key, "view": view}), key == period.range)
            for key, (text, _, _) in analytics.RANGES.items()
        ],
        "views": [
            (text, urlencode({"view": key, **chosen}), key == view)
            for key, text in (("weekly", "Weekly"), ("monthly", "Monthly"))
        ],
        "view": view,
        "query": urlencode({"view": view, **chosen}),
        "updated": timezone.now(),
    }


@staff_required
@require_GET
def analytics_page(request):
    context = {**period_context(request), **services.overview_context()}
    return render(request, "adminpanel/analytics.html", context)


@staff_required
@require_GET
def analytics_data(request):
    """The same numbers for another period. static/js/analytics.js puts them on the page."""
    context = {**period_context(request), "worker": services.worker_status()}
    parts = {name: render_to_string(file, context, request) for name, file in PERIOD_PARTS.items()}
    return JsonResponse({"parts": parts})


@staff_required
@require_GET
def worker(request):
    """Asked every few seconds, so the pill on the overview is live."""
    status = services.worker_status()
    return JsonResponse({"running": status["running"], "pill": status["pill"]})


@staff_required
@require_GET
def search(request):
    """The field at the top. The script shows the results under it, Enter opens this page."""
    template = "adminpanel/_found.html" if in_panel(request) else "adminpanel/search.html"
    return render(request, template, services.search(request.GET.get("q", "")))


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


def back_to(request, page):
    """Other pages have these buttons too. They send their own address, so the filters stay."""
    next_page = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_page, allowed_hosts={request.get_host()}):
        return redirect(next_page)
    return redirect(page)


@staff_required
@require_POST
def retry(request, pk):
    try:
        services.retry_reminder(request.user, pk)
    except services.ActionError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Reminder {pk} is queued again. It goes out at the next check.")
    return back_to(request, "adminpanel:reminders")


@staff_required
@require_POST
def retry_all(request):
    queued = services.retry_all(request.user)
    if queued:
        number = services.count_of(queued, "reminder")
        messages.success(request, f"{number} queued again. They go out at the next check.")
    else:
        messages.error(request, "No failed reminder can still arrive in time.")
    return back_to(request, "adminpanel:reminders")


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
@require_POST
def feedback_review_all(request):
    """The button above the list, for every ticked message."""
    rows = Feedback.objects.filter(pk__in=ticked(request), is_reviewed=False)
    number = services.mark_all(request.user, services.mark_reviewed, list(rows))
    messages.success(request, f"{services.count_of(number, 'message')} marked as reviewed.")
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
        template="settings.html",
    )


@staff_required
@require_POST
def backup(request):
    """Superusers only: the file has every account, with the hashed passwords."""
    if not request.user.is_superuser:
        raise PermissionDenied
    record(request.user, AuditLog.Action.BACKUP, "The whole database")
    try:
        data = database_copy()
    except TimeoutError:
        messages.error(request, "The database is busy. Try the backup again in a minute.")
        return redirect("adminpanel:settings")
    name = f"leakguard-{timezone.localdate()}.sqlite3"
    return HttpResponse(
        data,
        content_type="application/vnd.sqlite3",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@staff_required
@require_GET
def audit_log(request):
    rows = AuditLog.objects.select_related("admin")
    return list_page(request, "audit_log.html", rows, AuditFilterForm(request.GET))
