from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Creates users from an email and password, with no username."""

    def get_by_natural_key(self, email):
        # Django calls this when someone logs in. Stored emails are lowercase.
        return self.get(email=email.strip().lower())

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """A LeakGuard account. People log in with their email address."""

    username = None
    email = models.EmailField(
        "email",
        unique=True,
        error_messages={
            "unique": "An account with this email already exists. Use a different email or log in."
        },
    )
    is_suspended = models.BooleanField("suspended", default=False)
    # After signing up, an account is not active until the person opens the link in the email.
    # See verify.py. Accounts that staff or commands make are already fine.
    email_verified = models.BooleanField("email confirmed", default=True)
    # Google's own number for the person. Unlike an email address, it never changes.
    google_id = models.CharField(
        max_length=255, unique=True, null=True, blank=True, editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        ordering = ["email"]

    def __str__(self):
        return self.email

    @property
    def is_waiting(self):
        """Signed up, but did not open the link in the email yet."""
        return not self.email_verified and not self.is_active

    def save(self, *args, **kwargs):
        # One spelling per address, so "Sita@x.com" and "sita@x.com" are the same account.
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class Attempt(models.Model):
    """One login try, or one request for an email. limits.py counts them.

    The email is what the visitor typed, so it may not belong to any account.
    Rows are deleted when they are too old to count.
    """

    class Kind(models.TextChoices):
        LOGIN = "login", "Login"
        FORGOT = "forgot", "Forgot password"
        VERIFY = "verify", "Confirm email"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    email = models.CharField(max_length=254)
    ip = models.CharField(max_length=45)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["kind", "ip", "created_at"])]

    def __str__(self):
        return f"{self.kind} {self.email}"
