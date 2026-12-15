"""Phase 5: lifecycle, Quick Add, calendar, cancel guide and dashboard."""

import time as clock
from datetime import date, datetime, timedelta
from decimal import Decimal

import icalendar
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from guides.models import CancelGuide, Category, Service
from guides.services import seed_services
from reminders import sending
from reminders.models import Reminder, ReminderSettings
from reminders.services import schedule_reminders
from reminders.tests import KATHMANDU, NOW, at, ktm

from .dashboard import dashboard_context
from .ics import build_ics
from .lifecycle import catch_up, catch_up_renewals, next_renewal, snooze
from .models import Subscription
from .quick_add import parse_line
from .services import mark_state

User = get_user_model()
State = Subscription.State
PENDING = Reminder.Status.PENDING


def make_item(user, now=NOW, **extra):
    fields = {"custom_name": "Gym app", "price": Decimal("11.99"), **extra}
    fields.setdefault("kind", "trial")
    with at(now):
        item = Subscription.objects.create(user=user, **fields)
        schedule_reminders(item)
    return item


class Phase5TestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sita@example.com", "pw")
        self.client.force_login(self.user)

    def trial(self, end, **extra):
        return make_item(self.user, trial_end_at=end, **extra)

    def regular(self, charge_date, **extra):
        fields = {"custom_name": "Internet", **extra}
        return make_item(self.user, kind="regular", next_charge_date=charge_date, **fields)

    def live_trial(self, **delta):
        """A trial that is right for the real clock, for tests that open pages."""
        now = timezone.now()
        return self.trial(now + timedelta(**delta), now=now)

    def pending(self):
        rows = Reminder.objects.filter(status=PENDING)
        return [(r.type, timezone.localtime(r.remind_at, KATHMANDU)) for r in rows]


class RenewalDateTests(Phase5TestCase):
    def test_next_renewal_keeps_the_day_of_the_month(self):
        cases = [
            # (date, cycle, day, today, expected)
            (date(2026, 1, 15), "monthly", 15, date(2026, 1, 16), date(2026, 2, 15)),
            (date(2026, 1, 31), "monthly", 31, date(2026, 2, 1), date(2026, 2, 28)),
            (date(2026, 2, 28), "monthly", 31, date(2026, 3, 1), date(2026, 3, 31)),
            (date(2026, 1, 15), "monthly", 15, date(2026, 6, 1), date(2026, 6, 15)),
            (date(2025, 12, 5), "monthly", 5, date(2025, 12, 6), date(2026, 1, 5)),
            (date(2024, 2, 29), "yearly", 29, date(2024, 3, 1), date(2025, 2, 28)),
            (date(2026, 1, 15), "monthly", 15, date(2026, 1, 15), date(2026, 1, 15)),
        ]
        for start, cycle, day, today, expected in cases:
            with self.subTest(start=start, today=today):
                self.assertEqual(next_renewal(start, cycle, day, today), expected)

    def test_a_passed_renewal_moves_on_and_gets_a_new_reminder(self):
        item = self.regular(date(2026, 3, 10))
        with at(ktm(10, 23)):
            catch_up_renewals()
        item.refresh_from_db()
        self.assertEqual(item.next_charge_date, date(2026, 3, 10))  # still that day
        with at(ktm(11, 1)):
            catch_up_renewals()
        item.refresh_from_db()
        self.assertEqual(item.next_charge_date, date(2026, 4, 10))
        self.assertEqual(
            self.pending(), [("renewal", datetime(2026, 4, 7, 8, 0, tzinfo=KATHMANDU))]
        )

    def test_the_worker_moves_renewals_on_without_a_visit(self):
        item = self.regular(date(2026, 3, 10))
        with at(ktm(11, 1)):
            sending.send_due_reminders(lambda line: None)
        item.refresh_from_db()
        self.assertEqual(item.next_charge_date, date(2026, 4, 10))

    def test_cancelled_subscriptions_do_not_move(self):
        item = self.regular(date(2026, 3, 10), state="cancelled")
        with at(ktm(20)):
            catch_up_renewals()
        item.refresh_from_db()
        self.assertEqual(item.next_charge_date, date(2026, 3, 10))

    def test_the_form_remembers_the_day_of_the_month(self):
        item = self.regular(timezone.localdate() + timedelta(days=5))
        data = {
            "custom_name": "Internet",
            "custom_category": "other",
            "price": "5",
            "currency": "USD",
            "billing_cycle": "monthly",
            "next_charge_date": "2099-01-31",
        }
        self.client.post(f"/subscriptions/{item.pk}/edit/", data)
        item.refresh_from_db()
        self.assertEqual(item.renewal_day, 31)


