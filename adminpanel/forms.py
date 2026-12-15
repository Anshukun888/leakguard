from django import forms
from django.db.models import Case, When
from django.utils import timezone
from django.utils.text import slugify

from accounts.forms import SignUpForm
from accounts.models import User
from core.choices import Currency
from core.forms import StyledFormMixin
from core.models import SiteSettings
from feedback.models import Feedback
from guides.models import CancelGuide, Category, Service
from guides.search import fold, rank, search_services
from reminders.models import EmailLog

from . import analytics
from .models import AuditLog
from .services import needs_review_filter

# --- Filters above the lists. Every field is optional. -----------------------


class FilterForm(StyledFormMixin, forms.Form):
    """The filters of a list. A few fixed choices are links that look like chips."""

    CHIPS = ()  # names of choice fields

    def chips(self):
        """[(label, [{"text", "query", "on"}])], one group for each field in CHIPS."""
        groups = []
        for name in self.CHIPS:
            now, options = self.data.get(name, ""), []
            for value, text in self.fields[name].choices:
                query = self.data.copy()
                query.pop("page", None)
                query.pop(name, None)
                if value != "":
                    query[name] = value
                on = now == str(value)
                options.append({"text": text, "query": query.urlencode(), "on": on})
            groups.append((self[name].label, options))
        return groups

    def kept(self):
        """The chip that is on, sent along when someone uses the other filters."""
        return [(name, self.data[name]) for name in self.CHIPS if self.data.get(name)]

    def inputs(self):
        return [field for field in self if field.name not in self.CHIPS]

    def has_dates(self):
        return "start" in self.fields

    def apply(self, rows):
        """Use the fields that are filled in correctly."""
        self.is_valid()
        for name, value in self.cleaned_data.items():
            if value not in ("", None):
                rows = self.narrow(rows, name, value)
        return rows

    def narrow(self, rows, name, value):
        return rows.filter(**{name: value})


class UserFilterForm(FilterForm):
    STATUSES = {
        "active": {"is_suspended": False, "is_active": True},
        "suspended": {"is_suspended": True},
        "waiting": {"is_suspended": False, "is_active": False, "email_verified": False},
        "off": {"is_suspended": False, "is_active": False, "email_verified": True},
    }
    CHIPS = ("status",)
    q = forms.CharField(
        label="Search by email",
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Search by email"}),
    )
    status = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Any status"),
            ("active", "Active"),
            ("suspended", "Suspended"),
            ("waiting", "Email not confirmed"),
            ("off", "Turned off"),
        ],
    )

    def narrow(self, rows, name, value):
        if name == "q":
            return rows.filter(email__icontains=value)
        return rows.filter(**self.STATUSES[value])


class ServiceFilterForm(FilterForm):
    q = forms.CharField(
        label="Search by name",
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Search by name"}),
    )
    category = forms.ModelChoiceField(
        Category.objects.all(), required=False, empty_label="Any category"
    )

    def narrow(self, rows, name, value):
        if name != "q":
            return super().narrow(rows, name, value)
        # The same rules as the picker, and the best result first.
        found = [service.pk for service in search_services(value, rows)]
        places = [When(pk=pk, then=place) for place, pk in enumerate(found)]
        rows = rows.filter(pk__in=found)
        return rows.order_by(Case(*places)) if found else rows


class CustomNameFilterForm(FilterForm):
    q = forms.CharField(
        label="Search by name",
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Search by name"}),
    )

    def narrow(self, rows, name, value):
        typed = "".join(fold(value))
        return [row for row in rows if rank(typed, row["name"], []) is not None]


class GuideFilterForm(FilterForm):
    CHIPS = ("review",)
    review = forms.ChoiceField(
        label="Show", required=False, choices=[("", "All guides"), ("needed", "Needs review")]
    )

    def narrow(self, rows, name, value):
        return rows.filter(needs_review_filter())


