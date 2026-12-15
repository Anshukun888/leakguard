from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings

from guides.models import Service
from subscriptions.models import Subscription

User = get_user_model()


class PublicPageTests(TestCase):
    def test_home_logged_out_offers_sign_up_and_login(self):
        response = self.client.get("/")
        self.assertContains(response, "Create free account")
        self.assertContains(response, "Log in")

    def test_home_logged_in_shows_the_user_area(self):
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        response = self.client.get("/")
        self.assertContains(response, "Add your first free trial")
        self.assertContains(response, "Log out")

    def test_privacy_page_says_there_is_no_bank_connection(self):
        self.assertContains(self.client.get("/privacy/"), "never asks for your bank")

    def test_pages_load_nothing_from_other_sites(self):
        for path in ("/", "/privacy/", "/accounts/login/", "/accounts/signup/"):
            with self.subTest(path=path):
                self.assertNotContains(self.client.get(path), 'src="http')
                self.assertNotContains(self.client.get(path), 'rel="stylesheet" href="http')


class LandingPageTests(TestCase):
    def test_says_what_it_is(self):
        page = self.client.get("/")
        self.assertContains(page, "Cancel before the charge, not after.</h1>")
        for text in ("No bank connection. Free.", "Read the privacy policy", "belong to their owners"):
            self.assertContains(page, text)
        self.assertContains(page, "Built by Anshu Kunwar")
        for name in ("img/share.png", "img/icon.svg"):  # the share picture and the tab icon
            self.assertContains(page, name)
            self.assertIsNotNone(finders.find(name), name)

    def test_every_number_names_its_source_and_year(self):
        page = self.client.get("/")
        self.assertContains(page, "CNET survey of US adults, 2024")
        self.assertContains(page, "C+R Research, 1,000 US consumers, 2022", count=2)

    def test_the_example_uses_the_catalog_and_saves_nothing(self):
        page = self.client.get("/")  # no services yet
        self.assertNotContains(page, "data-scene")
        self.assertNotContains(page, "data-step")
        call_command("seed_services", stdout=StringIO())
        page = self.client.get("/")
        self.assertContains(page, "Your Spotify trial ends in 3 days")
        self.assertContains(page, "$11.99 saved")
        self.assertContains(page, "LeakGuard knows 28 services")
        self.assertContains(page, "Finish Cancellation")  # a step of the real guide
        self.assertFalse(Subscription.objects.exists())

    def test_the_saved_amount_ends_at_the_price(self):
        call_command("seed_services", stdout=StringIO())
        saved = self.client.get("/").context["scene"]["saved"]
        self.assertEqual((saved[0], saved[-1]), (0, Decimal("11.99")))

    def test_a_hidden_service_is_not_in_the_example(self):
        call_command("seed_services", stdout=StringIO())
        Service.objects.filter(slug__in=["netflix", "spotify"]).update(is_active=False)
        page = self.client.get("/")
        self.assertContains(page, "Your ChatGPT Plus trial ends in 8 days")
        self.assertNotContains(page, "Netflix")
        self.assertNotContains(page, "Spotify")

    def test_new_user_gets_an_empty_dashboard_with_services_to_start_from(self):
        call_command("seed_services", stdout=StringIO())
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        page = self.client.get("/")
        self.assertContains(page, "Add your first free trial")
        self.assertContains(page, "?service=", count=3)
        self.assertContains(page, "<strong>sita@example.com</strong>")

    def test_logged_in_users_go_straight_to_the_dashboard(self):
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        self.assertNotContains(self.client.get("/"), "img/share.png")


class StyleguideTests(TestCase):
    url = "/styleguide/"

    def test_logged_out_visitor_is_sent_to_login(self):
        self.assertRedirects(self.client.get(self.url), f"/accounts/login/?next={self.url}")

    def test_normal_user_is_refused_with_our_own_page(self):
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")

    def test_staff_can_see_every_urgency_badge(self):
        self.client.force_login(User.objects.create_superuser("admin@example.com", "pw"))
        response = self.client.get(self.url)
        for label in ("12 days left", "2 days left", "Ends today"):
            self.assertContains(response, label)


class ErrorPageTests(TestCase):
    def test_unknown_address_shows_our_404_page(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")

    def test_opening_a_button_address_shows_our_page(self):
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        response = self.client.get("/subscriptions/1/state/")
        self.assertContains(response, "Nothing was changed", status_code=405)

    def test_crash_shows_our_500_page(self):
        client = Client(raise_request_exception=False)
        with (
            patch("django.template.response.TemplateResponse.render", side_effect=RuntimeError),
            self.assertLogs("django.request", "ERROR"),
        ):
            response = client.get("/accounts/login/")
        self.assertContains(response, "LeakGuard hit a problem", status_code=500)

    def test_expired_form_shows_our_own_page(self):
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs("django.security.csrf", "WARNING"):
            response = client.post("/accounts/login/", {})
        self.assertContains(response, "This form has expired", status_code=403)


@override_settings(EMAIL_HOST_USER="sender@example.com", EMAIL_HOST_PASSWORD="app-password")
class SendTestEmailTests(TestCase):
    def test_sends_html_and_plain_text(self):
        out = StringIO()
        call_command("send_test_email", "--to", "sita@example.com", stdout=out)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["sita@example.com"])
        self.assertIn("LeakGuard", message.body)
        self.assertEqual(message.alternatives[0].mimetype, "text/html")
        self.assertIn("Test email sent to sita@example.com", out.getvalue())

    @override_settings(EMAIL_HOST_PASSWORD="")
    def test_missing_gmail_settings_are_explained(self):
        with self.assertRaisesMessage(CommandError, "EMAIL_HOST_PASSWORD"):
            call_command("send_test_email", "--to", "sita@example.com")
        self.assertEqual(mail.outbox, [])

    def test_send_failure_is_a_clear_error_not_a_crash(self):
        with patch(
            "core.services.EmailMultiAlternatives.send", side_effect=TimeoutError("timed out")
        ):
            with self.assertRaisesMessage(CommandError, "timed out"):
                call_command("send_test_email", "--to", "sita@example.com")
