"""The limit on wrong passwords, and "Forgot password"."""

import re
from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from .models import Attempt, User

PASSWORD = "Himalaya-trek-42"
LOGIN = "/accounts/login/"
FORGOT = "/accounts/forgot/"
WAIT = "Too many wrong passwords"


def make_user(email="sita@example.com", **extra):
    return User.objects.create_user(email=email, password=PASSWORD, **extra)


class LoginLimitTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def log_in(self, password=PASSWORD, email="sita@example.com", ip="10.0.0.1", url=LOGIN):
        return self.client.post(url, {"username": email, "password": password}, REMOTE_ADDR=ip)

    def fail(self, times, **kwargs):
        for _ in range(times):
            response = self.log_in("wrong", **kwargs)
        return response

    def is_logged_in(self):
        return "_auth_user_id" in self.client.session

    def test_four_wrong_passwords_do_not_block(self):
        self.assertNotContains(self.fail(4), WAIT)
        self.log_in()
        self.assertTrue(self.is_logged_in())

    def test_the_fifth_wrong_password_says_to_wait(self):
        self.assertContains(self.fail(5), WAIT)

    def test_the_right_password_does_not_work_while_blocked(self):
        self.fail(5)
        self.assertContains(self.log_in(), WAIT)
        self.assertFalse(self.is_logged_in())

    def test_writing_the_email_differently_does_not_get_around_the_limit(self):
        self.fail(5)
        self.log_in(email="SITA@Example.com")
        self.assertFalse(self.is_logged_in())

    def test_the_block_ends_after_15_minutes(self):
        self.fail(5)
        Attempt.objects.update(created_at=timezone.now() - timedelta(minutes=15, seconds=1))
        self.log_in()
        self.assertTrue(self.is_logged_in())

    def test_trying_while_blocked_does_not_make_the_block_longer(self):
        self.fail(5)
        self.fail(3)
        self.assertEqual(Attempt.objects.count(), 5)

    def test_a_stranger_cannot_lock_the_owner_out_from_another_connection(self):
        self.fail(5, ip="10.0.0.9")
        self.log_in(ip="10.0.0.1")
        self.assertTrue(self.is_logged_in())

    def test_one_connection_cannot_try_many_accounts(self):
        for number in range(30):
            self.log_in("wrong", email=f"person{number}@example.com")
        self.assertContains(self.log_in(), WAIT)
        self.assertFalse(self.is_logged_in())

    def test_a_successful_login_starts_the_count_again(self):
        self.fail(4)
        self.log_in()
        self.client.logout()
        self.assertNotContains(self.fail(4), WAIT)

    def test_an_email_without_an_account_is_blocked_the_same_way(self):
        self.assertContains(self.fail(5, email="nobody@example.com"), WAIT)

    def test_the_django_admin_login_has_the_same_limit(self):
        User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.fail(5, email="admin@example.com", url="/admin/login/")
        self.log_in(email="admin@example.com", url="/admin/login/")
        self.assertFalse(self.is_logged_in())

    def test_old_attempts_are_deleted(self):
        self.fail(1)
        Attempt.objects.update(created_at=timezone.now() - timedelta(hours=2))
        self.fail(1, email="other@example.com")
        self.assertEqual(Attempt.objects.get().email, "other@example.com")


class ForgotPasswordTests(TestCase):
    def ask(self, email="sita@example.com", ip="10.0.0.1"):
        return self.client.post(FORGOT, {"email": email}, REMOTE_ADDR=ip, follow=True)

    def link(self):
        return re.search(r"http://\S+(/accounts/reset/\S+)", mail.outbox[-1].body)[1]

    def choose(self, password):
        page = self.client.get(self.link(), follow=True)
        data = {"new_password1": password, "new_password2": password}
        return self.client.post(page.redirect_chain[-1][0], data, follow=True)

    def test_the_login_page_links_to_it(self):
        self.assertContains(self.client.get(LOGIN), f'href="{FORGOT}"')

    def test_the_link_in_the_email_sets_a_new_password(self):
        user = make_user()
        self.assertContains(self.ask(), "Check your email")
        self.assertEqual(mail.outbox[0].to, ["sita@example.com"])
        self.choose("Everest-climb-77")
        user.refresh_from_db()
        self.assertTrue(user.check_password("Everest-climb-77"))

    def test_the_link_works_once(self):
        make_user()
        self.ask()
        self.choose("Everest-climb-77")
        page = self.client.get(self.link(), follow=True)
        self.assertContains(page, "This link no longer works")
        self.assertContains(page, f'href="{FORGOT}"')

    def test_the_email_does_not_say_an_admin_sent_it(self):
        make_user()
        self.ask()
        html = mail.outbox[0].alternatives[0][0]
        for text in (mail.outbox[0].body, html):
            self.assertNotIn("admin", text)

    def test_the_email_is_found_whatever_the_case(self):
        make_user()
        self.ask("SITA@Example.com")
        self.assertEqual(len(mail.outbox), 1)

    def test_an_unknown_email_gets_the_same_answer_and_no_email(self):
        make_user()
        known = self.ask()
        unknown = self.ask("nobody@example.com")
        self.assertEqual(known.redirect_chain, unknown.redirect_chain)
        self.assertContains(unknown, "Check your email")
        self.assertEqual(len(mail.outbox), 1)

    def test_accounts_that_cannot_log_in_with_a_password_get_no_email(self):
        make_user("suspended@example.com", is_suspended=True)
        make_user("inactive@example.com", is_active=False)
        User.objects.create_user(email="google@example.com", google_id="1")
        for name in ("suspended", "inactive", "google"):
            self.assertContains(self.ask(f"{name}@example.com"), "Check your email")
        self.assertEqual(mail.outbox, [])

    def test_one_address_gets_at_most_three_emails_an_hour(self):
        make_user()
        for number in range(3):
            self.ask(ip=f"10.0.0.{number}")
        self.assertContains(self.ask(ip="10.0.0.9"), "Too many requests")
        self.assertEqual(len(mail.outbox), 3)

    def test_one_connection_can_ask_ten_times_an_hour(self):
        for number in range(10):
            self.ask(f"person{number}@example.com")
        self.assertContains(self.ask("new@example.com"), "Too many requests")

    def test_a_new_password_ends_the_login_block(self):
        make_user()
        for _ in range(5):
            self.client.post(LOGIN, {"username": "sita@example.com", "password": "wrong"})
        self.ask()
        self.choose("Everest-climb-77")
        self.client.post(LOGIN, {"username": "sita@example.com", "password": "Everest-climb-77"})
        self.assertIn("_auth_user_id", self.client.session)

    def test_a_mail_problem_is_explained(self):
        make_user()
        with patch("accounts.services.EmailMultiAlternatives.send", side_effect=SMTPException):
            self.assertContains(self.ask(), "could not send the email")

    def test_someone_who_is_logged_in_is_sent_home(self):
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get(FORGOT), "/")
