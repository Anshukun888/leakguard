"""Tests for the pages under /manage/: users, catalog, feedback, settings and privacy."""

import re
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core import mail
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import resolve
from django.utils import timezone

from core.models import SiteSettings
from feedback.models import Feedback
from guides.models import CancelGuide, Category, Service
from guides.services import seed_services
from reminders.models import EmailLog, Reminder, WorkerHeartbeat
from reminders.services import settings_for
from subscriptions.models import Subscription

from .models import AuditLog
from .services import mask_address, mask_addresses, safe_subject
from .tests import SEND, Action, ManageTestCase, Status, User, every_url

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0h1v1z"/></svg>'


class PageTestCase(ManageTestCase):
    def service(self, name="Zoom", **fields):
        category = Category.objects.get(slug="work")
        return Service.objects.create(
            name=name,
            slug=name.lower(),
            **{"category": category, "brand_color": "#000000", **fields},
        )

    def post(self, url, data=None):
        return self.client.post(f"/manage/{url}", data or {}, follow=True)

    def get(self, url, data=None):
        return self.client.get(f"/manage/{url}", data or {})


class AttentionTests(PageTestCase):
    def test_lists_only_what_staff_can_act_on(self):
        guide = CancelGuide.objects.create(
            service=self.service(), steps="Go", official_url="https://x.com"
        )
        feedback = Feedback.objects.create(user=self.user, rating=4, message="Nice")
        page = self.get("")
        self.assertContains(page, "The email worker is stopped")
        self.assertContains(page, "1 new feedback message<")
        self.assertContains(page, '1<span class="lg-hide"> new</span>')  # in the menu
        self.assertContains(page, "1 cancel guide to check again")
        self.assertContains(page, "/manage/guides/?review=needed")

        WorkerHeartbeat.objects.update_or_create(
            pk=1, defaults={"last_check_at": timezone.now()}
        )
        CancelGuide.objects.filter(pk=guide.pk).update(last_verified=timezone.localdate())
        Feedback.objects.filter(pk=feedback.pk).update(is_reviewed=True)
        page = self.get("")
        for gone in ("The email worker is stopped", "new feedback message", "to check again"):
            self.assertNotContains(page, gone)
        self.assertContains(page, "Every guide was checked in the last 90 days.")

    def test_activity_is_counts_and_admin_actions(self):
        for email in ("ram@example.com", "gita@example.com"):
            User.objects.create_user(email, "pw")
        failed = {"user": self.user, "to_address": "sita@example.com", "subject": "Your Zoom trial"}
        EmailLog.objects.create(**failed, status="failed")
        AuditLog.objects.create(admin=self.staff, action=Action.SUSPEND, target="User 9")
        page = self.get("")
        self.assertContains(page, "3 people signed up")
        self.assertContains(page, "1 email failed")
        self.assertContains(page, "Suspended: User 9")
        for private in ("ram@example.com", "sita@example.com", "Zoom"):
            self.assertNotContains(page, private)

    def test_retry_all_goes_back_to_the_overview(self):
        self.reminder(status=Status.FAILED, attempts=3)
        page = self.get("", {"range": "30d"})
        self.assertContains(page, "1 can still arrive in time.")
        back = "/manage/?range=30d"
        response = self.client.post("/manage/reminders/retry-all/", {"next": back})
        self.assertRedirects(response, back)


