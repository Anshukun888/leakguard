from django.urls import path

from . import views, views_catalog, views_users

app_name = "adminpanel"

# The menu finds the current page by the start of these names. See templatetags/admin_menu.py.
urlpatterns = [
    path("", views.analytics_page, name="analytics"),
    path("data/", views.analytics_data, name="analytics_data"),
    path("export/", views.analytics_export, name="analytics_export"),
    path("worker/", views.worker, name="worker"),
    path("search/", views.search, name="search"),
    path("users/", views_users.user_list, name="users"),
    path("users/add/", views_users.add, name="user_add"),
    path("users/<int:pk>/", views_users.detail, name="user_detail"),
    path("users/<int:pk>/<slug:name>/", views_users.act, name="user_act"),
    path("feedback/", views.feedback_list, name="feedback"),
    path("feedback/reviewed/", views.feedback_review_all, name="feedback_review_all"),
    path("feedback/<int:pk>/reviewed/", views.feedback_review, name="feedback_review"),
    path("feedback/<int:pk>/delete/", views.feedback_delete, name="feedback_delete"),
    path("services/", views_catalog.service_list, name="services"),
    path("services/add/", views_catalog.service_add, name="service_add"),
    path("services/<int:pk>/", views_catalog.service_edit, name="service_edit"),
    path("services/<int:pk>/delete/", views_catalog.service_delete, name="service_delete"),
    path("categories/", views_catalog.category_list, name="categories"),
    path("categories/add/", views_catalog.category_add, name="category_add"),
    path("categories/<int:pk>/", views_catalog.category_edit, name="category_edit"),
    path("categories/<int:pk>/delete/", views_catalog.category_delete, name="category_delete"),
    path("guides/", views_catalog.guide_list, name="guides"),
    path("guides/add/", views_catalog.guide_add, name="guide_add"),
    path("guides/verify/", views_catalog.guides_verify, name="guides_verify"),
    path("guides/<int:pk>/", views_catalog.guide_edit, name="guide_edit"),
    path("guides/<int:pk>/verify/", views_catalog.guide_verify, name="guide_verify"),
    path("guides/<int:pk>/delete/", views_catalog.guide_delete, name="guide_delete"),
    path("custom-services/", views_catalog.custom_names, name="custom_names"),
    path("reminders/", views.reminders, name="reminders"),
    path("reminders/send/", views.send_now, name="send_now"),
    path("reminders/retry-all/", views.retry_all, name="retry_all"),
    path("reminders/<int:pk>/retry/", views.retry, name="retry"),
    path("emails/", views.email_log, name="emails"),
    path("settings/", views.settings, name="settings"),
    path("backup/", views.backup, name="backup"),
    path("audit/", views.audit_log, name="audit"),
]
