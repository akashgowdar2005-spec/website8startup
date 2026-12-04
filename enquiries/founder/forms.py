from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.crypto import get_random_string

from ..models import FounderProfile, StartupApplication, StartupApplicationImage
from ..venture_forms import VideoURLField


class FounderAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Registered Email Address",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    remember_me = forms.BooleanField(
        required=False,
        label="Remember me",
    )


class FounderPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        user_model = get_user_model()
        return user_model._default_manager.filter(
            email__iexact=email,
            is_active=True,
            founder_profile__isnull=False,
        ).iterator()


class FounderProfileForm(forms.Form):
    full_name = forms.CharField(max_length=160)
    email = forms.EmailField(max_length=254)
    phone = forms.CharField(max_length=32)

    def __init__(self, *args, profile, **kwargs):
        self.profile = profile
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        user_model = get_user_model()
        if (
            FounderProfile.objects.filter(email__iexact=email)
            .exclude(pk=self.profile.pk)
            .exists()
            or user_model.objects.filter(email__iexact=email)
            .exclude(pk=self.profile.user_id)
            .exists()
        ):
            raise forms.ValidationError("An account with this email already exists.")
        return email


class FounderSignupForm(forms.Form):
    startup_name = forms.CharField(max_length=160, label="Startup Name")
    founder_name = forms.CharField(max_length=160, label="Founder Name")
    email = forms.EmailField(max_length=254, label="Email Address")
    phone = forms.CharField(max_length=32, label="Phone Number")
    category = forms.CharField(max_length=80, label="Startup Category")
    website = forms.URLField(max_length=500, required=False)
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        user_model = get_user_model()
        if FounderProfile.objects.filter(email__iexact=email).exists() or (
            user_model.objects.filter(email__iexact=email).exists()
        ):
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not phone:
            raise forms.ValidationError("Enter your phone number.")
        return phone

    def clean_password1(self):
        password = self.cleaned_data["password1"]
        user = get_user_model()(
            username=self.cleaned_data.get("email", ""),
            email=self.cleaned_data.get("email", ""),
            first_name=self.cleaned_data.get("founder_name", ""),
        )
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise forms.ValidationError(error.messages) from error
        return password

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("password1")
            and cleaned_data.get("password2")
            and cleaned_data["password1"] != cleaned_data["password2"]
        ):
            self.add_error("password2", "The passwords do not match.")
        return cleaned_data

    def save(self):
        user_model = get_user_model()
        email = self.cleaned_data["email"]
        username = f"founder_{get_random_string(20)}"
        while user_model.objects.filter(username=username).exists():
            username = f"founder_{get_random_string(20)}"
        return user_model.objects.create_user(
            username=username,
            email=email,
            password=self.cleaned_data["password1"],
        )


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [super().clean(upload, initial) for upload in files]


class StartupApplicationForm(forms.ModelForm):
    video_url = VideoURLField(max_length=500, required=False)
    images = MultipleFileField(
        required=False,
        widget=MultipleFileInput(attrs={"accept": "image/*"}),
        help_text="Upload up to 5 startup images.",
    )
    remove_images = forms.ModelMultipleChoiceField(
        queryset=StartupApplicationImage.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Remove existing images",
    )

    class Meta:
        model = StartupApplication
        fields = [
            "startup_name",
            "tagline",
            "category",
            "founded",
            "website",
            "video_url",
            "logo",
            "problem_statement",
            "proposed_solution",
            "detailed_description",
            "target_audience",
            "business_model",
            "technology_used",
            "funding_requirement",
            "market_value",
            "team_details",
            "contact_information",
            "pitch_deck",
        ]
        widgets = {
            "logo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "pitch_deck": forms.ClearableFileInput(attrs={"accept": "application/pdf"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, (forms.Textarea, forms.TextInput)):
                field.widget.attrs.setdefault("class", "form-control")
        if self.instance.pk:
            self.fields["remove_images"].queryset = self.instance.images.all()

    def clean(self):
        cleaned_data = super().clean()
        for field_name in self.Meta.fields:
            value = cleaned_data.get(field_name)
            if isinstance(value, str):
                cleaned_data[field_name] = value.strip()
        images = cleaned_data.get("images") or []
        if self.instance.pk:
            removed_ids = [image.pk for image in cleaned_data.get("remove_images", [])]
            remaining_count = self.instance.images.exclude(pk__in=removed_ids).count()
        else:
            remaining_count = 0
        if remaining_count + len(images) > 5:
            self.add_error("images", "A startup can have no more than 5 images.")
        return cleaned_data

    def validate_for_submission(self):
        required_fields = (
            "startup_name",
            "tagline",
            "category",
            "problem_statement",
            "proposed_solution",
            "detailed_description",
            "target_audience",
            "business_model",
            "technology_used",
            "funding_requirement",
            "team_details",
            "contact_information",
            "logo",
            "pitch_deck",
        )
        for field_name in required_fields:
            if not self.cleaned_data.get(field_name):
                self.add_error(field_name, "This field is required to submit for review.")

        if self.instance.pk:
            removed_ids = [image.pk for image in self.cleaned_data.get("remove_images", [])]
            retained_images = self.instance.images.exclude(pk__in=removed_ids).exists()
        else:
            retained_images = False
        if not retained_images and not self.cleaned_data.get("images"):
            self.add_error("images", "Upload at least one startup image.")
        return not self.errors

    def clean_remove_images(self):
        selected = self.cleaned_data["remove_images"]
        if self.instance.pk:
            allowed = self.instance.images.all()
            return allowed.filter(pk__in=selected.values_list("pk", flat=True))
        return StartupApplicationImage.objects.none()
