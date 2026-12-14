from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from . import limits


class SuspensionBackend(ModelBackend):
    """Django's normal login, with a limit on wrong passwords.

    Suspending someone also ends their open sessions. The limit is here and not in the
    login page, so the login of /admin/ has it too.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is None or not username:  # not from a login page
            return super().authenticate(request, username, password, **kwargs)
        if not limits.allow_login(request, username):
            raise PermissionDenied  # Django then treats it as a failed login
        user = super().authenticate(request, username, password, **kwargs)
        if user:
            limits.forget_logins(username, ip=limits.address_of(request))
        return user

    def get_user(self, user_id):
        # Django calls this on every request of a logged-in user.
        user = super().get_user(user_id)
        return None if user is None or user.is_suspended else user
