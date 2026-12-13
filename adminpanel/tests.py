from datetime import date, timedelta
from decimal import Decimal
from smtplib import SMTPAuthenticationError
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.utils import timezone

from guides.models import CancelGuide, Service
from reminders.models import EmailLog, Reminder, WorkerHeartbeat
from subscriptions.models import Subscription
from subscriptions.services import mark_state

from .models import AuditLog
from .services import popular_custom_names, trial_stats, worker_status

User = get_user_model()
Action = AuditLog.Action
Status = Reminder.Status
SEND = "django.core.mail.EmailMultiAlternatives.send"


class ManageTestCase(TestCase):
    def setUp(self):
        self.staff = User.objects.create_superuser("admin@example.com", "pw")
        self.user = User.objects.create_user("sita@example.com", "pw")
        self.client.force_login(self.staff)

    def trial(self, user=None, ends_in=timedelta(days=2), **fields):
        if "service" not in fields:
            fields.setdefault("custom_name", "Secret diary app")
        return Subscription.objects.create(
            user=user or self.user,
            kind="trial",
            price=Decimal("11.99"),
            trial_end_at=timezone.now() + ends_in,
            **fields,
        )

    def reminder(self, trial=None, remind_in=timedelta(minutes=-1), **fields):
        trial = trial or self.trial()
        return Reminder.objects.create(
            subscription=trial,
            user=trial.user,
            type=Reminder.Type.TRIAL_1D,
            remind_at=timezone.now() + remind_in,
            deadline_at=trial.trial_end_at,
            dedupe_key=f"test:{Reminder.objects.count()}",
            **fields,
        )

    def actions(self):
        return list(AuditLog.objects.order_by("pk").values_list("action", "target"))


class AccessTests(ManageTestCase):
    def test_every_manage_page_is_staff_only(self):
        pk = self.user.pk
        pages = [
            ("get", "/manage/"),
            ("get", "/manage/emails/"),
            ("get", "/manage/users/"),
            ("post", "/manage/send/"),
            ("post", "/manage/reminders/1/retry/"),
            ("post", f"/manage/users/{pk}/suspend/"),
            ("post", f"/manage/users/{pk}/reactivate/"),
            ("get", f"/manage/users/{pk}/delete/"),
            ("post", f"/manage/users/{pk}/delete/"),
        ]
        for method, url in pages:
            with self.subTest(url=url, method=method):
                self.client.force_login(self.user)
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)
                self.client.logout()
                self.assertRedirects(
                    getattr(self.client, method)(url), f"/accounts/login/?next={url}"
                )
        self.assertEqual(self.actions(), [])
        self.assertTrue(User.objects.filter(pk=pk, is_suspended=False).exists())

    def test_changes_need_a_post(self):
        for url in ("send/", "reminders/1/retry/", f"users/{self.user.pk}/suspend/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(f"/manage/{url}").status_code, 405)

    def test_only_staff_see_the_manage_link(self):
        self.assertContains(self.client.get("/"), 'href="/manage/"')
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get("/"), 'href="/manage/"')

    def test_subscription_is_not_in_the_django_admin(self):
        self.assertFalse(admin.site.is_registered(Subscription))


class StatsTests(ManageTestCase):
    def test_cancelled_before_charge_and_kept(self):
        self.trial()
        mark_state(self.trial(), "cancelled")
        mark_state(self.trial(), "cancelled")
        mark_state(self.trial(), "kept")  # becomes a regular subscription, still counted
        late = self.trial(ends_in=timedelta(days=-1), state="ended")
        mark_state(late, "cancelled")  # after the charge
        Subscription.objects.create(
            user=self.user,
            kind="regular",
            custom_name="Internet",
            price=1500,
            next_charge_date=date(2030, 1, 1),
        )
        self.assertEqual(trial_stats(), {"added": 5, "cancelled_in_time": 2, "kept": 1})

    def test_custom_names_are_counted_per_person_and_hidden_for_one_person(self):
        other = User.objects.create_user("ram@example.com", "pw")
        self.trial(custom_name="Duolingo")
        self.trial(custom_name="Duolingo")
        self.trial(user=other, custom_name="duolingo ")
        self.trial(custom_name="Sita's private thing")
        names = list(popular_custom_names())
        self.assertEqual(names, [{"name": "duolingo", "people": 2}])


