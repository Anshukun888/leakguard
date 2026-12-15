"""What every email must have, whoever sends it."""

import re
from email import message_from_bytes
from email.policy import default
from email.utils import parsedate_to_datetime
from html import unescape

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings

from accounts.services import send_password_reset
from accounts.verify import send_account_exists, send_address_link, send_link
from core.services import send_test_email
from reminders.models import Reminder
from reminders.tests import ReminderTestCase, at, ktm
from subscriptions.services import send_notice

User = get_user_model()
SITE = "https://leakguard.example"


@override_settings(
    SITE_URL=SITE, CONTACT_EMAIL="help@example.com", DEFAULT_FROM_EMAIL="LeakGuard <sender@gmail.com>"
)
class EveryEmailTests(ReminderTestCase):
    def account_emails(self):
        send_test_email("sita@example.com")
        send_link(self.user)
        send_account_exists(self.user)
        send_address_link(self.user, "login", "new@example.com")
        send_password_reset(self.user)
        send_password_reset(self.user, by_admin=False)
        return list(mail.outbox)

    def reminder_emails(self):
        trial = self.trial(ktm(9, 10))
        regular = self.regular(ktm(20).date())
        start = len(mail.outbox)
        with at(ktm(2, 11)):
            for item in (trial, regular):
                for notice in ("trial_added", "changed", "deleted"):
                    send_notice(item, Reminder.Type(notice))
        self.run_worker(ktm(6, 8, 1))
        self.run_worker(ktm(17, 8, 1))
        return mail.outbox[start:]

    def parse(self, message):
        return message_from_bytes(message.message().as_bytes(), policy=default)

    def test_the_headers(self):
        ids = []
        messages = self.account_emails() + self.reminder_emails()
        self.assertGreaterEqual(len(messages), 13)
        for message in messages:
            with self.subTest(message.subject):
                email = self.parse(message)
                for name in ("Message-ID", "Date", "From", "Reply-To", "Subject", "To"):
                    self.assertEqual(len(email.get_all(name)), 1, name)
                self.assertRegex(email["Message-ID"], r"^<[^<>@\s]+@leakguard\.example>$")
                self.assertIsNotNone(parsedate_to_datetime(email["Date"]))
                self.assertEqual(email["From"], "LeakGuard <sender@gmail.com>")
                self.assertEqual(email["Reply-To"], "help@example.com")
                ids.append(email["Message-ID"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_text_and_html_have_the_same_links(self):
        for message in self.account_emails() + self.reminder_emails():
            with self.subTest(message.subject):
                (html,) = [a.content for a in message.alternatives if a.mimetype == "text/html"]
                in_html = {unescape(link) for link in re.findall(r'href="([^"]+)"', html)}
                self.assertEqual(in_html, set(re.findall(r"https?://\S+", message.body)))

    def test_no_pictures_hidden_text_or_other_sites(self):
        for message in self.account_emails() + self.reminder_emails():
            html = message.alternatives[0].content
            for bad in ("<img", "display:none", "font-size:0", "<script", "visibility:hidden"):
                self.assertNotIn(bad, html)
            for link in re.findall(r'href="([^"]+)"', html):
                self.assertTrue(link.startswith((SITE, "https://calendar.google.com/")), link)

    def test_only_reminder_emails_have_one_click_unsubscribe(self):
        for message in self.account_emails():
            email = self.parse(message)
            self.assertIsNone(email["List-Unsubscribe"])
            self.assertIsNone(email["List-Unsubscribe-Post"])
        for message in self.reminder_emails():
            email = self.parse(message)
            self.assertRegex(email["List-Unsubscribe"], rf"^<{SITE}/reminders/off/[^/\s]+/>$")
            self.assertEqual(email["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")


class NoContactTests(TestCase):
    @override_settings(CONTACT_EMAIL="")
    def test_without_a_contact_address_there_is_no_reply_to(self):
        send_test_email("sita@example.com")
        self.assertIsNone(mail.outbox[0].message()["Reply-To"])