class DateRangeForm(FilterForm):
    start = forms.DateField(
        label="From", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    end = forms.DateField(
        label="To", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )

    def clean(self):
        answers = super().clean()
        start, end = answers.get("start"), answers.get("end")
        if start and end and end < start:
            self.add_error("end", "Pick an end date on or after the start date.")
        return answers


class EmailLogFilterForm(DateRangeForm):
    LOOKUPS = {"start": "created_at__date__gte", "end": "created_at__date__lte"}
    CHIPS = ("channel", "status")
    field_order = ["channel", "status", "start", "end"]
    channel = forms.ChoiceField(
        required=False,
        choices=[("", "Both"), (EmailLog.Channel.EMAIL, "Emails"), (EmailLog.Channel.PUSH, "Phone alerts")],
    )
    status = forms.ChoiceField(
        required=False, choices=[("", "Any status"), *EmailLog.Status.choices]
    )

    def narrow(self, rows, name, value):
        return super().narrow(rows, self.LOOKUPS.get(name, name), value)


class AnalyticsForm(DateRangeForm):
    """The period of the overview: one of four ranges, or two dates."""

    MOST_DAYS = 731
    view = forms.ChoiceField(
        required=False,
        choices=[("weekly", "Weekly"), ("monthly", "Monthly")],
        widget=forms.HiddenInput,
    )

    range = forms.ChoiceField(
        required=False,
        choices=[(key, text) for key, (text, _, _) in analytics.RANGES.items()],
        widget=forms.HiddenInput,
    )

    def clean(self):
        answers = super().clean()
        start, end = answers.get("start"), answers.get("end")
        if self.errors:
            return answers
        today = timezone.localdate(timezone=analytics.ZONE)
        if bool(start) != bool(end):
            self.add_error("end" if start else "start", "Pick both dates.")
        elif start and end > today:
            self.add_error("end", "Pick today or an earlier date.")
        elif start and start.year < 2000:
            self.add_error("start", "Pick a date after 1999.")
        elif start and (end - start).days >= self.MOST_DAYS:
            self.add_error("start", "Pick at most 2 years.")
        return answers

    def period(self):
        """What to show. Wrong dates are explained under the field and not used."""
        correct = self.is_valid()
        answers = self.cleaned_data
        monthly = answers.get("view") == "monthly"
        chosen = answers.get("range") or "7d"
        if not correct:
            return analytics.choose_period(monthly, chosen)
        return analytics.choose_period(monthly, chosen, answers["start"], answers["end"])


class FeedbackFilterForm(FilterForm):
    CHIPS = ("rating",)
    rating = forms.ChoiceField(
        required=False, choices=[("", "Any rating"), *Feedback.Rating.choices]
    )


class AuditFilterForm(FilterForm):
    admin = forms.ModelChoiceField(User.objects.none(), required=False, empty_label="Any admin")
    action = forms.ChoiceField(
        required=False, choices=[("", "Any action"), *AuditLog.Action.choices]
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["admin"].queryset = User.objects.filter(audit_logs__isnull=False).distinct()


# --- Add and edit forms ------------------------------------------------------


class NameAndSlugMixin:
    """For services and categories: no double names, and an empty slug is made from the name."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["slug"].help_text = (
            "Short name used in addresses, such as youtube-premium. Blank makes one for you."
        )

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        others = self._meta.model.objects.exclude(pk=self.instance.pk)
        if others.filter(name__iexact=name).exists():
            raise forms.ValidationError(f"{name} is already in the list. Use another name.")
        return name

    def clean_slug(self):
        slug = self.cleaned_data["slug"] or slugify(self.cleaned_data.get("name", ""))
        if not slug and "name" in self.cleaned_data:  # an empty name has its own message
            raise forms.ValidationError("Type a slug with the letters a to z or numbers.")
        return slug


class ServiceForm(NameAndSlugMixin, StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Service
        fields = [
            "name",
            "slug",
            "category",
            "region",
            "aliases",
            "brand_color",
            "uploaded_logo",
            "default_cycle",
            "website",
            "sort_order",
            "is_active",
        ]
        labels = {
            "brand_color": "Brand colour",
            "default_cycle": "Usual billing",
            "is_active": "Active",
        }
        help_texts = {
            "brand_color": "A hex colour such as #1ED760. It is behind the letter "
            "when there is no logo.",
            "website": "Optional. Starts with https://",
            "sort_order": "Lower numbers come first in the picker.",
            "is_active": "Untick to hide the service from the picker. Nothing is deleted.",
        }
        error_messages = {
            "name": {"required": "Enter the name of the service."},
            "category": {"required": "Choose a category."},
            "brand_color": {"required": "Enter a hex colour such as #1ED760."},
        }
        widgets = {"uploaded_logo": forms.ClearableFileInput(attrs={"accept": ".svg,.png"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].empty_label = "Choose a category"
        self.fields["uploaded_logo"].widget.clear_checkbox_label = "Remove the uploaded logo"

    def clean_brand_color(self):
        # Checked here already, so a wrong colour never reaches the preview of the tile.
        colour = self.cleaned_data["brand_color"]
        Service._meta.get_field("brand_color").run_validators(colour)
        return colour


class CategoryForm(NameAndSlugMixin, StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "slug", "sort_order"]
        help_texts = {"sort_order": "Lower numbers come first in the picker."}
        error_messages = {"name": {"required": "Enter the name of the category."}}


class CancelGuideForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CancelGuide
        fields = ["service", "steps", "official_url", "last_verified"]
        labels = {"official_url": "Official URL"}
        help_texts = {
            "official_url": "The page of the service that explains how to cancel.",
            "last_verified": "The day someone followed the steps. Blank means nobody has.",
        }
        error_messages = {
            "service": {"required": "Choose a service."},
            "steps": {"required": "Write at least one step."},
            "official_url": {"required": "Enter the address of the official page."},
        }
        widgets = {
            "steps": forms.Textarea(attrs={"rows": 8}),
            "last_verified": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].empty_label = "Choose a service"

    def clean_service(self):
        service = self.cleaned_data["service"]
        if service.cancel_guides.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                f"{service.name} already has a guide. Go back and edit that one."
            )
        return service

    def clean_last_verified(self):
        day = self.cleaned_data["last_verified"]
        if day and day > timezone.localdate():
            raise forms.ValidationError("Pick today or an earlier day.")
        return day


class UserCreateForm(SignUpForm):
    """The sign up form with one more question."""

    role = forms.ChoiceField(
        choices=[
            ("test", "Test account, works like a normal user"),
            ("staff", "Staff, can open these admin pages"),
        ]
    )
    email_verified = forms.BooleanField(
        label="The email address is correct",
        required=False,
        initial=True,
        help_text="Untick this to send a link. The account then opens when the person uses it.",
    )
    field_order = ["email", "role", "password1", "password2", "email_verified"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].help_text = "Reminders for this account go to this address."
        self.fields["email"].widget.attrs["autocomplete"] = "off"


class SiteSettingsForm(StyledFormMixin, forms.ModelForm):
    allowed_currencies = forms.MultipleChoiceField(
        choices=Currency.choices,
        widget=forms.CheckboxSelectMultiple,
        help_text=SiteSettings._meta.get_field("allowed_currencies").help_text,
        error_messages={"required": "Tick at least one currency."},
    )

    class Meta:
        model = SiteSettings
        fields = ["default_send_time", "sender_name", "allowed_currencies", "default_currency"]
        widgets = {
            "default_send_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def clean(self):
        answers = super().clean()
        allowed, default = answers.get("allowed_currencies"), answers.get("default_currency")
        if allowed and default and default not in allowed:
            self.add_error(
                "default_currency",
                f"{default} is not ticked above. Tick it, or choose another currency.",
            )
        return answers
