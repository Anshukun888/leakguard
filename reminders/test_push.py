"""Phone alerts. Only the call to the push service is replaced, so all of our own code runs."""

import json
from datetime import timedelta
from io import StringIO
from smtplib import SMTPAuthenticationError
from unittest.mock import Mock, patch

import pywebpush
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from pywebpush import WebPushException
from requests.exceptions import ConnectionError, ProxyError

from subscriptions.services import mark_state, send_notice

from . import push
from .devices import describe
from .models import EmailLog, PushDelivery, PushSubscription, Reminder, WorkerHeartbeat
from .services import settings_for
from .tests import SEND, ReminderTestCase, at, ktm

User = get_user_model()
Status = Reminder.Status
P256DH = "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM"
AUTH = "tBHItJI5svbpez7KI4CCXg"
CHROME = "https://fcm.googleapis.com/fcm/send/"
FIREFOX = "https://updates.push.services.mozilla.com/wpush/v2/"
CHROME_UA = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/143.0.0.0 Mobile Safari/537.36"
)


def refused(status):
    """What pywebpush raises when the push service says no."""
    return WebPushException(f"Push failed: {status}", response=Mock(status_code=status))


@override_settings(
    VAPID_PUBLIC_KEY="public", VAPID_PRIVATE_KEY="private", VAPID_SUBJECT="mailto:us@example.com"
)
class PushTestCase(ReminderTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("reminders.push.webpush")
        self.webpush = patcher.start()
        self.addCleanup(patcher.stop)

    def device(self, name="one", user=None, host=CHROME, **extra):
        user = user or self.user
        settings = settings_for(user)
        settings.push_enabled = True
        settings.save()
        return PushSubscription.objects.create(
            user=user, endpoint=host + name, p256dh=P256DH, auth=AUTH,
            browser="Chrome", platform="Android", **extra,
        )  # fmt: skip

    def pushed(self):
        """The messages that went out, as the browser gets them."""
        return [json.loads(call.kwargs["data"]) for call in self.webpush.call_args_list]


class SendingTests(PushTestCase):
    def test_a_bad_address_from_before_is_never_called(self):
        self.device(host="https://127.0.0.1\\.push.apple.com/")
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.webpush.assert_not_called()
        self.assertFalse(PushSubscription.objects.exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_a_push_service_cannot_send_us_on_to_another_address(self):
        self.device()
        push.send_test(self.user)
        self.assertEqual(self.webpush.call_args.kwargs["requests_session"].max_redirects, 0)

    def test_a_due_reminder_goes_out_as_email_and_as_alert(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(len(mail.outbox), 1)
        (message,) = self.pushed()
        self.assertEqual(message["title"], "Gym app trial ends in 3 days")
        self.assertEqual(message["body"], "You'll be charged $11.99/month unless you cancel.")
        reminder = trial.reminders.get(type="trial_3d")
        self.assertEqual(message["tag"], f"reminder-{reminder.pk}")
        self.assertEqual(message["data"]["url"], f"/subscriptions/{trial.pk}/#decide")
        self.assertEqual(
            [action["title"] for action in message["actions"]],
            ["Open cancel guide", "Remind me later"],
        )
        self.assertEqual(
            list(EmailLog.objects.order_by("channel").values_list("channel", "status")),
            [("email", "sent"), ("push", "sent")],
        )

    def test_it_lives_until_the_deadline_and_is_urgent_on_the_last_day(self):
        self.change_settings(trial_3d=False)
        self.device()
        self.trial(ktm(9, 10))
        self.run_worker(ktm(8, 8))
        self.run_worker(ktm(9, 8))
        first, last = [call.kwargs for call in self.webpush.call_args_list]
        self.assertEqual((first["ttl"], first["headers"]["Urgency"]), (26 * 3600, "normal"))
        self.assertEqual((last["ttl"], last["headers"]["Urgency"]), (2 * 3600, "high"))
        self.assertEqual(last["timeout"], 10)

    def test_a_renewal_says_renews(self):
        self.device()
        self.regular(ktm(12).date())
        self.run_worker(ktm(9, 8, 1))
        (message,) = self.pushed()
        self.assertEqual(message["title"], "Internet renews in 3 days")
        self.assertEqual(message["body"], "You'll be charged Rs\xa01,500/month.")
        self.assertEqual([action["action"] for action in message["actions"]], ["guide"])

    def test_every_device_gets_it_once_also_when_two_passes_run(self):
        self.device("one")
        self.device("two")
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.run_worker(ktm(6, 8, 2))
        self.assertEqual(len(self.pushed()), 2)

    def test_only_the_owners_devices_get_it(self):
        self.device("ram", user=User.objects.create_user("ram@example.com", "pw"))
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(self.pushed(), [])

    def test_confirmations_of_what_the_user_did_are_pushed_once(self):
        self.device()
        trial = self.trial(ktm(9, 10))
        with at(ktm(2, 10)):
            mark_state(trial, "cancelled")
            send_notice(trial, Reminder.Type.STOPPED)  # test_notices.py has the rest
        self.run_worker(ktm(2, 10, 1))
        self.assertEqual([m["title"] for m in self.pushed()], ["Gym app marked as cancelled"])

    def test_phone_alerts_turned_off_sends_none(self):
        self.device()
        self.change_settings(push_enabled=False)
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(self.pushed(), [])
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(VAPID_PRIVATE_KEY="")
    def test_without_keys_only_the_email_goes_out(self):
        self.device()
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(self.pushed(), [])
        self.assertEqual(len(mail.outbox), 1)

    def test_with_emails_off_the_alert_still_goes_out_and_counts_as_sent(self):
        self.device()
        self.change_settings(email_enabled=False)
        trial = self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(mail.outbox, [])
        self.assertEqual(len(self.pushed()), 1)
        self.assertEqual(trial.reminders.get(type="trial_3d").status, Status.SENT)

    def test_nothing_for_an_item_that_is_muted_decided_suspended_or_over(self):
        self.device()
        changes = {
            "muted": lambda trial: setattr(trial, "mute_reminders", True),
            "decided": lambda trial: setattr(trial, "state", "cancelled"),
        }
        for name, change in changes.items():
            with self.subTest(name):
                trial = self.trial(ktm(9, 10))
                change(trial)
                trial.save()  # without schedule_reminders, as if it happened just now
                self.run_worker(ktm(6, 8, 1))
                self.assertEqual(self.pushed(), [])
        self.trial(ktm(9, 10))
        self.run_worker(ktm(9, 11))  # the worker was off until the trial had ended
        self.assertEqual(self.pushed(), [])


class FailureTests(PushTestCase):
    def test_a_failed_alert_does_not_stop_the_email(self):
        self.device()
        self.webpush.side_effect = refused(500)
        trial = self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(trial.reminders.get(type="trial_3d").status, Status.SENT)
        log = EmailLog.objects.get(channel="push")
        self.assertEqual((log.status, log.to_address), ("failed", "Chrome on Android"))
        self.assertIn("500", log.error)

    def test_a_failed_email_does_not_stop_the_alert_or_repeat_it(self):
        self.device()
        self.trial(ktm(9, 10))
        with patch(SEND, side_effect=OSError("offline")):
            self.run_worker(ktm(6, 8))
            self.run_worker(ktm(6, 8, 1))
        self.assertEqual(len(self.pushed()), 1)

    def test_a_rejected_gmail_login_does_not_stop_the_alert(self):
        self.device()
        self.trial(ktm(9, 10))
        self.trial(ktm(9, 10), custom_name="Second")
        with patch(SEND, side_effect=SMTPAuthenticationError(535, b"no")):
            self.run_worker(ktm(6, 8))
        self.assertEqual(len(self.pushed()), 2)

    def test_it_is_tried_three_times_and_the_email_only_goes_out_once(self):
        self.device()
        self.webpush.side_effect = refused(503)
        self.trial(ktm(9, 10))
        start = ktm(6, 8)
        for seconds in (0, 5, 21, 82, 200):
            self.run_worker(start + timedelta(seconds=seconds))
        self.assertEqual(self.webpush.call_count, 3)
        self.assertEqual(PushDelivery.objects.get().status, PushDelivery.Status.FAILED)
        self.assertEqual(len(mail.outbox), 1)
        attempts = EmailLog.objects.filter(channel="push").order_by("attempt_number")
        self.assertEqual([log.attempt_number for log in attempts], [1, 2, 3])

    def test_a_device_that_is_gone_is_deleted(self):
        for status in (404, 410):
            with self.subTest(status=status):
                self.device(f"gone-{status}")
                self.webpush.side_effect = refused(status)
                self.trial(ktm(9, 10))
                self.run_worker(ktm(6, 8, 1))
                self.assertFalse(PushSubscription.objects.exists())

    def test_after_five_refusals_in_a_row_a_device_gets_no_more(self):
        device = self.device(failure_count=4)
        self.webpush.side_effect = refused(400)
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        device.refresh_from_db()
        self.assertFalse(device.is_reachable)
        self.run_worker(ktm(8, 8, 1))
        self.assertEqual(self.webpush.call_count, 1)

    def test_a_success_starts_the_count_again(self):
        device = self.device(failure_count=4)
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        device.refresh_from_db()
        self.assertEqual(device.failure_count, 0)
        self.assertEqual(device.last_success_at, ktm(6, 8, 1))

    def test_no_internet_is_not_the_fault_of_the_device(self):
        device = self.device(failure_count=4)
        self.webpush.side_effect = ConnectionError("getaddrinfo failed")
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        device.refresh_from_db()
        self.assertTrue(device.is_reachable)
        self.assertEqual(PushDelivery.objects.get().status, PushDelivery.Status.PENDING)

    def test_an_alert_is_not_tried_again_after_the_user_decided(self):
        self.device()
        self.webpush.side_effect = refused(503)
        trial = self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8))
        with at(ktm(6, 8)):
            mark_state(trial, "cancelled")
        self.run_worker(ktm(6, 8, 5))
        self.assertEqual(self.webpush.call_count, 1)

    def test_an_alert_that_was_cut_off_is_sent_by_a_later_pass(self):
        self.device()
        self.trial(ktm(9, 10))
        with patch("reminders.push.deliver", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.run_worker(ktm(6, 8))
        self.run_worker(ktm(6, 8, 5))
        self.assertEqual(self.pushed(), [])
        self.run_worker(ktm(6, 8, 11))
        self.assertEqual(len(self.pushed()), 1)


class FirefoxTests(PushTestCase):
    def blocked(self, now):
        self.webpush.side_effect = ProxyError("Tunnel connection failed: 403 Forbidden")
        self.trial(ktm(9, 10))
        self.run_worker(now)

    def test_a_host_that_blocks_firefox_is_noted_once_and_the_device_stays(self):
        device = self.device(host=FIREFOX)
        self.blocked(ktm(6, 8))
        self.assertEqual(WorkerHeartbeat.load().firefox_blocked_at, ktm(6, 8))
        self.run_worker(ktm(6, 8, 5))
        self.assertEqual(self.webpush.call_count, 1)  # no retries, the host will not change its mind
        device.refresh_from_db()
        self.assertEqual(device.failure_count, 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(EmailLog.objects.filter(channel="push").count(), 1)

    def test_it_is_tried_again_a_day_later_and_the_note_goes_away(self):
        self.device(host=FIREFOX)
        self.blocked(ktm(6, 8))
        self.webpush.side_effect = None
        self.run_worker(ktm(8, 8))
        self.assertEqual(self.webpush.call_count, 2)
        self.assertIsNone(WorkerHeartbeat.load().firefox_blocked_at)

    def test_no_internet_on_a_laptop_is_not_a_blocked_host(self):
        self.device(host=FIREFOX)
        self.webpush.side_effect = ConnectionError("getaddrinfo failed")
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8))
        self.assertIsNone(WorkerHeartbeat.load().firefox_blocked_at)

    def test_a_proxy_problem_for_chrome_says_nothing_about_firefox(self):
        self.device()
        self.blocked(ktm(6, 8))
        self.assertIsNone(WorkerHeartbeat.load().firefox_blocked_at)

    def test_only_firefox_users_see_the_note_in_settings(self):
        text = "Phone alerts in Firefox may not work on our current hosting"
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get("/reminders/settings/"), text)
        self.device(host=FIREFOX)
        self.blocked(ktm(6, 8))
        self.assertContains(self.client.get("/reminders/settings/"), text)


class DevicePageTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def subscribe(self, **changes):
        data = {"endpoint": CHROME + "abc", "p256dh": P256DH, "auth": AUTH, **changes}
        return self.client.post(
            "/reminders/push/subscribe/", data, headers={"user-agent": CHROME_UA}
        )

    def test_subscribing_saves_the_device_and_turns_alerts_on(self):
        self.assertEqual(self.subscribe().json(), {"ok": True})
        device = PushSubscription.objects.get()
        self.assertEqual((device.user, str(device.name)), (self.user, "Chrome on Android"))
        self.assertTrue(settings_for(User.objects.get()).push_enabled)

    def test_subscribing_again_keeps_one_row_and_makes_it_reachable(self):
        self.subscribe()
        PushSubscription.objects.update(failure_count=5)
        self.subscribe()
        self.assertTrue(PushSubscription.objects.get().is_reachable)

    def test_a_shared_browser_belongs_to_the_last_account_that_turned_alerts_on(self):
        ram = User.objects.create_user("ram@example.com", "pw")
        self.device("abc", user=ram)
        self.subscribe()
        self.assertEqual(PushSubscription.objects.get().user, self.user)

    def test_only_real_push_services_are_accepted(self):
        bad = [
            "http://fcm.googleapis.com/x",
            "https://localhost/x",
            "https://169.254.169.254/latest",
            "https://evil.example/fcm.googleapis.com",
            "https://fcm.googleapis.com.evil.example/x",
            "https://notgoogleapis.com/x",
            "https://fcm.googleapis.com@evil.example/x",
            "https://fcm.googleapis.com:8443/x",
            # Python's urlsplit and the library that sends the request read a \\ differently.
            "https://evil.example\\.fcm.googleapis.com/x",
            "https://127.0.0.1\\.push.apple.com/",
            "https://evil.example\t.push.apple.com/x",
            "https://push.apple.com",
            "",
        ]
        for endpoint in bad:
            with self.subTest(endpoint):
                self.assertEqual(self.subscribe(endpoint=endpoint).status_code, 400)
        self.assertEqual(self.subscribe(p256dh="short").status_code, 400)
        self.assertEqual(self.subscribe(auth="!!").status_code, 400)
        self.assertFalse(PushSubscription.objects.exists())

    def test_the_four_push_services_are_accepted(self):
        for endpoint in (
            CHROME + "x",
            FIREFOX + "x",
            "https://web.push.apple.com/x",
            "https://wns2-sg2p.notify.windows.com/w/?token=x",
        ):
            with self.subTest(endpoint):
                self.assertEqual(self.subscribe(endpoint=endpoint).status_code, 200)

    def test_a_person_keeps_the_ten_newest_devices(self):
        for number in range(12):
            self.subscribe(endpoint=f"{CHROME}{number}")
        self.assertEqual(PushSubscription.objects.count(), 10)
        self.assertFalse(PushSubscription.objects.filter(endpoint=f"{CHROME}0").exists())

    def test_removing_the_last_device_turns_alerts_off(self):
        first, second = self.device("one"), self.device("two")
        self.client.post(f"/reminders/push/{first.pk}/remove/")
        self.assertTrue(settings_for(User.objects.get()).push_enabled)
        page = self.client.post(f"/reminders/push/{second.pk}/remove/", follow=True)
        self.assertContains(page, "Chrome on Android removed")
        self.assertFalse(settings_for(User.objects.get()).push_enabled)

    def test_nobody_can_remove_someone_elses_device(self):
        other = self.device("ram", user=User.objects.create_user("ram@example.com", "pw"))
        self.assertEqual(self.client.post(f"/reminders/push/{other.pk}/remove/").status_code, 404)
        self.assertTrue(PushSubscription.objects.exists())

    def test_the_test_alert_goes_once_to_each_own_device(self):
        self.device("one")
        self.device("two")
        self.device("ram", user=User.objects.create_user("ram@example.com", "pw"))
        page = self.client.post("/reminders/push/test/", follow=True)
        sent = [call.kwargs["subscription_info"]["endpoint"] for call in self.webpush.call_args_list]
        self.assertCountEqual(sent, [CHROME + "one", CHROME + "two"])
        self.assertContains(page, "Test alert sent to 2 devices")

    def test_a_test_alert_that_fails_says_so(self):
        self.device()
        self.webpush.side_effect = refused(500)
        page = self.client.post("/reminders/push/test/", follow=True)
        self.assertContains(page, "could not reach Chrome on Android")

    def test_everything_needs_a_login_and_post(self):
        urls = ["/reminders/push/subscribe/", "/reminders/push/test/", "/reminders/push/1/remove/"]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        for url in [*urls, "/reminders/push/token/"]:
            self.assertEqual(
                self.client.post(url)["Location"], f"/accounts/login/?next={url}"
            )

    def test_the_settings_page_lists_the_devices(self):
        self.device(failure_count=5)
        self.device("ram", user=User.objects.create_user("ram@example.com", "pw"))
        page = self.client.get("/reminders/settings/")
        self.assertContains(page, "Chrome on Android", count=2)  # the name and the Remove label
        self.assertContains(page, "Not reachable")

    @override_settings(VAPID_PUBLIC_KEY="")
    def test_without_keys_the_settings_page_says_so(self):
        self.assertContains(self.client.get("/reminders/settings/"), "not set up on this server")

    def test_turning_off_all_reminders_also_stops_the_alerts(self):
        self.device()
        self.client.post("/reminders/off/")
        settings = settings_for(User.objects.get())
        self.assertFalse(settings.email_enabled or settings.push_enabled)

    def test_snooze_works_with_emails_off_when_alerts_are_on(self):
        self.device()
        self.change_settings(email_enabled=False)
        trial = self.trial(timezone.now() + timedelta(days=2), now=timezone.now())
        page = self.client.post(f"/subscriptions/{trial.pk}/snooze/", follow=True)
        self.assertContains(page, "Reminder snoozed until")

    def test_the_service_worker_can_snooze_with_the_token(self):
        self.client.handler.enforce_csrf_checks = True
        trial = self.trial(timezone.now() + timedelta(days=2), now=timezone.now())
        token = self.client.get("/reminders/push/token/").json()["token"]
        headers = {"x-csrftoken": token, "accept": "application/json"}
        answer = self.client.post(f"/subscriptions/{trial.pk}/snooze/", headers=headers)
        self.assertTrue(answer.json()["success"])


