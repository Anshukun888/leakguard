from django.urls import path

from . import views

app_name = "adminpanel"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("send/", views.send_now, name="send_now"),
    path("reminders/<int:pk>/retry/", views.retry, name="retry"),
    path("emails/", views.email_log, name="emails"),
    path("users/", views.users, name="users"),
    path("users/<int:pk>/suspend/", views.suspend, name="suspend"),
    path("users/<int:pk>/reactivate/", views.reactivate, name="reactivate"),
    path("users/<int:pk>/delete/", views.delete_user, name="delete_user"),
]
