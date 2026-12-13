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
        numbers = analytics.Comparison(analytics.choose_period(**period))
        return {label: (value, change) for label, value, change in analytics.summary(numbers)}

    def charts(self, **period):
        return analytics.time_charts(analytics.choose_period(**period))

    def starts(self, **period):
        period = analytics.choose_period(**period)
        return analytics.bucket_starts(period.charts, period.unit)


class PeriodTests(AnalyticsTestCase):
    def test_twelve_weeks_start_on_sunday(self):
        starts = self.starts()
        self.assertEqual((len(starts), starts[0], starts[-1]), (12, date(2025, 12, 21), date(2026, 3, 8)))
        self.assertEqual({day.strftime("%a") for day in starts}, {"Sun"})

    def test_twelve_months_across_the_new_year(self):
        starts = self.starts(monthly=True)
        self.assertEqual((len(starts), starts[0], starts[-1]), (12, date(2025, 4, 1), date(2026, 3, 1)))

    def test_the_four_ranges(self):
        for chosen, first, sparks, bars in [
            ("today", date(2026, 3, 11), 7, 12),
            ("7d", date(2026, 3, 5), 7, 12),
            ("30d", date(2026, 2, 10), 30, 12),
            ("12m", date(2025, 3, 12), 12, 52),
        ]:
            with self.subTest(chosen=chosen):
                period = analytics.choose_period(chosen=chosen)
                self.assertEqual(period.numbers, (first, date(2026, 3, 11)))
                self.assertEqual(len(self.starts(chosen=chosen)), bars)
                points = analytics.bucket_starts(period.sparks, period.spark_unit)
                self.assertEqual(len(points), sparks)

    def test_the_days_before_have_the_same_length(self):
        days = analytics.Days(date(2026, 3, 5), date(2026, 3, 11))
        self.assertEqual(days.before(), (date(2026, 2, 26), date(2026, 3, 4)))


class BoundaryTests(AnalyticsTestCase):
    """Kathmandu is 5:45 ahead of UTC, so counting in UTC would give other answers."""

    def counts(self, key, **period):
        if key == "trials":
            rows = analytics.trials_added(analytics.choose_period(**period))
        else:
            rows = self.charts(**period)[key]["rows"]
        return {row[0]: row[1] for row in rows if row[1]}

    def test_week_changes_at_midnight_between_saturday_and_sunday(self):
        self.trial(ktm(2026, 3, 7, 23, 59), ktm(2026, 4, 1))
        self.trial(ktm(2026, 3, 8, 0, 0), ktm(2026, 4, 1))
        self.trial(ktm(2026, 3, 8, 0, 1), ktm(2026, 4, 1))
        self.assertEqual(self.counts("trials"), {"1 Mar": 1, "8 Mar": 2})

    def test_month_changes_at_midnight(self):
        self.person("a@example.com", ktm(2026, 2, 28, 23, 59))
        self.person("b@example.com", ktm(2026, 3, 1, 0, 1))
        self.assertEqual(self.counts("users", monthly=True), {"Feb 2026": 1, "Mar 2026": 1})

    def test_nothing_before_the_first_week_or_after_the_last_day(self):
        self.trial(ktm(2025, 12, 20, 23, 59), ktm(2026, 4, 1))
        self.trial(ktm(2025, 12, 21, 0, 0), ktm(2026, 4, 1))
        self.assertEqual(self.counts("trials"), {"21 Dec": 1})

    def test_chosen_dates_include_both_days(self):
        for when in (ktm(2026, 2, 1, 23, 59), ktm(2026, 2, 2), ktm(2026, 2, 3, 23, 59), ktm(2026, 2, 4)):
            self.trial(when, ktm(2026, 4, 1))
        dates = {"start": date(2026, 2, 2), "end": date(2026, 2, 3)}
        self.assertEqual(self.numbers(**dates)["Trials added"], ("2", "+100% vs previous 2 days"))
        self.assertEqual(self.counts("trials", **dates), {"1 Feb": 2})

    def test_the_admins_own_time_zone_changes_nothing(self):
        self.trial(ktm(2026, 3, 8, 0, 1), ktm(2026, 4, 1))
        with timezone.override(ZoneInfo("America/New_York")):
            self.assertEqual(self.counts("trials"), {"8 Mar": 1})


