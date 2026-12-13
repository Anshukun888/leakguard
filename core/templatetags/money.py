from django import template

register = template.Library()

# \xa0 is a space that never breaks the line, so "Rs" stays next to its number.
SYMBOLS = {"USD": "$", "NPR": "Rs\xa0", "INR": "₹", "EUR": "€", "GBP": "£"}
# Rupee prices are normally written without ".00".
HIDE_ZERO_DECIMALS = ("NPR", "INR")


@register.filter
def money(amount, currency):
    """{{ price|money:currency }} gives "$11.99" or "Rs 650"."""
    text = f"{amount:,.2f}"
    if currency in HIDE_ZERO_DECIMALS:
        text = text.removesuffix(".00")
    return SYMBOLS[currency] + text
