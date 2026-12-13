from django.shortcuts import render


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