class EndedTrialTests(Phase5TestCase):
    def test_a_passed_trial_ends_without_a_decision(self):
        item = self.trial(ktm(9, 10))
        with at(ktm(9, 10, 1)):
            catch_up(item)
        item.refresh_from_db()
        self.assertEqual(item.state, State.ENDED)
        self.assertIsNone(item.decision_at)
        self.assertEqual(self.pending(), [])

    def test_dashboard_asks_until_the_user_answers(self):
        item = self.live_trial(days=1)
        Subscription.objects.update(trial_end_at=timezone.now() - timedelta(hours=1))
        for _ in range(2):
            self.assertContains(self.client.get("/"), "Did you keep it or cancel it?")
        self.client.post(f"/subscriptions/{item.pk}/state/", {"state": "cancelled"})
        self.assertNotContains(self.client.get("/"), "Did you keep it or cancel it?")

    def test_not_using_is_an_answer_too(self):
        item = self.trial(ktm(9, 10))
        with at(ktm(9, 11)):
            catch_up(item)
            mark_state(item, State.ENDED)
        self.assertIsNotNone(item.decision_at)

    def test_giving_an_ended_trial_a_new_end_makes_it_active_again(self):
        item = self.live_trial(days=1)
        Subscription.objects.update(trial_end_at=timezone.now() - timedelta(hours=1))
        self.client.get("/")
        data = {
            "trial_end_at": "2099-01-05T10:00",
            "price": "5",
            "currency": "USD",
            "billing_cycle": "monthly",
            "custom_name": "Gym",
            "custom_category": "other",
        }
        self.client.post(f"/subscriptions/{item.pk}/edit/", data)
        item.refresh_from_db()
        self.assertEqual(item.state, State.ACTIVE)
        self.assertEqual(len(self.pending()), 3)


class KeepTests(Phase5TestCase):
    def test_keep_turns_the_trial_into_a_regular_subscription(self):
        item = self.trial(ktm(19, 10))
        with at(NOW):
            mark_state(item, State.KEPT)
        item.refresh_from_db()
        self.assertEqual((item.kind, item.state), ("regular", "kept"))
        self.assertEqual((item.next_charge_date, item.renewal_day), (date(2026, 3, 19), 19))
        self.assertEqual(self.pending(), [("renewal", ktm(16, 8))])

    def test_a_kept_subscription_really_gets_its_email(self):
        item = self.trial(ktm(19, 10))
        with at(NOW):
            mark_state(item, State.KEPT)
        with at(ktm(16, 8, 1)):
            sending.send_due_reminders(lambda line: None)
        self.assertIn("renews in 3 days", mail.outbox[0].subject)

    def test_the_end_date_is_read_in_the_users_time_zone(self):
        ReminderSettings.objects.create(user=self.user, timezone="America/New_York")
        item = self.trial(ktm(19, 5))  # still 18 March in New York
        with at(NOW):
            mark_state(item, State.KEPT)
        self.assertEqual(item.next_charge_date, date(2026, 3, 18))

    def test_keeping_after_the_end_sets_the_next_date_in_the_future(self):
        item = self.trial(ktm(9, 10))
        with at(ktm(20)):
            catch_up(item)
            mark_state(item, State.KEPT)
        self.assertEqual(item.next_charge_date, date(2026, 4, 9))

    def test_changed_settings_reach_kept_subscriptions(self):
        item = self.trial(timezone.now() + timedelta(days=20), now=timezone.now())
        mark_state(item, State.KEPT)
        data = {"email_enabled": "on", "renewal_days": "0", "send_time": "08:00"}
        self.client.post("/reminders/settings/", {**data, "timezone": "UTC"})
        self.assertEqual(self.pending(), [])


