import os
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright

from guides.services import seed_services

# Playwright runs inside an event loop, and Django then refuses to use the database.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"


class BrowserTestCase(StaticLiveServerTestCase):
    """A user who is logged in, in a real browser."""

    channel = "chrome"
    phone = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel=cls.channel)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    def setUp(self):
        seed_services()
        self.user = get_user_model().objects.create_user("sita@example.com", "Himalaya-trek-42")
        size = {"width": 390, "height": 844} if self.phone else {"width": 1280, "height": 900}
        self.context = self.browser.new_context(
            viewport=size, has_touch=self.phone, is_mobile=self.phone
        )
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.problems = []
        self.page.on("pageerror", lambda error: self.problems.append(str(error)))
        self.log_in()

    def log_in(self, user=None):
        self.client.force_login(user or self.user)
        cookie = self.client.cookies["sessionid"].value
        self.context.add_cookies(
            [{"name": "sessionid", "value": cookie, "url": self.live_server_url}]
        )

    def open(self, path):
        return self.page.goto(self.live_server_url + path)

    def picture(self, name):
        if folder := os.environ.get("SCREENSHOTS"):
            self.page.screenshot(path=Path(folder) / f"{name}.png")

    def tearDown(self):
        self.assertEqual(self.problems, [])
