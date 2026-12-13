from django import template

register = template.Library()

WHITE = "#FFFFFF"
INK = "#0E1A1F"  # --grey-900 in static/css/tokens.css


def luminance(hex_colour):
    """Brightness of a colour from 0 to 1, using the WCAG formula."""
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    lighter, darker = sorted([luminance(first), luminance(second)], reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def readable_text_colour(background):
    """White or ink, whichever is easier to read on the brand colour."""
    return max((WHITE, INK), key=lambda colour: contrast(colour, background))


@register.inclusion_tag("guides/_service_logo.html")
def service_logo(service):
    """The service's logo, or a brand-coloured circle with its first letter."""
    return {
        "service": service,
        "letter": service.name[:1].upper(),
        "text_colour": readable_text_colour(service.brand_color),
    }
