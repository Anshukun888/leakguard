"""Choice lists shared by services and, later, subscriptions."""

from django.db import models


class Category(models.TextChoices):
    ENTERTAINMENT = "entertainment", "Entertainment"
    AI = "ai", "AI tools"
    DESIGN = "design", "Design"
    WORK = "work", "Work"
    STORAGE = "storage", "Storage"
    LEARNING = "learning", "Learning"
    SECURITY = "security", "Security"
    SHOPPING = "shopping", "Shopping"
    OTHER = "other", "Other"


class BillingCycle(models.TextChoices):
    MONTHLY = "monthly", "Monthly"
    YEARLY = "yearly", "Yearly"


class Currency(models.TextChoices):
    USD = "USD", "USD"
    NPR = "NPR", "NPR"
    INR = "INR", "INR"
    EUR = "EUR", "EUR"
    GBP = "GBP", "GBP"
