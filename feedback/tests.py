import csv
from io import StringIO

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Feedback

User = get_user_model()


class FeedbackTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sita@example.com", "pw")
        self.client.force_login(self.user)


class FeedbackFormTests(FeedbackTestCase):
    def test_login_is_required(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/feedback/"), "/accounts/login/?next=/feedback/")

    def test_feedback_is_saved_for_the_logged_in_user(self):
        response = self.client.post(
            "/feedback/", {"rating": "4", "message": "Clear and calm", "user": "999"}, follow=True
        )
        self.assertContains(response, "Feedback sent.")
        saved = Feedback.objects.get()
        self.assertEqual((saved.user, saved.rating), (self.user, 4))
        self.assertEqual(saved.message, "Clear and calm")

    def test_bad_answers_are_refused(self):
        for rating, message in [("", "Good"), ("0", "Good"), ("6", "Good"), ("5", "  ")]:
            with self.subTest(rating=rating, message=message):
                page = self.client.post("/feedback/", {"rating": rating, "message": message})
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, 'aria-invalid="true"')
        self.assertFalse(Feedback.objects.exists())

    def test_footer_links_to_the_form_only_when_logged_in(self):
        self.assertContains(self.client.get("/"), 'href="/feedback/"')
        self.client.logout()
        self.assertNotContains(self.client.get("/"), 'href="/feedback/"')


class FeedbackExportTests(FeedbackTestCase):
    url = "/feedback/export/"

    def rows(self):
        staff = User.objects.create_superuser("admin@example.com", "pw")
        self.client.force_login(staff)
        response = self.client.get(self.url)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn('filename="leakguard-feedback.csv"', response["Content-Disposition"])
        return list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))

    def test_staff_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"/accounts/login/?next={self.url}")

    def test_csv_has_every_answer(self):
        text = 'धन्यवाद, "great"\nreally'
        Feedback.objects.create(user=self.user, rating=5, message=text)
        header, row = self.rows()
        self.assertEqual(header, ["Date", "Email", "Rating", "Message"])
        self.assertEqual(row[1:], ["sita@example.com", "5", text])

    def test_a_message_cannot_run_as_a_spreadsheet_formula(self):
        for start in ("=", "+", "-", "@", "\t="):
            Feedback.objects.create(user=self.user, rating=1, message=f"{start}1+1")
        for row in self.rows()[1:]:
            self.assertTrue(row[3].startswith("'"), row)
