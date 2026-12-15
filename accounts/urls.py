from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("verify/", views.verify_sent, name="verify_sent"),
    path("verify/<str:code>/", views.verify, name="verify"),
    path("address/<str:code>/", views.confirm_address, name="confirm_address"),
    path("login/", views.EmailLoginView.as_view(), name="login"),
    path("google/", views.google_start, name="google_start"),
    path("google/callback/", views.google_callback, name="google_callback"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("forgot/", views.forgot_password, name="forgot"),
    path("forgot/sent/", views.forgot_sent, name="forgot_sent"),
    path(
        "reset/<uidb64>/<token>/", views.ResetPasswordView.as_view(), name="reset_password"
    ),
    path("profile/", views.profile, name="profile"),
    path("password/", views.ChangePasswordView.as_view(), name="password"),
    path("download/", views.download_data, name="download"),
    path("delete/", views.delete_account, name="delete"),
]
