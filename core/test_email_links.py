"""Every link in the reminder emails: logged in, logged out, and as somebody else."""

import re
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from reminders.models import PushSubscription, Reminder
from subscriptions.models import Subscription
from subscriptions.services import send_notice
from subscriptions.urls import urlpatterns

User = get_user_model()
PASSWORD = "Himalaya-trek-42"


def make_trial(user):
    return Subscription.objects.create(
        user=user, kind="trial", custom_name="Gym", price=Decimal("5"),
        trial_end_at=timezone.now() + timedelta(days=5),
    )  # fmt: skip


@override_settings(SITE_URL="http://localhost:8000")
class EmailLinkTests(TestCase):
    def setUp(self):
        patcher = patch("reminders.sending.time.sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = User.objects.create_user("sita@example.com", PASSWORD)
        User.objects.create_user("ram@example.com", PASSWORD)
        item = make_trial(self.user)
        for notice in ("trial_added", "changed", "stopped", "deleted"):
            if notice == "stopped":
                item.state = "cancelled"
                item.save()
            send_notice(item, Reminder.Type(notice))
        self.assertEqual(len(mail.outbox), 4)
        links = {
            link for m in mail.outbox for link in re.findall(r"http://localhost:8000(\S+)", m.body)
        }
        self.no_login = {link for link in links if link.startswith("/reminders/off/")}
        self.private = {urlsplit(link).path for link in links - self.no_login}
        self.assertTrue(self.no_login)
        self.assertEqual(
            self.private, {f"/subscriptions/{item.pk}/", f"/subscriptions/{item.pk}/cancel/"}
        )

    def test_logged_in(self):
        self.client.login(username="sita@example.com", password=PASSWORD)
        for link in self.private | self.no_login:
            self.assertEqual(self.client.get(link).status_code, 200, link)

    def test_logged_out_comes_back_to_the_same_page_after_login(self):
        for link in self.private:
            with self.subTest(link):
                login = f"/accounts/login/?next={link}"
                self.assertRedirects(self.client.get(link), login)
                self.assertContains(self.client.get(login), f'name="next" value="{link}"')
                data = {"username": "sita@example.com", "password": PASSWORD, "next": link}
                self.assertRedirects(self.client.post("/accounts/login/", data), link)
                self.client.logout()
        for link in self.no_login:
            self.assertEqual(self.client.get(link).status_code, 200)

    def test_somebody_else_sees_nothing_and_is_told_what_to_check(self):
        self.client.login(username="ram@example.com", password=PASSWORD)
        for link in self.private:
            page = self.client.get(link)
            self.assertContains(page, "right account", status_code=404)
            self.assertNotContains(page, "Gym", status_code=404)

    def test_login_never_sends_people_to_another_site(self):
        for bad in ("https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"):
            data = {"username": "sita@example.com", "password": PASSWORD, "next": bad}
            self.assertEqual(self.client.post("/accounts/login/", data)["Location"], "/")
            self.client.logout()


class OwnItemsTests(TestCase):
    def test_no_address_with_a_number_works_for_somebody_else(self):
        owner = User.objects.create_user("sita@example.com", PASSWORD)
        item = make_trial(owner)
        device = PushSubscription.objects.create(user=owner, endpoint="https://fcm.googleapis.com/x")
        # Taken from urls.py, so a page that is added later is tested too.
        names = [path.name for path in urlpatterns if "<int:pk>" in str(path.pattern)]
        self.assertGreaterEqual(len(names), 8)
        urls = [reverse(f"subscriptions:{name}", args=[item.pk]) for name in names]
        urls.append(reverse("reminders:push_remove", args=[device.pk]))
        self.client.force_login(User.objects.create_user("ram@example.com", PASSWORD))
        for url in urls:
            answers = {self.client.get(url).status_code, self.client.post(url).status_code}
            self.assertIn(404, answers, url)
            self.assertLessEqual(answers, {404, 405}, url)
        item.refresh_from_db()
        self.assertEqual((item.state, item.mute_reminders), ("active", False))
        self.assertTrue(PushSubscription.objects.exists())
