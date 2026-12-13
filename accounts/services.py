from .models import User


def delete_account(user_id):
    """Delete a user. Everything linked to them is deleted by the database cascade."""
    User.objects.filter(pk=user_id).delete()
