from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from core.decorators import staff_required

from .forms import FeedbackForm
from .models import Feedback
from .services import write_csv


@login_required
@require_http_methods(["GET", "POST"])
def give_feedback(request):
    form = FeedbackForm(request.POST or None, instance=Feedback(user=request.user))
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Feedback sent. Thank you.")
        return redirect("core:home")
    return render(request, "feedback/form.html", {"form": form})


@staff_required
@require_GET
def export(request):
    response = HttpResponse(
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="leakguard-feedback.csv"'},
    )
    write_csv(response)
    return response