class NumberTests(AnalyticsTestCase):
    def test_an_empty_site_divides_nothing_by_zero(self):
        numbers = self.numbers()
        self.assertEqual(numbers["Cancelled before charge"], ("No trial ended", "Nothing to compare"))
        self.assertEqual(numbers["Delivery rate"], ("Nothing sent", "Nothing to compare"))
        self.assertEqual(numbers["Trials added"], ("0", "No change vs previous 7 days"))
        self.assertTrue(all(chart["is_empty"] for chart in self.charts().values()))

    def test_users_without_the_admins(self):
        self.person("new@example.com", ktm(2026, 3, 10))
        self.person("older@example.com", ktm(2026, 3, 2))
        for user, day in ((self.user, 10), (self.user, 11), (self.staff, 10), (self.user, 2)):
            LoginDay.objects.create(user=user, day=date(2026, 3, day))
        numbers = self.numbers()
        self.assertEqual(numbers["New users"], ("1", "No change vs previous 7 days"))
        self.assertEqual(numbers["Total users"], ("3", "+50% vs previous 7 days"))
        self.assertEqual(numbers["Active users"], ("1", "No change vs previous 7 days"))
        users = self.charts()["users"]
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
            numbers["Cancelled before charge"], ("2 (50%)", "No change vs previous 7 days")
        )
        self.assertEqual(numbers["Kept on purpose"], ("1 (25%)", "+25 points vs previous 7 days"))
        self.assertEqual(
            numbers["Ended with no decision"], ("1 (25%)", "-25 points vs previous 7 days")
        )
        rows = self.charts()["outcomes"]["rows"]
        self.assertEqual(rows[-2:], [("1 Mar", 1, 0, 1, "50%"), ("8 Mar", 2, 1, 1, "50%")])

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
        self.assertEqual(numbers["Failed reminders"], ("1", "Up from 0 vs previous 7 days"))
        self.assertEqual(self.charts()["reminders"]["rows"][-1], ("8 Mar", 3, 1, "75%"))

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
        days = analytics.choose_period().numbers
        services = analytics.top_services(days)
        self.assertEqual((len(services), services[0]["service"].name), (8, "App 11"))
        self.assertEqual([services[0][key] for key in ("trials", "share")], [2, 100])
        categories = analytics.trials_by_category(days)
        self.assertEqual(categories, [("Entertainment", 13), ("Other", 2), ("Work", 1)])

    def test_small_categories_are_one_part_of_the_donut(self):
        rows = [("A", 50), ("B", 20), ("Other", 10), ("C", 10), ("D", 5), ("E", 5)]
        donut = analytics.category_parts(rows)
        parts = [(part["name"], part["amount"]) for part in donut["parts"]]
        self.assertEqual(parts, [("A", 50), ("B", 20), ("C", 10), ("D", 5), ("Other", 15)])
        self.assertEqual(sum(part["percent"] for part in donut["parts"]), 100)
        self.assertEqual(analytics.category_parts([])["parts"], [])

    def test_tiles_say_if_a_change_is_good(self):
        self.person("new@example.com", ktm(2026, 3, 10))
        trial = self.cancelled(ktm(2026, 3, 9, 10))
        self.trial(ktm(2026, 3, 2, 10), ktm(2026, 3, 2, 10))  # last week: forgotten
        self.reminder(trial, ktm(2026, 3, 9), status="failed")
        period = analytics.choose_period()
        tiles = {tile["label"]: tile for tile in analytics.tiles(analytics.Comparison(period))}

        def shown(label):
            return [tiles[label][key] for key in ("value", "change", "arrow", "status")]

        self.assertEqual(shown("New users"), ["1", "Up from 0", "arrow-up", "safe"])
        self.assertEqual(shown("Cancelled before charge"), ["100%", "100 pts", "arrow-up", "safe"])
        self.assertEqual(shown("Failed reminders"), ["1", "Up from 0", "arrow-up", "due"])
        self.assertEqual(shown("Active users"), ["0", "No change", "", "quiet"])
        self.assertEqual(shown("Reminder delivery"), ["0%", "", "", "quiet"])
        self.assertEqual(tiles["New users"]["spark"], [0, 0, 0, 0, 0, 1, 0])
        self.assertEqual(tiles["Cancelled before charge"]["spark"], [100])  # no other day has a rate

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
        months = analytics.money_by_month(date(2026, 3, 11))
        self.assertEqual(len(months["USD"]), 12)
        self.assertEqual(
            months["USD"][-1], {"label": "Mar 2026", "text": "$20.00", "share": 100}
        )
        self.assertEqual(months["NPR"][0]["share"], 0)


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
        self.assertContains(page, "No activity in this period yet.", count=3)
        self.assertContains(page, "No trials were added in this period.", count=2)
        self.assertContains(page, "No reminders went out in this period.")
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

    def test_the_ranges_keep_weekly_or_monthly(self):
        page = self.client.get("/manage/", {"view": "monthly", "range": "30d"})
        self.assertContains(page, 'href="/manage/?range=12m&amp;view=monthly"')
        self.assertContains(page, 'href="/manage/?view=weekly&amp;range=30d"')
        self.assertContains(page, "vs previous 30 days")
        self.assertEqual(self.client.get("/manage/", {"range": "nonsense"}).status_code, 200)

    def test_another_period_without_the_rest_of_the_page(self):
        self.cancelled(ktm(2026, 3, 9, 10))
        answer = self.client.get("/manage/data/", {"range": "30d", "view": "monthly"}).json()
        self.assertEqual(set(answer["parts"]), {"range", "controls", "numbers"})
        self.assertIn('id="chart-outcomes"', answer["parts"]["numbers"])
        self.assertIn("10 Feb 2026 to 11 Mar 2026", answer["parts"]["controls"])
        self.assertNotIn("<html", "".join(answer["parts"].values()))
        wrong = self.client.get("/manage/data/", {"start": "2026-03-05", "end": ""}).json()
        self.assertIn("Pick both dates.", wrong["parts"]["controls"])

    def test_the_worker_pill_is_live(self):
        self.assertEqual(
            self.client.get("/manage/worker/").json(), {"running": False, "pill": "Worker stopped"}
        )
        WorkerHeartbeat.objects.update(last_check_at=NOW - timedelta(seconds=3))
        pill = self.client.get("/manage/worker/").json()["pill"]
        self.assertEqual(pill, "Worker running · last check 3 s ago")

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
                values = [value for row in rows for value in row[:2]]
                for tile in page.context["tiles"]:
                    self.assertContains(page, tile["value"])
                    self.assertTrue(
                        tile["value"] in ("–", *values) or any(tile["value"] in v for v in values)
                    )
                for chart in page.context["charts"].values():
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
        columns = list(zip(*page["charts"]["outcomes"]["rows"], strict=True))
        totals = [sum(numbers) for numbers in columns[1:4]]
        self.assertTrue(all(total > 10 for total in totals), totals)
        self.assertFalse(any(chart["is_empty"] for chart in page["charts"].values()))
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
        with self.assertNumQueries(40):
            self.client.get("/manage/?view=monthly")