class PrivacyTests(PageTestCase):
    def test_no_page_shows_what_a_user_tracks(self):
        """Seeds trials with words that can only come from a subscription, then reads
        the HTML of every page."""
        end = datetime(2031, 11, 23, 13, 47, tzinfo=ZoneInfo("Asia/Kathmandu"))
        netflix = self.service("Netflix")
        CancelGuide.objects.create(service=netflix, steps="Go", official_url="https://x.com")
        Feedback.objects.create(user=self.user, rating=4, message="Nice")
        for pk in range(1, 4):  # the pages below open number 1, whatever it is
            User.objects.get_or_create(pk=pk, defaults={"email": f"person{pk}@example.com"})
        for user in User.objects.all():
            for what in ({"service": netflix}, {"custom_name": "Secret diary app"}):
                trial = Subscription.objects.create(
                    user=user, kind="trial", price=Decimal("8642.19"), trial_end_at=end, **what
                )
                failed = self.reminder(
                    trial,
                    status=Status.FAILED,
                    attempts=1,
                    last_error=f"SMTPRecipientsRefused: {{'{user.email}': (550, b'no')}}",
                )
                EmailLog.objects.create(
                    user=user,
                    reminder=failed,
                    subject=f"Your {trial.display_name} trial ends in 3 days (LeakGuard)",
                    to_address=user.email,
                    status="failed",
                    error=failed.last_error,
                )
        self.reminder(Subscription.objects.filter(service=netflix).first())

        secrets = ["Secret diary app", "8642", "8,642", "2031", "23 Nov", "Nov 23", "1:47"]
        catalog = {"services", "service_edit", "service_delete", "guides", "guide_edit"}
        catalog |= {"guide_add", "guide_delete", "reminders", "analytics", "analytics_export", "analytics_data"}
        opened = 0
        for url in every_url():
            page = self.client.get(url, follow=True)
            if page.status_code == 405:
                continue
            opened += 1
            html = re.sub(r"csrfmiddlewaretoken\" value=\"\w+", "", page.content.decode())
            with self.subTest(url=url):
                self.assertEqual(page.status_code, 200)
                for secret in secrets:
                    self.assertNotIn(secret, html)
                if resolve(url).url_name not in catalog:
                    self.assertNotIn("Netflix", html)
                else:  # a page with service names never names a user
                    self.assertNotIn("sita", html)
        self.assertGreater(opened, 20)

    def test_masking(self):
        self.assertEqual(mask_address("sita@gmail.com"), "s***@gmail.com")
        self.assertEqual(
            mask_addresses("{'sita.k+x@gmail.com': (550, b'<ram@x.co.uk> no')}"),
            "{'s***@gmail.com': (550, b'<r***@x.co.uk> no')}",
        )

    def test_subjects_keep_only_the_kind_of_email(self):
        for subject, shown in {
            "Your Netflix trial ends in 3 days (LeakGuard)": "Trial reminder",
            "Your Netflix subscription renews tomorrow (LeakGuard)": "Renewal reminder",
            "Netflix trial added, it ends in 3 days (LeakGuard)": "Item added",
            "Netflix trial changed, it now ends tomorrow (LeakGuard)": "Date changed",
            "Your Netflix trial was deleted (LeakGuard)": "Item deleted",
            "": "Reminder",
        }.items():
            with self.subTest(subject=subject):
                self.assertEqual(safe_subject(subject), shown)


class MenuTests(PageTestCase):
    def test_menu_marks_the_current_page(self):
        service = self.service()
        page = self.get(f"services/{service.pk}/")
        here = 'class="lg-side-link" href="/manage/services/" aria-current="page"'
        self.assertContains(page, here)
        self.assertContains(page, 'aria-current="page"', count=1)


class SearchTests(PageTestCase):
    def test_finds_users_by_email_and_services_by_name(self):
        self.service("Sitara")
        page = self.get("search/", {"q": "SITA"})
        self.assertContains(page, f'href="/manage/users/{self.user.pk}/"')
        self.assertContains(page, "Sitara")
        self.assertContains(self.get("search/", {"q": "zzz"}), "No user or service matches")
        self.assertContains(self.get("search/"), "Type a part of an email address")

    def test_a_trial_never_shows_up(self):
        self.trial(custom_name="Secret diary app")
        self.assertNotContains(self.get("search/", {"q": "Secret"}), "diary")


class PanelTests(PageTestCase):
    """static/js/admin.js opens forms and questions next to the list."""

    headers = {"X-Panel": "1"}

    def test_a_form_comes_without_the_page_and_says_where_to_go(self):
        page = self.client.get("/manage/categories/add/", headers=self.headers)
        self.assertContains(page, "data-panel-body")
        self.assertNotContains(page, "<html")
        wrong = self.client.post("/manage/categories/add/", {"name": ""}, headers=self.headers)
        self.assertContains(wrong, 'aria-invalid="true"')
        self.assertContains(wrong, "data-panel-body")
        data = {"name": "Health", "sort_order": "5"}
        saved = self.client.post("/manage/categories/add/", data, headers=self.headers)
        self.assertEqual(saved.json(), {"go": "/manage/categories/"})
        self.assertContains(self.get("categories/"), "Category added.")

    def test_a_question_and_a_refusal_come_without_the_page(self):
        zoom = self.service("Zoom")
        url = f"/manage/services/{zoom.pk}/delete/"
        self.assertContains(self.client.get(url, headers=self.headers), "Delete Zoom?")
        self.trial(service=zoom)
        page = self.client.get(url, headers=self.headers)
        self.assertContains(page, "Can&#x27;t delete Zoom: 1 subscription uses it.")
        self.assertNotContains(page, "<html")


