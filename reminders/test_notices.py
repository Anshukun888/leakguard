"""The email and the phone alert right after someone adds, changes, stops or deletes an item."""

from datetime import date, timedelta
from smtplib import SMTPAuthenticationError
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from requests.exceptions import ConnectTimeout

from subscriptions.models import Subscription
from subscriptions.services import delete_with_notice, mark_state, send_notice

from . import push, sending
from .models import EmailLog, PushDelivery, Reminder
from .test_push import FIREFOX, PushTestCase, refused
from .tests import SEND, at, ktm

User = get_user_model()
Type = Reminder.Type
NOW = ktm(2, 11)


class NoticeTestCase(PushTestCase):
    def notify(self, item, notice=Type.ADDED, now=NOW):
        with at(now):
            return send_notice(item, notice)

    def alert(self):
        (message,) = self.pushed()
        return message["title"], message["body"], message["data"]["url"]


class MessageTests(NoticeTestCase):
    def test_trial(self):
        self.device()
        trial = self.trial(ktm(9, 21), custom_name="Netflix")
        page = f"/subscriptions/{trial.pk}/"
        self.notify(trial)
        self.assertEqual(
            self.alert(), ("Netflix trial added", "It ends Monday 9 March, 9:00 PM.", page)
        )
        self.webpush.reset_mock()
        self.notify(trial, Type.CHANGED)
        self.assertEqual(
            self.alert(), ("Netflix trial changed", "It now ends Monday 9 March, 9:00 PM.", page)
        )

    def test_regular_subscription(self):
        self.device()
        item = self.regular(date(2026, 3, 20))
        self.notify(item)
        self.assertEqual(self.alert()[:2], ("Internet subscription added", "It renews Friday 20 March."))
        self.webpush.reset_mock()
        self.notify(item, Type.CHANGED)
        self.assertEqual(
            self.alert()[:2], ("Internet subscription changed", "It now renews Friday 20 March.")
        )

    def test_cancelled_and_not_using(self):
        self.device()
        for state, words in (("cancelled", "cancelled"), ("ended", "not using")):
            with self.subTest(state):
                self.webpush.reset_mock()
                trial = self.trial(ktm(9, 10), custom_name="Netflix")
                with at(NOW):
                    mark_state(trial, state)
                self.notify(trial, Type.STOPPED)
                title, body, url = self.alert()
                self.assertEqual(title, f"Netflix marked as {words}")
                self.assertEqual(body, "Also cancel it with Netflix, or you may still be charged.")
                self.assertEqual(url, f"/subscriptions/{trial.pk}/")

    def test_deleted_opens_the_dashboard(self):
        self.device()
        trial = self.trial(ktm(9, 10), custom_name="Netflix")
        with at(NOW):
            delete_with_notice(trial)
        self.assertEqual(
            self.alert(),
            ("Netflix trial deleted", "This does not cancel it with Netflix.", "/dashboard/"),
        )

    def test_no_remind_me_later(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        for notice in Reminder.NOTICES:
            if notice == Type.STOPPED:
                trial.state = "cancelled"
                trial.save()
            self.notify(trial, notice)
        messages = self.pushed()
        self.assertEqual(len(messages), 4)
        for message in messages:
            self.assertEqual(message["actions"], [])
            self.assertNotIn("snooze", message["data"])

    def test_the_time_is_in_the_zone_of_the_person(self):
        self.device()
        self.change_settings(timezone="UTC")
        self.user.refresh_from_db()
        self.notify(self.trial(ktm(9, 10)))
        self.assertIn("4:15 AM", self.alert()[1])


class WhoGetsItTests(NoticeTestCase):
    def test_email_and_alert_both_go_out_at_once(self):
        self.device()
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 1))
        self.assertEqual(
            text, " We emailed the reminder dates to sita@example.com and sent an alert to 1 device."
        )

    def test_every_device_of_the_owner_and_nobody_else(self):
        self.device("one")
        self.device("two")
        self.device("other", user=User.objects.create_user("ram@example.com", "pw"))
        text = self.notify(self.trial(ktm(9, 10)))
        sent_to = {call.kwargs["subscription_info"]["endpoint"][-3:] for call in self.webpush.call_args_list}
        self.assertEqual(sent_to, {"one", "two"})
        self.assertIn("2 devices", text)
        self.assertEqual(PushDelivery.objects.filter(status="sent").count(), 2)

    def test_with_emails_off_the_alert_still_goes_out(self):
        self.device()
        self.change_settings(email_enabled=False)
        self.user.refresh_from_db()
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual((len(mail.outbox), len(self.pushed())), (0, 1))
        self.assertEqual(text, " We sent an alert to 1 device.")
        self.assertEqual(Reminder.objects.get(type=Type.ADDED).status, "sent")
        self.run_worker(NOW + timedelta(minutes=5))
        self.assertEqual((len(mail.outbox), len(self.pushed())), (0, 1))

    def test_with_alerts_off_only_the_email_goes_out(self):
        self.device()
        self.change_settings(push_enabled=False)
        self.user.refresh_from_db()
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual((len(mail.outbox), self.pushed()), (1, []))
        self.assertEqual(text, " We emailed the reminder dates to sita@example.com.")

    def test_with_both_off_the_page_says_so(self):
        self.device()
        self.change_settings(push_enabled=False, email_enabled=False)
        self.user.refresh_from_db()
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual((mail.outbox, self.pushed()), ([], []))
        self.assertIn("sent no email or alert", text)
        self.assertFalse(Reminder.objects.filter(type=Type.ADDED).exists())

    def test_a_muted_item_sends_nothing(self):
        self.device()
        trial = self.trial(ktm(9, 10), mute_reminders=True)
        for notice in (Type.CHANGED, Type.DELETED):
            self.assertIn("sent no email or alert", self.notify(trial, notice))
        self.assertEqual((mail.outbox, self.pushed()), ([], []))

    def test_a_suspended_account_gets_nothing(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        self.user.is_suspended = True
        self.user.save()
        self.notify(trial)
        self.run_worker(NOW + timedelta(minutes=5))
        self.assertEqual((mail.outbox, self.pushed()), ([], []))

    @override_settings(VAPID_PRIVATE_KEY="")
    def test_without_keys_only_the_email_goes_out(self):
        self.device()
        self.assertNotIn("alert", self.notify(self.trial(ktm(9, 10))))
        self.assertEqual((len(mail.outbox), self.pushed()), (1, []))

    def test_too_many_emails_do_not_stop_the_alert(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        with patch("subscriptions.services.MOST_EMAILS_PER_HOUR", 0):
            text = self.notify(trial)
        self.assertEqual((mail.outbox, len(self.pushed())), ([], 1))
        self.assertIn("did not email you", text)
        self.assertIn("sent an alert to 1 device", text)


class ProblemTests(NoticeTestCase):
    def test_a_failed_alert_does_not_stop_the_email_and_is_tried_again(self):
        self.device()
        self.webpush.side_effect = refused(500)
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("We emailed", text)
        self.assertIn("alert to 1 device did not go out yet. We will try again.", text)
        self.webpush.side_effect = None
        self.run_worker(NOW + timedelta(minutes=2))
        self.assertEqual(PushDelivery.objects.get().status, "sent")
        self.assertEqual(len(mail.outbox), 1)

    def test_a_failed_email_does_not_stop_the_alert_and_the_alert_comes_once(self):
        self.device()
        for error in (OSError("offline"), SMTPAuthenticationError(535, b"no")):
            with self.subTest(error):
                mail.outbox.clear()
                self.webpush.reset_mock()
                with patch(SEND, side_effect=error):
                    text = self.notify(self.trial(ktm(9, 10)))
                self.assertIn("We sent an alert to 1 device.", text)
                self.assertIn("did not go out yet", text)
                self.run_worker(NOW + timedelta(minutes=2))
                self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 1))

    def test_an_unexpected_error_in_the_alerts_does_not_stop_the_email(self):
        self.device()
        with (
            patch("reminders.push.notice_message", side_effect=RuntimeError("bug")),
            self.assertLogs("reminders.push", "ERROR"),
        ):
            self.notify(self.trial(ktm(9, 10)))
        self.assertEqual(len(mail.outbox), 1)

    def test_one_bad_device_does_not_stop_the_other(self):
        self.device("one")
        self.device("two")
        self.webpush.side_effect = [refused(410), None]
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertIn("sent an alert to 1 device.", text)
        self.assertIn("alert to 1 device could not be sent.", text)  # the browser removed it

    def test_it_stops_after_five_seconds_and_the_cron_pass_does_the_rest(self):
        for name in ("one", "two", "three"):
            self.device(name)
        clock = [0.0]

        def slow(**kwargs):
            self.assertLessEqual(2 * kwargs["timeout"], 5 - clock[0])  # to connect and to read
            clock[0] += 2.2
            raise ConnectTimeout("slow")

        self.webpush.side_effect = slow
        with patch("reminders.push.monotonic", side_effect=lambda: clock[0]):
            text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual(self.webpush.call_count, 2)
        self.assertIn("3 devices did not go out yet", text)
        self.webpush.side_effect = None
        self.run_worker(NOW + timedelta(minutes=2))
        self.assertEqual(PushDelivery.objects.filter(status="sent").count(), 3)
        self.assertEqual(len(mail.outbox), 1)

    def test_nothing_is_sent_inside_a_transaction(self):
        self.device()
        outside = len(connection.savepoint_ids)  # a TestCase has its own transaction around it
        self.webpush.side_effect = lambda **kwargs: self.assertEqual(
            len(connection.savepoint_ids), outside
        )
        self.notify(self.trial(ktm(9, 10)))
        self.assertEqual(PushDelivery.objects.get().status, "sent")

    def test_firefox_that_the_host_blocks_is_left_out(self):
        self.device(host=FIREFOX)
        with at(NOW):
            sending.save_heartbeat(firefox_blocked_at=timezone.now())
        self.assertNotIn("alert", self.notify(self.trial(ktm(9, 10))))
        self.assertEqual(self.pushed(), [])