class WorkerStatusTests(ManageTestCase):
    def status_after(self, **ago):
        WorkerHeartbeat.objects.update_or_create(
            pk=1, defaults={"last_check_at": timezone.now() - timedelta(**ago)}
        )
        return worker_status()

    def test_running_under_two_minutes(self):
        status = self.status_after(seconds=3)
        self.assertTrue(status["running"])
        self.assertEqual(status["text"], "Running, last check 3 s ago")

    def test_stopped_after_two_minutes(self):
        status = self.status_after(minutes=2)
        self.assertFalse(status["running"])
        self.assertEqual(status["text"], "Stopped, last check 2\xa0minutes ago")

    def test_never_started(self):
        self.assertEqual(worker_status()["text"], "Stopped, it has never run")


class OverviewTests(ManageTestCase):
    def test_next_reminders_show_the_service_and_time_only(self):
        spotify = Service.objects.create(
            name="Spotify", slug="spotify", category="entertainment", brand_color="#1ED760"
        )
        self.reminder(self.trial(service=spotify), remind_in=timedelta(hours=1))
        self.reminder(self.trial(), remind_in=timedelta(hours=2))
        page = self.client.get("/manage/")
        self.assertContains(page, "Spotify")
        self.assertContains(page, "Typed by the user")
        self.assertNotContains(page, "Secret diary app")
        self.assertNotContains(page, "sita@example.com")

    def test_only_ten_are_listed_soonest_first(self):
        trial = self.trial()
        for hours in range(12, 0, -1):
            self.reminder(trial, remind_in=timedelta(hours=hours))
        rows = self.client.get("/manage/").context["next_reminders"]
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows, sorted(rows, key=lambda row: row["time"]))

    def test_failed_reminder_shows_its_error_and_a_retry_button(self):
        failed = self.reminder(status=Status.FAILED, last_error="TimeoutError: timed out")
        page = self.client.get("/manage/")
        self.assertContains(page, "TimeoutError: timed out")
        self.assertContains(page, f"/manage/reminders/{failed.pk}/retry/")
        self.assertNotContains(page, "Secret diary app")

    def test_no_retry_button_when_the_deadline_has_passed(self):
        trial = self.trial(ends_in=timedelta(hours=-1))
        failed = self.reminder(trial, status=Status.FAILED)
        page = self.client.get("/manage/")
        self.assertNotContains(page, f"/manage/reminders/{failed.pk}/retry/")
        self.assertContains(page, "Too late")

    def test_old_and_unchecked_guides_need_a_review(self):
        today = timezone.localdate()
        for name, checked in [
            ("Old", today - timedelta(days=91)),
            ("Unchecked", None),
            ("Fresh", today - timedelta(days=90)),
        ]:
            service = Service.objects.create(
                name=name, slug=name.lower(), category="ai", brand_color="#000000"
            )
            CancelGuide.objects.create(
                service=service, steps="x", official_url="https://x.com", last_verified=checked
            )
        guides = self.client.get("/manage/").context["guides_to_review"]
        self.assertEqual([g.service.name for g in guides], ["Old", "Unchecked"])


class RetryTests(ManageTestCase):
    def retry(self, reminder):
        return self.client.post(f"/manage/reminders/{reminder.pk}/retry/", follow=True)

    def test_failed_reminder_is_queued_again_and_logged(self):
        failed = self.reminder(status=Status.FAILED, attempts=3, last_error="timed out")
        self.retry(failed)
        failed.refresh_from_db()
        self.assertEqual((failed.status, failed.attempts), (Status.PENDING, 0))
        self.assertEqual(failed.last_error, "")
        self.assertEqual(self.actions(), [(Action.RETRY, f"Reminder {failed.pk}")])

    def test_a_sent_reminder_is_never_sent_again(self):
        sent = self.reminder(status=Status.SENT)
        self.assertContains(self.retry(sent), "cannot be retried")
        sent.refresh_from_db()
        self.assertEqual(sent.status, Status.SENT)
        self.assertEqual(self.actions(), [])

    def test_too_late_to_retry(self):
        failed = self.reminder(self.trial(ends_in=timedelta(hours=-1)), status=Status.FAILED)
        self.retry(failed)
        failed.refresh_from_db()
        self.assertEqual(failed.status, Status.FAILED)
        self.assertEqual(self.actions(), [])