class UserPageTests(PageTestCase):
    def act(self, name, user=None):
        return self.post(f"users/{(user or self.user).pk}/{name}/")

    def test_list_has_search_status_filter_and_a_count_only(self):
        self.trial()
        self.trial()
        User.objects.create_user("ram@example.com", "pw", is_suspended=True)
        page = self.get("users/", {"q": "SITA"})
        self.assertContains(page, "sita@example.com")
        self.assertNotContains(page, "ram@example.com")
        self.assertEqual(page.context["rows"][0].trial_count, 2)
        suspended = self.get("users/", {"status": "suspended"}).context["rows"]
        self.assertEqual([user.email for user in suspended], ["ram@example.com"])
        self.assertContains(self.get("users/", {"q": "zzz"}), "No account matches.")

    def add(self, **changes):
        data = {
            "email": "New@example.com",
            "role": "test",
            "password1": "Himalaya-trek-42",
            "password2": "Himalaya-trek-42",
            **changes,
        }
        return self.post("users/add/", data)

    def test_add_a_test_account(self):
        self.assertContains(self.add(), "User added.")
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(user.check_password("Himalaya-trek-42"))
        self.assertTrue(hasattr(user, "reminder_settings"))
        self.assertEqual(self.actions(), [(Action.ADD, f"User {user.pk} (test account)")])

    def test_add_staff(self):
        self.add(role="staff")
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_wrong_answers_add_nobody(self):
        for changes in ({"email": "sita@example.com"}, {"password2": "x"}, {"role": "boss"}):
            with self.subTest(changes=changes):
                self.assertContains(self.add(**changes), 'aria-invalid="true"')
        self.assertEqual((User.objects.count(), self.actions()), (2, []))

    def test_every_action_asks_first(self):
        for name in ("suspend", "make-staff", "reset-password", "delete"):
            with self.subTest(name=name):
                page = self.get(f"users/{self.user.pk}/{name}/")
                self.assertRegex(page.context["heading"], r"sita@example.com.*\?$")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_suspended or self.user.is_staff)
        self.assertEqual((len(mail.outbox), self.actions()), (0, []))
        self.assertEqual(self.get(f"users/{self.user.pk}/nonsense/").status_code, 404)

    def test_suspend_and_reactivate(self):
        self.assertContains(self.act("suspend"), "sita@example.com suspended.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_suspended)
        self.act("suspend")  # again: nothing changes, nothing is logged
        self.act("reactivate")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_suspended)
        name = f"User {self.user.pk}"
        self.assertEqual(self.actions(), [(Action.SUSPEND, name), (Action.REACTIVATE, name)])

    def test_reactivate_also_turns_on_an_account_that_was_turned_off(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.act("reactivate")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_make_and_remove_staff(self):
        self.act("make-staff")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_staff)
        self.act("remove-staff")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)
        name = f"User {self.user.pk}"
        self.assertEqual(self.actions(), [(Action.MAKE_STAFF, name), (Action.REMOVE_STAFF, name)])

    def test_delete_removes_everything(self):
        self.reminder()
        pk = self.user.pk
        self.assertContains(self.act("delete"), "sita@example.com deleted.")
        self.assertFalse(User.objects.filter(pk=pk).exists())
        self.assertFalse(Subscription.objects.exists() or Reminder.objects.exists())
        self.assertEqual(self.actions(), [(Action.DELETE, f"User {pk}")])

    def test_nobody_can_change_their_own_account(self):
        for name in ("suspend", "remove-staff", "delete"):
            with self.subTest(name=name):
                self.assertContains(self.act(name, self.staff), "your own account")
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_staff and not self.staff.is_suspended)
        self.assertEqual(self.actions(), [])

    def test_staff_cannot_change_a_superuser(self):
        helper = User.objects.create_user("helper@example.com", "pw", is_staff=True)
        self.client.force_login(helper)
        for name in ("suspend", "remove-staff", "delete", "reset-password"):
            with self.subTest(name=name):
                self.assertContains(self.act(name, self.staff), "Only a superuser")
        self.assertEqual((len(mail.outbox), self.actions()), (0, []))

    def test_password_reset_email_works_once(self):
        self.assertContains(self.act("reset-password"), "Password reset email sent")
        self.assertEqual(self.actions(), [(Action.RESET_EMAIL, f"User {self.user.pk}")])
        (message,) = mail.outbox
        self.assertEqual(message.to, ["sita@example.com"])
        link = re.search(r"http://\S+?(/accounts/reset/\S+)", message.body)[1]

        self.client.logout()
        page = self.client.get(link, follow=True)
        self.assertContains(page, "Choose a new password")
        new = {"new_password1": "Himalaya-trek-42", "new_password2": "Himalaya-trek-42"}
        page = self.client.post(page.redirect_chain[-1][0], new, follow=True)
        self.assertContains(page, "Password changed.")
        self.assertTrue(self.client.login(username="sita@example.com", password="Himalaya-trek-42"))
        self.client.logout()
        self.assertContains(self.client.get(link, follow=True), "This link no longer works")

    def test_password_reset_problems_are_explained(self):
        with patch(SEND, side_effect=TimeoutError("timed out")):
            self.assertContains(self.act("reset-password"), "The email could not be sent.")
        self.user.set_unusable_password()
        self.user.save()
        self.assertContains(self.act("reset-password"), "logs in with Google")
        self.assertEqual(self.actions(), [])


