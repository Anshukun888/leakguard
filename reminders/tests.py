from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from smtplib import SMTPAuthenticationError
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from subscriptions.models import Subscription
from subscriptions.services import mark_state

from . import sending
from .models import EmailLog, Reminder, ReminderSettings, WorkerHeartbeat
from .services import cancel_pending, planned_reminders, schedule_reminders, settings_for

User = get_user_model()
Status = Reminder.Status
Type = Reminder.Type
KATHMANDU = ZoneInfo("Asia/Kathmandu")
SEND = "django.core.mail.EmailMultiAlternatives.send"


def ktm(day, hour=0, minute=0):
    """A time in March 2026 in Kathmandu. 2 March is a Monday."""
    return datetime(2026, 3, day, hour, minute, tzinfo=KATHMANDU)


NOW = ktm(2, 10)


@contextmanager
def at(moment):
    """Run code as if the clock showed this moment."""
    with patch("django.utils.timezone.now", return_value=moment):
        yield


class ReminderTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sita@example.com", "pw")
        patcher = patch("reminders.sending.time.sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def trial(self, end, now=NOW, **extra):
        fields = {"custom_name": "Gym app", "price": Decimal("11.99"), **extra}
        with at(now):
            trial = Subscription.objects.create(
                user=self.user, kind="trial", trial_end_at=end, **fields
            )
            schedule_reminders(trial)
        return trial

    def regular(self, charge_date, now=NOW, **extra):
        with at(now):
            regular = Subscription.objects.create(
                user=self.user,
                kind="regular",
                custom_name="Internet",
                price=Decimal("1500"),
                currency="NPR",
                next_charge_date=charge_date,
                **extra,
            )
            schedule_reminders(regular)
        return regular

    def reschedule(self, subscription, now=NOW, **changes):
        for name, value in changes.items():
            setattr(subscription, name, value)
        with at(now):
            subscription.save()
            schedule_reminders(subscription)

    def change_settings(self, **changes):
        ReminderSettings.objects.update_or_create(user=self.user, defaults=changes)

    def times(self, status=Status.PENDING):
        rows = Reminder.objects.filter(status=status).order_by("remind_at")
        return [(r.type, timezone.localtime(r.remind_at, KATHMANDU)) for r in rows]

    def run_worker(self, now):
        lines = []
        with at(now):
            count = sending.send_due_reminders(lines.append)
        return count, lines


class NewTrialEmailTests(ReminderTestCase):
    """Adds trials through the real form, then runs the worker."""

    def add(self, email, name, end, now=NOW):
        user = User.objects.filter(email=email).first()
        self.client.force_login(user or User.objects.create_user(email, "pw"))
        data = {
            "custom_name": name,
            "custom_category": "other",
            "price": "11.99",
            "currency": "USD",
            "billing_cycle": "monthly",
            "trial_end_at": end.strftime("%Y-%m-%dT%H:%M"),
        }
        with at(now):
            return self.client.post(
                f"/subscriptions/add/trial/?custom={name}", data, follow=True
            )

    def test_every_user_gets_every_email_at_their_own_address(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        self.add("ram@example.com", "Yoga app", ktm(9, 10))
        for now in (ktm(2, 10, 1), ktm(6, 8, 1), ktm(8, 8, 1), ktm(9, 8, 1)):
            self.run_worker(now)
        sent = [(message.to, message.subject) for message in mail.outbox]
        for address, name in (("sita@example.com", "Gym app"), ("ram@example.com", "Yoga app")):
            subjects = [subject for to, subject in sent if to == [address]]
            self.assertEqual(len(subjects), 4)
            self.assertTrue(all(name in subject for subject in subjects))
        self.assertEqual(len(sent), 8)

    def test_first_email_comes_at_once_and_lists_the_others(self):
        page = self.add("sita@example.com", "Gym app", ktm(9, 10))
        self.assertContains(page, "We emailed the reminder dates to sita@example.com")
        (message,) = mail.outbox  # no worker has run
        self.assertEqual(message.subject, "Gym app trial added, it ends in 7 days (LeakGuard)")
        for body in (message.body, message.alternatives[0][0]):
            for text in ("Friday 6 March, 8:00 AM", "Sunday 8 March, 8:00 AM", "Monday 9 March, 8:00 AM"):
                self.assertIn(text, body)

    def test_trial_that_ends_today_still_gets_one_email(self):
        self.add("sita@example.com", "Gym app", ktm(2, 18), now=ktm(2, 15))
        self.assertIn("No other email is planned", mail.outbox[0].body)

    def test_if_gmail_fails_the_trial_is_saved_and_the_worker_tries_again(self):
        with patch(SEND, side_effect=OSError("offline")):
            page = self.add("sita@example.com", "Gym app", ktm(9, 10))
        self.assertContains(page, "did not go out yet")
        self.assertEqual(Subscription.objects.count(), 1)
        self.run_worker(ktm(2, 10, 1))
        self.run_worker(ktm(2, 10, 2))
        self.assertEqual(len(mail.outbox), 1)

    def post(self, path, data, now):
        with at(now):
            return self.client.post(path, data, follow=True)

    def edit(self, end, now, price="11.99"):
        pk = Subscription.objects.get().pk
        data = {
            "custom_name": "Gym app",
            "custom_category": "other",
            "price": price,
            "currency": "USD",
            "billing_cycle": "monthly",
            "trial_end_at": end.strftime("%Y-%m-%dT%H:%M"),
        }
        return self.post(f"/subscriptions/{pk}/edit/", data, now)

    def test_every_change_of_date_or_time_sends_the_new_dates(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        page = self.edit(ktm(12, 10), ktm(2, 11))  # another day
        self.assertContains(page, "Changes saved. We emailed the reminder dates to sita@example")
        self.edit(ktm(12, 15), ktm(2, 12))  # another time
        self.edit(ktm(9, 10), ktm(2, 13))  # back to the first date
        self.assertEqual(len(mail.outbox), 4)
        message = mail.outbox[1]
        self.assertEqual(message.to, ["sita@example.com"])
        self.assertEqual(
            message.subject, "Gym app trial changed, it now ends in 10 days (LeakGuard)"
        )
        for body in (message.body, message.alternatives[0][0]):
            self.assertIn("It now ends Thursday 12 March at 10:00 AM", body)
            self.assertIn("Monday 9 March, 8:00 AM", body)

    def test_changing_only_the_price_sends_nothing(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        page = self.edit(ktm(9, 10), ktm(2, 11), price="15")
        self.assertContains(page, "Changes saved.")
        self.assertEqual(len(mail.outbox), 1)

    def test_reminders_after_an_edit_follow_the_new_date(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        self.edit(ktm(12, 10), ktm(2, 11))
        mail.outbox.clear()
        self.run_worker(ktm(6, 8, 1))  # 3 days before the old date
        self.assertEqual(mail.outbox, [])
        self.run_worker(ktm(9, 8, 1))  # 3 days before the new date
        self.assertEqual(len(mail.outbox), 1)

    def test_deleting_sends_a_confirmation_and_stops_the_rest(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        mail.outbox.clear()
        pk = Subscription.objects.get().pk
        page = self.post(f"/subscriptions/{pk}/delete/", {}, ktm(2, 11))
        self.assertContains(page, "Gym app deleted. We emailed a confirmation to sita@example")
        self.assertFalse(Subscription.objects.exists() or Reminder.objects.exists())
        (message,) = mail.outbox
        self.assertEqual(message.subject, "Your Gym app trial was deleted (LeakGuard)")
        for body in (message.body, message.alternatives[0][0]):
            self.assertIn("This does not cancel it with Gym app.", body)
            self.assertNotIn(f"/subscriptions/{pk}/", body)  # those pages are gone
        self.run_worker(ktm(9, 8, 1))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(EmailLog.objects.count(), 2)

    def test_deleting_a_cancelled_trial_does_not_warn_about_a_charge(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        trial = Subscription.objects.get()
        with at(ktm(2, 11)):
            mark_state(trial, "cancelled")
        self.post(f"/subscriptions/{trial.pk}/delete/", {}, ktm(2, 12))
        self.assertNotIn("charged", mail.outbox[-1].body)

    def test_item_is_deleted_even_if_gmail_fails(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        pk = Subscription.objects.get().pk
        with patch(SEND, side_effect=OSError("offline")):
            page = self.post(f"/subscriptions/{pk}/delete/", {}, ktm(2, 11))
        self.assertContains(page, "could not be sent")
        self.assertFalse(Subscription.objects.exists())

    def test_regular_subscriptions_get_the_same_emails(self):
        self.client.force_login(self.user)
        data = {
            "custom_name": "Internet",
            "custom_category": "other",
            "price": "1500",
            "currency": "NPR",
            "billing_cycle": "monthly",
            "next_charge_date": "2026-03-20",
        }
        self.post("/subscriptions/add/regular/?custom=Internet", data, NOW)
        pk = Subscription.objects.get().pk
        data["next_charge_date"] = "2026-03-25"
        self.post(f"/subscriptions/{pk}/edit/", data, ktm(2, 11))
        self.post(f"/subscriptions/{pk}/delete/", {}, ktm(2, 12))
        self.assertEqual(
            [message.subject for message in mail.outbox],
            [
                "Internet subscription added, it renews in 18 days (LeakGuard)",
                "Internet subscription changed, it now renews in 23 days (LeakGuard)",
                "Your Internet subscription was deleted (LeakGuard)",
            ],
        )

    def decide(self, state, now):
        pk = Subscription.objects.get().pk
        return self.post(f"/subscriptions/{pk}/state/", {"state": state}, now)

    def test_cancelled_and_not_using_send_a_confirmation_at_once(self):
        for state, label in (("cancelled", "cancelled"), ("ended", "not using")):
            with self.subTest(state=state):
                Subscription.objects.all().delete()
                self.add("sita@example.com", "Gym app", ktm(9, 10))
                mail.outbox.clear()
                page = self.decide(state, ktm(2, 11))
                self.assertContains(
                    page, f"marked as {label}. We emailed a confirmation to sita@example.com"
                )
                (message,) = mail.outbox  # no worker has run
                self.assertEqual(message.to, ["sita@example.com"])
                self.assertEqual(
                    message.subject, f"Your Gym app trial is marked as {label} (LeakGuard)"
                )
                for body in (message.body, message.alternatives[0][0]):
                    self.assertIn(f"You marked your Gym app trial as {label}", body)
                    self.assertIn("LeakGuard cannot cancel it with Gym app for you.", body)
                    self.assertIn("Monday 9 March", body)
                self.run_worker(ktm(9, 8, 1))  # the old reminders stay stopped
                self.assertEqual(len(mail.outbox), 1)

    def test_same_decision_twice_sends_one_email_and_keeping_sends_none(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        mail.outbox.clear()
        self.decide("cancelled", ktm(2, 11))
        self.decide("cancelled", ktm(2, 12))
        self.assertEqual(len(mail.outbox), 1)
        self.decide("kept", ktm(2, 13))
        self.assertEqual(len(mail.outbox), 1)

    def test_deciding_after_the_trial_ended_still_sends_but_does_not_warn(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        mail.outbox.clear()
        self.decide("ended", ktm(10, 9))
        (message,) = mail.outbox
        for body in (message.body, message.alternatives[0][0]):
            self.assertNotIn("charged", body)

    def test_cancelled_email_is_tried_again_unless_the_user_keeps_the_item(self):
        for state, emails in ((None, 1), ("kept", 0)):
            with self.subTest(then=state):
                Subscription.objects.all().delete()
                self.add("sita@example.com", "Gym app", ktm(9, 10))
                mail.outbox.clear()
                with patch(SEND, side_effect=OSError("offline")):
                    page = self.decide("cancelled", ktm(2, 11))
                self.assertContains(page, "did not go out yet")
                if state:
                    self.decide(state, ktm(2, 11))
                self.run_worker(ktm(2, 11, 1))
                self.assertEqual(len(mail.outbox), emails)

    def test_cancelling_a_muted_item_sends_nothing(self):
        self.add("sita@example.com", "Gym app", ktm(9, 10))
        mail.outbox.clear()
        Subscription.objects.update(mute_reminders=True)
        self.decide("cancelled", ktm(2, 11))
        self.assertEqual(mail.outbox, [])

    def test_cancelling_a_regular_subscription_sends_a_confirmation(self):
        self.client.force_login(self.user)
        self.regular(date(2026, 3, 20))
        self.decide("cancelled", ktm(2, 11))
        (message,) = mail.outbox
        self.assertEqual(
            message.subject, "Your Internet subscription is marked as cancelled (LeakGuard)"
        )
        self.assertIn("Friday 20 March", message.body)

    def test_not_sent_when_the_user_turned_reminders_off(self):
        self.change_settings(email_enabled=False)
        page = self.add("sita@example.com", "Gym app", ktm(9, 10))
        self.assertNotContains(page, "We emailed")
        self.run_worker(ktm(2, 10, 1))
        self.assertEqual(mail.outbox, [])


class TrialScheduleTests(ReminderTestCase):
    def test_7_day_trial_gets_three_reminders_at_the_send_time(self):
        self.trial(ktm(9, 10))
        self.assertEqual(
            self.times(),
            [
                (Type.TRIAL_3D, ktm(6, 8)),
                (Type.TRIAL_1D, ktm(8, 8)),
                (Type.TRIAL_DAY_OF, ktm(9, 8)),
            ],
        )

    def test_saving_twice_still_gives_three(self):
        trial = self.trial(ktm(9, 10))
        self.reschedule(trial)
        self.assertEqual(Reminder.objects.count(), 3)

    def test_the_same_end_in_another_time_zone_gives_no_duplicates(self):
        # The form gives Kathmandu time, the database gives UTC.
        self.trial(ktm(9, 10))
        self.reschedule(Subscription.objects.get())
        self.assertEqual(Reminder.objects.count(), 3)
        self.assertEqual(len(self.times()), 3)

    def test_2_day_trial_gets_two(self):
        self.trial(ktm(4, 10))
        self.assertEqual(
            self.times(), [(Type.TRIAL_1D, ktm(3, 8)), (Type.TRIAL_DAY_OF, ktm(4, 8))]
        )

    def test_trial_ending_in_20_hours_gets_only_the_final_one(self):
        # At 7:00 the 1-day reminder (today 8:00) is still ahead, but must not be made.
        for now in (ktm(2, 7), ktm(2, 10), ktm(2, 23)):
            with self.subTest(now=now):
                Subscription.objects.all().delete()
                end = now + timedelta(hours=20)
                self.trial(end, now=now)
                ((kind, remind_at),) = self.times()
                self.assertEqual(kind, Type.TRIAL_DAY_OF)
                self.assertTrue(now < remind_at < end)

    def test_final_reminder_is_two_hours_before_an_early_end(self):
        self.trial(ktm(9, 9))
        self.assertEqual(self.times()[-1], (Type.TRIAL_DAY_OF, ktm(9, 7)))

    def test_final_reminder_can_fall_on_the_evening_before(self):
        self.trial(ktm(9, 0, 30))
        self.assertEqual(self.times()[-1], (Type.TRIAL_DAY_OF, ktm(8, 22, 30)))

    def test_trial_ending_within_two_hours_gets_none(self):
        self.trial(NOW + timedelta(hours=1))
        self.assertEqual(self.times(), [])

    def test_only_the_types_switched_on_are_made(self):
        self.change_settings(trial_3d=False, trial_day_of=False)
        self.trial(ktm(9, 10))
        self.assertEqual(self.times(), [(Type.TRIAL_1D, ktm(8, 8))])

    def test_uses_the_users_send_time_and_time_zone(self):
        self.change_settings(send_time=time(20, 0), timezone="America/New_York")
        new_york = ZoneInfo("America/New_York")
        self.trial(datetime(2026, 3, 9, 22, 0, tzinfo=new_york))
        self.assertEqual(
            [moment for _, moment in self.times()],
            [datetime(2026, 3, day, 20, 0, tzinfo=new_york) for day in (6, 8, 9)],
        )


class ChangeScheduleTests(ReminderTestCase):
    def test_moving_the_end_moves_pending_and_keeps_sent(self):
        trial = self.trial(ktm(9, 10))
        Reminder.objects.filter(type=Type.TRIAL_3D).update(status=Status.SENT)
        self.reschedule(trial, now=ktm(7, 10), trial_end_at=ktm(19, 10))
        self.assertEqual([day for _, day in self.times()], [ktm(16, 8), ktm(18, 8), ktm(19, 8)])
        self.assertEqual(self.times(Status.SENT), [(Type.TRIAL_3D, ktm(6, 8))])
        self.assertEqual(len(self.times(Status.CANCELLED)), 2)

    def test_moving_the_end_away_and_back_brings_the_reminders_back(self):
        trial = self.trial(ktm(9, 10))
        self.reschedule(trial, trial_end_at=ktm(19, 10))
        self.reschedule(trial, trial_end_at=ktm(9, 10))
        self.assertEqual([day for _, day in self.times()], [ktm(6, 8), ktm(8, 8), ktm(9, 8)])

    def test_editing_something_else_keeps_a_reminder_that_is_already_due(self):
        trial = self.trial(ktm(9, 10))
        self.reschedule(trial, now=ktm(6, 8, 5), price=Decimal("15"))
        self.assertIn((Type.TRIAL_3D, ktm(6, 8)), self.times())

    def test_a_new_send_time_moves_pending_reminders(self):
        trial = self.trial(ktm(9, 10))
        self.change_settings(send_time=time(6, 30))
        self.reschedule(Subscription.objects.get(pk=trial.pk))
        self.assertEqual([m.hour for _, m in self.times()], [6, 6, 6])

    def test_every_decision_stops_pending_reminders(self):
        for state in ("cancelled", "kept", "ended"):
            with self.subTest(state=state):
                Subscription.objects.all().delete()
                with at(NOW):
                    mark_state(self.trial(ktm(9, 10)), state)
                # A kept trial is now a regular subscription with its own reminder.
                kept = [(Type.RENEWAL, ktm(6, 8))] if state == "kept" else []
                self.assertEqual(self.times(), kept)
                self.assertEqual(len(self.times(Status.CANCELLED)), 3)

    def test_cancel_pending_leaves_sent_reminders_alone(self):
        trial = self.trial(ktm(9, 10))
        Reminder.objects.filter(type=Type.TRIAL_3D).update(status=Status.SENT)
        cancel_pending(trial)
        self.assertEqual(len(self.times(Status.SENT)), 1)
        self.assertEqual(len(self.times(Status.CANCELLED)), 2)

    def test_muting_stops_reminders_and_unmuting_restores_them(self):
        trial = self.trial(ktm(9, 10))
        self.reschedule(trial, mute_reminders=True)
        self.assertEqual(self.times(), [])
        self.reschedule(trial, mute_reminders=False)
        self.assertEqual(len(self.times()), 3)

    def test_a_snooze_survives_an_edit_unless_the_end_moves(self):
        trial = self.trial(ktm(9, 10))
        Reminder.objects.create(
            subscription=trial,
            user=self.user,
            type=Type.SNOOZE,
            remind_at=ktm(7, 22),
            deadline_at=ktm(9, 10),
            dedupe_key="snooze",
        )
        self.reschedule(trial, price=Decimal("15"))
        self.assertIn((Type.SNOOZE, ktm(7, 22)), self.times())
        self.reschedule(trial, trial_end_at=ktm(19, 10))
        self.assertNotIn((Type.SNOOZE, ktm(7, 22)), self.times())


class RenewalScheduleTests(ReminderTestCase):
    def test_one_reminder_three_days_before_by_default(self):
        self.regular(date(2026, 3, 20))
        self.assertEqual(self.times(), [(Type.RENEWAL, ktm(17, 8))])

    def test_zero_days_means_no_reminder(self):
        self.change_settings(renewal_days=0)
        self.regular(date(2026, 3, 20))
        self.assertEqual(self.times(), [])

    def test_never_in_the_past(self):
        self.regular(date(2026, 3, 4))
        self.assertEqual(self.times(), [])


class WorkerTests(ReminderTestCase):
    def setUp(self):
        super().setUp()
        self.item = self.trial(ktm(9, 10))
        self.first = Reminder.objects.get(type=Type.TRIAL_3D)
        self.due = ktm(6, 8, 1)

    def refresh(self):
        self.first.refresh_from_db()
        return self.first

    def test_nothing_is_sent_early(self):
        count, _ = self.run_worker(ktm(6, 7, 59))
        self.assertEqual((count, mail.outbox), (0, []))

    def test_due_reminder_is_sent_once(self):
        count, lines = self.run_worker(self.due)
        self.run_worker(self.due)
        self.assertEqual((count, len(lines), len(mail.outbox)), (1, 1, 1))
        self.assertEqual(self.refresh().status, Status.SENT)
        self.assertEqual(self.first.sent_at, self.due)
        log = EmailLog.objects.get()
        self.assertEqual(
            (log.status, log.to_address, log.attempt_number, log.reminder),
            ("sent", "sita@example.com", 1, self.first),
        )

    def test_only_one_of_two_claims_succeeds(self):
        self.assertTrue(sending.claim(self.first.pk))
        self.assertFalse(sending.claim(self.first.pk))

    def test_past_deadline_is_missed_without_an_email(self):
        self.run_worker(ktm(9, 10))
        self.assertEqual(self.refresh().status, Status.MISSED)
        self.assertEqual(mail.outbox, [])

    def test_blocked_reminders_are_skipped_with_a_reason(self):
        cases = {
            "suspended": lambda: User.objects.update(is_suspended=True),
            "not active": lambda: User.objects.update(is_active=False),
            "turned off": lambda: self.change_settings(email_enabled=False),
            "muted": lambda: Subscription.objects.update(mute_reminders=True),
            "cancelled": lambda: Subscription.objects.update(state="cancelled"),
        }
        for reason, block in cases.items():
            with self.subTest(reason=reason):
                User.objects.update(is_suspended=False, is_active=True)
                self.change_settings(email_enabled=True)
                Subscription.objects.update(mute_reminders=False, state="active")
                Reminder.objects.filter(pk=self.first.pk).update(status=Status.PENDING)
                block()
                self.run_worker(self.due)
                self.assertEqual(self.refresh().status, Status.SKIPPED)
                self.assertIn(reason, self.first.last_error)
        self.assertEqual(mail.outbox, [])

    def test_failed_send_retries_after_20_then_60_seconds_then_fails(self):
        now = self.due
        with patch(SEND, side_effect=TimeoutError("no network")):
            for attempt, wait in [(1, 20), (2, 60)]:
                self.run_worker(now)
                self.assertEqual(self.refresh().status, Status.PENDING)
                self.assertEqual(self.first.attempts, attempt)
                self.assertEqual(self.first.next_attempt_at, now + timedelta(seconds=wait))
                self.run_worker(now + timedelta(seconds=wait - 1))  # too early
                self.assertEqual(self.refresh().attempts, attempt)
                now += timedelta(seconds=wait)
            self.run_worker(now)
        self.assertEqual((self.refresh().status, self.first.attempts), (Status.FAILED, 3))
        self.assertIn("no network", self.first.last_error)
        self.assertEqual(EmailLog.objects.filter(status="failed").count(), 3)

    def test_one_failure_does_not_stop_the_others(self):
        self.trial(ktm(9, 11), custom_name="Second")
        with patch(SEND, side_effect=[TimeoutError("no network"), 1]):
            count, _ = self.run_worker(self.due)
        self.assertEqual(count, 1)
        self.sleep.assert_called_once_with(1)

    def test_stuck_sending_goes_back_to_pending_after_10_minutes(self):
        with at(self.due):
            sending.claim(self.first.pk)
        self.run_worker(self.due + timedelta(minutes=9))
        self.assertEqual(self.refresh().status, Status.SENDING)
        self.run_worker(self.due + timedelta(minutes=10))
        self.assertEqual(self.refresh().status, Status.SENT)

    def test_rejected_login_stops_the_run_and_uses_up_no_attempt(self):
        self.trial(ktm(9, 11), custom_name="Second")
        error = SMTPAuthenticationError(535, b"Bad credentials")
        with patch(SEND, side_effect=error) as send:
            _, first_lines = self.run_worker(self.due)
            self.assertEqual(send.call_count, 1)
            _, second_lines = self.run_worker(self.due + timedelta(seconds=30))
        self.assertEqual((len(first_lines), len(second_lines)), (1, 0))
        self.assertEqual(EmailLog.objects.count(), 1)
        self.assertIn("Gmail rejected the login", WorkerHeartbeat.objects.get().last_error)
        self.assertEqual((self.refresh().status, self.first.attempts), (Status.PENDING, 0))

        self.run_worker(self.due + timedelta(seconds=60))
        self.assertEqual(self.refresh().status, Status.SENT)
        self.assertEqual(WorkerHeartbeat.objects.get().last_error, "")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_HOST_PASSWORD=""
    )
    def test_missing_gmail_settings_do_not_use_up_attempts(self):
        _, lines = self.run_worker(self.due)
        self.assertIn("EMAIL_HOST_PASSWORD", lines[0])
        self.assertEqual((self.refresh().status, self.first.attempts), (Status.PENDING, 0))

    def test_item_deleted_while_its_email_is_sending(self):
        with patch(SEND, side_effect=lambda: self.item.delete()):
            self.run_worker(self.due)
        self.assertFalse(Reminder.objects.exists())
        self.assertIsNone(EmailLog.objects.get().reminder)

    def test_account_deleted_while_its_email_is_sending(self):
        with patch(SEND, side_effect=lambda: self.user.delete()):
            self.run_worker(self.due)
        self.assertFalse(EmailLog.objects.exists())

    def test_heartbeat_is_one_row_that_updates(self):
        self.run_worker(NOW)
        self.run_worker(self.due)
        heartbeat = WorkerHeartbeat.objects.get()
        self.assertEqual((heartbeat.last_check_at, heartbeat.last_sent_count), (self.due, 1))

    def test_once_command_makes_one_pass(self):
        out = StringIO()
        with at(self.due):
            call_command("send_reminders", "--once", stdout=out)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(out.getvalue().splitlines()), 1)

    def test_loop_survives_a_crash_and_waits_30_seconds(self):
        out, err = StringIO(), StringIO()
        self.sleep.side_effect = [None, KeyboardInterrupt]
        with patch(
            "reminders.sending.send_due_reminders", side_effect=[RuntimeError("disk full"), 0]
        ) as run:
            call_command("send_reminders", stdout=out, stderr=err)
        self.assertEqual(run.call_count, 2)
        self.sleep.assert_called_with(30)
        self.assertIn("disk full", err.getvalue())


@override_settings(SITE_URL="http://localhost:8000")
class EmailContentTests(ReminderTestCase):
    def send(self, now):
        self.run_worker(now)
        return mail.outbox[-1]

    def test_trial_email_states_the_facts_first(self):
        trial = self.trial(ktm(9, 10), custom_name="Spotify")
        message = self.send(ktm(6, 8, 1))
        self.assertEqual(message.subject, "Your Spotify trial ends in 3 days (LeakGuard)")
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        for body in (message.body, html):
            self.assertIn("Your Spotify trial ends Monday 9 March at 10:00 AM.", body)
            self.assertIn("You will be charged $11.99/month unless you cancel.", body)
            self.assertIn(f"http://localhost:8000/subscriptions/{trial.pk}/", body)
            self.assertIn("http://localhost:8000/reminders/settings/", body)
            self.assertIn("http://localhost:8000/reminders/off/", body)
        self.assertNotIn("<style", html)

    def test_subject_counts_the_days_that_are_really_left(self):
        self.trial(ktm(9, 10))
        for now, words in [
            (ktm(6, 8, 1), "ends in 3 days"),
            (ktm(8, 8, 1), "ends tomorrow"),
            (ktm(9, 8, 1), "ends today"),
        ]:
            with self.subTest(words=words):
                self.assertIn(words, self.send(now).subject)

    def test_late_reminder_does_not_say_three_days(self):
        self.trial(ktm(9, 10))
        self.assertIn("ends in 2 days", self.send(ktm(7, 9)).subject)

    def test_renewal_email(self):
        self.regular(date(2026, 3, 20))
        message = self.send(ktm(17, 8, 1))
        self.assertEqual(
            message.subject, "Your Internet subscription renews in 3 days (LeakGuard)"
        )
        self.assertIn("Your Internet subscription renews Friday 20 March.", message.body)
        self.assertIn("Rs\xa01,500/month", message.body)

    def test_times_are_in_the_users_time_zone(self):
        self.change_settings(timezone="UTC")
        self.trial(ktm(9, 10))
        self.assertIn("Monday 9 March at 4:15 AM", self.send(ktm(6, 14)).body)

    def test_names_cannot_break_the_email(self):
        self.trial(ktm(9, 10), custom_name="<b>Tom & Co</b>\nBcc: x@example.com")
        message = self.send(ktm(6, 8, 1))
        self.assertNotIn("\n", message.subject)
        self.assertEqual(message.recipients(), ["sita@example.com"])
        self.assertIn("Tom & Co", message.body)
        self.assertNotIn("<b>Tom", message.alternatives[0][0])

    def test_separate_reminder_address_is_used(self):
        self.change_settings(reminder_email="other@example.com")
        self.trial(ktm(9, 10))
        self.assertEqual(self.send(ktm(6, 8, 1)).to, ["other@example.com"])


class SettingsTests(ReminderTestCase):
    url = "/reminders/settings/"

    def data(self, **changes):
        fields = {
            "email_enabled": "on",
            "trial_3d": "on",
            "trial_1d": "on",
            "trial_day_of": "on",
            "renewal_days": "3",
            "send_time": "08:00",
            "timezone": "Asia/Kathmandu",
            "reminder_email": "",
            **changes,
        }
        return {name: value for name, value in fields.items() if value is not None}

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def future_trial(self):
        now = timezone.now()
        return self.trial(now + timedelta(days=10), now=now)

    def test_sign_up_creates_settings_with_the_defaults(self):
        self.client.logout()
        self.client.post(
            "/accounts/signup/",
            {
                "email": "ram@example.com",
                "password1": "Himalaya-trek-42",
                "password2": "Himalaya-trek-42",
                "agree": "on",
            },
        )
        row = ReminderSettings.objects.get(user__email="ram@example.com")
        self.assertTrue(row.email_enabled and row.trial_3d and row.trial_1d and row.trial_day_of)
        self.assertEqual(
            (row.renewal_days, row.send_time, row.timezone), (3, time(8), "Asia/Kathmandu")
        )

    def test_accounts_without_settings_get_them_when_needed(self):
        self.assertEqual(settings_for(self.user), settings_for(self.user))
        self.assertEqual(ReminderSettings.objects.count(), 1)

    def test_login_is_required(self):
        self.client.logout()
        for url in (self.url, "/reminders/off/"):
            self.assertRedirects(self.client.get(url), f"/accounts/login/?next={url}")

    def test_saving_reschedules_active_items(self):
        self.future_trial()
        self.assertContains(self.client.get(self.url), "Save changes")
        data = self.data(send_time="06:30", trial_3d=None)
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual([(m.hour, m.minute) for _, m in self.times()], [(6, 30), (6, 30)])

    def test_bad_values_are_rejected(self):
        for field, value in [
            ("renewal_days", "5"),
            ("send_time", ""),
            ("timezone", "Mars/Base"),
            ("reminder_email", "nope"),
        ]:
            with self.subTest(field=field):
                response = self.client.post(self.url, self.data(**{field: value}))
                self.assertIn(field, response.context["form"].errors)

    def test_model_refuses_an_unknown_time_zone(self):
        with self.assertRaises(ValidationError):
            ReminderSettings(user=self.user, timezone="Mars/Base").full_clean()

    def test_turn_off_all_asks_first(self):
        settings_for(self.user)
        self.assertContains(self.client.get("/reminders/off/"), "Turn off all reminders?")
        self.assertTrue(ReminderSettings.objects.get().email_enabled)
        self.assertRedirects(self.client.post("/reminders/off/"), self.url)
        self.assertFalse(ReminderSettings.objects.get().email_enabled)

    def test_pages_use_the_users_time_zone(self):
        self.change_settings(timezone="UTC")
        trial = self.trial(datetime(2099, 3, 9, 4, 15, tzinfo=UTC), now=timezone.now())
        self.assertContains(self.client.get(f"/subscriptions/{trial.pk}/"), "4:15 AM")
        data = {
            "trial_end_at": "2099-03-09T06:00",
            "price": "5",
            "currency": "USD",
            "billing_cycle": "monthly",
            "custom_name": "Gym",
            "custom_category": "other",
        }
        self.client.post(f"/subscriptions/{trial.pk}/edit/", data)
        trial.refresh_from_db()
        self.assertEqual(trial.trial_end_at, datetime(2099, 3, 9, 6, 0, tzinfo=UTC))


class SubscriptionPageTests(ReminderTestCase):
    """The views from Phase 3 must keep the reminders up to date."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.end = timezone.localtime(timezone.now() + timedelta(days=10))

    def data(self, end=None):
        return {
            "trial_end_at": (end or self.end).strftime("%Y-%m-%dT%H:%M"),
            "price": "11.99",
            "currency": "USD",
            "billing_cycle": "monthly",
            "custom_name": "Gym app",
            "custom_category": "other",
        }

    def add(self):
        response = self.client.post(
            "/subscriptions/add/trial/?custom=Gym", self.data(), follow=True
        )
        return Subscription.objects.get(), response

    def scheduled(self):
        """The waiting reminders without the email that goes out at once."""
        return [row for row in self.times() if row[0] not in Reminder.NOTICES]

    def test_adding_a_trial_schedules_and_lists_the_reminders(self):
        _, response = self.add()
        self.assertEqual(len(self.scheduled()), 3)
        self.assertContains(response, "We will email sita@example.com on")
        for words in ("3 days before", "1 day before", "Final day"):
            self.assertContains(response, words)

    def test_editing_moves_them(self):
        trial, _ = self.add()
        before = self.scheduled()
        self.client.post(
            f"/subscriptions/{trial.pk}/edit/", self.data(self.end + timedelta(days=5))
        )
        after = self.scheduled()
        self.assertEqual([b[1] + timedelta(days=5) for b in before], [a[1] for a in after])

    def test_deciding_stops_them(self):
        trial, _ = self.add()
        self.client.post(f"/subscriptions/{trial.pk}/state/", {"state": "cancelled"})
        self.assertEqual(self.times(), [])

    def test_deleting_leaves_nothing_to_send(self):
        trial, _ = self.add()
        self.client.post(f"/subscriptions/{trial.pk}/delete/")
        self.assertEqual(self.times(), [])

    def test_mute_switch(self):
        trial, _ = self.add()
        url = f"/subscriptions/{trial.pk}/mute/"
        response = self.client.post(url, {"mute": "on"}, follow=True)
        self.assertContains(response, "Reminders for this trial are off.")
        self.assertEqual(self.times(), [])
        self.client.post(url, {"mute": "off"})
        self.assertEqual(len(self.scheduled()), 3)

    def test_another_user_cannot_mute(self):
        trial, _ = self.add()
        self.client.force_login(User.objects.create_user("ram@example.com", "pw"))
        response = self.client.post(f"/subscriptions/{trial.pk}/mute/", {"mute": "on"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(len(self.scheduled()), 3)

    def test_page_says_when_all_reminders_are_off(self):
        self.change_settings(email_enabled=False)
        _, response = self.add()
        self.assertContains(response, "All your reminders are off.")


class ReminderAdminTests(ReminderTestCase):
    def test_pages_open_and_do_not_reveal_names(self):
        self.trial(ktm(9, 10), custom_name="Secret club")
        self.run_worker(ktm(6, 8, 1))
        settings_row = settings_for(self.user)
        self.client.force_login(User.objects.create_superuser("admin@example.com", "pw"))
        for path in (
            "reminders/reminder/",
            f"reminders/reminder/{Reminder.objects.first().pk}/change/",
            "reminders/emaillog/",
            f"reminders/emaillog/{EmailLog.objects.first().pk}/change/",
            "reminders/workerheartbeat/",
            f"reminders/remindersettings/{settings_row.pk}/change/",
            f"accounts/user/{self.user.pk}/delete/",
        ):
            with self.subTest(path=path):
                response = self.client.get(f"/admin/{path}")
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "Secret club")

    def test_admin_can_still_delete_a_user(self):
        self.trial(ktm(9, 10))
        self.client.force_login(User.objects.create_superuser("admin@example.com", "pw"))
        self.client.post(f"/admin/accounts/user/{self.user.pk}/delete/", {"post": "yes"})
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())


class PlannedTests(ReminderTestCase):
    def test_key_has_the_subscription_type_and_deadline(self):
        trial = self.trial(ktm(9, 10))
        keys = {item.key for item in planned_reminders(trial, settings_for(self.user))}
        self.assertIn(f"{trial.pk}:trial_3d:2026-03-09T04:15:00+00:00", keys)
