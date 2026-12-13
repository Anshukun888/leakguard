from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .services import picker_context


@login_required
def service_list(request):
    """Shows the picker on its own page. Phase 3 reuses the picker to add a trial."""
    context = picker_context(request.GET.get("service", ""), request.GET.get("custom", ""))
    return render(request, "guides/service_list.html", context)