class LogoFolderTestCase(PageTestCase):
    """Uploads go to a folder that is deleted after the test."""

    def setUp(self):
        super().setUp()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        setting = override_settings(MEDIA_ROOT=Path(folder.name))
        setting.enable()
        self.addCleanup(setting.disable)


class ServicePageTests(LogoFolderTestCase):
    def data(self, **changes):
        return {
            "name": "Duolingo",
            "slug": "",
            "category": Category.objects.get(slug="learning").pk,
            "region": "global",
            "aliases": "duo",
            "brand_color": "#58CC02",
            "default_cycle": "yearly",
            "website": "https://www.duolingo.com",
            "sort_order": "5",
            "is_active": "on",
            **changes,
        }

    def test_add_edit_and_delete(self):
        self.assertContains(self.post("services/add/", self.data()), "Service added.")
        service = Service.objects.get()
        self.assertEqual((service.slug, service.category.name), ("duolingo", "Learning"))
        edited = self.data(name="Duolingo Super", slug="duolingo")
        del edited["is_active"]
        self.assertContains(self.post(f"services/{service.pk}/", edited), "Service saved.")
        service.refresh_from_db()
        self.assertEqual((service.name, service.is_active), ("Duolingo Super", False))
        self.assertContains(self.get(f"services/{service.pk}/delete/"), "Delete Duolingo Super?")
        self.assertTrue(Service.objects.exists())
        self.assertContains(self.post(f"services/{service.pk}/delete/"), "Service deleted.")
        self.assertFalse(Service.objects.exists())
        self.assertEqual(
            self.actions(),
            [
                (Action.ADD, "Service: Duolingo"),
                (Action.CHANGE, "Service: Duolingo Super"),
                (Action.DELETE, "Service: Duolingo Super"),
            ],
        )

    def test_wrong_answers_are_explained(self):
        self.service("Zoom")
        for changes, text in [
            ({"name": "zoom"}, "zoom is already in the list."),
            ({"name": "Other", "slug": "zoom"}, "Slug already exists."),
            ({"brand_color": "red;}"}, "Use a hex colour"),
            ({"name": "नेपाल"}, "Type a slug"),
            ({"category": ""}, "Choose a category."),
            ({"website": "javascript:alert(1)"}, "Enter a valid URL."),
        ]:
            with self.subTest(changes=changes):
                self.assertContains(self.post("services/add/", self.data(**changes)), text)
        self.assertEqual((Service.objects.count(), self.actions()), (1, []))

    def test_an_empty_name_gets_one_message(self):
        page = self.post("services/add/", self.data(name=""))
        self.assertContains(page, "Enter the name of the service.")
        self.assertNotContains(page, "Type a slug")

    def test_a_service_people_track_cannot_be_deleted(self):
        zoom = self.service()
        self.trial(service=zoom)
        page = self.post(f"services/{zoom.pk}/delete/")
        self.assertContains(page, "Can&#x27;t delete Zoom: 1 subscription uses it.")
        self.assertTrue(Service.objects.filter(pk=zoom.pk).exists())
        self.assertEqual(self.actions(), [])

    def test_filters_and_pages(self):
        for number in range(26):
            self.service(f"App{number:02}")
        self.service("Zoom", category=Category.objects.get(slug="ai"))
        self.assertEqual(len(self.get("services/").context["rows"]), 25)
        self.assertEqual(len(self.get("services/", {"page": 2}).context["rows"]), 2)
        ai = {"category": Category.objects.get(slug="ai").pk}
        self.assertEqual([s.name for s in self.get("services/", ai).context["rows"]], ["Zoom"])
        self.assertContains(self.get("services/", {"q": "nope"}), "No service matches.")

    def upload(self, name, content, **changes):
        return self.post(
            "services/add/",
            self.data(uploaded_logo=SimpleUploadedFile(name, content), **changes),
        )

    def test_uploaded_logo_is_used_everywhere_and_served_safely(self):
        self.upload("my logo.SVG", SVG)
        service = Service.objects.get()
        self.assertEqual(service.logo_url, "/media/logos/duolingo.svg")
        self.assertContains(self.get(f"services/{service.pk}/"), f'src="{service.logo_url}"')
        self.client.logout()
        Service.objects.filter(pk=service.pk).update(slug="spotify")  # one that the landing page shows
        self.assertContains(self.client.get("/"), f'src="{service.logo_url}"')
        response = self.client.get(service.logo_url)
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertIn("sandbox", response["Content-Security-Policy"])
        response.close()
        self.assertEqual(self.client.get("/media/logos/nope.svg").status_code, 404)
        self.assertEqual(self.client.get("/media/logos/..%2f..%2f.env").status_code, 404)

    def test_replacing_removing_and_deleting_clean_up_the_old_file(self):
        self.upload("a.png", PNG)
        service = Service.objects.get()
        storage, first = service.uploaded_logo.storage, service.uploaded_logo.name
        edit = f"services/{service.pk}/"
        new = SimpleUploadedFile("b.svg", SVG)
        self.post(edit, self.data(slug="duolingo", uploaded_logo=new))
        service.refresh_from_db()
        second = service.uploaded_logo.name
        self.assertEqual((storage.exists(first), storage.exists(second)), (False, True))
        self.post(edit, self.data(slug="duolingo"))  # no new file: the logo stays
        self.assertTrue(storage.exists(second))
        self.post(edit, self.data(slug="duolingo", **{"uploaded_logo-clear": "on"}))
        service.refresh_from_db()
        self.assertEqual((service.logo_url, storage.exists(second)), ("", False))

    def test_unsafe_and_wrong_files_are_refused(self):
        files = [
            ("a.png", PNG + b"0" * 200 * 1024, "larger than 200 KB"),
            ("a.png", b"<html>", "not a real PNG"),
            ("a.jpg", PNG, "Choose an SVG or PNG file."),
            ("a.svg", b"not xml", "damaged"),
            ("a.svg", SVG.replace(b"<path", b"<script>alert(1)</script><path"), "scripts"),
            ("a.svg", SVG.replace(b"<path", b'<path onload="alert(1)"'), "scripts"),
            ("a.svg", SVG.replace(b"<path", b'<a href="javascript:alert(1)"/><path'), "scripts"),
            ("a.svg", b'<!DOCTYPE svg [<!ENTITY a "b">]>' + SVG, "scripts"),
        ]
        for name, content, text in files:
            with self.subTest(name=name, text=text, start=content[:60]):
                self.assertContains(self.upload(name, content), text)
        self.assertFalse(Service.objects.exists())

    def test_every_built_in_svg_would_pass_the_check(self):
        from django.conf import settings

        from guides.logos import is_safe_svg

        for path in (settings.BASE_DIR / "static" / "logos").glob("*.svg"):
            with self.subTest(path=path.name):
                self.assertTrue(is_safe_svg(path.read_bytes()))

    def test_seeding_again_keeps_the_uploaded_logo(self):
        seed_services()
        spotify = Service.objects.get(slug="spotify")
        Service.objects.filter(pk=spotify.pk).update(uploaded_logo="logos/mine.png")
        Category.objects.filter(slug="ai").update(slug="ai-tools")
        seed_services()
        spotify.refresh_from_db()
        self.assertEqual(spotify.logo_url, "/media/logos/mine.png")
        self.assertEqual(Category.objects.count(), 9)  # the renamed one is found by its name


