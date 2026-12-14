import secrets
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordResetConfirmView
from django.contrib.messages.views import SuccessMessageMixin
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from reminders.services import settings_for

from . import google, limits, services
from .forms import ForgotPasswordForm, LoginForm, NewPasswordForm, ProfileForm, SignUpForm


@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect(services.start_page(request.user))
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        settings_for(user)  # creates the default reminder settings
        login(request, user)
        messages.success(request, "Account created. You are logged in.")
        return redirect("core:home")
    context = {"form": form, "google_on": google.is_configured()}
    return render(request, "accounts/signup.html", context)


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
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Changes saved.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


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
