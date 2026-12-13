from django.conf import settings
from django.db import models


class Feedback(models.Model):
    """What one user thinks of LeakGuard."""

    class Rating(models.IntegerChoices):
        FIVE = 5, "5, very good"
        FOUR = 4, "4, good"
        THREE = 3, "3, okay"
        TWO = 2, "2, poor"
        ONE = 1, "1, very poor"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feedback"
    )
    rating = models.PositiveSmallIntegerField(choices=Rating.choices)
    message = models.TextField(max_length=2000)
    is_reviewed = models.BooleanField("reviewed", default=False)  # staff set this in /manage/
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "feedback"

    def __str__(self):
        return f"Feedback {self.pk} ({self.rating} of 5)"