class SendNowTests(ManageTestCase):
    def send(self):
        return self.client.post("/manage/send/", follow=True)

    def test_sends_what_is_due_and_logs_it(self):
        self.reminder()
        self.reminder(remind_in=timedelta(hours=1))
        self.assertContains(self.send(), "1 reminder sent.")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.actions(), [(Action.SEND_NOW, "1 reminder due")])

    def test_nothing_due(self):
        self.assertContains(self.send(), "No reminders are due.")
        self.assertEqual(self.actions(), [(Action.SEND_NOW, "0 reminders due")])

    def test_button_does_not_make_a_stopped_worker_look_alive(self):
        self.reminder()
        self.assertContains(self.send(), "Stopped, it has never run")

    def test_a_failed_email_is_explained_not_a_crash(self):
        self.reminder()
        with patch(SEND, side_effect=TimeoutError("timed out")):
            page = self.send()
        self.assertContains(page, "0 reminders sent. 1 was not sent")

    def test_rejected_gmail_login_is_explained(self):
        self.reminder()
        with patch(SEND, side_effect=SMTPAuthenticationError(535, b"no")):
            self.send()
            page = self.send()  # the second time it is already known
        self.assertContains(page, "Gmail rejected the login", count=2)  # message and card


class EmailLogTests(ManageTestCase):
    def setUp(self):
        super().setUp()
        self.log("sent", days_ago=0)
        self.log("failed", days_ago=5, error="TimeoutError: timed out")

    def log(self, status, days_ago, error=""):
        row = EmailLog.objects.create(
            user=self.user,
            subject="Your Spotify trial ends today",
            to_address="sita@example.com",
            status=status,
            error=error,
        )
        EmailLog.objects.filter(pk=row.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )

    def statuses(self, **filters):
        page = self.client.get("/manage/emails/", filters)
        return [row.status for row in page.context["page"]]

    def test_shows_errors_but_never_the_subject(self):
        page = self.client.get("/manage/emails/")
        self.assertContains(page, "TimeoutError: timed out")
        self.assertNotContains(page, "Spotify")

    def test_filters(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        today = timezone.localdate().isoformat()
        self.assertEqual(self.statuses(), ["sent", "failed"])
        self.assertEqual(self.statuses(status="failed"), ["failed"])
        self.assertEqual(self.statuses(start=yesterday), ["sent"])
        self.assertEqual(self.statuses(end=yesterday), ["failed"])
        self.assertEqual(self.statuses(start=today, end=today), ["sent"])

    def test_bad_filters_are_explained(self):
        page = self.client.get("/manage/emails/", {"start": "2026-03-02", "end": "2026-03-01"})
        self.assertContains(page, "Pick an end date on or after the start date.")
        page = self.client.get("/manage/emails/", {"start": "nonsense", "page": "x"})
        self.assertEqual(page.status_code, 200)

    def test_page_links_keep_the_filter(self):
        for _ in range(50):
            self.log("sent", days_ago=0)
        page = self.client.get("/manage/emails/", {"status": "sent"})
        self.assertContains(page, "?status=sent&amp;page=2")
        self.assertEqual(len(self.statuses(status="sent", page=2)), 1)


class UserTests(ManageTestCase):
    def post(self, action, user=None):
        pk = (user or self.user).pk
        return self.client.post(f"/manage/users/{pk}/{action}/", follow=True)

    def test_search_by_email(self):
        page = self.client.get("/manage/users/", {"q": "SITA"})
        self.assertContains(page, "sita@example.com")
        self.assertNotContains(page, "admin@example.com</td>")
        self.assertContains(self.client.get("/manage/users/", {"q": "zzz"}), "No account")

    def test_suspend_and_reactivate(self):
        self.post("suspend")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_suspended)
        self.post("suspend")  # again: nothing changes, nothing is logged
        self.post("reactivate")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_suspended)
        name = f"User {self.user.pk}"
        self.assertEqual(self.actions(), [(Action.SUSPEND, name), (Action.REACTIVATE, name)])

    def test_delete_asks_first_then_removes_everything(self):
        self.reminder()
        pk = self.user.pk
        self.assertContains(self.client.get(f"/manage/users/{pk}/delete/"), "sita@example.com")
        self.assertTrue(User.objects.filter(pk=pk).exists())
        self.post("delete")
        self.assertFalse(User.objects.filter(pk=pk).exists())
        self.assertFalse(Subscription.objects.exists() or Reminder.objects.exists())
        self.assertEqual(self.actions(), [(Action.DELETE, f"User {pk}")])

    def test_staff_accounts_cannot_be_suspended_or_deleted_here(self):
        other = User.objects.create_user("boss@example.com", "pw", is_staff=True)
        for account in (self.staff, other):
            for action in ("suspend", "delete"):
                with self.subTest(account=account.email, action=action):
                    self.assertEqual(self.post(action, account).status_code, 404)
        self.assertEqual(self.actions(), [])


