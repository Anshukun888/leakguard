import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from reminders.models import ReminderSettings

from . import google

User = get_user_model()
PASSWORD = "Himalaya-trek-42"
START = "/accounts/google/"
CALLBACK = "/accounts/google/callback/"
LOGIN = "/accounts/login/"
SITA = {
    "sub": "1001",
    "email": "Sita@example.com",
    "email_verified": True,
    "given_name": "Sita",
}


@override_settings(GOOGLE_CLIENT_ID="our-id", GOOGLE_CLIENT_SECRET="our-secret")
class GoogleTestCase(TestCase):
    """Google is replaced at the network call, so all of our own code runs."""

    def start(self, next_page=""):
        """Press the button. Returns what we sent to Google."""
        response = self.client.post(START, {"next": next_page})
        self.assertEqual(response.status_code, 302)
        return parse_qs(urlsplit(response["Location"]).query)

    def come_back(self, profile=SITA, next_page="", follow=True):
        state = self.start(next_page)["state"][0]
        answers = [{"access_token": "token-1"}, profile]
        replies = [BytesIO(json.dumps(answer).encode()) for answer in answers]
        with patch("accounts.google.urlopen", side_effect=replies) as self.urlopen:
            return self.client.get(CALLBACK, {"state": state, "code": "abc"}, follow=follow)

    def assertLoggedIn(self, user):
        self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))

    def assertLoggedOut(self):
        self.assertNotIn("_auth_user_id", self.client.session)


class ButtonTests(GoogleTestCase):
    def test_button_is_on_login_and_sign_up(self):
        for url in (LOGIN, "/accounts/signup/"):
            self.assertContains(self.client.get(url), "Continue with Google")

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_without_keys_the_button_is_hidden_and_its_address_is_a_404(self):
        for url in (LOGIN, "/accounts/signup/"):
            self.assertNotContains(self.client.get(url), "Continue with Google")
        self.assertEqual(self.client.post(START).status_code, 404)

    def test_button_sends_the_person_to_google(self):
        sent = self.start()
        self.assertEqual(sent["client_id"], ["our-id"])
        self.assertEqual(sent["redirect_uri"], ["http://testserver" + CALLBACK])
        self.assertEqual(sent["scope"], ["openid email profile"])
        self.assertNotIn("our-secret", str(sent))

    def test_every_login_gets_a_new_state(self):
        self.assertNotEqual(self.start()["state"], self.start()["state"])


class NewPersonTests(GoogleTestCase):
    def test_first_login_creates_an_account(self):
        self.assertRedirects(self.come_back(), "/")
        user = User.objects.get()
        self.assertEqual(
            (user.email, user.first_name, user.google_id), ("sita@example.com", "Sita", "1001")
        )
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(ReminderSettings.objects.filter(user=user).exists())
        self.assertLoggedIn(user)

    def test_second_login_opens_the_same_account(self):
        self.come_back()
        self.client.post("/accounts/logout/")
        self.come_back()
        self.assertLoggedIn(User.objects.get())

    def test_account_is_found_again_after_the_email_changed(self):
        self.come_back()
        User.objects.update(email="new@example.com")
        self.client.post("/accounts/logout/")
        self.come_back()
        self.assertLoggedIn(User.objects.get())

    def test_code_and_secret_are_sent_to_google(self):
        self.come_back()
        sent = parse_qs(self.urlopen.call_args_list[0].args[0].data.decode())
        self.assertEqual((sent["code"], sent["client_secret"]), (["abc"], ["our-secret"]))

    def test_goes_to_the_page_the_person_wanted(self):
        response = self.come_back(next_page="/accounts/profile/", follow=False)
        self.assertEqual(response["Location"], "/accounts/profile/")

    def test_never_goes_to_another_site(self):
        response = self.come_back(next_page="https://evil.example/", follow=False)
        self.assertEqual(response["Location"], "/")


