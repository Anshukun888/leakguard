from datetime import UTC, datetime, timedelta
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from core.templatetags.money import money
from guides.models import Service

from .forms import RegularForm, TrialForm
from .models import Subscription
from .services import mark_state

User = get_user_model()
State = Subscription.State
Kind = Subscription.Kind


def make_user(email="sita@example.com"):
    return User.objects.create_user(email=email, password="pw")


def make_service(name="Spotify", slug="spotify", **extra):
    fields = {"category": "entertainment", "brand_color": "#1ED760", **extra}
    return Service.objects.create(name=name, slug=slug, **fields)


def make_trial(user, **extra):
    fields = {
        "kind": Kind.TRIAL,
        "custom_name": "Gym app",
        "price": Decimal("11.99"),
        "trial_end_at": timezone.now() + timedelta(days=7),
        **extra,
    }
    return Subscription.objects.create(user=user, **fields)


def make_regular(user, **extra):
    fields = {
        "kind": Kind.REGULAR,
        "custom_name": "Internet",
        "price": Decimal("1500"),
        "currency": "NPR",
        "next_charge_date": timezone.localdate() + timedelta(days=12),
        **extra,
    }
    return Subscription.objects.create(user=user, **fields)


def form_time(moment):
    """The text a datetime-local input sends, in Kathmandu time."""
    return timezone.localtime(moment).strftime("%Y-%m-%dT%H:%M")


def trial_data(**changes):
    return {
        "trial_end_at": form_time(timezone.now() + timedelta(days=7)),
        "price": "11.99",
        "currency": "USD",
        "billing_cycle": "monthly",
        **changes,
    }


def regular_data(**changes):
    return {
        "price": "1500",
        "currency": "NPR",
        "billing_cycle": "monthly",
        "next_charge_date": (timezone.localdate() + timedelta(days=12)).isoformat(),
        **changes,
    }


class SubscriptionModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.service = make_service()

    def errors(self, **changes):
        fields = {
            "user": self.user,
            "kind": Kind.TRIAL,
            "service": self.service,
            "price": Decimal("11.99"),
            "trial_end_at": timezone.now() + timedelta(days=7),
            **changes,
        }
        try:
            Subscription(**fields).full_clean()
        except ValidationError as error:
            return error.message_dict
        return {}

    def test_valid_trial_has_no_errors(self):
        self.assertEqual(self.errors(), {})

    def test_needs_a_service_or_a_name(self):
        self.assertIn("custom_name", self.errors(service=None))
        self.assertIn("custom_name", self.errors(service=None, custom_name="   "))

    def test_cannot_have_both_a_service_and_a_name(self):
        self.assertIn("custom_name", self.errors(custom_name="Gym app"))

    def test_trial_needs_an_end_date(self):
        self.assertIn("trial_end_at", self.errors(trial_end_at=None))

    def test_regular_needs_a_renewal_date(self):
        self.assertIn("next_charge_date", self.errors(kind=Kind.REGULAR, trial_end_at=None))

    def test_price_must_be_above_zero(self):
        self.assertIn("price", self.errors(price=Decimal("0")))
        self.assertIn("price", self.errors(price=Decimal("-5")))

    def test_display_name_uses_the_service_or_the_typed_name(self):
        self.assertEqual(Subscription(service=self.service).display_name, "Spotify")
        self.assertEqual(Subscription(custom_name="Gym app").display_name, "Gym app")


class AdminPrivacyTests(TestCase):
    """Staff must never see which subscriptions a user has."""

    def test_subscription_is_not_in_the_django_admin(self):
        self.assertFalse(admin.site.is_registered(Subscription))

    def test_admin_delete_pages_do_not_show_subscription_names(self):
        user, service = make_user(), make_service()
        make_trial(user, custom_name="Secret club")
        make_trial(user, custom_name="", service=service)
        self.client.force_login(User.objects.create_superuser("admin@example.com", "pw"))
        page = self.client.get(f"/admin/accounts/user/{user.pk}/delete/")
        self.assertNotContains(page, "Secret club")
        self.assertNotContains(page, "Spotify")


