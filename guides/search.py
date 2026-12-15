"""How typed text finds a service. The one place with the rules.

static/js/service-search.js does the same in the browser, so the list can change on
every key without asking the server. They stay in sync in two ways:
1. RULES below is sent to the page together with the services, so no number is written twice.
2. guides/data/search_cases.json has the expected results. guides/test_search.py runs them
   through this file, and dev/browser_search.py runs them through the JavaScript.
After a change here, make the same change there and run both.
"""

import unicodedata

from .models import Service

RULES = {
    "contains_from": 3,  # letters typed before "flix" finds Netflix
    "typo_from": 3,  # letters typed before one mistake is allowed
    "typo_while_typing_from": 5,  # from here "spotf" already finds Spotify
}

# Best first. The place in this list decides the order of the results.
EXACT, START, WORD, ALIAS, INSIDE, TYPO = range(6)


def fold(text, plus=""):
    """The words of a text without capitals, accents and signs: "Dísney+" is ["disney"].

    `plus` is what a plus sign becomes, so "Disney+" can also be read as "disney plus".
    """
    text = (text or "").replace("+", f" {plus} ")
    letters = []
    for letter in unicodedata.normalize("NFKD", text.lower()):
        kind = unicodedata.category(letter)[0]
        if kind in "LN":  # letters and numbers of any alphabet
            letters.append(letter)
        elif kind != "M":  # accents disappear, every other sign ends a word
            letters.append(" ")
    return "".join(letters).split()


def spellings(text):
    """One list of words, or two when the text has a plus sign."""
    return [fold(text), fold(text, "plus")] if "+" in text else [fold(text)]


def one_typo(first, second):
    """True if one letter is wrong, missing or extra, or two letters changed places.

    The first letter must be right. People rarely miss it, and "black" is not Slack.
    """
    if first[:1] != second[:1]:
        return False
    while first and second and first[0] == second[0]:
        first, second = first[1:], second[1:]
    while first and second and first[-1] == second[-1]:
        first, second = first[:-1], second[:-1]
    swapped = len(first) == 2 and first == second[::-1]
    return swapped or max(len(first), len(second)) <= 1


def has_typo(typed, words):
    """Compares with the whole name and, while someone is still typing, with its start."""
    whole = "".join(words)
    texts = [whole, *words]
    if len(typed) >= RULES["typo_while_typing_from"]:
        texts += [whole[: len(typed) + extra] for extra in (-1, 0, 1)]
    return any(len(text) >= RULES["typo_from"] and one_typo(typed, text) for text in texts)


def rank(typed, name, aliases):
    """How well the typed letters fit a service, or None. Lower is better."""
    names = spellings(name)
    others = [words for alias in aliases for words in spellings(alias)]
    texts = ["".join(words) for words in names + others]
    if any(typed == "".join(words) for words in names):
        return EXACT
    if any("".join(words).startswith(typed) for words in names):
        return START
    if any("".join(words[i:]).startswith(typed) for words in names for i in range(len(words))):
        return WORD
    if any("".join(words).startswith(typed) for words in others):
        return ALIAS
    if len(typed) >= RULES["contains_from"] and any(typed in text for text in texts):
        return INSIDE
    if len(typed) >= RULES["typo_from"] and any(has_typo(typed, w) for w in names + others):
        return TYPO
    return None


def ranked(text, services=None):
    """[(rank, service)], the best first. Without `services`: every service that is shown."""
    if services is None:
        services = Service.objects.filter(is_active=True)
    typed = "".join(fold(text))
    found = []
    for service in services:
        place = rank(typed, service.name, service.alias_list) if typed else EXACT
        if place is not None:
            found.append((place, service))
    return sorted(found, key=lambda row: (row[0], row[1].sort_order, row[1].name))


def search_services(text, services=None):
    """The services that fit the text. An empty text gives all of them."""
    return [service for _, service in ranked(text, services)]
