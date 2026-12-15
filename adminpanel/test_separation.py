"""Staff accounts manage the system. Normal accounts track trials. Never both."""

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.middleware import FOR_EVERYONE, STAFF_MESSAGE
from accounts.models import User
from reminders.urls import urlpatterns as reminder_urls
from subscriptions.models import Subscription
from subscriptions.urls import urlpatterns as subscription_urls

HOME = "/manage/"


def user_pages():
    """Every page that belongs to a normal account, read from urls.py."""
    for app, patterns in (("subscriptions", subscription_urls), ("reminders", reminder_urls)):
        for pattern in patterns:
            if f"{app}:{pattern.name}" in FOR_EVERYONE:
                continue
            numbers = {name: 1 for name in pattern.pattern.converters}
            yield reverse(f"{app}:{pattern.name}", kwargs=numbers)
    yield from ("/", "/feedback/", "/services/", "/accounts/profile/", "/accounts/delete/")


class SeparationTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("admin@example.com", "pw", is_staff=True)
        self.user = User.objects.create_user("sita@example.com", "pw")

    def log_in(self, email, next_page=""):
        url = "/accounts/login/" + (f"?next={next_page}" if next_page else "")
        return self.client.post(url, {"username": email, "password": "pw"}, follow=True)

    def test_staff_are_sent_away_from_every_user_page(self):
        self.client.force_login(self.staff)
        for url in user_pages():
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    page = getattr(self.client, method)(url, follow=True)
                    self.assertEqual(page.redirect_chain, [(HOME, 302)])
                    self.assertContains(page, STAFF_MESSAGE)
        self.assertFalse(Subscription.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.staff.pk).exists())

    def test_normal_users_can_still_open_their_pages(self):
        self.client.force_login(self.user)
        for url in ("/", "/subscriptions/add/trial/", "/reminders/settings/", "/accounts/profile/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_login_opens_the_right_start_page(self):
        page = self.log_in("admin@example.com")
        self.assertEqual(page.redirect_chain, [(HOME, 302)])
        self.assertNotContains(page, STAFF_MESSAGE)
        self.client.logout()
        self.assertEqual(self.log_in("sita@example.com").redirect_chain, [("/", 302)])

    def test_login_still_opens_the_page_that_was_asked_for(self):
        page = self.log_in("admin@example.com", "/manage/users/")
        self.assertEqual(page.redirect_chain, [("/manage/users/", 302)])

    def test_login_and_sign_up_pages_send_logged_in_staff_to_manage(self):
        self.client.force_login(self.staff)
        for url in ("/accounts/login/", "/accounts/signup/"):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), HOME)

    def test_each_side_sees_only_its_own_links(self):
        self.client.force_login(self.staff)
        for url in ("/manage/users/", "/privacy/", "/no-such-page/"):
            html = self.client.get(url).content.decode()
            for link in ("/subscriptions/", "/reminders/", "/feedback/", "/accounts/profile/"):
                with self.subTest(url=url, link=link):
                    self.assertNotIn(f'href="{link}', html)
        self.client.force_login(self.user)
        for url in ("/", "/privacy/", "/accounts/profile/"):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertNotIn('href="/manage/', html)
                self.assertNotIn('href="/admin/', html)

    def test_someone_who_tracks_trials_cannot_become_staff(self):
        Subscription.objects.create(
            user=self.user, kind="regular", custom_name="Internet", price=1,
            next_charge_date="2030-01-01",
        )
        self.client.force_login(self.staff)
        page = self.client.post(f"/manage/users/{self.user.pk}/make-staff/", follow=True)
        self.assertContains(page, "Add a separate staff account")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)


@override_settings(GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
class GoogleLoginTests(TestCase):
    def test_staff_start_at_manage_after_google_too(self):
        from unittest.mock import patch

        User.objects.create_user("admin@example.com", is_staff=True, google_id="7")
        self.client.post("/accounts/google/")
        state = self.client.session["google_login"]["state"]
        profile = {"id": "7", "email": "admin@example.com", "name": "Admin"}
        with patch("accounts.google.get_profile", return_value=profile):
            page = self.client.get("/accounts/google/callback/", {"state": state, "code": "x"})
        self.assertRedirects(page, HOME)