class MoneyTests(TestCase):
    def test_amounts_are_written_the_way_people_write_them(self):
        cases = [
            ("11.99", "USD", "$11.99"),
            ("20", "USD", "$20.00"),
            ("650.00", "NPR", "Rs 650"),
            ("1500.50", "NPR", "Rs 1,500.50"),
            ("199", "INR", "₹199"),
            ("9.5", "EUR", "€9.50"),
            ("8", "GBP", "£8.00"),
        ]
        for amount, currency, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(money(Decimal(amount), currency), expected)


class TrialFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.service = make_service()

    def form(self, instance=None, **changes):
        instance = instance or Subscription(
            user=self.user, kind=Kind.TRIAL, service=self.service
        )
        return TrialForm(trial_data(**changes), instance=instance)

    def test_end_time_is_read_as_kathmandu_time(self):
        form = self.form(trial_end_at="2099-11-07T09:00")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().trial_end_at, datetime(2099, 11, 7, 3, 15, tzinfo=UTC))

    def test_past_end_date_gives_one_clear_error(self):
        form = self.form(trial_end_at=form_time(timezone.now() - timedelta(hours=1)))
        self.assertEqual(form.errors["trial_end_at"], ["Pick an end date in the future."])

    def test_missing_end_date_gives_one_clear_error(self):
        form = self.form(trial_end_at="")
        self.assertEqual(form.errors["trial_end_at"], ["Pick the date and time the trial ends."])

    def test_extreme_dates_are_errors_not_crashes(self):
        for text in ("0001-01-01T00:00", "99999-01-01T00:00", "not a date"):
            with self.subTest(text=text):
                self.assertIn("trial_end_at", self.form(trial_end_at=text).errors)

    def test_bad_price_currency_and_cycle_are_rejected(self):
        for field, value in [
            ("price", ""),
            ("price", "0"),
            ("price", "abc"),
            ("price", "1.999"),
            ("currency", "XYZ"),
            ("billing_cycle", "weekly"),
        ]:
            with self.subTest(field=field, value=value):
                self.assertEqual(list(self.form(**{field: value}).errors), [field])

    def test_name_is_asked_only_when_no_service_was_picked(self):
        self.assertNotIn("custom_name", self.form().fields)
        manual = self.form(Subscription(user=self.user, kind=Kind.TRIAL), custom_name="  ")
        self.assertEqual(manual.errors["custom_name"], ["Enter a name."])

    def test_ended_trial_can_be_edited_without_moving_its_end(self):
        ended = timezone.now() - timedelta(days=2)
        trial = make_trial(self.user, trial_end_at=ended)
        data = {
            "trial_end_at": form_time(ended),
            "price": "15",
            "custom_name": "Gym app",
            "custom_category": "other",
        }
        form = self.form(trial, **data)
        self.assertTrue(form.is_valid(), form.errors)
        # The browser sends no seconds. The stored moment must not shift because of that.
        self.assertEqual(form.save().trial_end_at, ended)