class SnoozeTests(Phase5TestCase):
    def snoozes(self):
        return [moment for kind, moment in self.pending() if kind == "snooze"]

    def test_twelve_hours_from_now(self):
        item = self.trial(ktm(4, 10))
        with at(NOW):
            snooze(item)
        self.assertEqual(self.snoozes(), [ktm(2, 22)])

    def test_one_hour_before_the_end_when_that_is_sooner(self):
        item = self.trial(ktm(2, 18))
        with at(NOW):
            snooze(item)
        self.assertEqual(self.snoozes(), [ktm(2, 17)])

    def test_not_possible_in_the_last_hour(self):
        item = self.trial(ktm(2, 10, 59))
        with at(NOW):
            self.assertIsNone(snooze(item))
        self.assertEqual(self.snoozes(), [])

    def test_again_replaces_the_waiting_one_and_works_after_it_was_sent(self):
        item = self.trial(ktm(4, 10))
        with at(NOW):
            snooze(item)
        with at(ktm(2, 11)):
            snooze(item)
        self.assertEqual(self.snoozes(), [ktm(2, 23)])
        Reminder.objects.filter(type="snooze", status=PENDING).update(status="sent")
        with at(ktm(2, 23, 5)):
            snooze(item)
        self.assertEqual(self.snoozes(), [ktm(3, 11, 5)])

    def test_button_confirms_the_time_and_refuses_when_reminders_are_off(self):
        item = self.live_trial(days=2)
        url = f"/subscriptions/{item.pk}/snooze/"
        self.assertContains(self.client.post(url, follow=True), "Reminder snoozed until")
        self.assertEqual(len(self.snoozes()), 1)
        Subscription.objects.update(mute_reminders=True)
        self.assertContains(self.client.post(url, follow=True), "Turn them on first")