class ExistingAccountTests(GoogleTestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="sita@example.com", password=PASSWORD)

    def log_in(self, email="sita@example.com", password=PASSWORD):
        return self.client.post(LOGIN, {"username": email, "password": password}, follow=True)

    def test_google_alone_does_not_open_a_password_account(self):
        response = self.come_back()
        self.assertContains(response, "already has a LeakGuard account")
        self.assertContains(response, 'value="sita@example.com"')
        self.assertLoggedOut()
        self.assertEqual(User.objects.count(), 1)

    def test_password_connects_google_and_both_ways_work_after_that(self):
        self.come_back()
        self.assertContains(self.log_in(), "Google connected")
        self.client.post("/accounts/logout/")
        self.come_back()
        self.assertLoggedIn(self.user)
        self.client.post("/accounts/logout/")
        self.assertNotContains(self.log_in(), "Google connected")
        self.assertLoggedIn(self.user)

    def test_wrong_password_does_not_connect(self):
        self.come_back()
        self.log_in(password="wrong")
        self.user.refresh_from_db()
        self.assertIsNone(self.user.google_id)

    def test_logging_in_to_another_account_does_not_connect(self):
        ram = User.objects.create_user(email="ram@example.com", password=PASSWORD)
        self.come_back()
        self.log_in("ram@example.com")
        ram.refresh_from_db()
        self.assertIsNone(ram.google_id)

    def test_suspended_and_inactive_accounts_stay_out(self):
        for field, value, text in (
            ("is_suspended", True, "This account is suspended"),
            ("is_active", False, "This account is turned off"),
        ):
            with self.subTest(field=field):
                User.objects.update(
                    google_id="1001", **{"is_suspended": False, "is_active": True, field: value}
                )
                self.assertContains(self.come_back(), text)
                self.assertLoggedOut()


class ProblemTests(GoogleTestCase):
    def test_wrong_or_missing_state_is_refused(self):
        for state in ("wrong", "", "é"):
            with self.subTest(state=state):
                self.start()
                with patch("accounts.google.urlopen") as urlopen:
                    response = self.client.get(
                        CALLBACK, {"state": state, "code": "abc"}, follow=True
                    )
                self.assertContains(response, "no longer valid")
                urlopen.assert_not_called()
        self.assertFalse(User.objects.exists())

    def test_callback_without_starting_is_refused(self):
        response = self.client.get(CALLBACK, {"state": "", "code": "abc"}, follow=True)
        self.assertContains(response, "no longer valid")

    def test_state_works_only_once(self):
        state = self.start()["state"][0]
        self.client.get(CALLBACK, {"state": state, "error": "access_denied"})
        response = self.client.get(CALLBACK, {"state": state, "code": "abc"}, follow=True)
        self.assertContains(response, "no longer valid")

    def test_pressing_cancel_at_google(self):
        state = self.start()["state"][0]
        response = self.client.get(
            CALLBACK, {"state": state, "error": "access_denied"}, follow=True
        )
        self.assertContains(response, "Google login was cancelled")

    def test_unchecked_email_is_refused(self):
        response = self.come_back({**SITA, "email_verified": False})
        self.assertContains(response, "Google login did not work")
        self.assertFalse(User.objects.exists())

    def test_google_problems_show_a_message_and_not_an_error_page(self):
        for reply in (URLError("offline"), BytesIO(b"<html>"), BytesIO(b'{"error": "x"}')):
            with self.subTest(reply=reply):
                state = self.start()["state"][0]
                with patch("accounts.google.urlopen", side_effect=[reply]):
                    response = self.client.get(
                        CALLBACK, {"state": state, "code": "abc"}, follow=True
                    )
                self.assertContains(response, "Google login did not work")
                self.assertLoggedOut()

    def test_login_address_is_googles(self):
        self.assertTrue(google.login_url("x", "y").startswith("https://accounts.google.com/"))
