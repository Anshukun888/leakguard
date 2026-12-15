import json
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.template import Context, Template
from django.test import TestCase
from django.utils import timezone

from .models import CancelGuide, Category, Service
from .services import match_service
from .templatetags.service_logos import readable_text_colour


def seed():
    call_command("seed_services", stdout=StringIO())


def make_service(name="Testflix", slug="testflix", **extra):
    category = Category.objects.get(slug="entertainment")
    fields = {"category": category, "brand_color": "#112233", **extra}
    return Service.objects.create(name=name, slug=slug, **fields)


class SeedServicesTests(TestCase):
    def test_creates_28_valid_services_and_6_guides(self):
        seed()
        self.assertEqual(Service.objects.count(), 28)
        self.assertEqual(CancelGuide.objects.count(), 6)
        for service in Service.objects.all():
            service.full_clean()

    def test_running_twice_changes_no_counts(self):
        seed()
        seed()
        self.assertEqual(Service.objects.count(), 28)
        self.assertEqual(CancelGuide.objects.count(), 6)

    def test_reseeding_repairs_catalog_data_but_keeps_admin_choices(self):
        seed()
        Service.objects.filter(slug="spotify").update(
            name="Wrong", is_active=False, sort_order=999
        )
        seed()
        spotify = Service.objects.get(slug="spotify")
        self.assertEqual(spotify.name, "Spotify")
        self.assertFalse(spotify.is_active)
        self.assertEqual(spotify.sort_order, 999)

    def test_reseeding_keeps_a_guide_the_admin_has_checked(self):
        seed()
        today = timezone.localdate()
        guide = CancelGuide.objects.get(service__slug="spotify")
        guide.steps, guide.last_verified = "Real step", today
        guide.save()
        seed()
        guide.refresh_from_db()
        self.assertEqual((guide.steps, guide.last_verified), ("Real step", today))

    def test_only_checked_guides_get_a_verified_date(self):
        seed()
        unchecked = CancelGuide.objects.filter(last_verified=None)
        self.assertEqual(
            {guide.service.slug for guide in unchecked}, {"canva-pro", "adobe-creative-cloud"}
        )
        self.assertFalse(CancelGuide.objects.filter(steps__contains="verify before demo").exists())

    def test_every_named_logo_file_exists(self):
        seed()
        for service in Service.objects.exclude(logo_file=""):
            with self.subTest(service=service.slug):
                path = Path(settings.BASE_DIR, "static", "logos", service.logo_file)
                self.assertTrue(path.is_file())


class CancelGuideTests(TestCase):
    def guide(self, last_verified):
        return CancelGuide(steps="One\n\n Two ", last_verified=last_verified)

    def test_needs_review_after_90_days(self):
        today = timezone.localdate()
        self.assertFalse(self.guide(today - timedelta(days=90)).needs_review)
        self.assertTrue(self.guide(today - timedelta(days=91)).needs_review)

    def test_a_guide_nobody_has_verified_needs_review(self):
        self.assertTrue(self.guide(None).needs_review)

    def test_step_list_skips_blank_lines(self):
        self.assertEqual(self.guide(None).step_list, ["One", "Two"])


class MatchServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_finds_the_right_service(self):
        cases = {
            "Netflix": "netflix",
            "  NETFLIX ": "netflix",
            "netflx": "netflix",
            "spotfy": "spotify",
            "prime": "amazon-prime",
            "gpt": "chatgpt-plus",
            "openai": "chatgpt-plus",
            "chat gpt": "chatgpt-plus",
            "hotstar": "jiohotstar",
            "jio cinema": "jiohotstar",
            "disney hotstar": "jiohotstar",
            "Disney+": "disney-plus",
            "disney plus": "disney-plus",
            "claude": "claude-ai",
            "mj": "midjourney",
            "photoshop": "adobe-creative-cloud",
            "office 365": "microsoft-365",
            "apple music": "apple-one",
            "icloud": "icloud-plus",
            "apple storage": "icloud-plus",
            "nord": "nordvpn",
            "express vpn": "expressvpn",
            "gramarly": "grammarly",
            "canva": "canva-pro",
            "YouTube": "youtube-premium",
            "copilot": "github-copilot",
            "Spotify family plan": "spotify",
        }
        for text, slug in cases.items():
            with self.subTest(text=text):
                match = match_service(text)
                self.assertEqual(match.slug if match else None, slug)

    def test_unknown_or_empty_text_matches_nothing(self):
        for text in ("", "   ", "+", None, "Yoga with Ram", "black", "room", "adobo recipes"):
            with self.subTest(text=text):
                self.assertIsNone(match_service(text))

    def test_text_that_fits_two_services_equally_matches_nothing(self):
        self.assertIsNone(match_service("vpn"))

    def test_hidden_services_are_not_matched(self):
        Service.objects.filter(slug="netflix").update(is_active=False)
        self.assertIsNone(match_service("netflix"))


