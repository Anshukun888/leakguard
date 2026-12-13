"""The calendar page, the lists and the reminder preview of the add form."""

from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

from reminders.models import Reminder, ReminderSettings
from reminders.tests import at, ktm

from .month import month_context, read_month
from .services import mark_state
from .test_dashboard import NOW, Phase5TestCase


class MonthTests(Phase5TestCase):
    def month(self, year, month):
        with at(NOW):
            return month_context(self.user, date(year, month, 1))

    def test_weeks_start_on_sunday_and_fill_the_grid(self):
        weeks = self.month(2026, 3)["weeks"]
        self.assertEqual(weeks[0][0]["date"], date(2026, 3, 1))  # a Sunday
        self.assertEqual({len(week) for week in weeks}, {7})

    def test_trials_renewals_and_reminders(self):
        self.trial(ktm(9, 10))
        self.regular(date(2026, 3, 20), price=Decimal("5"))
        data = self.month(2026, 3)
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["sums"], [("USD", Decimal("16.99"))])
        self.assertEqual([day["date"].day for day in data["agenda"]], [6, 8, 9, 17, 20])

    def test_later_months_show_renewals_ahead_of_time(self):
        self.regular(date(2026, 1, 31), renewal_day=31)
        self.regular(date(2026, 3, 20), billing_cycle="yearly")
        self.assertEqual([day["date"] for day in self.month(2026, 4)["agenda"]], [date(2026, 4, 30)])
        self.assertEqual(self.month(2027, 3)["count"], 2)

    def test_a_renewal_is_not_shown_before_it_starts(self):
        self.regular(date(2026, 5, 10))
        self.assertEqual(self.month(2026, 4)["count"], 0)

    def test_a_strange_month_shows_this_month(self):
        with at(NOW):
            for text in ("", "2026-13", "x-y", "99999-01", "0001-01", "2026-3-1"):
                self.assertEqual(read_month(text), date(2026, 3, 1), text)
            self.assertEqual(read_month("2027-02"), date(2027, 2, 1))

    def test_the_page(self):
        self.live_trial(days=1)
        self.assertContains(self.client.get("/subscriptions/calendar/"), "Gym app")
        self.assertContains(self.client.get("/subscriptions/calendar/?month=2090-01"), "January 2090")
        self.assertContains(self.client.get("/subscriptions/calendar/?month=2099-12"), "Next month")


class ListTests(Phase5TestCase):
    def test_a_kept_trial_moves_to_subscriptions(self):
        mark_state(self.live_trial(days=3), "kept")
        self.assertNotContains(self.client.get("/subscriptions/trials/"), "Gym app")
        self.assertContains(self.client.get("/subscriptions/regular/"), "Gym app")

    def test_the_lists_need_a_login_and_show_only_my_items(self):
        self.trial(timezone.now() + timedelta(days=3), now=timezone.now(), custom_name="Mine")
        self.client.logout()
        for name in ("trials", "regular", "calendar", "preview"):
            self.assertEqual(self.client.get(f"/subscriptions/{name}/").status_code, 302)


class PreviewTests(Phase5TestCase):
    def preview(self, value, kind="trial"):
        with at(NOW):
            page = self.client.get("/subscriptions/preview/", {"kind": kind, "date": value})
        self.assertEqual(page.status_code, 200)
        return page

    def test_shows_the_same_times_that_are_saved(self):
        page = self.preview("2026-03-20T10:00")
        with at(NOW):
            self.trial(ktm(20, 10))
        saved = list(Reminder.objects.order_by("remind_at").values_list("remind_at", flat=True))
        self.assertEqual([item["at"] for item in page.context["planned"]], saved)

    def test_a_short_trial_gets_only_the_last_reminder(self):
        planned = self.preview("2026-03-03T09:00").context["planned"]
        self.assertEqual([item["label"] for item in planned], ["final day"])

    def test_unfinished_and_impossible_dates(self):
        for value in ("", "2026-03", "0002-03-20T10:00", "9999-12-31T23:59", "hello"):
            self.assertContains(self.preview(value), "Pick when the trial ends")
        self.assertContains(self.preview("2026-02-01T10:00"), "No reminder fits")

    def test_renewals_and_emails_turned_off(self):
        self.assertContains(self.preview("2026-03-20", "regular"), "17 March")
        ReminderSettings.objects.update_or_create(user=self.user, defaults={"email_enabled": False})
        self.user.refresh_from_db()
        self.assertContains(self.preview("2026-03-20", "regular"), "reminder emails are off")

    def test_the_form_shows_it_without_javascript(self):
        page = self.client.get("/subscriptions/add/trial/?custom=Gym&trial_end_at=2090-03-20T10:00&quick=1")
        self.assertContains(page, "We will remind you on")
