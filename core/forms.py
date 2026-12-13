from django import forms


class BootstrapFormMixin:
    """Adds Bootstrap's class to each input and dropdown, and removes the ':' after labels."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            is_dropdown = isinstance(field.widget, forms.Select)
            css_class = "form-select" if is_dropdown else "form-control"
            field.widget.attrs.setdefault("class", css_class)