class AuditLogTests(ManageTestCase):
    def service_form(self, **changes):
        return {
            "name": "Spotify",
            "slug": "spotify",
            "category": "entertainment",
            "region": "global",
            "brand_color": "#1ED760",
            "default_cycle": "monthly",
            "sort_order": "10",
            "is_active": "on",
            "cancel_guides-TOTAL_FORMS": "0",
            "cancel_guides-INITIAL_FORMS": "0",
            **changes,
        }

    def test_service_edits_in_the_django_admin_are_logged(self):
        self.client.post("/admin/guides/service/add/", self.service_form())
        service = Service.objects.get()
        url = f"/admin/guides/service/{service.pk}"
        self.client.post(f"{url}/change/", self.service_form(name="Spotify Premium"))
        self.client.post(f"{url}/delete/", {"post": "yes"})
        self.assertEqual(
            self.actions(),
            [
                (Action.ADD, "Service: Spotify"),
                (Action.CHANGE, "Service: Spotify Premium"),
                (Action.DELETE, "Service: Spotify Premium"),
            ],
        )

    def test_edits_in_the_service_list_are_logged(self):
        service = Service.objects.create(
            name="Zoom", slug="zoom", category="work", brand_color="#000000"
        )
        self.client.post(
            "/admin/guides/service/",
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-0-id": service.pk,
                "form-0-sort_order": "5",
                "_save": "Save",
            },
        )
        self.assertEqual(self.actions(), [(Action.CHANGE, "Service: Zoom")])

    def test_guide_edits_are_logged(self):
        service = Service.objects.create(
            name="Zoom", slug="zoom", category="work", brand_color="#000000"
        )
        guide = CancelGuide.objects.create(service=service, steps="a", official_url="https://x.com")
        self.client.post(
            f"/admin/guides/cancelguide/{guide.pk}/change/",
            {"service": service.pk, "steps": "b", "official_url": "https://x.com"},
        )
        self.assertEqual(self.actions(), [(Action.CHANGE, "Cancel guide: Zoom")])

    def test_deleting_a_user_in_the_django_admin_is_logged_without_the_email(self):
        pk = self.user.pk
        self.client.post(f"/admin/accounts/user/{pk}/delete/", {"post": "yes"})
        self.assertEqual(self.actions(), [(Action.DELETE, f"User {pk}")])

    def test_log_is_read_only_in_the_django_admin(self):
        row = AuditLog.objects.create(admin=self.staff, action=Action.RETRY, target="Reminder 1")
        url = "/admin/adminpanel/auditlog/"
        self.assertContains(self.client.get(url), "Reminder 1")
        self.assertEqual(self.client.get(f"{url}add/").status_code, 403)
        self.assertEqual(self.client.post(f"{url}{row.pk}/change/", {}).status_code, 403)
        self.assertEqual(self.client.post(f"{url}{row.pk}/delete/").status_code, 403)

    def test_rows_outlive_the_admin_who_made_them(self):
        AuditLog.objects.create(admin=self.staff, action=Action.RETRY, target="Reminder 1")
        self.staff.delete()
        self.assertEqual(str(AuditLog.objects.get().who), "Deleted account")
