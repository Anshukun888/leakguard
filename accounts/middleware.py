from django.contrib import messages
from django.shortcuts import redirect

STAFF_MESSAGE = "Admin accounts manage the system. Use a normal account to track trials."

# Pages that belong to a normal account. Whole apps, so a page added later is included.
USER_APPS = {"subscriptions", "reminders"}
USER_PAGES = {
    "core:home",
    "core:dashboard",
    "guides:services",
    "feedback:form",
    "accounts:profile",
    "accounts:delete",
    "accounts:download",
}

# The link in an email is for the person who got it, whoever is logged in on this browser.
FOR_EVERYONE = {"reminders:unsubscribe"}


class StaffUseManage:
    """Sends staff to /manage/ when they open a page for normal users."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        """Django calls this when it knows which page it is, and before it runs the page."""
        page = request.resolver_match
        is_user_page = page.app_name in USER_APPS or page.view_name in USER_PAGES
        if request.user.is_staff and is_user_page and page.view_name not in FOR_EVERYONE:
            messages.error(request, STAFF_MESSAGE)
            return redirect("adminpanel:analytics")
        return None