class CustomNamesTests(PageTestCase):
    def test_report_links_to_a_filled_in_form(self):
        other = User.objects.create_user("ram@example.com", "pw")
        for user in (self.user, other):
            self.trial(user=user, custom_name="headspace app")
            self.trial(user=user, custom_name="zoom")
        self.trial(custom_name="Only mine")
        self.service("Zoom")
        page = self.get("custom-services/")
        self.assertContains(page, "/manage/services/add/?name=headspace%20app")
        self.assertContains(page, "Already in the catalog", count=1)
        self.assertNotContains(page, "Only mine")
        form = self.get("services/add/", {"name": "headspace app"}).context["form"]
        self.assertEqual((form["name"].value(), form["slug"].value()), ("Headspace App", "headspace-app"))


    def test_search_uses_the_rules_of_the_picker(self):
        other = User.objects.create_user("ram@example.com", "pw")
        for user in (self.user, other):
            self.trial(user=user, custom_name="headspace app")
            self.trial(user=user, custom_name="duolingo")
        page = self.get("custom-services/", {"q": "hedspace"})
        self.assertContains(page, "headspace app")
        self.assertNotContains(page, "duolingo")
        self.assertContains(self.get("custom-services/", {"q": "xyz"}), "No name matches")

    def test_a_name_that_looks_like_a_service_says_which_one(self):
        other = User.objects.create_user("ram@example.com", "pw")
        for user in (self.user, other):
            self.trial(user=user, custom_name="netflx")
        self.service("Netflix")
        self.assertContains(self.get("custom-services/"), "Looks like Netflix")


