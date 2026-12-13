from django.contrib.auth.backends import ModelBackend


class SuspensionBackend(ModelBackend):
    """Django's normal login, except that suspending someone also ends their open sessions."""

    def get_user(self, user_id):
        # Django calls this on every request of a logged-in user.
        user = super().get_user(user_id)
        return None if user is None or user.is_suspended else user
