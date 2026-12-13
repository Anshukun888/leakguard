from django import forms

from core.forms import BootstrapFormMixin

from .models import Feedback


class FeedbackForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ["rating", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}
        help_texts = {"message": "What works well, and what should change?"}
        error_messages = {
            "rating": {"required": "Choose a rating from 1 to 5."},
            "message": {"required": "Write a short message."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rating"].choices = [("", "Choose a rating"), *Feedback.Rating.choices]