class RegularFormTests(TestCase):
    def form(self, **changes):
        instance = Subscription(user=make_user(), kind=Kind.REGULAR, service=make_service())
        return RegularForm(regular_data(**changes), instance=instance)

    def test_renewal_today_is_allowed(self):
        form = self.form(next_charge_date=timezone.localdate().isoformat())
        self.assertTrue(form.is_valid(), form.errors)

    def test_past_renewal_date_gives_one_clear_error(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        form = self.form(next_charge_date=yesterday.isoformat())
        self.assertEqual(
            form.errors["next_charge_date"], ["Pick a renewal date that is today or later."]
        )

    def test_missing_renewal_date_gives_one_clear_error(self):
        form = self.form(next_charge_date="")
        self.assertEqual(form.errors["next_charge_date"], ["Pick the next renewal date."])


class AddTests(TestCase):
    trial_url = "/subscriptions/add/trial/"
    regular_url = "/subscriptions/add/regular/"

    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.service = make_service(
            typical_price=Decimal("10.99"), currency="EUR", default_cycle="yearly"
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_login_is_required(self):
        self.client.logout()
        for url in (self.trial_url, self.regular_url):
            self.assertRedirects(self.client.get(url), f"/accounts/login/?next={url}")

    def test_picker_comes_first(self):
        response = self.client.get(self.trial_url)
        self.assertContains(response, 'id="service-picker"')
        self.assertNotContains(response, 'name="price"')

    def test_switch_keeps_the_chosen_service(self):
        response = self.client.get(self.trial_url + "?service=spotify")
        self.assertContains(response, f'href="{self.regular_url}?service=spotify"')

    def test_form_starts_with_the_usual_price_of_the_service(self):
        form = self.client.get(self.trial_url + "?service=spotify").context["form"]
        self.assertEqual(form["price"].value(), Decimal("10.99"))
        self.assertEqual(form["currency"].value(), "EUR")
        self.assertEqual(form["billing_cycle"].value(), "yearly")

    def test_add_trial_from_the_picker(self):
        response = self.client.post(self.trial_url + "?service=spotify", trial_data(), follow=True)
        trial = Subscription.objects.get()
        self.assertEqual((trial.user, trial.service), (self.user, self.service))
        self.assertEqual((trial.kind, trial.state), (Kind.TRIAL, State.ACTIVE))
        self.assertRedirects(response, f"/subscriptions/{trial.pk}/")
        self.assertContains(response, "Trial added.")

    def test_add_trial_by_typing_a_name(self):
        page = self.client.get(self.trial_url + "?custom=Gym+app")
        self.assertContains(page, 'value="Gym app"')
        data = trial_data(custom_name="Gym app", custom_category="other")
        self.client.post(self.trial_url + "?custom=Gym+app", data)
        trial = Subscription.objects.get()
        self.assertIsNone(trial.service)
        self.assertEqual(trial.display_name, "Gym app")

    def test_add_regular_subscription(self):
        self.client.post(self.regular_url + "?service=spotify", regular_data())
        regular = Subscription.objects.get()
        self.assertEqual(regular.kind, Kind.REGULAR)
        self.assertIsNone(regular.trial_end_at)

    def test_unknown_or_hidden_service_shows_the_picker_again(self):
        make_service("Old", "old", is_active=False)
        for slug in ("nope", "old"):
            with self.subTest(slug=slug):
                url = f"{self.trial_url}?service={slug}"
                self.assertContains(self.client.get(url), 'id="service-picker"')
                self.client.post(url, trial_data())
                self.assertFalse(Subscription.objects.exists())

    def test_form_cannot_set_the_owner_kind_or_state(self):
        other = make_user("ram@example.com")
        data = trial_data(user=other.pk, kind="regular", state="cancelled")
        self.client.post(self.trial_url + "?service=spotify", data)
        trial = Subscription.objects.get()
        self.assertEqual(
            (trial.user, trial.kind, trial.state), (self.user, Kind.TRIAL, State.ACTIVE)
        )

    def test_mistakes_are_shown_and_nothing_is_saved(self):
        response = self.client.post(self.trial_url + "?service=spotify", trial_data(price=""))
        self.assertContains(response, "Enter the price.")
        self.assertFalse(Subscription.objects.exists())


class OwnerOnlyTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.trial = make_trial(self.owner)
        base = f"/subscriptions/{self.trial.pk}/"
        self.urls = [base, base + "edit/", base + "delete/", base + "state/"]

    def test_another_user_gets_404_and_changes_nothing(self):
        self.client.force_login(make_user("ram@example.com"))
        for url in self.urls[:3]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        for url in self.urls[1:]:
            with self.subTest(url=url):
                data = trial_data(
                    state="cancelled", custom_name="Hacked", custom_category="other"
                )
                self.assertEqual(self.client.post(url, data).status_code, 404)
        self.trial.refresh_from_db()
        self.assertEqual((self.trial.custom_name, self.trial.state), ("Gym app", State.ACTIVE))

    def test_staff_get_404_too(self):
        self.client.force_login(User.objects.create_superuser("admin@example.com", "pw"))
        self.assertEqual(self.client.get(self.urls[0]).status_code, 404)

    def test_login_is_required(self):
        for url in self.urls:
            with self.subTest(url=url):
                self.assertRedirects(self.client.post(url), f"/accounts/login/?next={url}")
        self.assertTrue(Subscription.objects.exists())


class EditDeleteTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_edit_trial(self):
        trial = make_trial(self.user)
        url = f"/subscriptions/{trial.pk}/edit/"
        self.assertContains(self.client.get(url), form_time(trial.trial_end_at))
        data = trial_data(price="15.50", custom_name="New gym", custom_category="other")
        response = self.client.post(url, data, follow=True)
        self.assertContains(response, "Changes saved.")
        trial.refresh_from_db()
        self.assertEqual((trial.price, trial.custom_name), (Decimal("15.50"), "New gym"))

    def test_edit_regular(self):
        regular = make_regular(self.user)
        url = f"/subscriptions/{regular.pk}/edit/"
        self.assertContains(self.client.get(url), regular.next_charge_date.isoformat())
        data = regular_data(price="1800", custom_name="Internet", custom_category="other")
        self.client.post(url, data)
        regular.refresh_from_db()
        self.assertEqual(regular.price, Decimal("1800"))

    def test_delete_asks_first(self):
        trial = make_trial(self.user)
        url = f"/subscriptions/{trial.pk}/delete/"
        self.assertContains(self.client.get(url), "Delete Gym app?")
        self.assertTrue(Subscription.objects.exists())
        self.assertRedirects(self.client.post(url), "/")
        self.assertFalse(Subscription.objects.exists())


class MarkStateTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.trial = make_trial(self.user)
        self.client.force_login(self.user)

    def mark(self, subscription, state):
        url = f"/subscriptions/{subscription.pk}/state/"
        response = self.client.post(url, {"state": state}, follow=True)
        subscription.refresh_from_db()
        return response

    def test_each_button_sets_its_state(self):
        for state, words in [
            ("cancelled", "marked as cancelled"),
            ("kept", "marked as kept"),
            ("ended", "marked as not using"),
        ]:
            with self.subTest(state=state):
                self.assertContains(self.mark(self.trial, state), words)
                self.assertEqual(self.trial.state, state)
                self.assertIsNotNone(self.trial.decision_at)

    def test_cancelled_at_is_set_only_while_cancelled(self):
        mark_state(self.trial, State.CANCELLED)
        self.assertIsNotNone(self.trial.cancelled_at)
        mark_state(self.trial, State.KEPT)
        self.assertIsNone(self.trial.cancelled_at)

    def test_clicking_twice_keeps_the_first_time(self):
        mark_state(self.trial, State.CANCELLED)
        first = self.trial.cancelled_at
        mark_state(self.trial, State.CANCELLED)
        self.assertEqual(self.trial.cancelled_at, first)

    def test_other_values_are_refused(self):
        for state in ("", "active", "nonsense"):
            with self.subTest(state=state):
                self.assertContains(self.mark(self.trial, state), "Choose one of the buttons")
                self.assertEqual(self.trial.state, State.ACTIVE)

    def test_a_regular_subscription_cannot_be_marked_as_kept(self):
        regular = make_regular(self.user)
        self.mark(regular, "kept")
        self.assertEqual(regular.state, State.ACTIVE)

    def test_opening_the_address_changes_nothing(self):
        response = self.client.get(f"/subscriptions/{self.trial.pk}/state/")
        self.assertEqual(response.status_code, 405)


class HomeListTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_shows_only_my_items(self):
        make_trial(self.user, custom_name="Mine")
        make_trial(make_user("ram@example.com"), custom_name="Theirs")
        response = self.client.get("/")
        self.assertContains(response, "Mine")
        self.assertNotContains(response, "Theirs")

    def test_trial_that_ends_first_comes_first(self):
        make_trial(self.user, custom_name="Later")
        make_trial(
            self.user, custom_name="Sooner", trial_end_at=timezone.now() + timedelta(days=1)
        )
        html = self.client.get("/").content.decode()
        self.assertLess(html.index("Sooner"), html.index("Later"))

    def test_a_decided_trial_leaves_the_active_list(self):
        mark_state(make_trial(self.user), State.CANCELLED)
        response = self.client.get("/")
        self.assertNotContains(response, "Active trials")
        self.assertContains(response, "Already decided")

    def test_typed_names_are_escaped(self):
        make_trial(self.user, custom_name="<b>Gym</b>")
        self.assertNotContains(self.client.get("/"), "<b>Gym</b>")

    def test_more_items_do_not_mean_more_queries(self):
        service = make_service()
        for _ in range(5):
            make_trial(self.user, custom_name="", service=service)
        with self.assertNumQueries(3):  # session, user, subscriptions with services
            self.client.get("/")