QUICK_LINES = [
    # (line, service slug or typed name, local end, price, currency). Now is Mon 2 March 10:00.
    ("Spotify, trial ends Friday, $11.99", "spotify", (2026, 3, 6, 23, 59), "11.99", "USD"),
    ("Netflix trial ends 20 Dec Rs 650", "netflix", (2026, 12, 20, 23, 59), "650", "NPR"),
    ("canva pro 30 days $14.99", "canva-pro", (2026, 4, 1, 10, 0), "14.99", "USD"),
    ("ChatGPT Plus free trial until March 15, $20", "chatgpt-plus", (2026, 3, 15, 23, 59), "20", "USD"),
    ("gpt ends tomorrow $20/month", "chatgpt-plus", (2026, 3, 3, 23, 59), "20", "USD"),
    ("7 day trial of Notion, $10 per month", "notion", (2026, 3, 9, 10, 0), "10", "USD"),
    ("Adobe 14-day trial then $59.99", "adobe-creative-cloud", (2026, 3, 16, 10, 0), "59.99", "USD"),
    ("hotstar ends 2026-04-05 ₹299", "jiohotstar", (2026, 4, 5, 23, 59), "299", "INR"),
    ("YouTube Premium ends Sunday 5pm NPR 400", "youtube-premium", (2026, 3, 8, 17, 0), "400", "NPR"),
    ("Microsoft 365 trial ends Apr 1 $9.99", "microsoft-365", (2026, 4, 1, 23, 59), "9.99", "USD"),
    ("Google One ends 5th April, Rs. 250 monthly", "google-one", (2026, 4, 5, 23, 59), "250", "NPR"),
    ("Coursera trial ends in 7 days USD 49", "coursera", (2026, 3, 9, 10, 0), "49", "USD"),
    ("grammarly expires on 12 march 2026 $144/year", "grammarly", (2026, 3, 12, 23, 59), "144", "USD"),
    ("NordVPN in 2 weeks 12.99 USD", "nordvpn", (2026, 3, 16, 10, 0), "12.99", "USD"),
    ("Figma trial, ends today at 6:30 pm, $15", "figma", (2026, 3, 2, 18, 30), "15", "USD"),
    ("Disney+ ends next Friday $7.99", "disney-plus", (2026, 3, 13, 23, 59), "7.99", "USD"),
    ("amazon prime ends 25/12/2026 Rs 1,499", "amazon-prime", (2026, 12, 25, 23, 59), "1499", "NPR"),
    ("Claude trial ends Wednesday $20", "claude-ai", (2026, 3, 4, 23, 59), "20", "USD"),
    ("midjourney $10 ends 8 March", "midjourney", (2026, 3, 8, 23, 59), "10", "USD"),
    ("GitHub Copilot 30-day free trial $10/month", "github-copilot", (2026, 4, 1, 10, 0), "10", "USD"),
    ("Apple Music 3 months free then $10.99", "apple-one", (2026, 6, 2, 10, 0), "10.99", "USD"),
    ("icloud ends on saturday 0.99 USD", "icloud-plus", (2026, 3, 7, 23, 59), "0.99", "USD"),
    ("Dropbox ends Jan 5 €11.99", "dropbox", (2027, 1, 5, 23, 59), "11.99", "EUR"),
    ("zoom trial ends 10 May 2026 £12.99", "zoom", (2026, 5, 10, 23, 59), "12.99", "GBP"),
    ("Slack trial ends monday 650 rupees", "slack", (2026, 3, 9, 23, 59), "650", "NPR"),
    ("LinkedIn Premium one month free, $29.99", "linkedin-premium", (2026, 4, 2, 10, 0), "29.99", "USD"),
    ("udemy ends 1 April Rs650", "udemy", (2026, 4, 1, 23, 59), "650", "NPR"),
    ("netflx trial ends thursday $15.49", "netflix", (2026, 3, 5, 23, 59), "15.49", "USD"),
    ("Yoga with Ram, trial ends Friday, Rs 500", "Yoga with Ram", (2026, 3, 6, 23, 59), "500", "NPR"),
    ("Expressvpn trial till 9 march, usd 12.95", "expressvpn", (2026, 3, 9, 23, 59), "12.95", "USD"),
]


class QuickAddParserTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_services()

    def parse(self, line):
        with at(NOW):
            return parse_line(line)

    def test_recognises_at_least_25_of_30_lines(self):
        right = 0
        for line, name, end, price, currency in QUICK_LINES:
            found = self.parse(line)
            got = (found.service_slug or found.name, found.end, found.price, found.currency)
            if got == (name, datetime(*end), Decimal(price), currency):
                right += 1
            else:
                print(f"\n  Not recognised: {line!r} gave {got}")
        print(f"\nQuick Add recognised {right} of {len(QUICK_LINES)} lines")
        self.assertEqual(len(QUICK_LINES), 30)
        self.assertGreaterEqual(right, 25)

    def test_reads_the_billing_cycle(self):
        self.assertEqual(self.parse("grammarly $144/year").cycle, "yearly")
        self.assertEqual(self.parse("notion $10 per month").cycle, "monthly")
        self.assertEqual(self.parse("notion $10 a month").cycle, "monthly")
        self.assertIsNone(self.parse("notion $10").cycle)

    def test_reads_a_day_and_month_without_a_year(self):
        found = self.parse("Hulu finishes 31/12 $7.99")
        self.assertEqual((found.name, found.end), ("Hulu", datetime(2026, 12, 31, 23, 59)))

    def test_missing_parts_stay_empty(self):
        found = self.parse("Spotify")
        self.assertEqual((found.service_slug, found.end, found.price), ("spotify", None, None))

    def test_odd_input_never_crashes(self):
        for line in ("", "   ", "$", "99/99/9999", "31 Feb $5", "in 99999999999 days", "🎉" * 50):
            with self.subTest(line=line):
                self.parse(line)


