"""The installable app: manifest, service worker, offline page and start address."""

import json
import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

User = get_user_model()


class ManifestTests(TestCase):
    def setUp(self):
        self.response = self.client.get("/manifest.webmanifest")
        self.manifest = json.loads(self.response.content)

    def test_type_and_fields(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(self.response["Content-Type"], "application/manifest+json")
        expected = {
            "id": "/",
            "name": "LeakGuard",
            "short_name": "LeakGuard",
            "start_url": "/dashboard/",
            "scope": "/",
            "display": "standalone",
        }
        self.assertEqual({key: self.manifest[key] for key in expected}, expected)

    def test_every_icon_is_a_png_of_the_size_it_says(self):
        sizes = {(icon["sizes"], icon["purpose"]) for icon in self.manifest["icons"]}
        self.assertEqual(sizes, {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")})
        for icon in self.manifest["icons"]:
            data = (settings.BASE_DIR / icon["src"].lstrip("/")).read_bytes()
            width = int.from_bytes(data[16:20], "big")
            self.assertEqual(f"{width}x{width}", icon["sizes"])

    def test_every_page_links_to_it(self):
        self.assertContains(self.client.get("/"), 'rel="manifest" href="/manifest.webmanifest"')
        self.assertContains(self.client.get("/accounts/login/"), "apple-touch-icon")


class ServiceWorkerTests(TestCase):
    def test_headers(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/javascript")
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", response["Cache-Control"])

    def test_every_file_it_saves_exists(self):
        shell = json.loads(re.search(r"const SHELL = (\[.*?\]);", self.client.get("/sw.js").content.decode())[1])
        self.assertIn("/offline/", shell)
        for path in shell:
            if path.startswith("/static/"):
                with self.subTest(path):
                    self.assertTrue((settings.BASE_DIR / path.lstrip("/")).is_file())

    def test_the_offline_page_is_the_same_for_everyone(self):
        page = self.client.get("/offline/")
        self.assertContains(page, "You're offline. Your reminders still arrive by email.", html=False)
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        self.assertNotContains(self.client.get("/offline/"), "sita@example.com")


class StartTests(TestCase):
    def test_the_start_address_opens_the_dashboard(self):
        self.assertRedirects(self.client.get("/dashboard/"), "/accounts/login/?next=/dashboard/")
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        self.assertRedirects(self.client.get("/dashboard/"), "/")

    def test_staff_go_to_their_own_start_page(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))
        self.assertRedirects(self.client.get("/dashboard/"), "/manage/")

    def test_logged_in_pages_register_the_service_worker(self):
        self.assertNotContains(self.client.get("/"), "js/pwa.js")
        self.client.force_login(User.objects.create_user("sita@example.com", "pw"))
        self.assertContains(self.client.get("/"), "js/pwa.js")