class ServiceSearchTests(PageTestCase):
    def names(self, query):
        return [service.name for service in self.get("services/", query).context["rows"]]

    def setUp(self):
        super().setUp()
        self.service("Zoom", sort_order=1)
        self.service("Netflix", sort_order=2, is_active=False)
        self.service("ChatGPT", sort_order=3, aliases="openai, gpt")
        self.service("My Netbank", sort_order=4, slug="bank")

    def service(self, name="Zoom", **fields):
        fields.setdefault("slug", name.lower())
        category = Category.objects.get(slug="work")
        return Service.objects.create(
            name=name, **{"category": category, "brand_color": "#000000", **fields}
        )

    def test_list_uses_the_rules_of_the_picker_and_shows_hidden_ones_too(self):
        self.assertEqual(self.names({"q": "netflx"}), ["Netflix"])
        self.assertEqual(self.names({"q": "openai"}), ["ChatGPT"])
        self.assertEqual(self.names({"q": "net"}), ["Netflix", "My Netbank"])

    def test_search_and_category_work_together(self):
        design = Category.objects.get(slug="design")
        self.assertEqual(self.names({"q": "net", "category": design.pk}), [])

    def test_the_field_at_the_top_uses_them_too(self):
        self.assertContains(self.get("search/", {"q": "netflx"}), "Netflix")


class CategoryPageTests(PageTestCase):
    def test_add_edit_and_delete(self):
        self.assertContains(
            self.post("categories/add/", {"name": "Health", "sort_order": "5"}), "Category added."
        )
        health = Category.objects.get(slug="health")
        data = {"name": "Health and sport", "slug": "health", "sort_order": "6"}
        self.assertContains(self.post(f"categories/{health.pk}/", data), "Category saved.")
        self.assertContains(self.get(f"categories/{health.pk}/delete/"), "Health and sport?")
        self.assertContains(self.post(f"categories/{health.pk}/delete/"), "Category deleted.")
        self.assertFalse(Category.objects.filter(slug="health").exists())
        self.assertEqual(
            [action for action, _ in self.actions()], [Action.ADD, Action.CHANGE, Action.DELETE]
        )

    def test_a_category_in_use_cannot_be_deleted(self):
        self.service("Zoom")
        self.service("Slack", is_active=False)
        work = Category.objects.get(slug="work")
        for method in (self.get, self.post):
            method(f"categories/{work.pk}/delete/")
        page = self.post(f"categories/{work.pk}/delete/")
        self.assertContains(page, "Can&#x27;t delete Work: 2 services use it.")
        self.assertTrue(Category.objects.filter(pk=work.pk).exists())
        self.assertEqual(self.actions(), [])

    def test_the_picker_follows_the_categories(self):
        self.service("Zoom")
        Category.objects.filter(slug="work").update(name="Office")
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/services/"), ">Office</button>")


class GuidePageTests(PageTestCase):
    def data(self, service, **changes):
        return {
            "service": service.pk,
            "steps": "Open settings\nPress cancel",
            "official_url": "https://zoom.us/cancel",
            "last_verified": "",
            **changes,
        }

    def test_add_edit_and_delete(self):
        zoom = self.service()
        self.assertContains(self.post("guides/add/", self.data(zoom)), "Guide added.")
        guide = CancelGuide.objects.get()
        self.post(f"guides/{guide.pk}/", self.data(zoom, steps="One step"))
        guide.refresh_from_db()
        self.assertEqual(guide.step_list, ["One step"])
        self.assertContains(self.post(f"guides/{guide.pk}/delete/"), "Guide deleted.")
        self.assertFalse(CancelGuide.objects.exists())
        target = "Cancel guide: Zoom"
        self.assertEqual(
            self.actions(),
            [(Action.ADD, target), (Action.CHANGE, target), (Action.DELETE, target)],
        )

    def test_wrong_answers_are_explained(self):
        zoom, slack = self.service("Zoom"), self.service("Slack")
        self.post("guides/add/", self.data(zoom))
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        for service, changes, text in [
            (zoom, {}, "Zoom already has a guide."),
            (slack, {"steps": " \n "}, "Write at least one step."),
            (slack, {"last_verified": tomorrow}, "Pick today or an earlier day."),
        ]:
            with self.subTest(text=text):
                page = self.post("guides/add/", self.data(service, **changes))
                self.assertContains(page, text)
        self.assertEqual(CancelGuide.objects.count(), 1)

    def test_needs_review_filter_and_mark_verified(self):
        today = timezone.localdate()
        for name, checked in [
            ("Old", today - timedelta(days=91)),
            ("Unchecked", None),
            ("Fresh", today - timedelta(days=90)),
        ]:
            CancelGuide.objects.create(
                service=self.service(name), steps="x", official_url="https://x.com",
                last_verified=checked,
            )
        rows = self.get("guides/", {"review": "needed"}).context["rows"]
        self.assertEqual([guide.service.name for guide in rows], ["Old", "Unchecked"])
        self.assertTrue(all(guide.needs_review for guide in rows))
        page = self.post(f"guides/{rows[0].pk}/verify/")
        self.assertContains(page, "Guide marked as verified.")
        self.assertEqual(CancelGuide.objects.get(pk=rows[0].pk).last_verified, today)
        self.assertEqual(self.actions(), [(Action.VERIFY, "Cancel guide: Old")])