class DeviceNameTests(PushTestCase):
    def test_browser_and_platform(self):
        mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        win = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
        cases = [
            (CHROME_UA, "", "Chrome on Android"),
            (CHROME_UA.replace("Chrome/", "SamsungBrowser/29.0 Chrome/"), "", "Samsung Internet on Android"),
            (win, "", "Chrome on Windows"),
            (win, "brave", "Brave on Windows"),
            (win + " Edg/143.0.0.0", "", "Edge on Windows"),
            (win + " OPR/120.0.0.0", "", "Opera on Windows"),
            (mac + "Version/18.0 Safari/605.1.15", "", "Safari on Mac"),
            (mac + "Version/18.0 Safari/605.1.15", "touch", "Safari on iPad"),
            ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1", "", "Safari on iPhone"),
            ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "", "Firefox on Linux"),
            ("", "", "Browser on unknown device"),
        ]
        for agent, hint, name in cases:
            with self.subTest(name):
                browser, platform = describe(agent, hint)
                self.assertEqual(f"{browser} on {platform}", name)


class KeyTests(PushTestCase):
    def test_the_command_makes_keys_that_really_sign_and_encrypt(self):
        out = StringIO()
        call_command("generate_vapid_keys", stdout=out)
        keys = dict(line.split("=", 1) for line in out.getvalue().splitlines() if line.startswith("VAPID"))
        self.assertEqual(set(keys), {"VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT"})
        device = self.device()
        self.webpush.side_effect = pywebpush.webpush  # the real one
        with (
            override_settings(**{**keys, "VAPID_SUBJECT": "mailto:us@example.com"}),
            patch("requests.Session.post", return_value=Mock(status_code=201)) as post,
        ):
            outcome = push.deliver(device, push.test_message(), ttl=60)
        self.assertEqual(outcome.error, "")
        headers = post.call_args.kwargs["headers"]
        self.assertIn(keys["VAPID_PUBLIC_KEY"], str(headers))
        self.assertNotIn(b"Test alert", post.call_args.kwargs["data"])


class AdminTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))

    def test_reminder_health_has_the_numbers_of_both_channels(self):
        self.device()
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        self.webpush.side_effect = refused(500)
        self.run_worker(ktm(8, 8, 1))
        channels = {row["name"]: row for row in self.client.get("/manage/reminders/").context["channels"]}
        self.assertEqual(
            [channels["Email"][key] for key in ("sent", "failed", "rate")], [2, 0, "100%"]
        )
        self.assertEqual(
            [channels["Phone alerts"][key] for key in ("sent", "failed", "rate")], [1, 1, "50%"]
        )
        page = self.client.get("/manage/reminders/")
        self.assertContains(page, "1 person has phone alerts on")
        self.assertEqual(page.context["browsers"], [{"browser": "Chrome", "number": 1}])

    def test_the_log_can_show_one_channel(self):
        self.device()
        self.trial(ktm(9, 10), custom_name="Secret app")
        self.run_worker(ktm(6, 8, 1))
        rows = self.client.get("/manage/emails/", {"channel": "push"}).context["rows"]
        self.assertEqual([(row["to"], row["subject"]) for row in rows], [("Chrome on Android", "Trial reminder")])
        self.assertNotContains(self.client.get("/manage/emails/"), "Secret app")

    def test_an_alert_that_failed_is_not_counted_as_a_failed_email(self):
        self.device()
        self.webpush.side_effect = refused(500)
        self.trial(ktm(9, 10))
        self.run_worker(ktm(6, 8, 1))
        EmailLog.objects.update(created_at=timezone.now())
        self.assertNotContains(self.client.get("/manage/"), "1 email failed")

    def test_devices_are_not_in_the_django_admin(self):
        self.assertFalse(admin.site.is_registered(PushSubscription))
