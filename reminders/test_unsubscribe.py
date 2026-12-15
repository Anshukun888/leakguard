"""Turning reminders off from an email, without a login."""

import re

from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.test import Client, override_settings

from .services import settings_for
from .tests import ReminderTestCase, ktm
from .unsubscribe import make_link

User = get_user_model()


@override_settings(SITE_URL="http://localhost:8000")
class UnsubscribeTests(ReminderTestCase):
    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)  # Gmail has no CSRF token
        self.other = User.objects.create_user("ram@example.com", "pw")
        self.url = make_link(self.user).removeprefix("http://localhost:8000")

    def is_on(self, user):
        return settings_for(User.objects.get(pk=user.pk)).email_enabled

    def test_the_link_in_an_email_works_without_a_login(self):
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        url = re.search(r"https?://[^/]+(/reminders/off/\S+/)", mail.outbox[0].body)[1]
        response = self.client.post(url, {"List-Unsubscribe": "One-Click"})
        self.assertEqual(response.status_code, 200)  # one-click must not redirect
        self.assertFalse(self.is_on(self.user))
        self.assertTrue(self.is_on(self.other))

    def test_opening_it_only_asks(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Turn off all reminders?")
        self.assertContains(page, '<form method="post"')
        self.assertEqual(self.client.head(self.url).status_code, 200)
        self.assertTrue(self.is_on(self.user))

    def test_a_bad_code_gives_the_same_pages_and_changes_nothing(self):
        good_question, good_answer = self.client.get(self.url), self.client.post(self.url)
        settings = settings_for(User.objects.get(pk=self.user.pk))
        settings.email_enabled = True
        settings.save()
        for code in (
            "nonsense",
            self.url.split("/")[-2][:-2] + "xx",
            signing.dumps(self.user.pk),  # another salt
            signing.dumps([self.user.pk, self.user.email], salt="leakguard.verify"),
            signing.dumps(999999, salt="leakguard.unsubscribe"),  # no such user
        ):
            with self.subTest(code):
                url = f"/reminders/off/{code}/"
                question, answer = self.client.get(url), self.client.post(url)
                self.assertEqual((question.status_code, answer.status_code), (200, 200))
                self.assertEqual(question.content, good_question.content)
                self.assertEqual(answer.content, good_answer.content)
                self.assertTrue(self.is_on(self.user))

    def test_the_page_does_not_say_whose_link_it_is(self):
        for page in (self.client.get(self.url), self.client.post(self.url)):
            self.assertNotContains(page, "sita")

    def test_it_changes_the_person_in_the_link_and_not_the_one_who_is_logged_in(self):
        self.client.force_login(self.other)
        self.client.post(self.url)
        self.assertFalse(self.is_on(self.user))
        self.assertTrue(self.is_on(self.other))

    def test_it_works_in_a_browser_where_staff_is_logged_in(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))
        self.assertContains(self.client.get(self.url), "Turn off all reminders?")

    def test_the_code_opens_nothing_else(self):
        self.client.post(self.url)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.put(self.url).status_code, 405)
