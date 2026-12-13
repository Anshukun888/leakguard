"""Small helpers that all the admin views share: a list, a form, a confirmation."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import redirect, render, resolve_url

from . import services

ROWS_PER_PAGE = 25


def in_panel(request):
    """static/js/admin.js opens forms and questions next to the list. Without it they are pages."""
    return request.headers.get("X-Panel") == "1"


def show(request, template, context):
    frame = "adminpanel/_panel.html" if in_panel(request) else "adminpanel/base.html"
    return render(request, f"adminpanel/{template}", {**context, "frame": frame})


def refuse(request, problem, back):
    """Say why something cannot be done."""
    if in_panel(request):
        return show(request, "problem.html", {"problem": problem})
    messages.error(request, problem)
    return redirect(back)


def ticked(request):
    """The rows that are ticked in a list."""
    return [pk for pk in request.POST.getlist("pk") if pk.isdecimal()]


def list_page(request, template, rows, form=None, prepare=list, **extra):
    """A list with its filters, 25 rows per page. `prepare` can change the rows of the page."""
    if form is not None:
        rows = form.apply(rows)
    filters = request.GET.copy()
    filters.pop("page", None)
    page = Paginator(rows, ROWS_PER_PAGE).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "rows": prepare(page),
        "form": form,
        "filters": filters.urlencode(),  # the links to the other pages keep the filters
        **extra,
    }
    return render(request, f"adminpanel/{template}", context)


def form_page(
    request, form, heading, done, back, save=services.save_form, template="form.html", **extra
):
    """Show a form. When it is correct, save it, say so and go back to the list."""
    if request.method == "POST" and form.is_valid():
        save(request.user, form)
        messages.success(request, done)
        if in_panel(request):  # the script opens the list again, which shows the message
            return JsonResponse({"go": resolve_url(back)})
        return redirect(back)
    context = {
        "form": form,
        "heading": heading,
        "button": "Save changes",
        "back": resolve_url(back),
        **extra,
    }
    return show(request, template, context)


def confirm_page(request, heading, text, button, back, is_safe=False):
    """Asks before something happens. The button sends a POST to the same address."""
    context = {
        "heading": heading,
        "text": text,
        "button": button,
        "back": resolve_url(back),
        "is_safe": is_safe,  # a safe button is not red
    }
    return show(request, "confirm.html", context)


def delete_page(request, item, heading, text, button, done, back):
    """GET asks for confirmation; only POST deletes."""
    if problem := services.why_not_delete(item):
        return refuse(request, problem, back)
    if request.method == "POST":
        services.delete_item(request.user, item)
        messages.success(request, done)
        return redirect(back)
    return confirm_page(request, heading, text, button, back)