class ServiceLogoTests(TestCase):
    def render(self, service):
        template = Template("{% load service_logos %}{% service_logo service %}")
        return template.render(Context({"service": service}))

    def test_logo_has_alt_text_and_a_hidden_fallback(self):
        html = self.render(make_service(logo_file="netflix.svg"))
        self.assertIn('alt="Testflix logo"', html)
        self.assertIn("/static/logos/netflix.svg", html)
        self.assertNotIn("onerror", html)  # ui.js swaps them, the security policy blocks onerror
        self.assertInHTML(
            '<span class="lg-logo-letter" style="background:#112233;color:#FFFFFF" '
            'role="img" aria-label="Testflix logo" hidden>T</span>',
            html,
        )

    def test_without_a_logo_file_only_the_letter_shows(self):
        html = self.render(make_service())
        self.assertNotIn("<img", html)
        self.assertNotIn("hidden", html)
        self.assertIn(">T</span>", html)

    def test_letter_colour_is_readable_on_light_and_dark_brands(self):
        self.assertEqual(readable_text_colour("#FFFC00"), "#0E1A1F")
        self.assertEqual(readable_text_colour("#000000"), "#FFFFFF")

    def test_brand_colour_must_be_a_hex_value(self):
        service = make_service(brand_color="red;}")
        with self.assertRaises(ValidationError):
            service.full_clean()


class ServicePickerPageTests(TestCase):
    url = "/services/"

    @classmethod
    def setUpTestData(cls):
        seed()
        cls.user = get_user_model().objects.create_user("sita@example.com", "pw")

    def setUp(self):
        self.client.force_login(self.user)

    def test_login_is_required(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"/accounts/login/?next={self.url}")

    def test_shows_28_tiles_with_the_manual_tile_last(self):
        html = self.client.get(self.url).content.decode()
        self.assertEqual(html.count("data-slug="), 28)
        self.assertGreater(html.index("data-manual-tile"), html.rindex("data-slug="))

    def test_hidden_services_are_left_out(self):
        Service.objects.filter(slug="daraz").update(is_active=False)
        self.assertNotContains(self.client.get(self.url), "Daraz")

    def test_search_data_has_names_and_aliases(self):
        html = self.client.get(self.url).content.decode()
        data = html.split('id="service-data" type="application/json">')[1].split("</script>")[0]
        prime = next(item for item in json.loads(data)["services"] if item["slug"] == "amazon-prime")
        self.assertIn("prime", prime["aliases"])

    def test_chosen_service_is_marked(self):
        response = self.client.get(self.url, {"service": "spotify"})
        self.assertContains(response, 'aria-current="true"', count=1)
        self.assertContains(response, "You chose Spotify")

    def test_unknown_service_in_the_address_is_ignored(self):
        response = self.client.get(self.url, {"service": "nope"})
        self.assertNotContains(response, 'aria-current="true"')

    def test_typed_name_is_carried_over_and_escaped(self):
        response = self.client.get(self.url, {"custom": "<b>Gym</b>"})
        self.assertContains(response, "&lt;b&gt;Gym&lt;/b&gt;")
        self.assertNotContains(response, "<b>Gym</b>")

    def test_page_uses_one_query_for_services(self):
        with self.assertNumQueries(4):  # session, user, time zone, services
            self.client.get(self.url)


class GuidesAdminTests(TestCase):
    def test_admin_pages_open(self):
        seed()
        admin = get_user_model().objects.create_superuser("admin@example.com", "pw")
        self.client.force_login(admin)
        service, guide = Service.objects.first(), CancelGuide.objects.first()
        for path in (
            "service/",
            "service/add/",
            f"service/{service.pk}/change/",
            "cancelguide/",
            f"cancelguide/{guide.pk}/change/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/admin/guides/{path}").status_code, 200)
