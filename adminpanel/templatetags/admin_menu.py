from django import template

from adminpanel.services import login_problem, new_feedback

register = template.Library()

# Groups of (URL name, text, icon, starts of the URL names that belong to this page)
MENU = [
    [("analytics", "Overview", "layout-dashboard", ("analytics",)), ("users", "Users", "users", ("user",))],
    [
        ("services", "Services", "blocks", ("service", "custom")),
        ("categories", "Categories", "tag", ("categor",)),
        ("guides", "Cancel guides", "book-open", ("guide",)),
    ],
    [
        ("reminders", "Reminders", "bell", ("reminders",)),
        ("emails", "Email log", "mail", ("emails",)),
        ("feedback", "Feedback", "message-square", ("feedback",)),
    ],
    [
        ("settings", "Settings", "settings", ("settings",)),
        ("audit", "Audit log", "history", ("audit",)),
    ],
]


register.simple_tag(login_problem)


@register.inclusion_tag("adminpanel/_menu.html", takes_context=True)
def admin_menu(context):
    """The links on the left. Edit and delete pages mark the list they belong to."""
    here = context["request"].resolver_match.url_name
    return {
        "menu": [
            [
                {
                    "url": f"adminpanel:{name}",
                    "text": text,
                    "icon": icon,
                    "is_here": here.startswith(starts),
                    "count": new_feedback().count() if name == "feedback" else 0,
                }
                for name, text, icon, starts in links
            ]
            for links in MENU
        ]
    }
