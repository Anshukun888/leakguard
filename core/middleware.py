from django.shortcuts import render
from django.utils.cache import add_never_cache_headers

# What a page may load. Scripts only come from our own files, so a script that someone
# manages to write into a page does not run. Styles in the page are allowed: the charts and
# the deadline line use them for positions.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",  # blob: is the preview of a logo in the admin pages
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
        "form-action 'self' https://accounts.google.com",  # "Continue with Google" is a form
    ]
)


def security_headers(get_response):
    """The headers that Django's own middleware does not set."""

    def middleware(request):
        response = get_response(request)
        # setdefault: uploaded logos have a stricter policy, see guides/views.py.
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=(), payment=()"
        )
        user = getattr(request, "user", None)
        if user and user.is_authenticated and "Cache-Control" not in response:
            # After a log out, the back button must not show someone's trials.
            add_never_cache_headers(response)
        return response

    return middleware


def page_for_405(get_response):
    """Show our own page when someone opens the address of a button.

    This happens after "log in again": login sends people back to the address
    they came from, and a button's address only accepts POST. Django's own
    answer is an empty page.
    """

    def middleware(request):
        response = get_response(request)
        if response.status_code == 405 and request.method == "GET":
            page = render(request, "405.html", status=405)
            page["Allow"] = response["Allow"]  # HTTP asks for this header on every 405
            return page
        return response

    return middleware
