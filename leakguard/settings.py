"""Django settings for LeakGuard. Secrets and everything that differs between a laptop and
the live site come from the .env file. DEPLOY_PYTHONANYWHERE.md has the live values."""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# override: the file wins over old values that a terminal (for example in VS Code) still holds.
load_dotenv(os.getenv("ENV_FILE") or BASE_DIR / ".env", override=True)
TESTING = "test" in sys.argv


def is_yes(name, default):
    return os.getenv(name, default).strip().lower() in ("true", "1", "yes")


def words(name, default=""):
    """A list, written in .env as: one, two"""
    return [word.strip() for word in os.getenv(name, default).split(",") if word.strip()]


SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "SECRET_KEY is missing. Copy .env.example to .env and fill it in (see README.md)."
    )

DEBUG = is_yes("DEBUG", "False")

ALLOWED_HOSTS = words("ALLOWED_HOSTS") or ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = words("CSRF_TRUSTED_ORIGINS")

# Links in emails start with this address.
SITE_URL = os.getenv("SITE_URL", "").strip() or "http://localhost:8000"


# The live site is only reachable over HTTPS. A laptop has no HTTPS, also when it runs
# with DEBUG=False for the demo, so there these rules would lock everyone out.
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
if not DEBUG and not TESTING and SITE_URL.startswith("https://"):
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Browsers remember for this long to use only HTTPS.
    SECURE_HSTS_SECONDS = 30 * 24 * 3600
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # W021 asks for the preload list. That is for a domain we own, and hard to undo.
    SILENCED_SYSTEM_CHECKS = ["security.W021"]

# Behind a proxy every visitor seems to have the proxy's address. This header has the real
# one. Set it only if the host fills it in, or visitors can write anything in it.
CLIENT_IP_HEADER = os.getenv("CLIENT_IP_HEADER", "").strip()


INSTALLED_APPS = [
    # Must come before staticfiles so WhiteNoise serves files under runserver.
    "whitenoise.runserver_nostatic",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "accounts",
    "guides",
    "subscriptions",
    "reminders",
    "adminpanel",
    "feedback",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.security_headers",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "reminders.middleware.user_time_zone",  # needs request.user
    "django.contrib.messages.middleware.MessageMiddleware",
    "accounts.middleware.StaffUseManage",  # needs request.user and messages
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.page_for_405",
]

ROOT_URLCONF = "leakguard.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "leakguard.wsgi.application"


# SQLite is shared by the web server and the reminder worker. WAL mode lets one
# read while the other writes; IMMEDIATE makes writers wait instead of failing.
# WAL does not work on a network disk, so it is off on PythonAnywhere.
JOURNAL_MODE = "WAL" if is_yes("SQLITE_WAL", "True") else "DELETE"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 20,
            "transaction_mode": "IMMEDIATE",
            "init_command": f"PRAGMA journal_mode={JOURNAL_MODE};",
        },
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.SuspensionBackend"]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

if TESTING:
    # The normal password hash is slow on purpose. Tests do not need that.
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True


STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_ROOT.mkdir(exist_ok=True)  # WhiteNoise warns if this folder is missing

# Logos that staff upload in /manage/. guides/views.py serves them.
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}


# The live site has no worker. cron-job.org sends this secret to /cron/send-reminders/
# every minute. While it is empty, the address does not exist. See reminders/cron.py.
CRON_SECRET = os.getenv("CRON_SECRET", "").strip()
CRON_HEALTHY_MINUTES = int(os.getenv("CRON_HEALTHY_MINUTES", "").strip() or 10)


# Phone alerts (Web Push). Make the keys with: python manage.py generate_vapid_keys
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "").strip()
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "").strip() or "mailto:leakguard@localhost"


# The two accounts that seed_demo and reset_demo create.
DEMO_ADMIN_EMAIL = os.getenv("DEMO_ADMIN_EMAIL", "").strip()
DEMO_ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "")
DEMO_USER_EMAIL = os.getenv("DEMO_USER_EMAIL", "").strip()
DEMO_USER_PASSWORD = os.getenv("DEMO_USER_PASSWORD", "")


# "Continue with Google". The button is hidden while these are empty.
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()


# Gmail SMTP. The password is a Gmail app password, not the account password.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 15
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "").strip()
# Google shows the app password in groups of four; the spaces are not part of it.
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "").replace(" ", "")
DEFAULT_FROM_EMAIL = f"LeakGuard <{EMAIL_HOST_USER or 'leakguard@localhost'}>"

# Shown on the privacy and terms pages, and where answers to our emails go (Reply-To).
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "").strip() or EMAIL_HOST_USER


def error_log(folder):
    """Errors go to a file, because nobody watches the terminal of the live site."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"line": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
        "handlers": {
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": folder / "leakguard.log",
                "level": "ERROR",
                "formatter": "line",
                "maxBytes": 1_000_000,  # then it starts a new file and keeps the last 3
                "backupCount": 3,
                "encoding": "utf-8",
                "delay": True,
            }
        },
        "root": {"handlers": ["file"], "level": "WARNING"},
    }


if not TESTING:
    (BASE_DIR / "logs").mkdir(exist_ok=True)
    LOGGING = error_log(BASE_DIR / "logs")
