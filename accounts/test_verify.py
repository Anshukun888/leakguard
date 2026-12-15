"""Confirming the email address, changing the password, and downloading or reading about data."""

import json
import re
from datetime import timedelta
from decimal import Decimal
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from reminders.models import PushSubscription
from subscriptions.models import Subscription

from . import google
from .models import Attempt, User
from .services import google_account

PASSWORD = "Himalaya-trek-42"
LOGIN = "/accounts/login/"
SIGNUP = "/accounts/signup/"
SENT = "/accounts/verify/"


class VerifyTestCase(TestCase):
    email = "sita@example.com"

    def sign_up(self, **changes):
        data = {"email": self.email, "password1": PASSWORD, "password2": PASSWORD, "agree": "on"}
        return self.client.post(SIGNUP, {**data, **changes})

    def log_in(self, password=PASSWORD):
        return self.client.post(LOGIN, {"username": self.email, "password": password})

    def link(self, message=-1):
        return re.search(r"https?://[^/]+(/accounts/verify/\S+/)", mail.outbox[message].body)[1]

    def user(self):
        return User.objects.get(email=self.email)


class SignUpTests(VerifyTestCase):
    def test_a_new_account_waits_for_the_link(self):
        page = self.client.get(self.sign_up()["Location"])
        self.assertContains(page, self.email)
        user = self.user()
        self.assertFalse(user.is_active or user.email_verified)
        self.assertNotIn("_auth_user_id", self.client.session)
        (message,) = mail.outbox
        self.assertEqual(message.to, [self.email])
        self.assertEqual(message.subject, "Welcome to LeakGuard, confirm your email")
        self.assertIn(self.link(), message.alternatives[0].content)

    def test_the_link_opens_the_account_and_then_the_person_logs_in(self):
        self.sign_up()
        page = self.client.get(self.link(), follow=True)
        self.assertContains(page, "Email confirmed. You can log in now.")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.log_in(), "/")

    def test_the_link_works_for_three_days(self):
        self.sign_up()
        with patch("time.time", return_value=timezone.now().timestamp() + 3 * 86400 + 60):
            page = self.client.get(self.link(), follow=True)
        self.assertContains(page, "This link no longer works")
        self.assertFalse(self.user().is_active)

    def test_a_changed_link_is_refused(self):
        self.sign_up()
        link = self.link()
        self.assertContains(self.client.get(link[:-3] + "xx/", follow=True), "no longer works")
        self.assertFalse(self.user().is_active)

    def test_pressing_the_link_twice_is_fine(self):
        self.sign_up()
        self.client.get(self.link())
        self.assertContains(self.client.get(self.link(), follow=True), "Email confirmed")

    def test_the_link_does_not_bring_back_an_account_that_an_admin_turned_off(self):
        self.sign_up()
        self.client.get(self.link())
        User.objects.update(is_active=False)
        self.client.get(self.link())
        self.assertFalse(self.user().is_active)

    def test_people_must_accept_the_terms(self):
        page = self.sign_up(agree="")
        self.assertContains(page, "Tick this box to create an account.")
        self.assertContains(page, 'href="/terms/"')
        self.assertFalse(User.objects.exists())

    def test_a_mail_problem_keeps_the_account_and_offers_the_button(self):
        with patch("django.core.mail.EmailMultiAlternatives.send", side_effect=SMTPException):
            page = self.client.get(self.sign_up()["Location"])
        self.assertContains(page, "could not send the email")
        self.assertContains(page, "Resend link")

    def test_one_connection_cannot_make_endless_accounts(self):
        for number in range(20):
            self.sign_up(email=f"person{number}@example.com")
        self.assertContains(self.sign_up(), "Too many new accounts")
        self.assertEqual(User.objects.count(), 20)


