from django.urls import path

from . import views

app_name = "guides"

urlpatterns = [
    path("media/logos/<str:file_name>", views.uploaded_logo, name="uploaded_logo"),
    path("services/", views.service_list, name="services"),
]
