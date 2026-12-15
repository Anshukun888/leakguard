from collections.abc import Callable
from smtplib import SMTPException
from typing import NamedTuple

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from accounts.models import User
from accounts.verify import send_link
from core.decorators import staff_required

from . import services
from .forms import UserCreateForm, UserFilterForm
from .pages import confirm_page, form_page, list_page, refuse


class UserAction(NamedTuple):
    """One button on a user's page. {email} is filled in."""

    button: str
    question: str
    text: str
    done: str
    run: Callable


ACTIONS = {
    "suspend": UserAction(
        "Suspend user",
        "Suspend {email}?",
        "They are logged out, cannot log in and get no reminders. Their data stays, and you "
        "can reactivate them.",
        "{email} suspended.",
        lambda admin, user: services.set_suspended(admin, user, True),
    ),
    "reactivate": UserAction(
        "Reactivate user",
        "Reactivate {email}?",
        "They can log in again and get their reminders.",
        "{email} reactivated.",
        lambda admin, user: services.set_suspended(admin, user, False),
    ),
    "make-staff": UserAction(
        "Make staff",
        "Make {email} staff?",
        "They can open every page under Manage, and suspend or delete users.",
        "{email} is now staff.",
        lambda admin, user: services.set_staff(admin, user, True),
    ),
    "remove-staff": UserAction(
        "Remove from staff",
        "Remove {email} from staff?",
        "They can no longer open the pages under Manage. The account stays.",
        "{email} is no longer staff.",
        lambda admin, user: services.set_staff(admin, user, False),
    ),
    "reset-password": UserAction(
        "Send password reset email",
        "Send a password reset email to {email}?",
        "The email has a link for choosing a new password. It works once, for 3 days. The old "
        "password keeps working until then.",
        "Password reset email sent to {email}.",
        services.send_reset_email,
    ),
    "delete": UserAction(
        "Delete user and data",
        "Delete {email}?",
        "This deletes the account with all its trials, subscriptions, reminders and feedback. "
        "Do this only when the person asked for it. You cannot undo this.",
        "{email} deleted.",
        services.delete_user,
    ),
}


def possible_actions(admin, user):
    """(name, button, problem) for the actions that make sense now. "" means no problem."""
    names = [
        "reset-password",
        "reactivate" if services.is_blocked(user) else "suspend",
        "remove-staff" if user.is_staff else "make-staff",
        "delete",
    ]
    return [(name, ACTIONS[name].button, services.why_not(admin, user, name)) for name in names]


@staff_required
@require_GET
def user_list(request):
    rows = services.users_with_trial_count()
    return list_page(request, "users.html", rows, UserFilterForm(request.GET))


@staff_required
@require_http_methods(["GET", "POST"])
def add(request):
    def save(admin, form):
        user = services.create_user(admin, form)
        if not user.is_waiting:
            return
        try:
            send_link(user)
        except (SMTPException, OSError):
            text = "The email could not be sent. The person can ask for a link on the log in page."
            messages.error(request, text)

    return form_page(
        request,
        UserCreateForm(request.POST or None),
        heading="Add a user",
        button="Add user",
        done="User added.",
        back="adminpanel:users",
        save=save,
    )


@staff_required
@require_GET
def detail(request, pk):
    # Not named "user": the templates use that for the person who is logged in.
    account = get_object_or_404(services.users_with_trial_count(), pk=pk)
    actions = possible_actions(request.user, account)
    context = {
        "account": account,
        "allowed": [(name, button) for name, button, problem in actions if not problem],
        "not_allowed": [(button, problem) for _, button, problem in actions if problem],
    }
    return render(request, "adminpanel/user_detail.html", context)


@staff_required
@require_http_methods(["GET", "POST"])
def act(request, pk, name):
    """Any of the ACTIONS. GET asks for confirmation; only POST does it."""
    if name not in ACTIONS:
        raise Http404
    action = ACTIONS[name]
    account = get_object_or_404(User, pk=pk)
    email = account.email  # still needed after a delete
    user_page = reverse("adminpanel:user_detail", args=[pk])
    if problem := services.why_not(request.user, account, name):
        return refuse(request, problem, user_page)
    if request.method == "GET":
        heading = action.question.format(email=email)
        is_safe = name not in ("suspend", "remove-staff", "delete")
        return confirm_page(request, heading, action.text, action.button, user_page, is_safe)
    try:
        action.run(request.user, account)
    except services.ActionError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, action.done.format(email=email))
    return redirect("adminpanel:users" if name == "delete" else user_page)
