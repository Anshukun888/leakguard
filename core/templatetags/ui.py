"""Small drawn parts of the design system: icons, sparklines and rings."""

import re
from functools import cache

from django import template
from django.conf import settings

register = template.Library()

SPARK_TOP, SPARK_BOTTOM = 2, 30  # inside a drawing 100 wide and 32 high
MAX_SEGMENTS = 12


@cache
def icon_names():
    sprite = settings.BASE_DIR / "static" / "icons" / "lucide.svg"
    return set(re.findall(r'<symbol id="([\w-]+)"', sprite.read_text(encoding="utf-8")))


@register.inclusion_tag("components/icon.html")
def icon(name, label=""):
    """A Lucide icon. Give a label only when there is no text next to it."""
    if name not in icon_names():
        raise ValueError(f"{name} is not in static/icons/lucide.svg. See the README there.")
    return {"name": name, "label": label}


@register.inclusion_tag("components/sparkline.html")
def sparkline(values):
    """A tiny line without axes. The number next to it says what it shows."""
    values = list(values)
    if len(values) < 2:
        return {"line": ""}
    low, high = min(values), max(values)
    height = SPARK_BOTTOM - SPARK_TOP
    points = []
    for index, value in enumerate(values):
        share = (value - low) / (high - low) if high > low else 0.5
        points.append((100 * index / (len(values) - 1), SPARK_BOTTOM - share * height))
    texts = [f"{x:.4g},{y:.4g}" for x, y in points]
    return {"line": "M" + " L".join(texts), "last": texts[-1]}


@register.inclusion_tag("components/donut.html")
def donut(spending):
    """Parts of a whole. The legend next to it has the numbers. No currency: plain counts."""
    start, parts = 0, []
    for part in spending["parts"]:
        parts.append({**part, "start": start})
        start += part["percent"]
    return {"parts": parts, "single": len(parts) == 1, "currency": spending["currency"]}


@register.inclusion_tag("components/ring.html")
def ring(done, total):
    """How many of the total are done: one segment each, or one smooth ring for many."""
    return {
        "segments": [index < done for index in range(total)] if total <= MAX_SEGMENTS else [],
        "percent": round(100 * done / total) if total else 0,
        "smooth": total > MAX_SEGMENTS,
        "gap": 0 if total == 1 else 3,
        "size": 100 / total if total else 0,
    }


@register.inclusion_tag("accounts/_brand_panel.html")
def brand_panel():
    """The picture next to the log in form: two weeks with made-up trials."""
    from core.landing import example_trials
    from subscriptions.deadline import deadline

    return {"line": deadline(example_trials(), 14)}