class TickedRowsTests(PageTestCase):
    def test_marks_every_ticked_guide(self):
        guides = [
            CancelGuide.objects.create(
                service=self.service(name), steps="x", official_url="https://x.com"
            )
            for name in ("One", "Two", "Three")
        ]
        ticked = {"pk": [guides[0].pk, guides[1].pk, "nonsense"]}
        self.assertContains(self.post("guides/verify/", ticked), "2 guides marked as verified.")
        self.assertEqual(CancelGuide.objects.filter(last_verified=None).get(), guides[2])
        self.assertEqual(len(self.actions()), 2)
        self.assertContains(self.post("guides/verify/"), "0 guides marked as verified.")

    def test_marks_every_ticked_message_once(self):
        rows = [Feedback.objects.create(user=self.user, rating=4) for _ in range(2)]
        ticked = {"pk": [row.pk for row in rows]}
        self.assertContains(self.post("feedback/reviewed/", ticked), "2 messages marked as reviewed.")
        self.assertContains(self.post("feedback/reviewed/", ticked), "0 messages marked as reviewed.")
        self.assertEqual(len(self.actions()), 2)


class RetryPageTests(PageTestCase):
    def test_retry_all_takes_only_what_can_still_arrive(self):
        good = [self.reminder(status=Status.FAILED, attempts=3) for _ in range(2)]
        late = self.reminder(self.trial(ends_in=timedelta(hours=-1)), status=Status.FAILED)
        sent = self.reminder(status=Status.SENT)
        self.assertContains(self.post("reminders/retry-all/"), "2 reminders queued again.")
        for reminder, status in [
            (good[0], Status.PENDING),
            (good[1], Status.PENDING),
            (late, Status.FAILED),
            (sent, Status.SENT),
        ]:
            reminder.refresh_from_db()
            self.assertEqual(reminder.status, status)
        self.assertEqual(self.actions(), [(Action.RETRY, "All failed (2 reminders)")])
        self.assertContains(self.post("reminders/send/"), "2 reminders sent.")
        good[0].refresh_from_db()
        self.assertEqual(good[0].status, Status.SENT)

    def test_empty_state(self):
        page = self.get("reminders/")
        self.assertContains(page, "No failed reminders. Everything was delivered.")
        self.assertNotContains(page, "Retry all failed")

    def test_retry_from_the_email_log_goes_back_to_the_same_filter(self):
        failed = self.reminder(status=Status.FAILED, attempts=3)
        for attempt in (1, 2, 3):
            EmailLog.objects.create(
                user=self.user, reminder=failed, to_address="sita@example.com",
                status="failed", attempt_number=attempt, error="timed out for sita@example.com",
            )
        page = self.get("emails/", {"status": "failed"})
        self.assertContains(page, f"/manage/reminders/{failed.pk}/retry/", count=1)
        self.assertContains(page, "s***@example.com")
        url = f"/manage/reminders/{failed.pk}/retry/"
        back = "/manage/emails/?status=failed"
        self.assertRedirects(self.client.post(url, {"next": back}), back)
        failed.refresh_from_db()
        self.assertEqual(failed.status, Status.PENDING)
        outside = self.client.post(url, {"next": "https://evil.example/"})
        self.assertRedirects(outside, "/manage/reminders/")


