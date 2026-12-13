"""The deadline line: the next 30 days, with a flag on the day each trial ends."""

from datetime import timedelta

from django.utils import timezone

DAYS = 30
WEEK = 7
FLAG_DAYS = 5  # how many days wide a flag is
LONG_NAME = 12  # a longer name gets one day more


def deadline(trials, days=DAYS):
    from .dashboard import amounts_in_words  # dashboard.py imports this file

    today = timezone.localdate()
    shown = sorted((t for t in trials if 0 <= t.days_left < days), key=lambda t: t.trial_end_at)
    flags = place_flags(shown, days)
    this_week = [trial for trial in shown if trial.days_left < WEEK]
    urgency = {flag["day"]: flag["trial"].urgency for flag in flags}
    return {
        "days": [
            {"date": today + timedelta(days=day), "urgency": urgency.get(day, "")}
            for day in range(days)
        ],
        "flags": flags,
        "lanes": max((flag["lane"] + 1 for flag in flags), default=1),
        "week_days": WEEK,
        "week_count": len(this_week),
        "week_amounts": amounts_in_words(this_week),
    }


def place_flags(trials, days):
    """Give every flag the lowest lane where it covers no other flag.

    It starts with the last trial, so of two close flags the earlier one is
    higher and its pole does not cross the other flag.
    """
    lanes = []  # for every lane, the (first day, last day) of its flags
    flags = []
    for trial in reversed(trials):
        day = trial.days_left
        width = FLAG_DAYS + (len(trial.display_name) > LONG_NAME)
        flipped = day + width > days
        first = day - width if flipped else day
        lane = 0
        while lane < len(lanes) and any(
            first < end and start < first + width for start, end in lanes[lane]
        ):
            lane += 1
        if lane == len(lanes):
            lanes.append([])
        lanes[lane].append((first, first + width))
        flags.append(
            {"trial": trial, "day": day, "lane": lane, "width": width, "flipped": flipped}
        )
    return flags[::-1]