class QuickAddViewTests(Phase5TestCase):
    url = "/subscriptions/quick-add/"

    def test_a_service_picked_from_the_list_wins_over_the_text(self):
        Service.objects.create(
            name="Disney+ 30 Days",
            slug="disney-30",
            category=Category.objects.get(slug="entertainment"),
            brand_color="#112233",
        )
        line = {"text": "Disney+ 30 Days, ends in 5 days, $9.99", "service": "disney-30"}
        address = self.client.get(self.url, line)["Location"]
        self.assertIn("service=disney-30", address)
        self.assertIn("price=9.99", address)
        end = timezone.localdate() + timedelta(days=5)
        self.assertIn(f"trial_end_at={end}", address)

    def test_a_picked_service_is_ignored_when_the_text_changed(self):
        line = {"text": "Gym app, ends in 5 days", "service": "netflix"}
        self.assertIn("custom=Gym+app", self.client.get(self.url, line)["Location"])

    def setUp(self):
        super().setUp()
        seed_services()

    def test_fills_in_the_form_and_saves_nothing(self):
        response = self.client.get(self.url, {"text": "Spotify in 7 days $11.99"}, follow=True)
        form = response.context["form"]
        self.assertEqual(form.instance.service.slug, "spotify")
        self.assertEqual((form["price"].value(), form["currency"].value()), ("11.99", "USD"))
        self.assertTrue(form["trial_end_at"].value())
        self.assertContains(response, "Check the details")
        self.assertFalse(Subscription.objects.exists())

    def test_the_filled_in_form_can_be_saved(self):
        response = self.client.get(self.url, {"text": "Gym club in 7 days Rs 900"}, follow=True)
        form, address = response.context["form"], response.redirect_chain[-1][0]
        data = {name: form[name].value() for name in form.fields}
        data["custom_category"] = "other"
        self.client.post(address, data)
        item = Subscription.objects.get()
        self.assertEqual((item.display_name, item.price), ("Gym club", Decimal("900")))

    def test_empty_text_opens_the_picker(self):
        response = self.client.get(self.url, {"text": " "}, follow=True)
        self.assertContains(response, 'id="service-picker"')


class CalendarTests(Phase5TestCase):
    def test_event_at_the_end_with_an_alarm_one_day_before(self):
        item = self.trial(ktm(9, 10), custom_name="Tom, Dick & Co")
        calendar = icalendar.Calendar.from_ical(build_ics(item))
        (event,) = calendar.walk("VEVENT")
        (alarm,) = event.walk("VALARM")
        self.assertEqual(event.decoded("DTSTART"), ktm(9, 10))
        self.assertEqual(str(event["SUMMARY"]), "Tom, Dick & Co trial ends")
        self.assertEqual(alarm.decoded("TRIGGER"), timedelta(days=-1))
        for name in ("UID", "DTSTAMP"):
            self.assertIn(name, event)
        for name in ("PRODID", "VERSION"):
            self.assertIn(name, calendar)

    def test_download(self):
        item = self.live_trial(days=5)
        response = self.client.get(f"/subscriptions/{item.pk}/calendar.ics")
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertIn('filename="gym-app-trial.ics"', response["Content-Disposition"])

    def test_regular_subscriptions_have_no_calendar_file(self):
        item = self.regular(date(2099, 1, 5))
        response = self.client.get(f"/subscriptions/{item.pk}/calendar.ics")
        self.assertRedirects(response, f"/subscriptions/{item.pk}/")  # more in test_calendar.py


