"""Reads a typed line such as "Spotify, trial ends Friday, $11.99".

It takes out the price, the billing cycle, the date and the time, one after the
other. What is left is the name. Nothing is saved: the user checks the result
in the normal form first.
"""

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

import dateparser
from django.utils import timezone

from guides.services import match_service

CURRENCIES = {
    "$": "USD",
    "usd": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "rs": "NPR",
    "nrs": "NPR",
    "npr": "NPR",
    "rupee": "NPR",
    "rupees": "NPR",
    "₹": "INR",
    "inr": "INR",
    "€": "EUR",
    "eur": "EUR",
    "euros": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "pounds": "GBP",
}
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "six": 6}
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# Words that are never part of a name in these sentences.
FILLER = set(
    "free trial trials subscription ends end ending expires expire expiring finish finishes until till on in at "
    "by for then after of from my the a is it which costs cost price plan lasts next this".split()
)


def ignore_case(pattern):
    return re.compile(pattern, re.IGNORECASE)


NUMBER = r"(?P<number>\d[\d,]*(?:\.\d{1,2})?)(?!\d)"
CODES = r"usd|dollars?|nrs|npr|rs|rupees?|inr|eur|euros|gbp|pounds"
PRICES = [  # tried in this order, so "20 Dec Rs 650" does not read "20" as the price
    ignore_case(rf"(?P<currency>[$₹€£]|\b(?:{CODES}))\.?\s*{NUMBER}"),
    ignore_case(rf"(?<![\d.,]){NUMBER}\s*(?P<currency>[$₹€£]|(?:{CODES})\b)"),
    ignore_case(r"(?<![\d.,/])(?P<number>\d+\.\d{2})(?![\d./])"),
]
CYCLE = ignore_case(
    r"(?:/|\bper|\beach|\bevery)\s*(?P<unit>month|mo|year|yr)\b"
    r"|\b(?P<word>monthly|yearly|annually)\b"
)
CYCLE_AFTER_PRICE = ignore_case(r"\s*a\s+(?P<unit>month|year)\b")

MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
DATES = [
    ignore_case(r"\b\d{4}-\d{1,2}-\d{1,2}\b"),
    ignore_case(r"\b\d{1,2}[/.]\d{1,2}[/.]\d{4}\b"),
    ignore_case(rf"\b{DAY}\s+(?:of\s+)?{MONTH}\b(?:,?\s+\d{{4}}\b)?"),
    ignore_case(rf"\b{MONTH}\s+{DAY}\b(?:,?\s+\d{{4}}\b)?"),
    ignore_case(r"\b(?:today|tonight|tomorrow)\b"),
    ignore_case(r"\b\d{1,2}/\d{1,2}\b"),
]
LENGTH = ignore_case(
    r"\b(?P<count>\d{1,3}|an?|one|two|three|six)[\s-]*(?P<unit>day|week|month|year)s?\b"
)
WEEKDAY = ignore_case(
    r"\b(?P<next>next\s+)?(?P<day>mon|tue|wed|thu|fri|sat|sun)(?:s|nes|rs|ur)?(?:day)?\b"
)
TIME = ignore_case(
    r"\b(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)\b"
    r"|\b(?P<hour24>\d{1,2}):(?P<minute24>\d{2})\b"
)


@dataclass
class Found:
    """What was read from the line. None means it was not there."""

    service_slug: str | None = None
    name: str = ""
    end: datetime | None = None  # local time, without a time zone
    price: Decimal | None = None
    currency: str | None = None
    cycle: str | None = None


class Line:
    """The text that has not been read yet."""

    def __init__(self, text):
        self.text = text

    def take(self, *patterns):
        """Find the first pattern that matches and cut it out of the text."""
        for pattern in patterns:
            if match := pattern.search(self.text):
                self.text = f"{self.text[: match.start()]} , {self.text[match.end() :]}"
                return match
        return None


def parse_line(text, service=None):
    """`service` is the one the user picked from the list. It counts if its name is still there.

    Its name is then cut off first, so a number or a day in the name is not read as a price.
    """
    if service and not text.lower().startswith(service.name.lower()):
        service = None
    line = Line(text[len(service.name) if service else 0 :][:200])
    found = Found()
    read_price(line, found)
    read_end(line, found)
    if service:
        found.service_slug, found.name = service.slug, service.name
    else:
        read_name(line, found)
    return found


def read_price(line, found):
    for pattern in PRICES:
        match = pattern.search(line.text)
        if not match:
            continue
        found.price = Decimal(match["number"].replace(",", ""))
        found.currency = CURRENCIES.get((match.groupdict().get("currency") or "").lower())
        # "a month" means the cycle only straight after the price: "$10 a month".
        rest = line.text[match.end() :]
        if cycle := CYCLE_AFTER_PRICE.match(rest):
            found.cycle = cycle_from(cycle["unit"])
            rest = rest[cycle.end() :]
        line.text = f"{line.text[: match.start()]} , {rest}"
        break
    if cycle := line.take(CYCLE):
        found.cycle = cycle_from(cycle["unit"] or cycle["word"])


def cycle_from(word):
    return "monthly" if word.lower().startswith("m") else "yearly"


def read_end(line, found):
    now = timezone.localtime().replace(tzinfo=None, second=0, microsecond=0)
    clock = read_time(line)
    end_of_day = time(23, 59)  # "ends Friday" means some time on Friday
    if match := line.take(*DATES):
        day, default_clock = parse_date(match[0], now), end_of_day
    elif match := line.take(LENGTH):
        count = NUMBER_WORDS.get(match["count"].lower(), match["count"])
        day = parse_date(f"in {count} {match['unit']}s", now)
        default_clock = now.time()  # "7 days" counts from this moment
    elif match := line.take(WEEKDAY):
        day, default_clock = coming_weekday(match, now), end_of_day
    elif clock:
        day, default_clock = now, clock
    else:
        return
    if day:
        found.end = datetime.combine(day, clock or default_clock)


def read_time(line):
    match = line.take(TIME)
    if not match:
        return None
    hour = int(match["hour"] or match["hour24"])
    minute = int(match["minute"] or match["minute24"] or 0)
    if match["half"]:
        hour = hour % 12 + (12 if match["half"].lower() == "pm" else 0)
    try:
        return time(hour, minute)
    except ValueError:  # such as 29:75
        return None


def parse_date(text, now):
    if text.lower() == "tonight":
        text = "today"
    settings = {
        "PREFER_DATES_FROM": "future",
        "RELATIVE_BASE": now,
        "DATE_ORDER": "YMD" if re.match(r"\d{4}-", text) else "DMY",
        "RETURN_AS_TIMEZONE_AWARE": False,
    }
    try:
        return dateparser.parse(text, languages=["en"], settings=settings)
    except (ValueError, OverflowError):
        return None


def coming_weekday(match, now):
    """The next such day after today. "next Friday" skips the Friday of this week."""
    today = now.weekday()
    wanted = WEEKDAYS.index(match["day"].lower())
    days = (wanted - today) % 7 or 7
    if match["next"] and wanted > today:
        days += 7
    return now + timedelta(days=days)


def read_name(line, found):
    words = [word.strip(",.;:!-") for word in line.text.split()]
    name = " ".join(word for word in words if word and word.lower() not in FILLER)
    service = match_service(name)
    if service:
        found.service_slug = service.slug
    found.name = name[:80]