class ResendTests(VerifyTestCase):
    def setUp(self):
        self.sign_up()

    def resend(self, email=None):
        return self.client.post(SENT, {"email": email or self.email}, follow=True)

    def test_resend_sends_a_link_that_works(self):
        self.assertContains(self.resend(), "a new link is on its way")
        self.assertEqual(len(mail.outbox), 2)
        self.client.get(self.link())
        self.assertTrue(self.user().is_active)

    def test_the_answer_does_not_say_whether_an_account_exists(self):
        self.client.get(self.link())
        for email in (self.email, "nobody@example.com"):
            self.assertContains(self.resend(email), "a new link is on its way")
        self.assertEqual(len(mail.outbox), 1)

    def test_three_emails_an_hour_for_one_address(self):
        self.resend()
        self.resend()
        self.assertContains(self.resend(), "Too many requests")
        self.assertEqual(len(mail.outbox), 3)

    def test_logging_in_too_early_explains_it(self):
        page = self.log_in()
        self.assertContains(page, "Confirm your email first")
        self.assertContains(page, f'href="{SENT}"')

    def test_with_a_wrong_password_it_does_not(self):
        self.assertNotContains(self.log_in("wrong"), "Confirm your email first")

    def test_forgot_password_also_proves_the_address(self):
        self.client.post("/accounts/forgot/", {"email": self.email})
        link = re.search(r"https?://[^/]+(/accounts/reset/\S+)", mail.outbox[-1].body)[1]
        page = self.client.get(link, follow=True)
        new = {"new_password1": "Annapurna-5-view", "new_password2": "Annapurna-5-view"}
        self.client.post(page.request["PATH_INFO"], new)
        self.assertRedirects(self.log_in("Annapurna-5-view"), "/")

    def test_google_takes_over_an_account_nobody_confirmed(self):
        """A stranger may have made it with their own password, so that password stops working."""
        user = google_account({"id": "g-1", "email": self.email, "name": "Sita"})
        self.assertEqual(user, self.user())
        self.assertTrue(user.is_active and user.email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertIsNotNone(google)

    def test_google_does_not_open_a_suspended_account(self):
        User.objects.update(is_suspended=True)
        self.assertTrue(google_account({"id": "g-1", "email": self.email, "name": ""}).is_suspended)


class LocalTests(VerifyTestCase):
    @override_settings(
        DEBUG=True,
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
    )
    def test_on_a_laptop_without_gmail_the_link_is_printed(self):
        with patch("builtins.print") as printed:
            page = self.client.get(self.sign_up()["Location"])
        self.assertIn("/accounts/verify/", printed.call_args[0][0])
        self.assertContains(page, "in the terminal")


class AdminTests(VerifyTestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", PASSWORD))

    def add(self, **extra):
        data = {"email": self.email, "role": "test", "password1": PASSWORD, "password2": PASSWORD}
        return self.client.post("/manage/users/add/", {**data, **extra})

    def test_staff_can_add_someone_who_is_already_checked(self):
        self.add(email_verified="on")
        self.assertTrue(self.user().is_active and self.user().email_verified)
        self.assertEqual(mail.outbox, [])

    def test_or_let_them_confirm_it(self):
        self.add()
        self.assertFalse(self.user().is_active)
        self.assertEqual(mail.outbox[0].to, [self.email])

    def test_the_page_says_waiting_and_suspending_still_works(self):
        self.add()
        user = self.user()
        self.assertContains(self.client.get(f"/manage/users/{user.pk}/"), "Email not confirmed")
        self.client.post(f"/manage/users/{user.pk}/suspend/")
        self.assertTrue(self.user().is_suspended)
        self.client.post(f"/manage/users/{user.pk}/reactivate/")
        self.assertFalse(self.user().is_suspended)
        self.assertFalse(self.user().is_active)  # the address is still not confirmed


class WaitTimeTests(VerifyTestCase):
    def setUp(self):
        User.objects.create_user(self.email, PASSWORD)

    def test_the_message_has_the_minutes_that_are_left(self):
        for _ in range(5):
            self.log_in("wrong")
        Attempt.objects.update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertContains(self.log_in(), "Wait 4 minutes")
        Attempt.objects.update(created_at=timezone.now() - timedelta(minutes=14, seconds=20))
        self.assertContains(self.log_in(), "Wait 1 minute,")

    @override_settings(CLIENT_IP_HEADER="X-Real-IP")
    def test_behind_a_proxy_the_real_address_counts(self):
        data = {"username": self.email, "password": "wrong"}
        for _ in range(5):
            self.client.post(LOGIN, data, headers={"x-real-ip": "203.0.113.5"})
        data["password"] = PASSWORD
        self.client.post(LOGIN, data, headers={"x-real-ip": "203.0.113.9"})
        self.assertIn("_auth_user_id", self.client.session)

    def test_without_that_setting_the_header_is_ignored(self):
        for number in range(5):
            data = {"username": self.email, "password": "wrong"}
            self.client.post(LOGIN, data, headers={"x-real-ip": f"203.0.113.{number}"})
        self.assertContains(self.log_in(), "Too many wrong passwords")


class ChangePasswordTests(VerifyTestCase):
    url = "/accounts/password/"
    new = {"new_password1": "Annapurna-5-view", "new_password2": "Annapurna-5-view"}

    def setUp(self):
        self.client.force_login(User.objects.create_user(self.email, PASSWORD))

    def test_change_it_and_stay_logged_in(self):
        self.assertContains(self.client.get("/accounts/profile/"), self.url)
        page = self.client.post(self.url, {"old_password": PASSWORD, **self.new}, follow=True)
        self.assertContains(page, "Password changed.")
        self.assertTrue(self.user().check_password("Annapurna-5-view"))

    def test_the_old_password_is_needed(self):
        page = self.client.post(self.url, {"old_password": "wrong", **self.new})
        self.assertContains(page, "old password")
        self.assertTrue(self.user().check_password(PASSWORD))

    def test_an_account_from_google_can_choose_its_first_password(self):
        user = self.user()
        user.set_unusable_password()
        user.save()
        self.client.force_login(user)
        self.assertNotContains(self.client.get(self.url), "old_password")
        self.client.post(self.url, self.new)
        self.assertTrue(self.user().check_password("Annapurna-5-view"))

    def test_login_is_needed(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{LOGIN}?next={self.url}")


class DownloadTests(VerifyTestCase):
    url = "/accounts/download/"

    def test_it_has_everything_of_this_person_and_nothing_of_others(self):
        sita = User.objects.create_user(self.email, PASSWORD, first_name="Sita")
        ram = User.objects.create_user("ram@example.com", PASSWORD)
        for user, name in ((sita, "Gym app"), (ram, "Secret app")):
            Subscription.objects.create(
                user=user, kind="trial", custom_name=name, price=Decimal("11.99"),
                trial_end_at=timezone.now() + timedelta(days=9),
            )  # fmt: skip
        PushSubscription.objects.create(
            user=sita, endpoint="https://fcm.googleapis.com/secret-address", p256dh="k",
            auth="secret-key", browser="Chrome", platform="Android",
        )  # fmt: skip
        self.client.force_login(sita)
        self.client.post(
            "/feedback/", {"rating": 5, "message": "Good"}
        )
        self.assertContains(self.client.get("/accounts/profile/"), self.url)
        response = self.client.get(self.url)
        self.assertIn("attachment", response["Content-Disposition"])
        data = json.loads(response.content)
        self.assertEqual(
            set(data), {"account", "settings", "devices", "subscriptions", "feedback", "downloaded_at"}
        )
        self.assertEqual(data["account"]["email"], self.email)
        self.assertEqual(data["devices"][0]["name"], "Chrome on Android")
        (trial,) = data["subscriptions"]
        self.assertEqual((trial["name"], trial["price"]), ("Gym app", "11.99"))
        self.assertIn("reminders", trial)
        self.assertEqual(data["feedback"][0]["message"], "Good")
        text = response.content.decode()
        for secret in ("Secret app", "ram@", "secret-address", "secret-key", sita.password):
            self.assertNotIn(secret, text)

    def test_login_is_needed(self):
        self.assertRedirects(self.client.get(self.url), f"{LOGIN}?next={self.url}")


@override_settings(CONTACT_EMAIL="help@example.com")
class LegalTests(TestCase):
    def test_both_pages_name_the_contact_address(self):
        for url, words in (
            ("/privacy/", ["Privacy policy", "never asks for your bank", "push", "student project"]),
            ("/terms/", ["Terms of use", "student project", "may not arrive"]),
        ):
            page = self.client.get(url)
            for text in (*words, "help@example.com"):
                self.assertContains(page, text)

    def test_they_are_linked_everywhere(self):
        user = User.objects.create_user("sita@example.com", PASSWORD)
        for url in ("/", LOGIN, SIGNUP):
            page = self.client.get(url)
            self.assertContains(page, 'href="/privacy/"')
            self.assertContains(page, 'href="/terms/"')
        self.client.force_login(user)
        for url in ("/", "/reminders/settings/", "/accounts/profile/"):
            page = self.client.get(url)
            self.assertContains(page, 'href="/privacy/"')
            self.assertContains(page, 'href="/terms/"')
            self.assertContains(page, "logos belong to their owners")
