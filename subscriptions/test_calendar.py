"""Google Calendar links and the .ics file, on the pages and in the emails."""

from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import icalendar
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone

from reminders import sending
from reminders.models import Reminder
from reminders.tests import at, ktm

from .ics import google_calendar_url
from .services import mark_state, send_notice
from .test_dashboard import Phase5TestCase

User = get_user_model()
GOOGLE = "https://calendar.google.com/calendar/render?"


class GoogleLinkTests(Phase5TestCase):
    def test_has_the_name_and_the_end_in_utc(self):
        item = self.trial(ktm(9, 10), custom_name="Tom & Co\nक")
        link = google_calendar_url(item)
        self.assertTrue(link.startswith(GOOGLE))
        values = parse_qs(urlsplit(link).query)
        self.assertEqual(values["action"], ["TEMPLATE"])
        self.assertEqual(values["text"], ["Tom & Co क trial ends"])
        self.assertEqual(values["dates"], ["20260309T041500Z/20260309T044500Z"])
        self.assertIn("9 March 2026", values["details"][0])

    def test_has_nothing_private(self):
        item = self.trial(ktm(9, 10))
        link = google_calendar_url(item)
        self.assertEqual(set(parse_qs(urlsplit(link).query)), {"action", "text", "dates", "details"})
        for private in ("11.99", "sita", "example.com", "leakguard", "subscriptions"):
            self.assertNotIn(private, link.lower())


class CalendarPageTests(Phase5TestCase):
    def test_item_page_and_row_menu_offer_both(self):
        item = self.live_trial(days=5)
        for url in (f"/subscriptions/{item.pk}/", "/subscriptions/trials/"):
            page = self.client.get(url)
            self.assertContains(page, f'href="{GOOGLE}')
            self.assertContains(page, 'target="_blank" rel="noopener"')
            self.assertContains(page, f'href="/subscriptions/{item.pk}/calendar.ics"')

    def test_a_regular_subscription_has_neither(self):
        item = self.regular(date(2099, 1, 5))
        page = self.client.get(f"/subscriptions/{item.pk}/")
        self.assertNotContains(page, "calendar.google.com")
        self.assertNotContains(page, "calendar.ics")

    def test_an_old_link_after_keep_it_opens_the_item_with_a_message(self):
        item = self.live_trial(days=5)
        mark_state(item, "kept")
        page = self.client.get(f"/subscriptions/{item.pk}/calendar.ics", follow=True)
        self.assertRedirects(page, f"/subscriptions/{item.pk}/")
        self.assertContains(page, "Gym app is a regular subscription")

    def test_deleted_items_and_items_of_others_stay_404(self):
        item = self.live_trial(days=5)
        mark_state(item, "kept")
        url = f"/subscriptions/{item.pk}/calendar.ics"
        self.client.force_login(User.objects.create_user("ram@example.com", "pw"))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        item.delete()
        self.assertEqual(self.client.get(url).status_code, 404)


class CalendarEmailTests(Phase5TestCase):
    def send(self, item, notice):
        with at(ktm(2, 11)):
            send_notice(item, notice)
        return mail.outbox[-1].message()

    def files(self, message):
        return [part for part in message.walk() if part.get_content_disposition() == "attachment"]

    def test_added_and_changed_trials_have_the_file(self):
        item = self.trial(ktm(9, 10), custom_name="../Tom & Co\r\nX: y")
        for notice in (Reminder.Type.ADDED, Reminder.Type.CHANGED):
            (file,) = self.files(self.send(item, notice))
            self.assertEqual(file.get_filename(), "tom-co-x-y-trial.ics")
            self.assertEqual(file.get_content_type(), "text/calendar")
            calendar = icalendar.Calendar.from_ical(file.get_payload(decode=True))
            (event,) = calendar.walk("VEVENT")
            self.assertEqual(event.decoded("DTSTART"), ktm(9, 10))

    def test_a_name_without_latin_letters_still_gets_a_file_name(self):
        item = self.trial(ktm(9, 10), custom_name="नेपाल")
        (file,) = self.files(self.send(item, Reminder.Type.ADDED))
        self.assertEqual(file.get_filename(), "leakguard-trial.ics")

    def test_other_emails_have_no_file(self):
        item = self.trial(ktm(9, 10))
        self.assertEqual(self.files(self.send(item, Reminder.Type.DELETED)), [])
        regular = self.regular(date(2026, 3, 20))
        self.assertEqual(self.files(self.send(regular, Reminder.Type.ADDED)), [])
        with at(ktm(6, 8, 1)):
            sending.send_due_reminders(lambda line: None)
        self.assertEqual(self.files(mail.outbox[-1].message()), [])


class TooManyEmailsTests(Phase5TestCase):
    def test_one_person_cannot_make_us_send_emails_without_end(self):
        item = self.live_trial(days=5)
        for _ in range(35):
            text = send_notice(item, Reminder.Type.CHANGED)
        self.assertEqual(len(mail.outbox), 30)
        self.assertIn("did not email you", text)
        with at(timezone.now() + timedelta(hours=1, minutes=1)):
            send_notice(item, Reminder.Type.CHANGED)
        self.assertEqual(len(mail.outbox), 31)
