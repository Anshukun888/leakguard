"""Services, categories, cancel guides and the names that are missing from the catalog."""

from string import capwords

from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.decorators import staff_required
from guides.models import CancelGuide, Category, Service
from guides.templatetags.service_logos import INK

from . import services
from .forms import (
    CancelGuideForm,
    CategoryForm,
    CustomNameFilterForm,
    GuideFilterForm,
    ServiceFilterForm,
    ServiceForm,
)
from .pages import delete_page, form_page, list_page, ticked

# --- Services ----------------------------------------------------------------


@staff_required
@require_GET
def service_list(request):
    rows = Service.objects.select_related("category")
    return list_page(request, "services.html", rows, ServiceFilterForm(request.GET))


@staff_required
@require_http_methods(["GET", "POST"])
def service_add(request):
    # "Add to catalog" in the custom services report passes ?name=.
    name = capwords(request.GET.get("name", "").strip()[:80])
    service = Service(name=name, slug=slugify(name), brand_color=INK)
    return form_page(
        request,
        ServiceForm(request.POST or None, request.FILES or None, instance=service),
        heading="Add a service",
        button="Add service",
        done="Service added.",
        back="adminpanel:services",
        save=services.save_service,
        template="service_form.html",
    )


@staff_required
@require_http_methods(["GET", "POST"])
def service_edit(request, pk):
    service = get_object_or_404(Service, pk=pk)
    return form_page(
        request,
        ServiceForm(request.POST or None, request.FILES or None, instance=service),
        heading=f"Edit {service.name}",
        done="Service saved.",
        back="adminpanel:services",
        save=services.save_service,
        template="service_form.html",
        delete_url="adminpanel:service_delete",
        delete_button="Delete service",
    )


@staff_required
@require_http_methods(["GET", "POST"])
def service_delete(request, pk):
    service = get_object_or_404(Service, pk=pk)
    return delete_page(
        request,
        service,
        heading=f"Delete {service.name}?",
        text="This also deletes its cancel guide. To only hide it from the picker, go back and "
        "untick Active. You cannot undo this.",
        button="Delete service",
        done="Service deleted.",
        back="adminpanel:services",
    )


@staff_required
@require_GET
def custom_names(request):
    form = CustomNameFilterForm(request.GET)
    context = {
        "form": form,
        "filters": request.GET.urlencode(),
        "rows": form.apply(services.popular_custom_names()),
        "people_per_name": services.PEOPLE_PER_CUSTOM_NAME,
    }
    return render(request, "adminpanel/custom_names.html", context)


# --- Categories --------------------------------------------------------------


@staff_required
@require_GET
def category_list(request):
    rows = Category.objects.annotate(service_count=Count("services"))
    rows = rows.order_by("sort_order", "name")  # a query that counts ignores the model's order
    return list_page(request, "categories.html", rows)


@staff_required
@require_http_methods(["GET", "POST"])
def category_add(request):
    return form_page(
        request,
        CategoryForm(request.POST or None),
        heading="Add a category",
        button="Add category",
        done="Category added.",
        back="adminpanel:categories",
    )


@staff_required
@require_http_methods(["GET", "POST"])
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    return form_page(
        request,
        CategoryForm(request.POST or None, instance=category),
        heading=f"Edit {category.name}",
        done="Category saved.",
        back="adminpanel:categories",
        delete_url="adminpanel:category_delete",
        delete_button="Delete category",
    )


@staff_required
@require_http_methods(["GET", "POST"])
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    return delete_page(
        request,
        category,
        heading=f"Delete {category.name}?",
        text="No service uses this category. You cannot undo this.",
        button="Delete category",
        done="Category deleted.",
        back="adminpanel:categories",
    )


# --- Cancel guides -----------------------------------------------------------


@staff_required
@require_GET
def guide_list(request):
    rows = CancelGuide.objects.select_related("service")
    return list_page(request, "guides.html", rows, GuideFilterForm(request.GET))


@staff_required
@require_http_methods(["GET", "POST"])
def guide_add(request):
    return form_page(
        request,
        CancelGuideForm(request.POST or None),
        heading="Add a cancel guide",
        button="Add guide",
        done="Guide added.",
        back="adminpanel:guides",
    )


@staff_required
@require_http_methods(["GET", "POST"])
def guide_edit(request, pk):
    guide = get_object_or_404(CancelGuide.objects.select_related("service"), pk=pk)
    return form_page(
        request,
        CancelGuideForm(request.POST or None, instance=guide),
        heading=f"Edit the guide for {guide.service.name}",
        done="Guide saved.",
        back="adminpanel:guides",
        delete_url="adminpanel:guide_delete",
        delete_button="Delete guide",
    )


@staff_required
@require_POST
def guide_verify(request, pk):
    services.mark_verified(request.user, get_object_or_404(CancelGuide, pk=pk))
    messages.success(request, "Guide marked as verified.")
    return redirect("adminpanel:guides")


@staff_required
@require_POST
def guides_verify(request):
    """The button above the list, for every ticked guide."""
    guides = CancelGuide.objects.select_related("service").filter(pk__in=ticked(request))
    number = services.mark_all(request.user, services.mark_verified, list(guides))
    messages.success(request, f"{services.count_of(number, 'guide')} marked as verified.")
    return redirect("adminpanel:guides")


@staff_required
@require_http_methods(["GET", "POST"])
def guide_delete(request, pk):
    guide = get_object_or_404(CancelGuide.objects.select_related("service"), pk=pk)
    name = guide.service.name
    return delete_page(
        request,
        guide,
        heading=f"Delete the guide for {name}?",
        text=f"People who track {name} will no longer see the steps. You cannot undo this.",
        button="Delete guide",
        done="Guide deleted.",
        back="adminpanel:guides",
    )
