from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

User = get_user_model()
PASSWORD = "Himalaya-trek-42"


def make_user(email="sita@example.com", **extra):
    return User.objects.create_user(email=email, password=PASSWORD, **extra)


class UserModelTests(TestCase):
    def test_email_is_stored_in_lowercase(self):
        self.assertEqual(make_user("Sita@Example.COM").email, "sita@example.com")

    def test_two_users_cannot_share_an_email_in_different_case(self):
        make_user("sita@example.com")
        with self.assertRaises(IntegrityError):
            make_user("SITA@example.com")

    def test_email_is_required(self):
        with self.assertRaises(ValueError):
            make_user("")

    def test_new_user_is_active_and_not_suspended_or_staff(self):
        user = make_user()
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_suspended)
        self.assertFalse(user.is_staff)
        self.assertIsNotNone(user.created_at)

    def test_create_superuser_needs_only_email_and_password(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)


class SignUpTests(TestCase):
    url = "/accounts/signup/"

    def sign_up(self, email="sita@example.com", password2=PASSWORD):
        return self.client.post(
            self.url,
            {"email": email, "password1": PASSWORD, "password2": password2, "agree": "on"},
        )

    def test_sign_up_creates_the_user_and_asks_to_confirm_the_email(self):
        response = self.sign_up()  # test_verify.py has the rest
        self.assertRedirects(response, "/accounts/verify/")
        self.assertTrue(User.objects.filter(email="sita@example.com").exists())

    def test_existing_email_is_rejected_whatever_the_case(self):
        make_user("sita@example.com")
        response = self.sign_up("SITA@example.com")
        self.assertContains(response, "An account with this email already exists")
        self.assertEqual(User.objects.count(), 1)

    def test_mismatched_passwords_are_rejected(self):
        response = self.sign_up(password2="something-else-9")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_sign_up_cannot_grant_staff_access(self):
        self.client.post(
            self.url,
            {
                "email": "sita@example.com",
                "password1": PASSWORD,
                "password2": PASSWORD,
                "agree": "on",
                "is_staff": "on",
                "is_superuser": "on",
            },
        )
        user = User.objects.get()
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_logged_in_user_is_sent_home(self):
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get(self.url), "/")


class LoginTests(TestCase):
    url = "/accounts/login/"

    def setUp(self):
        self.user = make_user()

    def log_in(self, email, password=PASSWORD):
        return self.client.post(self.url, {"username": email, "password": password})

    def test_login_by_email(self):
        self.assertRedirects(self.log_in("sita@example.com"), "/")
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_login_ignores_email_case(self):
        self.assertRedirects(self.log_in("Sita@Example.com"), "/")

    def test_wrong_password_shows_a_helpful_error(self):
        response = self.log_in("sita@example.com", "wrong")
        self.assertContains(response, "The email or password is wrong")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_suspended_user_cannot_log_in_and_is_told_why(self):
        User.objects.update(is_suspended=True)
        self.assertContains(self.log_in("sita@example.com"), "This account is suspended")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_suspending_ends_a_session_that_is_already_open(self):
        self.log_in("sita@example.com")
        self.assertEqual(self.client.get("/accounts/profile/").status_code, 200)
        User.objects.update(is_suspended=True)
        self.assertEqual(self.client.get("/accounts/profile/").status_code, 302)

    def test_logout_needs_post_and_ends_the_session(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/accounts/logout/").status_code, 405)
        self.assertRedirects(self.client.post("/accounts/logout/"), "/")
        self.assertNotIn("_auth_user_id", self.client.session)


class ProfileTests(TestCase):
    url = "/accounts/profile/"

    def setUp(self):
        self.user = make_user()

    def test_profile_requires_login(self):
        self.assertRedirects(self.client.get(self.url), f"/accounts/login/?next={self.url}")

    def test_user_can_change_name_and_email(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"first_name": "Sita", "email": "New@example.com"})
        self.assertRedirects(response, self.url)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.email), ("Sita", "new@example.com"))

    def test_user_cannot_take_another_users_email(self):
        make_user("ram@example.com")
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"first_name": "", "email": "RAM@example.com"})
        self.assertContains(response, "An account with this email already exists")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "sita@example.com")


class DeleteAccountTests(TestCase):
    url = "/accounts/delete/"

    def setUp(self):
        self.user = make_user()
        self.other = make_user("ram@example.com")

    def test_delete_requires_login(self):
        self.client.post(self.url)
        self.assertEqual(User.objects.count(), 2)

    def test_opening_the_confirmation_page_deletes_nothing(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), "Delete my account and data")
        self.assertEqual(User.objects.count(), 2)

    def test_confirming_removes_only_this_user_and_logs_out(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(self.url), "/")
        self.assertEqual(list(User.objects.all()), [self.other])
        self.assertNotIn("_auth_user_id", self.client.session)


class UserAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(
            User.objects.create_superuser(email="admin@example.com", password=PASSWORD)
        )

    def test_admin_user_pages_work_without_a_username(self):
        user = make_user()
        for path in ("", "add/", f"{user.pk}/change/", "?q=sita"):
            with self.subTest(path=path):
                response = self.client.get(f"/admin/accounts/user/{path}")
                self.assertEqual(response.status_code, 200)
