"""The address that cron-job.org calls every minute on the live site.

A free PythonAnywhere account cannot keep send_reminders running, so each call here does one
pass of the same code. DEPLOY_PYTHONANYWHERE.md explains how to set it up.
"""

import hmac
import logging

from django.conf import settings
from django.http import Http404, HttpResponseNotAllowed, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from . import sending

log = logging.getLogger(__name__)

MOST_REMINDERS = 30
# No new email or alert starts after this. One that is running may take some seconds more, and
# cron-job.org waits 30.
MOST_SECONDS = 20


def has_secret(request):
    # Only from the header. Web servers write the address of every request to a log.
    sent = request.headers.get("X-Cron-Token", "")
    secret = settings.CRON_SECRET
    return bool(secret) and hmac.compare_digest(sent.encode(), secret.encode())


@csrf_exempt  # the secret protects it, and cron-job.org has no form
@never_cache
def send_reminders(request):
    if not has_secret(request):
        raise Http404  # the same as an address that does not exist
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    try:
        result = sending.run_pass(
            lambda line: None, source="cron", limit=MOST_REMINDERS, seconds=MOST_SECONDS
        )
    except Exception as error:
        log.exception("The reminder pass failed")
        sending.save_heartbeat(last_error=f"{type(error).__name__}: {error}")
        return JsonResponse({"ok": False}, status=500)
    # A Gmail problem is still a 200. With errors, cron-job.org would switch the job off.
    return JsonResponse(
        {
            "ok": not result.login_problem,
            "sent": result.sent,
            "failed": result.failed + result.push_failed,
            "push_sent": result.push_sent,
            "remaining": sending.remaining(),
        }
    )
