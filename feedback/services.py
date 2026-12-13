import csv

from django.utils import timezone

from .models import Feedback


def safe_cell(text):
    """Excel runs a cell that starts with one of these as a formula. A ' in front stops that."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def write_csv(file):
    """Write all feedback to an open file or response, newest first."""
    file.write("﻿")  # tells Excel the file is UTF-8, so Nepali text is readable
    writer = csv.writer(file)
    writer.writerow(["Date", "Email", "Rating", "Message"])
    for item in Feedback.objects.select_related("user"):
        date = timezone.localtime(item.created_at).strftime("%Y-%m-%d %H:%M")
        writer.writerow([date, safe_cell(item.user.email), item.rating, safe_cell(item.message)])
