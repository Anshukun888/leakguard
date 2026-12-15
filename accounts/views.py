import secrets
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
    PasswordResetConfirmView,
)
from django.contrib.messages.views import SuccessMessageMixin
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import export, google, limits, services
from . import verify as confirmation
from .forms import (
    AgreeForm,
    ChangePasswordForm,
    ForgotPasswordForm,
    LoginForm,
    NewPasswordForm,
    ProfileForm,
)

NOT_SENT = "We could not send the email. Wait a few minutes, then press Resend link."


@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect(services.start_page(request.user))
    form = AgreeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        if limits.allow_verify(request, email):
            request.session["verify_email"] = email
            try:
                confirmation.sign_up(form)
            except (SMTPException, OSError):
                messages.error(request, NOT_SENT)
            return redirect("accounts:verify_sent")
        form.add_error(None, "Too many new accounts from this connection. Try again in an hour.")
    context = {"form": form, "google_on": google.is_configured()}
    return render(request, "accounts/signup.html", context)


@require_http_methods(["GET", "POST"])
def verify_sent(request):
    """The "Check your email" page, with "Resend link".

    The answer is the same for an address without an account.
    """
    if request.user.is_authenticated:
        return redirect(services.start_page(request.user))
    form = ForgotPasswordForm(
        request.POST or None, initial={"email": request.session.get("verify_email", "")}
    )
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        request.session["verify_email"] = email
        if not limits.allow_verify(request, email):
            form.add_error(None, "Too many requests. Try again in an hour.")
        else:
            try:
                confirmation.resend_link(email)
                messages.success(
                    request, "If this address has an account that waits, a new link is on its way."
                )
                return redirect("accounts:verify_sent")
            except (SMTPException, OSError):
                form.add_error(None, NOT_SENT)
    context = {
        "form": form,
        "sent_to": request.session.get("verify_email", ""),
        "in_terminal": confirmation.prints_links(),
    }
    return render(request, "accounts/verify_sent.html", context)


@require_GET
def verify(request, code):
    """The link in the welcome email opens this.

    It does not log anyone in. If the address was typed wrong, a stranger gets the email.
    """
    if not confirmation.confirm(code):
        return render(request, "accounts/verify_failed.html")
    request.session.pop("verify_email", None)
    messages.success(request, "Email confirmed. You can log in now.")
    return redirect("accounts:login")


@require_http_methods(["GET", "POST"])
def confirm_address(request, code):
    """The link to a new address. Mail scanners open links, so only the button changes it."""
    if request.method == "POST" and confirmation.use_address(code):
        messages.success(request, "Address confirmed. LeakGuard uses it from now on.")
        return redirect("core:dashboard")  # or the log in page
    _, kind, address = confirmation.read_address_code(code) or (None, "", "")
    return render(request, "accounts/confirm_address.html", {"kind": kind, "address": address})


class EmailLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        return super().get_context_data(google_on=google.is_configured(), **kwargs)

    def get_default_redirect_url(self):
        return reverse(services.start_page(self.request.user))

    def get_initial(self):
        waiting = self.request.session.get("google_connect")
        return {"username": waiting["email"]} if waiting else {}

    def form_valid(self, form):
        """The password was right. If a Google login is waiting for it, connect the two."""
        user = form.get_user()
        waiting = self.request.session.pop("google_connect", None)
        if waiting and waiting["email"] == user.email:
            services.connect_google(user, waiting["id"])
            messages.success(
                self.request, "Google connected. From now on you can log in either way."
            )
        return super().form_valid(form)


@require_http_methods(["GET", "POST"])
def forgot_password(request):
    """Asks for an email address and sends the reset link.

    The answer is the same for an address without an account.
    """
    if request.user.is_authenticated:
        return redirect(services.start_page(request.user))
    form = ForgotPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        if not limits.allow_forgot(request, email):
            form.add_error(None, "Too many requests. Try again in an hour.")
        else:
            try:
                services.send_forgotten_password(email)
                return redirect("accounts:forgot_sent")
            except (SMTPException, OSError):
                form.add_error(None, "We could not send the email. Try again in a few minutes.")
    return render(request, "accounts/forgot_password.html", {"form": form})


