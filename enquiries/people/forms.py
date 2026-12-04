from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.crypto import get_random_string

from ..models import InvestorProfile, MentorProfile


class PeopleAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )


class PeopleSignupForm(forms.Form):
    full_name = forms.CharField(max_length=160)
    email = forms.EmailField(max_length=254)
    phone = forms.CharField(max_length=32)
    organization = forms.CharField(max_length=160, required=False)
    expertise = forms.CharField(max_length=160, required=False)
    experience = forms.IntegerField(min_value=0, max_value=60, required=False)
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

    def __init__(self, *args, role, **kwargs):
        self.role = role
        super().__init__(*args, **kwargs)
        if role == "investor":
            self.fields.pop("expertise")
            self.fields.pop("experience")
        else:
            self.fields["expertise"].required = True
            self.fields["experience"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_password1(self):
        password = self.cleaned_data["password1"]
        user = get_user_model()(
            username=self.cleaned_data.get("email", ""),
            email=self.cleaned_data.get("email", ""),
        )
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise forms.ValidationError(error.messages) from error
        return password

    def clean(self):
        data = super().clean()
        if data.get("password1") and data.get("password2") and data["password1"] != data["password2"]:
            self.add_error("password2", "The passwords do not match.")
        return data

    def save_user(self):
        user_model = get_user_model()
        username = f"{self.role}_{get_random_string(20)}"
        while user_model.objects.filter(username=username).exists():
            username = f"{self.role}_{get_random_string(20)}"
        return user_model.objects.create_user(
            username=username,
            email=self.cleaned_data["email"],
            password=self.cleaned_data["password1"],
        )

    def save_profile(self, user):
        values = {
            "user": user,
            "full_name": self.cleaned_data["full_name"].strip(),
            "email": self.cleaned_data["email"],
            "phone": self.cleaned_data["phone"].strip(),
            "organization": self.cleaned_data["organization"].strip(),
        }
        if self.role == "investor":
            return InvestorProfile.objects.create(**values)
        values["expertise"] = self.cleaned_data["expertise"].strip()
        values["experience"] = self.cleaned_data["experience"]
        return MentorProfile.objects.create(**values)