class NoDuplicatesTests(NoticeTestCase):
    def test_one_row_for_each_device_and_later_passes_send_nothing(self):
        self.device("one")
        self.device("two")
        self.notify(self.trial(ktm(9, 10)))
        for minutes in (0, 1, 2, 60):
            self.run_worker(NOW + timedelta(minutes=minutes))
        self.assertEqual(PushDelivery.objects.count(), 2)
        self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 2))

    def test_a_cron_pass_in_the_middle_takes_nothing(self):
        """It starts while the first alert is on its way, so before the email went out."""
        self.device("one")
        self.device("two")
        passes = []

        def cron_comes(**kwargs):
            if not passes:
                passes.append(1)
                sending.run_pass(lambda line: None, source="cron")

        self.webpush.side_effect = cron_comes
        text = self.notify(self.trial(ktm(9, 10)))
        self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 2))
        self.assertIn("We emailed", text)
        self.assertIn("2 devices", text)

    def test_if_the_site_stops_in_the_middle_cron_sends_both(self):
        self.device()
        with patch("subscriptions.services.push.send_notice_alerts", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.notify(self.trial(ktm(9, 10)))
        self.run_worker(NOW + timedelta(minutes=2))
        self.run_worker(NOW + timedelta(minutes=3))
        self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 1))

    def test_a_newer_notice_replaces_an_alert_that_still_waits(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        self.webpush.side_effect = refused(500)
        self.notify(trial)
        self.webpush.side_effect = None
        self.webpush.reset_mock()
        self.notify(trial, Type.CHANGED, NOW + timedelta(seconds=5))
        self.run_worker(NOW + timedelta(minutes=2))
        self.assertEqual(self.alert()[0], "Gym app trial changed")


class DeleteTests(NoticeTestCase):
    def delete(self, trial):
        with at(NOW):
            return delete_with_notice(trial)

    def test_both_go_out_before_the_item_is_gone(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        self.webpush.side_effect = lambda **kwargs: self.assertTrue(Subscription.objects.exists())
        text = self.delete(trial)
        self.assertEqual(
            text, " We emailed a confirmation to sita@example.com and sent an alert to 1 device."
        )
        self.assertFalse(Subscription.objects.exists() or PushDelivery.objects.exists())
        self.assertEqual(EmailLog.objects.filter(status="sent").count(), 2)

    def test_a_failed_alert_never_stops_it_and_the_page_says_so(self):
        for problem in (refused(500), RuntimeError("bug")):
            with self.subTest(problem):
                self.device(name=str(problem))
                self.webpush.side_effect = problem
                text = self.delete(self.trial(ktm(9, 10)))
                self.assertFalse(Subscription.objects.exists())
                self.assertIn("could not be sent.", text)
                self.assertNotIn("try again", text)

    def test_an_error_in_our_own_code_never_stops_it(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        with (
            patch("reminders.push.claim", side_effect=RuntimeError("bug")),
            self.assertLogs("reminders.push", "ERROR"),
        ):
            text = self.delete(trial)
        self.assertFalse(Subscription.objects.exists())
        self.assertIn("alert to 1 device could not be sent.", text)


class PageTests(NoticeTestCase):
    """The same through the real pages."""

    def test_add_change_stop_and_delete(self):
        self.device()
        self.client.force_login(self.user)
        end = timezone.localtime() + timedelta(days=5)
        data = {
            "custom_name": "Netflix", "custom_category": "other", "price": "5", "currency": "USD",
            "billing_cycle": "monthly", "trial_end_at": end.strftime("%Y-%m-%dT%H:%M"),
        }  # fmt: skip
        pages = [self.client.post("/subscriptions/add/trial/?custom=Netflix", data, follow=True)]
        base = f"/subscriptions/{Subscription.objects.get().pk}/"
        data["trial_end_at"] = (end + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        pages.append(self.client.post(base + "edit/", data, follow=True))
        pages.append(self.client.post(base + "state/", {"state": "cancelled"}, follow=True))
        pages.append(self.client.post(base + "delete/", follow=True))
        for page in pages:
            self.assertContains(page, "sent an alert to 1 device.")
        self.assertEqual(
            [message["title"] for message in self.pushed()],
            ["Netflix trial added", "Netflix trial changed", "Netflix marked as cancelled", "Netflix trial deleted"],
        )  # fmt: skip
        self.assertEqual(len(mail.outbox), 4)

    def test_settings_says_when_alerts_come(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/reminders/settings/"), "add, change, stop or delete")


class ReminderAlertTests(NoticeTestCase):
    def test_the_reminders_before_a_date_keep_their_buttons(self):
        trial = self.trial(ktm(9, 10))
        message = push.reminder_message(trial.reminders.get(type="trial_3d"))
        self.assertEqual(len(message["actions"]), 2)
