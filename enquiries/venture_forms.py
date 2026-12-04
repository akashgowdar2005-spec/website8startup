import html
import re

from django import forms

from .models import InvestorOffer, MentorOffer, Startup


_IFRAME_SRC_PATTERN = re.compile(
    r"<iframe\b[^>]*\bsrc\s*=\s*([\"'])(.*?)\1",
    re.IGNORECASE | re.DOTALL,
)


class VideoURLField(forms.URLField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", forms.TextInput)
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        if isinstance(value, str):
            match = _IFRAME_SRC_PATTERN.search(value)
            if match:
                value = html.unescape(match.group(2).strip())
        return super().to_python(value)


class StartupRegistrationForm(forms.ModelForm):
    video_url = VideoURLField(max_length=500, required=False)

    class Meta:
        model = Startup
        fields = [
            "name",
            "tagline",
            "category",
            "founded",
            "founders",
            "market_value",
            "website",
            "video_url",
            "story",
        ]

    def clean(self):
        cleaned_data = super().clean()
        for field in ("name", "tagline", "category", "founded", "founders", "story"):
            value = cleaned_data.get(field)
            if value:
                cleaned_data[field] = value.strip()
        return cleaned_data

    def clean_market_value(self):
        value = self.cleaned_data["market_value"]
        if value < 500_000:
            raise forms.ValidationError("Market value must be at least ₹5,00,000.")
        return value


class InvestorOfferForm(forms.ModelForm):
    class Meta:
        model = InvestorOffer
        fields = ["investor_name", "email", "amount", "phone", "organization", "message"]

    def clean_investor_name(self):
        return self.cleaned_data["investor_name"].strip()

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not 15_000 <= amount <= 5_000_000:
            raise forms.ValidationError(
                "Investment offers must be between ₹15,000 and ₹50,00,000."
            )
        return amount


class MentorOfferForm(forms.ModelForm):
    class Meta:
        model = MentorOffer
        fields = [
            "mentor_name",
            "contact",
            "domain",
            "note",
            "phone",
            "organization",
            "experience",
        ]

    def clean(self):
        cleaned_data = super().clean()
        for field in (
            "mentor_name",
            "contact",
            "domain",
            "note",
            "phone",
            "organization",
        ):
            value = cleaned_data.get(field)
            if value:
                cleaned_data[field] = value.strip()
        return cleaned_data


class StartupVideoForm(forms.Form):
    video_url = VideoURLField(max_length=500, required=False)
