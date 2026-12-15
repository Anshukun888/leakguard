"""The Content-Security-Policy and the other headers, and what the browser may keep."""

import re
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from subscriptions.models import Subscription

User = get_user_model()


def policy(response):
    parts = (part.split() for part in response["Content-Security-Policy"].split(";"))
    return {name: values for name, *values in parts}


class PolicyTests(TestCase):
    def test_scripts_come_only_from_our_own_files(self):
        for url in ("/", "/accounts/login/", "/admin/login/", "/nothing-here/", "/sw.js"):
            with self.subTest(url):
                rules = policy(self.client.get(url))
                self.assertEqual(rules["script-src"], ["'self'"])
                self.assertEqual(rules["object-src"], ["'none'"])
                self.assertEqual(rules["base-uri"], ["'none'"])
                self.assertEqual(rules["frame-ancestors"], ["'none'"])

    def test_what_the_site_needs_is_allowed(self):
        rules = policy(self.client.get("/"))
        self.assertEqual(rules["default-src"], ["'self'"])  # workers, fonts, fetch, manifest
        # "Continue with Google" is a form, and browsers check where it is sent on to.
        self.assertEqual(rules["form-action"], ["'self'", "https://accounts.google.com"])
        self.assertIn("blob:", rules["img-src"])  # the preview of a logo before it is saved

    def test_other_headers(self):
        response = self.client.get("/")
        self.assertIn("camera=()", response["Permissions-Policy"])
        self.assertEqual(response["X-Frame-Options"], "DENY")


class TemplateTests(SimpleTestCase):
    def test_no_template_has_a_script_in_the_page(self):
        for file in (settings.BASE_DIR / "templates").rglob("*.html"):
            text = file.read_text(encoding="utf-8")
            with self.subTest(file.name):
                self.assertNotRegex(text, r"<script(?![^>]*\bsrc=)")
                self.assertNotRegex(text, r"""\son[a-z]+\s*=\s*["']""")
                self.assertNotIn("javascript:", text)


class PrivatePagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sita@example.com", "pw")

    def test_the_browser_does_not_keep_pages_of_someone_who_is_logged_in(self):
        self.client.force_login(self.user)
        item = Subscription.objects.create(
            user=self.user, kind="trial", custom_name="Gym", price=Decimal("5"),
            trial_end_at=timezone.now() + timedelta(days=5),
        )  # fmt: skip
        for url in ("/", "/accounts/profile/", "/reminders/settings/", f"/subscriptions/{item.pk}/"):
            with self.subTest(url):
                self.assertIn("no-store", self.client.get(url).get("Cache-Control", ""))

    def test_public_pages_and_the_service_worker_are_not_changed(self):
        self.assertNotIn("Cache-Control", self.client.get("/privacy/"))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/sw.js")["Cache-Control"], "no-cache")

    def test_the_service_worker_saves_only_the_files_in_its_list(self):
        worker = self.client.get("/sw.js").content.decode()
        self.assertNotIn(".put(", worker)
        self.assertEqual(worker.count("addAll("), 1)
        shell = re.search(r"const SHELL = \[(.*?)\];", worker)[1]
        for path in re.findall(r'"([^"]+)"', shell):
            self.assertTrue(path == "/offline/" or path.startswith("/static/"), path)
