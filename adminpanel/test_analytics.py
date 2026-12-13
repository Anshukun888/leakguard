"""The numbers on the analytics page, and the command that fills it for the demo."""

import csv
from datetime import date, datetime, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from guides.models import Category, Service
from reminders.models import EmailLog, Reminder, WorkerHeartbeat
from reminders.sending import send_due_reminders
from subscriptions.models import Subscription
from subscriptions.services import mark_state

from . import analytics
from .demo_history import DOMAIN
from .models import LoginDay

KATHMANDU = ZoneInfo("Asia/Kathmandu")
NOW = datetime(2026, 3, 11, 12, 0, tzinfo=KATHMANDU)  # a Wednesday


def ktm(*when):
    return datetime(*when, tzinfo=KATHMANDU)


class AnalyticsTestCase(TestCase):
    def setUp(self):
        clock = patch("django.utils.timezone.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.staff = User.objects.create_superuser("admin@example.com", "pw")
        self.user = self.person("sita@example.com", ktm(2025, 1, 1))

    def person(self, email, joined):
        user = User.objects.create_user(email, "pw")
        User.objects.filter(pk=user.pk).update(created_at=joined)
        return user

    def trial(self, added, ends, **fields):
        if "service" not in fields:
            fields = {"custom_name": "Gym", "custom_category": "other", **fields}
        trial = Subscription.objects.create(
            **{"user": self.user, "kind": "trial", "price": 10, "trial_end_at": ends, **fields}
        )
        Subscription.objects.filter(pk=trial.pk).update(created_at=added)
        return trial

    def cancelled(self, ends):
        return self.trial(ends, ends, state="cancelled", cancelled_at=ends - timedelta(hours=1))

    def kept(self, ends):
        return self.trial(
            ends, ends, state="kept", kind="regular", next_charge_date=date(2026, 4, 1)
        )

    def reminder(self, trial, when, status="sent", kind="trial_1d"):
        return Reminder.objects.create(
            subscription=trial, user=trial.user, type=kind, status=status, remind_at=when,
            sent_at=when if status == "sent" else None, deadline_at=trial.trial_end_at,
            dedupe_key=f"t{Reminder.objects.count()}",
        )

    def numbers(self, **period):
        groups = analytics.summary(analytics.choose_period(**period))
        return {row["label"]: (row["value"], row["change"]) for _, rows in groups for row in rows}

    def charts(self, **period):
        page = analytics.page_numbers(analytics.choose_period(**period))
        return {item["script_id"]: item for item in [page["outcomes"], *page["charts"]]}


class PeriodTests(AnalyticsTestCase):
    def test_twelve_weeks_start_on_sunday(self):
        starts = analytics.bucket_starts(analytics.choose_period())
        self.assertEqual((len(starts), starts[0], starts[-1]), (12, date(2025, 12, 21), date(2026, 3, 8)))
        self.assertEqual({day.strftime("%a") for day in starts}, {"Sun"})

    def test_twelve_months_across_the_new_year(self):
        starts = analytics.bucket_starts(analytics.choose_period(monthly=True))
        self.assertEqual((len(starts), starts[0], starts[-1]), (12, date(2025, 4, 1), date(2026, 3, 1)))

    def test_the_days_before_have_the_same_length(self):
        days = analytics.Days(date(2026, 3, 5), date(2026, 3, 11))
        self.assertEqual(days.before(), (date(2026, 2, 26), date(2026, 3, 4)))


class BoundaryTests(AnalyticsTestCase):
    """Kathmandu is 5:45 ahead of UTC, so counting in UTC would give other answers."""

    def counts(self, key, **period):
        return {row[0]: row[1] for row in self.charts(**period)[key]["rows"] if row[1]}

    def test_week_changes_at_midnight_between_saturday_and_sunday(self):
        self.trial(ktm(2026, 3, 7, 23, 59), ktm(2026, 4, 1))
        self.trial(ktm(2026, 3, 8, 0, 0), ktm(2026, 4, 1))
        self.trial(ktm(2026, 3, 8, 0, 1), ktm(2026, 4, 1))
        self.assertEqual(self.counts("chart-trials"), {"1 Mar": 1, "8 Mar": 2})

    def test_month_changes_at_midnight(self):
        self.person("a@example.com", ktm(2026, 2, 28, 23, 59))
        self.person("b@example.com", ktm(2026, 3, 1, 0, 1))
        self.assertEqual(self.counts("chart-users", monthly=True), {"Feb 2026": 1, "Mar 2026": 1})

    def test_nothing_before_the_first_week_or_after_the_last_day(self):
        self.trial(ktm(2025, 12, 20, 23, 59), ktm(2026, 4, 1))
        self.trial(ktm(2025, 12, 21, 0, 0), ktm(2026, 4, 1))
        self.assertEqual(self.counts("chart-trials"), {"21 Dec": 1})

    def test_chosen_dates_include_both_days(self):
        for when in (ktm(2026, 2, 1, 23, 59), ktm(2026, 2, 2), ktm(2026, 2, 3, 23, 59), ktm(2026, 2, 4)):
            self.trial(when, ktm(2026, 4, 1))
        dates = {"start": date(2026, 2, 2), "end": date(2026, 2, 3)}
        self.assertEqual(self.numbers(**dates)["Trials added"], ("2", "+100% vs the 2 days before"))
        self.assertEqual(self.counts("chart-trials", **dates), {"1 Feb": 2})

    def test_the_admins_own_time_zone_changes_nothing(self):
        self.trial(ktm(2026, 3, 8, 0, 1), ktm(2026, 4, 1))
        with timezone.override(ZoneInfo("America/New_York")):
            self.assertEqual(self.counts("chart-trials"), {"8 Mar": 1})


class NumberTests(AnalyticsTestCase):
    def test_an_empty_site_divides_nothing_by_zero(self):
        numbers = self.numbers()
        self.assertEqual(numbers["Cancelled before charge"], ("No trial ended", "Nothing to compare"))
        self.assertEqual(numbers["Delivery rate"], ("Nothing sent", "Nothing to compare"))
        self.assertEqual(numbers["Trials added"], ("0", "No change vs the week before"))
        self.assertTrue(all(chart["is_empty"] for chart in self.charts().values()))

    def test_users_without_the_admins(self):
        self.person("new@example.com", ktm(2026, 3, 10))
        self.person("older@example.com", ktm(2026, 3, 2))
        for user, day in ((self.user, 10), (self.user, 11), (self.staff, 10), (self.user, 2)):
            LoginDay.objects.create(user=user, day=date(2026, 3, day))
        numbers = self.numbers()
        self.assertEqual(numbers["New users"], ("1", "No change vs the week before"))
        self.assertEqual(numbers["Total users"], ("3", "+50% vs the week before"))
        self.assertEqual(numbers["Active users"], ("1", "No change vs the week before"))
        users = self.charts()["chart-users"]
        self.assertEqual(users["rows"][0], ("21 Dec", 0, "1"))  # joined before the first week
        self.assertEqual(users["rows"][-1], ("8 Mar", 1, "3"))

    def test_outcomes_add_up(self):
        this_week, last_week = ktm(2026, 3, 9, 10), ktm(2026, 3, 2, 10)
        for _ in range(2):
            self.cancelled(this_week)
        self.kept(this_week)
        self.trial(this_week, this_week, state="ended")
        self.trial(last_week, last_week)  # nobody opened the site, so it is still "active"
        self.cancelled(last_week)
        numbers = self.numbers()
        self.assertEqual(
            numbers["Cancelled before charge"], ("2 (50%)", "No change vs the week before")
        )
        self.assertEqual(numbers["Kept on purpose"], ("1 (25%)", "+25 points vs the week before"))
        self.assertEqual(
            numbers["Ended with no decision"], ("1 (25%)", "-25 points vs the week before")
        )
        rows = self.charts()["chart-outcomes"]["rows"]
        self.assertEqual(rows[-2:], [("1 Mar", 1, 0, 1), ("8 Mar", 2, 1, 1)])

    def test_outcomes_after_the_buttons_on_the_site(self):
        soon = NOW + timedelta(hours=2)
        kept, cancelled, late = (self.trial(NOW, soon) for _ in range(3))
        mark_state(kept, "kept")
        mark_state(cancelled, "cancelled")
        self.assertEqual(self.numbers()["Kept on purpose"][0], "No trial ended")
        with patch("django.utils.timezone.now", return_value=soon + timedelta(hours=1)):
            mark_state(late, "cancelled")  # after the charge
            numbers = self.numbers()
        self.assertEqual(numbers["Cancelled before charge"][0], "1 (33%)")
        self.assertEqual(numbers["Kept on purpose"][0], "1 (33%)")
        self.assertEqual(numbers["Ended with no decision"][0], "1 (33%)")

    def test_reminders_and_delivery_rate(self):
        trial = self.trial(ktm(2026, 3, 9), ktm(2026, 3, 20))
        for _ in range(3):
            self.reminder(trial, ktm(2026, 3, 10))
        self.reminder(trial, ktm(2026, 3, 10), status="failed")
        self.reminder(trial, ktm(2026, 3, 10), kind="trial_added")  # only confirms a click
        self.reminder(trial, ktm(2026, 3, 10), status="pending")
        numbers = self.numbers()
        self.assertEqual(numbers["Reminders sent"][0], "3")
        self.assertEqual(numbers["Delivery rate"][0], "75%")
        self.assertEqual(numbers["Failed reminders"], ("1", "Up from 0 vs the week before"))
        self.assertEqual(self.charts()["chart-reminders"]["rows"][-1], ("8 Mar", 3, 1, "75%"))

    def test_services_and_categories(self):
        entertainment = Category.objects.get(slug="entertainment")
        for number in range(12):
            service = Service.objects.create(
                name=f"App {number:02}", slug=f"app-{number}", category=entertainment,
                brand_color="#000000",
            )
            self.trial(ktm(2026, 3, 9), ktm(2026, 4, 1), service=service)
        self.trial(ktm(2026, 3, 9), ktm(2026, 4, 1), service=service)
        self.trial(ktm(2026, 3, 9), ktm(2026, 4, 1), custom_name="Secret", custom_category="work")
        for category in ("other", ""):  # no category is shown as Other
            self.trial(ktm(2026, 3, 9), ktm(2026, 4, 1), custom_category=category)
        charts = self.charts()
        services = charts["chart-services"]["rows"]
        self.assertEqual((len(services), services[0]), (10, ("App 11", 2)))
        self.assertNotIn("Secret", str(charts))
        self.assertEqual(
            charts["chart-categories"]["rows"], [("Entertainment", 13), ("Other", 2), ("Work", 1)]
        )

    def test_money_counts_each_warned_trial_once_per_currency(self):
        first = self.trial(ktm(2026, 3, 1), ktm(2026, 3, 20), price="11.99")
        second = self.trial(ktm(2026, 3, 1), ktm(2026, 3, 20), price="8.01")
        rupees = self.trial(ktm(2026, 3, 1), ktm(2026, 3, 20), price="650", currency="NPR")
        not_warned = self.trial(ktm(2026, 3, 1), ktm(2026, 3, 20), price="99")
        for trial in (first, first, second, rupees):
            self.reminder(trial, ktm(2026, 3, 10))
        self.reminder(not_warned, ktm(2026, 3, 10), status="failed")
        self.reminder(not_warned, ktm(2026, 3, 10), kind="trial_added")
        money = analytics.money_warned_about(analytics.choose_period().charts)
        self.assertEqual([(row["text"], row["trials"]) for row in money], [("$20.00", 2), ("Rs\xa0650", 1)])


class AnalyticsPageTests(AnalyticsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def test_a_login_is_remembered_once_a_day(self):
        for _ in range(2):
            self.client.force_login(self.user)
        self.assertEqual(LoginDay.objects.filter(user=self.user, day=date(2026, 3, 11)).count(), 1)

    def test_empty_page(self):
        page = self.client.get("/manage/")
        self.assertContains(page, "No activity in this period yet.", count=7)
        self.assertNotContains(page, "<canvas")

    def test_wrong_dates_are_explained(self):
        for start, end, text in [
            ("2026-03-05", "2026-03-01", "Pick an end date on or after the start date."),
            ("2026-03-05", "", "Pick both dates."),
            ("2026-03-05", "2026-03-12", "Pick today or an earlier date."),
            ("2020-01-01", "2026-03-01", "Pick at most 2 years."),
            ("nonsense", "2026-03-01", "Enter a valid date."),
            ("0001-01-01", "0001-01-02", "Pick a date after 1999."),
        ]:
            with self.subTest(start=start, end=end):
                page = self.client.get("/manage/", {"start": start, "end": end})
                self.assertContains(page, text)
                export = self.client.get("/manage/export/", {"start": start, "end": end})
                self.assertEqual(export.status_code, 200)

    def test_weekly_and_monthly_keep_the_dates(self):
        page = self.client.get("/manage/", {"start": "2026-02-02", "end": "2026-02-03"})
        self.assertContains(page, "?view=monthly&amp;start=2026-02-02&amp;end=2026-02-03")

    def test_csv_has_the_numbers_of_the_page(self):
        trial = self.cancelled(ktm(2026, 3, 9, 10))
        self.reminder(trial, ktm(2026, 3, 9, 8))
        self.kept(ktm(2026, 2, 9, 10))
        for query in ({}, {"view": "monthly"}, {"start": "2026-02-01", "end": "2026-03-10"}):
            with self.subTest(query=query):
                page = self.client.get("/manage/", query)
                export = self.client.get("/manage/export/", query)
                self.assertIn("leakguard-analytics.csv", export["Content-Disposition"])
                rows = list(csv.reader(StringIO(export.content.decode("utf-8-sig"))))
                for _, numbers in page.context["summary"]:
                    for number in numbers:
                        self.assertContains(page, number["value"])
                        self.assertIn([number["label"], number["value"]], [row[:2] for row in rows])
                for chart in [page.context["outcomes"], *page.context["charts"]]:
                    for row in chart["rows"]:
                        self.assertIn([str(value) for value in row], rows)
                for row in page.context["money"]:
                    self.assertIn([row["currency"], f"{row['total']:.2f}", str(row["trials"])], rows)
                cells = [cell for row in rows for cell in row]
                self.assertFalse([cell for cell in cells if cell.startswith(("+", "-", "="))])


class SeedAnalyticsTests(TestCase):
    def seed(self, *options):
        out = StringIO()
        call_command("seed_analytics", *options, stdout=out)
        return out.getvalue()

    def test_a_year_of_marked_people_with_every_outcome(self):
        real = User.objects.create_user("sita@example.com", "pw")
        self.seed()
        demo = User.objects.filter(email__endswith=f"@{DOMAIN}")
        self.assertEqual(demo.count(), 60)
        self.assertFalse(any(user.has_usable_password() or user.is_staff for user in demo))
        page = analytics.page_numbers(analytics.choose_period(monthly=True))
        totals = [sum(numbers) for numbers in list(zip(*page["outcomes"]["rows"], strict=True))[1:]]
        self.assertTrue(all(total > 10 for total in totals), totals)
        self.assertFalse(any(chart["is_empty"] for chart in page["charts"]))
        self.assertTrue(page["money"])
        for trial in Subscription.objects.all():
            trial.full_clean()

        people, trials = demo.count(), Subscription.objects.count()
        self.seed()  # again: replaces the old ones
        self.assertEqual((demo.count(), Subscription.objects.count()), (people, trials))

        self.assertIn("Deleted 60 demo users", self.seed("--clear"))
        self.assertEqual(list(User.objects.all()), [real])
        self.assertFalse(Subscription.objects.exists() or EmailLog.objects.exists())

    def test_the_worker_never_emails_these_people(self):
        self.seed()
        self.assertFalse(Reminder.objects.filter(status="pending").exists())
        later = timezone.now() + timedelta(days=40)  # every kept item has renewed by then
        with patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(send_due_reminders(lambda line: None), 0)
        self.assertFalse(Reminder.objects.filter(status="pending").exists())
        failed = Reminder.objects.filter(status="failed")
        self.assertTrue(failed.exists())
        self.assertFalse(failed.filter(deadline_at__gt=timezone.now()).exists())

    def test_the_page_needs_few_queries(self):
        self.seed()
        admin = User.objects.create_superuser("admin@example.com", "pw")
        self.client.force_login(admin)
        WorkerHeartbeat.load()  # made once, the first time it is read
        with self.assertNumQueries(26):
            self.client.get("/manage/?view=monthly")