class CancelGuideTests(Phase5TestCase):
    def test_shows_steps_link_and_date(self):
        service = Service.objects.create(
            name="Spotify", slug="spotify", category=Category.objects.get(slug="entertainment"), brand_color="#1ED760"
        )
        guide = CancelGuide.objects.create(
            service=service, steps="Open settings\nClick cancel", official_url="https://s.example/"
        )
        item = self.live_trial(days=2)
        Subscription.objects.update(service=service, custom_name="")
        url = f"/subscriptions/{item.pk}/cancel/"
        page = self.client.get(url)
        for text in ("Click cancel", "https://s.example/", "Nobody has checked", "I have cancelled"):
            self.assertContains(page, text)
        guide.last_verified = date(2026, 3, 1)
        guide.save()
        self.assertContains(self.client.get(url), "Last verified 1 March 2026")

    def test_without_a_guide_it_still_helps(self):
        item = self.live_trial(days=2)
        page = self.client.get(f"/subscriptions/{item.pk}/cancel/")
        self.assertContains(page, "no cancel guide for Gym app")
        self.assertContains(page, "I have cancelled")


class EmailLinkTests(Phase5TestCase):
    def send(self, now):
        with at(now):
            sending.send_due_reminders(lambda line: None)
        message = mail.outbox[-1]
        return message.body, message.alternatives[0][0]

    def test_trial_email_links_to_the_guide_and_calendar(self):
        item = self.trial(ktm(9, 10))
        for body in self.send(ktm(6, 8, 1)):
            self.assertIn("Open cancel guide", body)
            self.assertIn(f"/subscriptions/{item.pk}/cancel/", body)
            self.assertIn("Add to Google Calendar", body)
            self.assertIn("https://calendar.google.com/calendar/render?action=TEMPLATE", body)
            self.assertNotIn("calendar.ics", body)

    def test_renewal_email_has_no_calendar_link(self):
        item = self.regular(date(2026, 3, 20))
        for body in self.send(ktm(17, 8, 1)):
            self.assertIn(f"/subscriptions/{item.pk}/cancel/", body)
            self.assertNotIn("calendar.google.com", body)


