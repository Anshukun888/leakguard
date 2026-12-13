"""Small helpers that all the admin views share: a list, a form, a confirmation."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render, resolve_url

from . import services

ROWS_PER_PAGE = 25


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
        return redirect(back)
    context = {
        "form": form,
        "heading": heading,
        "button": "Save changes",
        "back": resolve_url(back),
        **extra,
    }
    return render(request, f"adminpanel/{template}", context)


def confirm_page(request, heading, text, button, back):
    """Asks before something happens. The button sends a POST to the same address."""
    context = {"heading": heading, "text": text, "button": button, "back": resolve_url(back)}
    return render(request, "adminpanel/confirm.html", context)


def delete_page(request, item, heading, text, button, done, back):
    """GET asks for confirmation; only POST deletes."""
    if problem := services.why_not_delete(item):
        messages.error(request, problem)
        return redirect(back)
    if request.method == "POST":
        services.delete_item(request.user, item)
        messages.success(request, done)
        return redirect(back)
    return confirm_page(request, heading, text, button, back)
