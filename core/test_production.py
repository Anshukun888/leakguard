"""The settings that the live site uses, the error pages, the error log and the backup."""

import logging
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from adminpanel.models import AuditLog
from leakguard.settings import error_log

User = get_user_model()
LIVE = {
    "DEBUG": "False",
    "SECRET_KEY": secrets.token_urlsafe(50),
    "ALLOWED_HOSTS": "leakguard.pythonanywhere.com",
    "CSRF_TRUSTED_ORIGINS": "https://leakguard.pythonanywhere.com",
    "SITE_URL": "https://leakguard.pythonanywhere.com",
    "SQLITE_WAL": "False",
    "CLIENT_IP_HEADER": "X-Real-IP",
}
LAPTOP = {"DEBUG": "False", "SECRET_KEY": LIVE["SECRET_KEY"]}
NAMES = [
    "DEBUG", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS", "SECURE_SSL_REDIRECT",
    "SECURE_PROXY_SSL_HEADER", "SESSION_COOKIE_SECURE", "SESSION_COOKIE_HTTPONLY",
    "CSRF_COOKIE_SECURE", "SECURE_HSTS_SECONDS", "SECURE_REFERRER_POLICY", "X_FRAME_OPTIONS",
    "SECURE_CONTENT_TYPE_NOSNIFF",
]  # fmt: skip


def manage(values, *command):
    """Run manage.py with another .env file, as on the server."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "live.env"
        file.write_text("\n".join(f"{name}={value}" for name, value in values.items()))
        env = {name: value for name, value in os.environ.items() if name not in LIVE}
        return subprocess.run(
            [sys.executable, "manage.py", *command],
            cwd=settings.BASE_DIR, env={**env, "ENV_FILE": str(file)},
            capture_output=True, text=True, check=False,
        )  # fmt: skip


def read(values):
    code = (
        "from django.conf import settings;"
        f"print({{n: getattr(settings, n) for n in {NAMES}}});"
        "print(settings.DATABASES['default']['OPTIONS'])"
    )
    result = manage(values, "shell", "--no-imports", "-c", code)
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 2, result.stdout + result.stderr
    return eval(lines[0]), eval(lines[1])  # our own output


class LiveSettingsTests(SimpleTestCase):
    def test_check_deploy_has_no_warnings(self):
        result = manage(LIVE, "check", "--deploy", "--fail-level", "WARNING")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_live_site_is_https_only(self):
        values, database = read(LIVE)
        self.assertEqual(values["ALLOWED_HOSTS"], ["leakguard.pythonanywhere.com"])
        self.assertEqual(values["CSRF_TRUSTED_ORIGINS"], ["https://leakguard.pythonanywhere.com"])
        for name in NAMES[3:8]:
            self.assertTrue(values[name], name)
        self.assertEqual(values["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertEqual(values["SECURE_HSTS_SECONDS"], 30 * 24 * 3600)
        self.assertEqual(values["X_FRAME_OPTIONS"], "DENY")
        self.assertTrue(values["SECURE_CONTENT_TYPE_NOSNIFF"])
        self.assertIn("journal_mode=DELETE", database["init_command"])
        self.assertEqual(database["timeout"], 20)

    def test_the_demo_on_a_laptop_still_works_without_https(self):
        values, database = read(LAPTOP)
        self.assertFalse(values["SECURE_SSL_REDIRECT"] or values["SESSION_COOKIE_SECURE"])
        self.assertIsNone(values["SECURE_PROXY_SSL_HEADER"])
        self.assertEqual(values["ALLOWED_HOSTS"], ["localhost", "127.0.0.1"])
        self.assertIn("journal_mode=WAL", database["init_command"])


class ErrorTests(TestCase):
    def test_unknown_page(self):
        page = self.client.get("/nothing-here/")
        self.assertContains(page, "This page does not exist", status_code=404)

    def test_errors_go_to_a_file_that_is_not_in_git(self):
        self.assertIn("logs/", (settings.BASE_DIR / ".gitignore").read_text().split())
        with tempfile.TemporaryDirectory() as folder:
            config = error_log(Path(folder))
            handler_settings = dict(config["handlers"]["file"])
            self.assertEqual(
                handler_settings.pop("class"), "logging.handlers.RotatingFileHandler"
            )
            self.assertEqual(handler_settings["level"], "ERROR")
            self.assertGreater(handler_settings["maxBytes"], 0)
            self.assertGreater(handler_settings["backupCount"], 0)
        self.assertFalse(
            any(isinstance(h, logging.FileHandler) for h in logging.getLogger().handlers)
        )


class BackupTests(TransactionTestCase):
    """SQLite cannot copy a database in the middle of a transaction, so this is not a TestCase."""

    url = "/manage/backup/"

    def test_a_superuser_gets_a_copy_that_opens(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))
        self.assertContains(self.client.get("/manage/settings/"), "Download database backup")
        response = self.client.post(self.url)
        self.assertRegex(response["Content-Disposition"], r'leakguard-\d{4}-\d\d-\d\d\.sqlite3"')
        self.assertIn("no-store", response["Cache-Control"])
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "copy.sqlite3"
            file.write_bytes(b"".join(response))
            copy = sqlite3.connect(file)
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            emails = copy.execute("SELECT email FROM accounts_user").fetchall()
            copy.close()
        self.assertEqual(emails, [("boss@example.com",)])
        self.assertEqual(AuditLog.objects.get().action, "backup")

    def test_a_busy_database_is_explained(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))
        with patch("adminpanel.backup.GIVE_UP_AFTER", 0), transaction.atomic():
            AuditLog.objects.create(action="add", target="an open write")
            page = self.client.post(self.url, follow=True)
        self.assertContains(page, "The database is busy.")

    def test_other_staff_and_users_cannot(self):
        staff = User.objects.create_user("staff@example.com", "pw", is_staff=True)
        for user in (staff, User.objects.create_user("sita@example.com", "pw")):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url).status_code, 403)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get("/manage/settings/"), "Download database backup")

    def test_opening_the_address_does_nothing(self):
        self.client.force_login(User.objects.create_superuser("boss@example.com", "pw"))
        self.assertEqual(self.client.get(self.url).status_code, 405)