class DashboardDataTests(Phase5TestCase):
    def data(self, now=NOW):
        with at(now):
            return dashboard_context(self.user)

    def test_badges(self):
        for end, words, level in [
            (ktm(2, 20), "Ends today", "due"),
            (ktm(3, 10), "1 day left", "due"),
            (ktm(4, 10), "2 days left", "soon"),
            (ktm(9, 10), "7 days left", "soon"),
            (ktm(10, 10), "8 days left", "safe"),
        ]:
            with self.subTest(words=words), at(NOW):
                item = Subscription(kind="trial", trial_end_at=end)
                self.assertEqual((item.time_left_words, item.urgency), (words, level))

    def test_week_totals_are_per_currency(self):
        self.trial(ktm(3, 10), price=Decimal("11.99"))
        self.trial(ktm(5, 10), price=Decimal("14.99"))
        self.trial(ktm(8, 10), price=Decimal("650"), currency="NPR")
        self.trial(ktm(20, 10), price=Decimal("99"))
        data = self.data()
        self.assertEqual(data["week_sums"], [("USD", Decimal("26.98")), ("NPR", Decimal("650"))])
        self.assertEqual(data["week_count"], 3)

    def test_trials_within_three_days_need_a_decision_most_urgent_first(self):
        self.trial(ktm(5, 23), custom_name="C")
        self.trial(ktm(3, 10), custom_name="A")
        self.trial(ktm(6, 1), custom_name="D")
        data = self.data()
        self.assertEqual([i.custom_name for i in data["decisions"]], ["A", "C"])
        self.assertEqual([i.custom_name for i in data["trials"]], ["A", "C", "D"])

    def test_a_snoozed_trial_waits_until_its_reminder(self):
        item = self.trial(ktm(4, 10))
        with at(NOW):
            snooze(item)
        data = self.data()
        self.assertEqual((data["decisions"], data["waiting_count"]), ([], 0))
        self.assertEqual((data["trials"], data["week_count"]), ([item], 1))  # still at risk
        self.assertEqual(self.data(ktm(2, 23))["decisions"], [item])

    def test_protection_counts_decided_trials_of_the_next_30_days(self):
        self.trial(ktm(5, 10))
        self.trial(ktm(31, 10))  # the 30th day
        self.trial(ktm(31, 10) + timedelta(days=1))  # after the line
        for state in (State.KEPT, State.CANCELLED):
            with at(NOW):
                mark_state(self.trial(ktm(9, 10)), state)
        self.assertEqual(self.data()["protection"], {"done": 2, "total": 4, "open": 2})

    def test_avoided_counts_only_trials_cancelled_in_time(self):
        in_time = self.trial(ktm(9, 10))
        too_late = self.trial(ktm(5, 10), price=Decimal("50"))
        kept = self.trial(ktm(9, 10), price=Decimal("70"))
        with at(ktm(6, 10)):
            mark_state(in_time, State.CANCELLED)
            mark_state(too_late, State.CANCELLED)
            mark_state(kept, State.KEPT)
        self.assertEqual(self.data(ktm(6, 11))["avoided"], [("USD", Decimal("11.99"))])

    def test_categories_fold_into_other_and_add_up(self):
        names = ["entertainment", "ai", "design", "work", "storage", "learning"]
        for position, name in enumerate(names):
            self.regular(date(2026, 3, 20), custom_category=name, price=Decimal(60 - position))
        self.regular(date(2026, 3, 20), price=Decimal("900"), currency="NPR")
        spending = self.data()["categories"]
        self.assertEqual((spending["currency"], len(spending["parts"])), ("USD", 5))
        self.assertEqual(spending["parts"][-1]["name"], "Other")
        self.assertEqual(sum(part["amount"] for part in spending["parts"]), spending["total"])
        self.assertAlmostEqual(sum(part["percent"] for part in spending["parts"]), 100)

    def test_greeting_follows_the_clock(self):
        for hour, words in ((8, "Good morning"), (13, "Good afternoon"), (21, "Good evening")):
            self.assertEqual(self.data(ktm(2, hour))["greeting"], words)

    def test_regular_totals_include_kept_and_split_yearly(self):
        self.regular(date(2026, 3, 20), price=Decimal("10"))
        self.regular(date(2026, 3, 21), price=Decimal("120"), billing_cycle="yearly", state="kept")
        self.regular(date(2026, 3, 22), price=Decimal("1500"), currency="NPR")
        self.regular(date(2026, 3, 23), price=Decimal("99"), state="cancelled")
        data = self.data()
        self.assertEqual(
            data["totals"],
            [
                {"currency": "USD", "monthly": Decimal("20"), "yearly": Decimal("240")},
                {"currency": "NPR", "monthly": Decimal("1500"), "yearly": Decimal("18000")},
            ],
        )
        self.assertEqual(data["categories"]["currency"], "USD")
        self.assertEqual(data["categories"]["total"], Decimal("20"))

    def test_the_next_five_reminders(self):
        self.trial(ktm(9, 10))
        self.trial(ktm(20, 10))
        times = [reminder.remind_at for reminder in self.data()["reminders"]]
        self.assertEqual(times, [ktm(6, 8), ktm(8, 8), ktm(9, 8), ktm(17, 8), ktm(19, 8)])


