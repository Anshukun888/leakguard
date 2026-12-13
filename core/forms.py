from django import forms


class StyledFormMixin:
    """Gives each input its class from components.css, and removes the ':' after labels."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxSelectMultiple):
                css_class = "lg-check"
            elif isinstance(field.widget, forms.CheckboxInput):
                css_class = "lg-switch"
            elif isinstance(field.widget, forms.Select):
                css_class = "lg-input lg-select"
            else:
                css_class = "lg-input"
            field.widget.attrs.setdefault("class", css_class)
