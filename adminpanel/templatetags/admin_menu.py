from django import template

register = template.Library()

# (group, [(URL name, text, start of the URL names that belong to this page)])
MENU = [
    ("", [("analytics", "Analytics", "analytics")]),
    ("People", [("users", "Users", "user"), ("feedback", "Feedback", "feedback")]),
    (
        "Catalog",
        [
            ("services", "Services", "service"),
            ("categories", "Categories", "categor"),
            ("guides", "Cancel guides", "guide"),
            ("custom_names", "Custom services", "custom"),
        ],
    ),
    (
        "Email",
        [("reminders", "Reminder health", "reminders"), ("emails", "Email log", "emails")],
    ),
    ("System", [("settings", "Settings", "settings"), ("audit", "Audit log", "audit")]),
]


@register.inclusion_tag("adminpanel/_menu.html", takes_context=True)
def admin_menu(context):
    """The links on the left. Edit and delete pages mark the list they belong to."""
    here = context["request"].resolver_match.url_name
    return {
        "menu": [
            (group, [(f"adminpanel:{name}", text, here.startswith(start)) for name, text, start in links])
            for group, links in MENU
        ]
    }
