"""Example data for the style guide. Nothing here is saved."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from guides.models import Service
from subscriptions.deadline import deadline
from subscriptions.models import Subscription

# (service, days from now, price, currency)
TRIALS = [
    ("canva-pro", "Canva Pro", 0, "650", "NPR"),
    ("spotify", "Spotify", 2, "11.99", "USD"),
    ("netflix", "Netflix", 4, "14.99", "USD"),
    ("chatgpt-plus", "ChatGPT Plus", 9, "20.00", "USD"),
    ("youtube-premium", "YouTube Premium", 12, "13.99", "USD"),
    ("notion", "Notion", 21, "10.00", "USD"),
    ("figma", "Figma", 27, "16.00", "USD"),
]

COLOURS = [
    (
        "Petrol, the brand",
        [
            ("petrol-950", "Deepest surface"),
            ("petrol-900", "Dark surface"),
            ("petrol-800", "Raised on dark"),
            ("petrol-600", "Accent: main actions, links, focus"),
            ("petrol-300", "Focus on dark"),
            ("petrol-50", "Tint: current item, next 7 days"),
        ],
    ),
    (
        "Neutrals",
        [
            ("grey-0", "Surface"),
            ("grey-50", "App background"),
            ("grey-100", "Sunken"),
            ("grey-200", "Line"),
            ("grey-400", "Control border"),
            ("grey-500", "Muted text"),
            ("grey-700", "Soft text"),
            ("grey-900", "Text"),
        ],
    ),
    (
        "Status",
        [
            ("safe", "More than 7 days left, or it worked"),
            ("soon", "2 to 7 days left"),
            ("due", "1 day or less, or it failed"),
        ],
    ),
    (
        "Charts, in this order",
        [
            ("chart-1", "First series"),
            ("chart-2", "Second"),
            ("chart-3", "Third"),
            ("chart-4", "Fourth"),
            ("chart-5", "Fifth"),
        ],
    ),
]

TYPE = [
    ("64", "Cancel before the charge"),
    ("48", "Get reminded in time"),
    ("32", "You could be charged $26.98"),
    ("24", "Needs a decision"),
    ("20", "Your Spotify trial ends in 2 days"),
    ("16", "Text on public pages and in longer explanations."),
    ("14", "Text in the app: tables, forms, buttons and menus."),
    ("12", "Help text, table headings and dates on the line."),
]

DEPTHS = [
    (0, "Inside a panel"),
    (1, "Panels on the page"),
    (2, "Menus and pop-ups"),
    (3, "Dialogs and toasts"),
]

DURATIONS = [
    ("fast", "150 ms", "Hover, press, menus"),
    ("normal", "250 ms", "Dialogs, toasts"),
    ("slow", "400 ms", "A number that changes, a card that leaves"),
    ("scene", "700 ms", "The line drawing itself"),
]

KPIS = [
    {
        "label": "New users",
        "value": "148",
        "change": "12%",
        "up": True,
        "good": True,
        "values": [9, 14, 12, 18, 17, 22, 21, 26],
    },
    {
        "label": "Cancelled before charge",
        "value": "73%",
        "change": "10 points",
        "up": True,
        "good": True,
        "values": [58, 61, 57, 63, 66, 64, 70, 73],
    },
    {
        "label": "Failed reminders",
        "value": "2",
        "change": "1",
        "up": True,
        "good": False,
        "values": [1, 0, 0, 1, 0, 0, 1, 2],
    },
]

ICONS = [
    "layout-dashboard", "calendar-days", "hourglass", "repeat", "wallet", "bell", "mail",
    "shield-check", "users", "blocks", "tag", "book-open", "activity", "settings", "search",
    "plus", "check", "x", "pencil", "trash-2", "download", "list-filter", "ellipsis", "clock",
]  # fmt: skip


def example_trials():
    saved = Service.objects.in_bulk([row[0] for row in TRIALS], field_name="slug")
    now = timezone.localtime()
    end_of_today = now.replace(hour=23, minute=59, second=0, microsecond=0)
    return [
        Subscription(
            kind="trial",
            service=saved.get(slug) or Service(slug=slug, name=name, brand_color="#36444A"),
            price=Decimal(price),
            currency=currency,
            trial_end_at=end_of_today + timedelta(days=days),
        )
        for slug, name, days, price, currency in TRIALS
    ]


def styleguide_context():
    trials = example_trials()
    return {
        "trials": trials,
        "line": deadline(trials),
        "decide": trials[1],
        "colours": COLOURS,
        "type": TYPE,
        "depths": DEPTHS,
        "durations": DURATIONS,
        "kpis": KPIS,
        "icons": ICONS,
    }
