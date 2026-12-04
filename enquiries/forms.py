from django import forms

from .models import Enquiry


class EnquiryForm(forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = ["name", "email", "interest", "message", "phone", "organization"]
        widgets = {
            "name": forms.TextInput(attrs={"maxlength": 120}),
            "email": forms.EmailInput(attrs={"maxlength": 254}),
            "message": forms.Textarea(attrs={"maxlength": 5000}),
        }

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Enter your name.")
        return name

    def clean_message(self):
        message = self.cleaned_data["message"].strip()
        if not message:
            raise forms.ValidationError("Enter a message.")
        return message
