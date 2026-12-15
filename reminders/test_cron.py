"""The address that cron-job.org calls to send the reminders."""

from datetime import timedelta
from smtplib import SMTPAuthenticationError
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, override_settings
from django.utils import timezone

from . import sending
from .models import Reminder, WorkerHeartbeat
from .test_push import PushTestCase, refused
from .tests import SEND, at, ktm

User = get_user_model()
URL = "/cron/send-reminders/"
SECRET = "a-long-secret-for-tests"


@override_settings(CRON_SECRET=SECRET)
class CronTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)

    def call(self, now=None, method="get", token=SECRET, **kwargs):
        with at(now or ktm(6, 8, 1)):
            return getattr(self.client, method)(URL, headers={"x-cron-token": token}, **kwargs)

    def test_sends_what_is_due_as_email_and_alert(self):
        self.device()
        self.trial(ktm(9, 10))
        response = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"ok": True, "sent": 1, "failed": 0, "push_sent": 1, "remaining": 0}
        )
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual((len(mail.outbox), len(self.pushed())), (1, 1))

    def test_post_works_too(self):
        self.trial(ktm(9, 10))
        self.assertEqual(self.call(method="post").json()["sent"], 1)

    def test_the_token_in_the_address_does_not_work_because_servers_log_addresses(self):
        self.assertEqual(self.client.get(URL, {"token": SECRET}).status_code, 404)

    def test_without_the_right_token_the_address_does_not_exist(self):
        self.trial(ktm(9, 10))
        for token in ("", "wrong", SECRET[:-1], SECRET + "x", "\xe9", "नमस्ते"):
            with self.subTest(token):
                response = self.call(token=token)
                self.assertContains(response, "This page does not exist", status_code=404)
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(WorkerHeartbeat.load().last_check_at)

    @override_settings(CRON_SECRET="")
    def test_without_a_secret_in_env_nobody_gets_in(self):
        self.assertEqual(self.call(token="").status_code, 404)

    def test_other_methods_are_refused_like_an_unknown_page(self):
        self.assertEqual(self.call(method="put").status_code, 405)
        self.assertEqual(self.call(method="put", token="wrong").status_code, 404)

    def test_at_most_30_reminders_in_one_call_and_the_rest_in_the_next(self):
        for number in range(32):
            self.trial(ktm(9, 10), custom_name=f"App {number}")
        first, second = self.call().json(), self.call(ktm(6, 8, 2)).json()
        self.assertEqual((first["sent"], first["remaining"]), (30, 2))
        self.assertEqual((second["sent"], second["remaining"]), (2, 0))

    def test_stops_when_the_time_is_up(self):
        self.trial(ktm(9, 10), custom_name="One")
        self.trial(ktm(9, 10), custom_name="Two")
        with patch("reminders.sending.monotonic", side_effect=[0, 1, 99, 99, 99, 99]):
            answer = self.call().json()
        self.assertEqual((answer["sent"], answer["remaining"]), (1, 1))

    def test_a_gmail_login_problem_is_not_ok_but_still_200(self):
        self.device()
        for name in ("One", "Two"):
            self.trial(ktm(9, 10), custom_name=name)
        with patch(SEND, side_effect=SMTPAuthenticationError(535, b"no")) as send:
            response = self.call()
            again = self.call(ktm(6, 8, 2))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"ok": False, "sent": 0, "failed": 0, "push_sent": 2, "remaining": 2}
        )
        self.assertEqual(send.call_count, 2)  # one try in each call, then it stops
        self.assertFalse(again.json()["ok"])
        self.assertEqual(Reminder.objects.filter(status="pending", remind_at__lte=ktm(6, 9)).count(), 2)
        self.assertEqual(WorkerHeartbeat.load().last_error, sending.LOGIN_REJECTED)

    def test_failures_are_counted(self):
        self.device()
        self.webpush.side_effect = refused(500)
        self.trial(ktm(9, 10))
        with patch(SEND, side_effect=OSError("offline")):
            answer = self.call().json()
        # One email and one alert. Both are tried again later, so both still wait.
        self.assertEqual(answer, {"ok": True, "sent": 0, "failed": 2, "push_sent": 0, "remaining": 1})

    def test_an_unexpected_problem_is_a_500_that_cron_job_org_reports(self):
        with (
            patch("reminders.sending.due_reminder_ids", side_effect=RuntimeError("secret detail")),
            self.assertLogs("reminders.cron", "ERROR"),
        ):
            response = self.call()
        self.assertEqual((response.status_code, response.json()), (500, {"ok": False}))
        self.assertEqual(WorkerHeartbeat.load().last_error, "RuntimeError: secret detail")

    def test_a_good_call_clears_an_old_problem(self):
        sending.save_heartbeat(last_error="RuntimeError: old")
        self.assertTrue(self.call().json()["ok"])
        self.assertEqual(WorkerHeartbeat.load().last_error, "")


@override_settings(CRON_SECRET=SECRET)
class AdminTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))

    def status(self, minutes, source):
        moment = timezone.now() - timedelta(minutes=minutes)
        sending.save_heartbeat(last_check_at=moment, last_source=source)
        return self.client.get("/manage/reminders/").context["worker"]

    def test_cron_is_healthy_for_ten_minutes(self):
        self.assertTrue(self.status(9, "cron")["running"])
        self.assertFalse(self.status(11, "cron")["running"])
        self.assertIn("Last run 9 min ago", self.status(9, "cron")["text"])

    @override_settings(CRON_HEALTHY_MINUTES=3)
    def test_the_limit_is_a_setting(self):
        self.assertFalse(self.status(4, "cron")["running"])

    def test_the_worker_on_a_laptop_keeps_its_two_minutes(self):
        self.assertFalse(self.status(3, "worker")["running"])
        self.assertTrue(self.status(1, "worker")["running"])

    def test_a_call_marks_the_source(self):
        self.client.get(URL, headers={"x-cron-token": SECRET})
        self.assertEqual(WorkerHeartbeat.load().last_source, "cron")
        with patch("reminders.sending.catch_up_renewals"):
            sending.send_due_reminders(lambda line: None)
        self.assertEqual(WorkerHeartbeat.load().last_source, "worker")

    def test_a_gmail_problem_is_a_red_banner_on_every_admin_page(self):
        text = "Reminder emails are not going out"
        self.assertNotContains(self.client.get("/manage/"), text)
        sending.save_heartbeat(last_error=sending.LOGIN_REJECTED)
        for url in ("/manage/", "/manage/users/", "/manage/reminders/"):
            page = self.client.get(url)
            self.assertContains(page, text)
            self.assertContains(page, "Gmail rejected the login")
        sending.save_heartbeat(last_error="")
        self.assertNotContains(self.client.get("/manage/users/"), text)
