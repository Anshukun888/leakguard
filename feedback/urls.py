from django.urls import path

from . import views

app_name = "feedback"

urlpatterns = [
    path("", views.give_feedback, name="form"),
    path("export/", views.export, name="export"),
]
