from reminders.services import settings_for

from .models import User


def delete_account(user_id):
    """Delete a user. Everything linked to them is deleted by the database cascade."""
    User.objects.filter(pk=user_id).delete()


def google_account(profile):
    """The account for this Google login, created if it is new.

    Returns None if the email already has an account that is not connected to
    this Google login. Sign up does not check emails, so someone else may have
    made that account. The person must enter its password once (connect_google).
    """
    user = User.objects.filter(google_id=profile["id"]).first()
    if user or User.objects.filter(email=profile["email"]).exists():
        return user
    # No password is given, so this account can only be opened through Google.
    user = User.objects.create_user(
        email=profile["email"], first_name=profile["name"][:150], google_id=profile["id"]
    )
    settings_for(user)  # creates the default reminder settings
    return user


def connect_google(user, google_id):
    user.google_id = google_id
    user.save(update_fields=["google_id"])
