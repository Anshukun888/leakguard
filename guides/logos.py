"""Checks logo files that staff upload. Used by Service.uploaded_logo."""

from pathlib import Path
from xml.etree import ElementTree

from django.core.exceptions import ValidationError

MAX_LOGO_SIZE = 200 * 1024  # 200 KB
PNG_START = b"\x89PNG\r\n\x1a\n"
# An SVG is a small web page, so it can hold scripts and other pages.
UNSAFE_SVG_TAGS = {"script", "foreignobject", "iframe", "object", "embed", "handler", "set"}


def logo_path(service, file_name):
    """Where an upload is saved. Uses the slug, not the name the file had on someone's laptop."""
    return f"logos/{service.slug}{Path(file_name).suffix.lower()}"


def validate_logo(file):
    if file._committed:
        return  # already on disk from an earlier save, so it was checked then
    if file.size > MAX_LOGO_SIZE:
        raise ValidationError("This file is larger than 200 KB. Choose a smaller one.")
    suffix = Path(file.name).suffix.lower()
    file.seek(0)
    data = file.read()
    file.seek(0)  # Django reads the file again when it saves it
    if suffix == ".png":
        if not data.startswith(PNG_START):
            raise ValidationError("This is not a real PNG file. Choose another one.")
    elif suffix == ".svg":
        if not is_safe_svg(data):
            raise ValidationError(
                "This SVG is damaged, or has scripts or links in it. Use a plain SVG or a PNG."
            )
    else:
        raise ValidationError("Choose an SVG or PNG file.")


def is_safe_svg(data):
    try:
        text = data.decode("utf-8-sig")
        # Entities can make a tiny file use all the memory, so they are not read at all.
        if "<!entity" in text.lower():
            return False
        root = ElementTree.fromstring(text.encode())
    except (ValueError, ElementTree.ParseError):
        return False
    if local_name(root.tag) != "svg":
        return False
    for element in root.iter():
        if local_name(element.tag) in UNSAFE_SVG_TAGS:
            return False
        for name, value in element.attrib.items():
            name = local_name(name)
            if name.startswith("on"):  # onclick, onload and so on
                return False
            if name == "href" and not value.strip().startswith(("#", "data:image/png")):
                return False
    return True


def local_name(name):
    """"{http://www.w3.org/2000/svg}Path" becomes "path"."""
    return str(name).rsplit("}", 1)[-1].lower()