class DashboardPageTests(Phase5TestCase):
    def test_empty_state(self):
        page = self.client.get("/")
        self.assertContains(page, "Add your first free trial")
        self.assertContains(page, "Quick add")

    def test_decision_panel(self):
        item = self.live_trial(days=2)
        page = self.client.get("/")
        self.assertContains(page, "1 trial needs a decision")
        self.assertContains(page, "Gym app")
        self.assertContains(page, "unless you cancel")
        for label in ("Keep it", "Cancel it", "Remind me later"):
            self.assertContains(page, label)
        self.assertContains(page, f'href="/subscriptions/{item.pk}/cancel/"')

    def test_keep_from_the_dashboard_returns_there(self):
        item = self.live_trial(days=2)
        data = {"state": "kept", "from": "dashboard"}
        response = self.client.post(f"/subscriptions/{item.pk}/state/", data, follow=True)
        self.assertRedirects(response, "/")
        self.assertContains(response, "It is now a regular subscription.")

    def test_in_the_background_the_answer_is_json_with_the_new_parts(self):
        item = self.live_trial(days=2)
        data = {"state": "cancelled", "from": "dashboard"}
        url = f"/subscriptions/{item.pk}/state/"
        answer = self.client.post(url, data, headers={"accept": "application/json"}).json()
        self.assertEqual((answer["success"], answer["message"]), (True, "Gym app marked as cancelled. We emailed a confirmation to sita@example.com."))
        self.assertIn("No free trial can charge you right now", answer["parts"]["hero"])
        self.assertIn("You avoided", answer["parts"]["money"])
        self.assertEqual(answer["parts"]["decisions"].strip(), "")
        self.assertNotContains(self.client.get("/"), "marked as cancelled")  # shown only once

    def test_in_the_background_a_problem_is_not_a_success(self):
        item = self.live_trial(minutes=30)
        url = f"/subscriptions/{item.pk}/snooze/"
        answer = self.client.post(url, headers={"accept": "application/json"}).json()
        self.assertFalse(answer["success"])
        self.assertIn("ends too soon", answer["message"])

    def test_in_the_background_without_a_login_there_is_no_json(self):
        item = self.live_trial(days=2)
        self.client.logout()
        url = f"/subscriptions/{item.pk}/state/"
        response = self.client.post(url, {"state": "kept"}, headers={"accept": "application/json"})
        self.assertEqual(response.status_code, 302)

    def test_other_users_are_404_on_every_new_page(self):
        item = self.live_trial(days=2)
        self.client.force_login(User.objects.create_user("ram@example.com", "pw"))
        base = f"/subscriptions/{item.pk}/"
        self.assertEqual(self.client.get(base + "cancel/").status_code, 404)
        self.assertEqual(self.client.get(base + "calendar.ics").status_code, 404)
        self.assertEqual(self.client.post(base + "snooze/").status_code, 404)

    def test_names_are_escaped_everywhere(self):
        now = timezone.now()
        self.trial(now + timedelta(days=2), now=now, custom_name="<b>x</b>")
        for price in (5, 6):
            self.regular(date(2099, 1, 5), custom_name="</script><b>y</b>", price=price)
        page = self.client.get("/")
        self.assertNotContains(page, "<b>x</b>")
        self.assertNotContains(page, "</script><b>")

    def test_20_items_load_in_under_a_second_with_no_extra_queries(self):
        seed_services()
        services = list(Service.objects.all())
        now = timezone.now()

        def add(count):
            for n in range(count):
                fields = {"custom_name": "", "service": services[n], "now": now}
                if n % 3:
                    self.trial(now + timedelta(days=n + 1), **fields)
                else:
                    self.regular(timezone.localdate() + timedelta(days=n + 1), **fields)

        def load():
            with CaptureQueriesContext(connection) as queries:
                started = clock.perf_counter()
                self.assertEqual(self.client.get("/").status_code, 200)
            return len(queries), clock.perf_counter() - started

        add(4)
        few, _ = load()
        add(16)
        many, seconds = load()
        self.assertEqual(few, many)
        self.assertLess(seconds, 1)
