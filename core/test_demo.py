from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from reminders import sending
from reminders.models import EmailLog, Reminder
from reminders.services import settings_for
from subscriptions.models import Subscription

User = get_user_model()
Type = Reminder.Type
KATHMANDU = ZoneInfo("Asia/Kathmandu")
DEMO_TIME = datetime(2026, 3, 10, 11, 0, tzinfo=KATHMANDU)
NOW = DEMO_TIME - timedelta(minutes=20)
ACCOUNTS = {
    "DEMO_ADMIN_EMAIL": "Boss@example.com",
    "DEMO_ADMIN_PASSWORD": "Himalaya-trek-42",
    "DEMO_USER_EMAIL": "sita@example.com",
    "DEMO_USER_PASSWORD": "Annapurna-trek-42",
}


@override_settings(**ACCOUNTS)
class DemoTestCase(TestCase):
    def run_at(self, now, function, *args, **kwargs):
        with patch("django.utils.timezone.now", return_value=now):
            return function(*args, **kwargs)

    def command(self, name, demo_time="2026-03-10 11:00", now=NOW):
        out = StringIO()
        self.run_at(now, call_command, name, "--demo-time", demo_time, stdout=out)
        return out.getvalue()

    def trial(self, slug):
        return Subscription.objects.get(service__slug=slug)

    def pending(self, **filters):
        return Reminder.objects.filter(status="pending", **filters).order_by("remind_at")


class SeedDemoTests(DemoTestCase):
    def test_accounts_can_log_in_with_the_env_values(self):
        self.command("seed_demo")
        admin = User.objects.get(email="boss@example.com")
        user = User.objects.get(email="sita@example.com")
        self.assertTrue(admin.is_staff and admin.is_superuser)
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(
            self.client.login(username="sita@example.com", password="Annapurna-trek-42")
        )

    def test_creates_six_to_eight_items_for_the_demo_user_only(self):
        self.command("seed_demo")
        items = Subscription.objects.all()
        self.assertTrue(6 <= len(items) <= 8)
        self.assertEqual({item.user.email for item in items}, {"sita@example.com"})
        for item in items:
            item.full_clean()
        google = self.trial("google-one")
        self.assertEqual(google.next_charge_date, (DEMO_TIME + timedelta(days=12)).date())

    def test_two_demo_reminders_are_at_two_and_four_minutes(self):
        self.command("seed_demo")
        first, second = self.pending()[:2]
        self.assertEqual(first.subscription.trial_end_at, DEMO_TIME + timedelta(days=3))
        self.assertEqual(first.type, Type.TRIAL_3D)
        self.assertEqual(first.remind_at, DEMO_TIME + timedelta(minutes=2))
        self.assertEqual(second.type, Type.TRIAL_DAY_OF)
        self.assertEqual(second.remind_at, DEMO_TIME + timedelta(minutes=4))
        end = second.subscription.trial_end_at
        self.assertEqual(end.astimezone(KATHMANDU).date(), DEMO_TIME.date())
        self.assertGreater(end, DEMO_TIME + timedelta(minutes=30))

    def test_nothing_else_is_sent_until_the_day_after_the_demo(self):
        for days_before in (0, 1, 5):
            with self.subTest(days_before=days_before):
                self.command("reset_demo", now=NOW - timedelta(days=days_before))
                third = self.pending()[2]
                self.assertGreater(third.remind_at, DEMO_TIME + timedelta(days=1))

    def test_the_worker_sends_both_emails_at_their_times(self):
        self.command("seed_demo")
        expected = [
            (1, 0, None),
            (2, 1, "Your Netflix trial ends in 3 days (LeakGuard)"),
            (3, 0, None),
            (4, 1, "Your Canva Pro trial ends today (LeakGuard)"),
            (30, 0, None),
        ]
        with patch("reminders.sending.time.sleep"):
            for minutes, count, subject in expected:
                now = DEMO_TIME + timedelta(minutes=minutes)
                sent = self.run_at(now, sending.send_due_reminders, lambda line: None)
                self.assertEqual(sent, count, minutes)
                if subject:
                    self.assertEqual(mail.outbox[-1].subject, subject)
                    self.assertEqual(mail.outbox[-1].to, ["sita@example.com"])

    def test_late_demo_still_ends_the_same_day(self):
        self.command("seed_demo", demo_time="2026-03-10 22:30")
        end = self.trial("canva-pro").trial_end_at.astimezone(KATHMANDU)
        self.assertEqual((end.day, end.hour, end.minute), (10, 23, 59))

    def test_output_says_what_will_happen(self):
        out = self.command("seed_demo")
        self.assertIn("11:02 AM", out)
        self.assertIn("11:04 AM", out)
        self.assertNotIn("trek-42", out)

    def test_seeding_twice_is_refused_instead_of_doubling(self):
        self.command("seed_demo")
        count = Subscription.objects.count()
        with self.assertRaisesMessage(CommandError, "reset_demo"):
            self.command("seed_demo")
        self.assertEqual(Subscription.objects.count(), count)


class BadInputTests(DemoTestCase):
    def assert_refused(self, message, **kwargs):
        with self.assertRaisesMessage(CommandError, message):
            self.command("reset_demo", **kwargs)
        self.assertFalse(Subscription.objects.exists())

    def test_wrong_format(self):
        self.assert_refused("YYYY-MM-DD HH:MM", demo_time="10 March")

    def test_demo_time_in_the_past(self):
        self.assert_refused("in the past", demo_time="2026-03-10 09:00")

    def test_too_close_to_midnight(self):
        self.assert_refused("before 11:30 PM", demo_time="2026-03-10 23:45")

    def test_missing_env_values_are_named(self):
        with override_settings(DEMO_USER_EMAIL="", DEMO_ADMIN_PASSWORD=""):
            self.assert_refused("DEMO_ADMIN_PASSWORD, DEMO_USER_EMAIL")

    def test_one_address_for_both_accounts(self):
        with override_settings(DEMO_USER_EMAIL="boss@example.com"):
            self.assert_refused("two different")


class ResetDemoTests(DemoTestCase):
    def test_reset_gives_a_clean_demo_after_a_rehearsal(self):
        self.command("seed_demo")
        user = User.objects.get(email="sita@example.com")
        Reminder.objects.update(status="sent")
        EmailLog.objects.create(user=user, subject="x", to_address="a@x.com", status="sent")
        settings = settings_for(user)
        settings.email_enabled = False
        settings.save()
        User.objects.filter(pk=user.pk).update(is_suspended=True)

        self.command("reset_demo", demo_time="2026-03-11 15:00")

        user = User.objects.get(pk=user.pk)
        self.assertFalse(user.is_suspended)
        self.assertTrue(settings_for(user).email_enabled)
        self.assertFalse(EmailLog.objects.exists())
        self.assertFalse(Reminder.objects.exclude(status="pending").exists())
        self.assertEqual(Subscription.objects.count(), 7)
        new_time = datetime(2026, 3, 11, 15, 2, tzinfo=KATHMANDU)
        self.assertEqual(self.pending()[0].remind_at, new_time)

    def test_other_people_keep_their_data(self):
        other = User.objects.create_user("ram@example.com", "pw")
        mine = Subscription.objects.create(
            user=other, kind="trial", custom_name="Gym", price=5, trial_end_at=timezone.now()
        )
        EmailLog.objects.create(user=other, subject="x", to_address="r@x.com", status="sent")
        self.command("reset_demo")
        self.command("reset_demo")
        self.assertTrue(Subscription.objects.filter(pk=mine.pk).exists())
        self.assertEqual(EmailLog.objects.get().user, other)