@require_GET
def forgot_sent(request):
    return render(request, "accounts/forgot_sent.html", {"google_on": google.is_configured()})


class ResetPasswordView(SuccessMessageMixin, PasswordResetConfirmView):
    """The link in the password reset email opens this. Django checks the code in it."""

    template_name = "accounts/reset_password.html"
    form_class = NewPasswordForm
    success_url = reverse_lazy("accounts:login")
    success_message = "Password changed. Log in with the new one."

    def form_valid(self, form):
        limits.forget_logins(self.user.email)
        confirmation.open_account(self.user)  # they can read the mail of this address
        return super().form_valid(form)


# --- Continue with Google ----------------------------------------------------


def google_redirect_uri(request):
    """Google only accepts this address if it is listed in the Google console."""
    return request.build_absolute_uri(reverse("accounts:google_callback"))


def back_to_login(request, text):
    messages.error(request, text)
    return redirect("accounts:login")


@require_POST
def google_start(request):
    """The "Continue with Google" button. Sends the person to Google."""
    if not google.is_configured():
        raise Http404
    next_page = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_page, allowed_hosts={request.get_host()}):
        next_page = ""
    # Google sends the state back. If it matches, this browser really started the login.
    state = secrets.token_urlsafe(32)
    request.session["google_login"] = {"state": state, "next": next_page}
    return redirect(google.login_url(google_redirect_uri(request), state))


@require_GET
def google_callback(request):
    """Google sends the person back here."""
    if request.user.is_authenticated:
        return redirect(services.start_page(request.user))
    started = request.session.pop("google_login", None)
    if not started or not constant_time_compare(started["state"], request.GET.get("state", "")):
        return back_to_login(request, "That Google login is no longer valid. Try again.")
    if "code" not in request.GET:
        return back_to_login(request, "Google login was cancelled. You are not logged in.")
    try:
        profile = google.get_profile(request.GET["code"], google_redirect_uri(request))
    except google.GoogleError:
        return back_to_login(
            request, "Google login did not work. Try again, or use your email and password."
        )

    user = services.google_account(profile)
    if user is None:
        request.session["google_connect"] = {"id": profile["id"], "email": profile["email"]}
        return back_to_login(
            request,
            f"{profile['email']} already has a LeakGuard account. "
            "Enter its password once to connect Google.",
        )
    if user.is_suspended or not user.is_active:
        reason = "suspended" if user.is_suspended else "inactive"
        return back_to_login(request, LoginForm.error_messages[reason])
    login(request, user)
    return redirect(started["next"] or services.start_page(user))


# --- Profile -----------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    old_email = request.user.email
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        new_email = form.cleaned_data["email"]
        request.user.email = old_email  # it changes with the link in the email
        form.save()
        messages.success(request, "Changes saved.")
        if new_email != old_email:
            confirmation.ask_for_address(request, "login", new_email)
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


class ChangePasswordView(SuccessMessageMixin, LoginRequiredMixin, PasswordChangeView):
    """The person stays logged in here. Other devices are logged out."""

    template_name = "accounts/change_password.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Password changed."

    def get_form_class(self):
        # Someone who only used Google has no old password to type.
        return ChangePasswordForm if self.request.user.has_usable_password() else NewPasswordForm


@login_required
@require_GET
def download_data(request):
    response = JsonResponse(export.my_data(request.user), json_dumps_params={"indent": 2})
    name = f"leakguard-my-data-{timezone.localdate()}.json"
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"
    return response


@login_required
@require_http_methods(["GET", "POST"])
def delete_account(request):
    """GET shows the confirmation page; only POST deletes."""
    if request.method == "POST":
        user_id = request.user.pk
        logout(request)
        services.delete_account(user_id)
        messages.success(request, "Your account and data are deleted.")
        return redirect("core:home")
    return render(request, "accounts/delete_account.html")
