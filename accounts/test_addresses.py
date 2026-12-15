"""No account discovery when signing up, and a new address has to be confirmed."""

import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from reminders.services import settings_for

from .models import User

PASSWORD = "Himalaya-trek-42"


class SignUpDiscoveryTests(TestCase):
    def sign_up(self, email, password=PASSWORD, ip="10.0.0.1"):
        data = {"email": email, "password1": password, "password2": password, "agree": "on"}
        return self.client.post("/accounts/signup/", data, REMOTE_ADDR=ip, follow=True)

    def test_the_answer_is_the_same_for_an_address_with_an_account(self):
        User.objects.create_user("sita@example.com", PASSWORD)
        new, known = self.sign_up("new1@example.com"), self.sign_up("SITA@example.com")
        self.assertEqual(new.redirect_chain, known.redirect_chain)

        def text(page, email):
            content = page.content.decode().replace(email, "X")
            return re.sub(r'name="csrfmiddlewaretoken" value="\w+"', "", content)

        self.assertEqual(text(new, "new1@example.com"), text(known, "sita@example.com"))

    def test_the_owner_gets_an_email_and_the_account_stays_the_same(self):
        user = User.objects.create_user("sita@example.com", "Old-password-11")
        self.sign_up("sita@example.com")
        self.assertIn("already have", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["sita@example.com"])
        user.refresh_from_db()
        self.assertTrue(user.check_password("Old-password-11"))
        self.assertEqual(User.objects.count(), 1)

    def test_a_waiting_account_gets_its_link_again_but_not_the_new_password(self):
        self.sign_up("sita@example.com")
        self.sign_up("sita@example.com", password="Another-trek-43")
        self.assertIn("/accounts/verify/", mail.outbox[1].body)
        self.assertTrue(User.objects.get().check_password(PASSWORD))

    def test_a_suspended_account_gets_nothing(self):
        User.objects.create_user("sita@example.com", PASSWORD, is_suspended=True)
        self.sign_up("sita@example.com")
        self.assertEqual(mail.outbox, [])

    def test_the_limit_counts_addresses_with_an_account_too(self):
        User.objects.create_user("sita@example.com", PASSWORD)
        for number in range(3):
            self.sign_up("sita@example.com", ip=f"10.0.0.{number}")
        self.assertContains(self.sign_up("sita@example.com", ip="10.0.0.9"), "Too many")
        self.assertEqual(len(mail.outbox), 3)


class NewAddressTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sita@example.com", PASSWORD)
        self.client.force_login(self.user)

    def change_login(self, email):
        data = {"first_name": "Sita", "email": email}
        return self.client.post("/accounts/profile/", data, follow=True)

    def change_reminders(self, email):
        data = {
            "email_enabled": "on", "trial_3d": "on", "renewal_days": "3", "send_time": "06:30",
            "timezone": "Asia/Kathmandu", "reminder_email": email,
        }  # fmt: skip
        return self.client.post("/reminders/settings/", data, follow=True)

    def link(self):
        return re.search(r"https?://[^/]+(/accounts/address/\S+/)", mail.outbox[-1].body)[1]

    def saved(self):
        return User.objects.get(pk=self.user.pk)

    def reminder_email(self):
        return settings_for(self.saved()).reminder_email

    def test_the_login_address_changes_only_after_the_button_in_the_link(self):
        page = self.change_login("New@example.com")
        self.assertContains(page, "We sent a link to new@example.com")
        self.assertEqual(mail.outbox[0].to, ["new@example.com"])
        self.assertEqual((self.saved().email, self.saved().first_name), ("sita@example.com", "Sita"))
        self.client.logout()  # the link may be opened on another device
        self.assertContains(self.client.get(self.link()), "new@example.com")
        self.assertEqual(self.saved().email, "sita@example.com")
        self.client.post(self.link())
        self.assertEqual(self.saved().email, "new@example.com")

    def test_a_used_link_cannot_bring_an_old_address_back(self):
        self.change_login("new@example.com")
        link = self.link()
        self.client.post(link)
        User.objects.filter(pk=self.user.pk).update(email="third@example.com")
        self.assertContains(self.client.post(link), "This link no longer works")
        self.assertEqual(self.saved().email, "third@example.com")

    def test_links_that_are_wrong_or_too_old(self):
        self.change_login("new@example.com")
        link = self.link()
        self.assertContains(self.client.post(link[:-3] + "xx/"), "This link no longer works")
        late = (timezone.now() + timedelta(days=3, minutes=1)).timestamp()
        with patch("time.time", return_value=late):
            self.assertContains(self.client.post(link), "This link no longer works")
        self.assertEqual(self.saved().email, "sita@example.com")

    def test_an_address_with_an_account_gets_the_same_answer(self):
        User.objects.create_user("ram@example.com", PASSWORD)
        self.assertContains(self.change_login("RAM@example.com"), "We sent a link to ram@example.com")
        self.assertIn("already have", mail.outbox[0].body)
        self.assertEqual(self.saved().email, "sita@example.com")

    def test_an_address_that_got_an_account_meanwhile_is_refused(self):
        self.change_login("new@example.com")
        User.objects.create_user("new@example.com", PASSWORD)
        self.assertContains(self.client.post(self.link()), "This link no longer works")
        self.assertEqual(self.saved().email, "sita@example.com")

    def test_reminders_go_to_another_address_only_after_it_is_confirmed(self):
        page = self.change_reminders("other@example.com")
        self.assertContains(page, "Changes saved.")
        self.assertContains(page, "We sent a link to other@example.com")
        self.assertEqual(self.reminder_email(), "")
        self.assertEqual(settings_for(self.saved()).send_time.hour, 6)  # the rest is saved
        self.client.post(self.link())
        self.assertEqual(self.reminder_email(), "other@example.com")
        self.change_reminders("")  # back to the own address needs no link
        self.assertEqual(self.reminder_email(), "")
        self.assertEqual(len(mail.outbox), 1)

    def test_an_address_from_before_this_rule_stays(self):
        settings = settings_for(self.user)
        settings.reminder_email = "other@example.com"
        settings.save()
        self.change_reminders("other@example.com")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.reminder_email(), "other@example.com")

    def test_a_stranger_gets_at_most_three_links_an_hour(self):
        for _ in range(5):
            page = self.change_reminders("victim@example.com")
        self.assertEqual(len(mail.outbox), 3)
        self.assertContains(page, "Too many requests")