class FeedbackPageTests(PageTestCase):
    def setUp(self):
        super().setUp()
        for rating in (5, 4, 1):
            Feedback.objects.create(user=self.user, rating=rating, message=f"Message {rating}")

    def test_average_and_filter(self):
        page = self.get("feedback/", {"rating": "1"})
        self.assertContains(page, "3.3 of 5")
        self.assertEqual([item.rating for item in page.context["rows"]], [1])
        self.assertContains(self.get("feedback/", {"rating": "2"}), "No feedback has this rating.")
        self.assertContains(page, 'href="/feedback/export/"')

    def test_mark_reviewed_and_delete(self):
        item = Feedback.objects.first()
        for _ in range(2):  # the second time nothing changes and nothing is logged
            self.assertContains(
                self.post(f"feedback/{item.pk}/reviewed/"), "Feedback marked as reviewed."
            )
        item.refresh_from_db()
        self.assertTrue(item.is_reviewed)
        self.assertContains(self.get(f"feedback/{item.pk}/delete/"), "You cannot undo this.")
        self.assertContains(self.post(f"feedback/{item.pk}/delete/"), "Feedback deleted.")
        self.assertEqual(Feedback.objects.count(), 2)
        target = f"Feedback {item.pk}"
        self.assertEqual(self.actions(), [(Action.REVIEW, target), (Action.DELETE, target)])

    def test_empty_state(self):
        Feedback.objects.all().delete()
        self.assertContains(self.get("feedback/"), "No feedback yet.")


class SettingsPageTests(PageTestCase):
    def save(self, **changes):
        data = {
            "default_send_time": "07:15",
            "sender_name": "LeakGuard Nepal",
            "allowed_currencies": ["NPR", "INR"],
            "default_currency": "NPR",
            **changes,
        }
        return self.post("settings/", data)

    def test_saved_once_and_logged_only_when_something_changed(self):
        self.assertContains(self.save(), "Settings saved.")
        self.save()
        self.assertEqual(SiteSettings.objects.count(), 1)
        self.assertEqual(self.actions(), [(Action.CHANGE, "Site settings")])

    def test_the_settings_are_used(self):
        self.save()
        new = User.objects.create_user("new@example.com", "pw")
        self.assertEqual(settings_for(new).send_time, time(7, 15))
        self.reminder()
        self.post("reminders/send/")
        self.assertTrue(mail.outbox[0].from_email.startswith("LeakGuard Nepal <"))
        self.client.force_login(self.user)
        form = self.client.get("/subscriptions/add/trial/?custom=Gym").context["form"]
        self.assertEqual([value for value, _ in form.fields["currency"].choices], ["NPR", "INR"])
        self.assertEqual(form["currency"].value(), "NPR")

    def test_a_saved_item_keeps_a_currency_that_was_turned_off(self):
        trial = self.trial(currency="USD")
        self.save()
        self.client.force_login(self.user)
        form = self.client.get(f"/subscriptions/{trial.pk}/edit/").context["form"]
        self.assertEqual(form["currency"].value(), "USD")
        self.assertIn("USD", dict(form.fields["currency"].choices))

    def test_quick_add_drops_a_price_in_a_currency_that_is_turned_off(self):
        self.save()
        self.client.force_login(self.user)
        url = "/subscriptions/add/trial/?quick=1&custom=Gym&price=10&currency="
        form = self.client.get(url + "USD").context["form"]
        self.assertEqual((form["currency"].value(), form["price"].value()), ("NPR", None))
        form = self.client.get(url + "INR").context["form"]
        self.assertEqual((form["currency"].value(), form["price"].value()), ("INR", "10"))

    def test_wrong_answers_are_explained(self):
        for changes, text in [
            ({"default_currency": "USD"}, "USD is not ticked above."),
            ({"allowed_currencies": []}, "Tick at least one currency."),
            ({"sender_name": "Me <x@x.com>"}, "Use letters, numbers and spaces only."),
            ({"default_send_time": ""}, "This field is required."),
        ]:
            with self.subTest(changes=changes):
                self.assertContains(self.save(**changes), text)
        self.assertEqual(self.actions(), [])


class AuditPageTests(PageTestCase):
    def test_filters(self):
        helper = User.objects.create_user("helper@example.com", "pw", is_staff=True)
        AuditLog.objects.create(admin=self.staff, action=Action.RETRY, target="Reminder 1")
        AuditLog.objects.create(admin=helper, action=Action.SUSPEND, target="User 9")
        page = self.get("audit/")
        self.assertEqual(len(page.context["rows"]), 2)
        self.assertNotContains(page, "sita@example.com")  # only admins with rows are listed
        for filters in ({"admin": helper.pk}, {"action": "suspend"}):
            rows = self.get("audit/", filters).context["rows"]
            self.assertEqual([row.target for row in rows], ["User 9"])

    def test_code_cannot_change_or_delete_rows_either(self):
        row = AuditLog.objects.create(admin=self.staff, action=Action.RETRY, target="Reminder 1")
        row.target = "Nothing"
        for change in (
            row.save,
            row.delete,
            AuditLog.objects.all().delete,
            lambda: AuditLog.objects.update(target="Nothing"),
        ):
            with self.assertRaises(PermissionDenied):
                change()
        self.assertEqual(AuditLog.objects.get().target, "Reminder 1")
