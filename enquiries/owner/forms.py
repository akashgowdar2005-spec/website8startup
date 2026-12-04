from datetime import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from ..models import Enquiry, InvestorOffer, MentorOffer, Startup, StartupApplication
from ..publication import is_working_time, local_datetime, publication_localtime
from ..venture_forms import StartupRegistrationForm


class PublicationDateTimeField(forms.CharField):
    widget = forms.DateTimeInput(
        attrs={"type": "datetime-local"},
        format="%Y-%m-%dT%H:%M",
    )

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except ValueError as error:
            raise forms.ValidationError("Enter a valid publication date and time.") from error


class EnquiryStatusForm(forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = ["status"]


class StartupApplicationReviewForm(forms.Form):
    action = forms.ChoiceField(
        choices=[
            ("save_notes", "Save private notes"),
            ("under_review", "Mark under review"),
            ("request_changes", "Request changes"),
            ("approve", "Approve and publish immediately"),
            ("reject", "Reject"),
            ("schedule_publish", "Schedule publication"),
            ("publish", "Publish"),
            ("unpublish", "Unpublish"),
            ("send_message", "Send private message"),
        ]
    )
    feedback = forms.CharField(
        required=False,
        max_length=3000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Required when requesting changes or rejecting an application.",
    )
    admin_notes = forms.CharField(
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 5}),
        label="Private admin notes",
    )
    scheduled_publish_at = PublicationDateTimeField(
        required=False,
        label="Publish at (Asia/Kolkata)",
    )
    owner_message = forms.CharField(
        required=False,
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 4}),
        label="Private message to founder",
    )

    def __init__(self, *args, application, **kwargs):
        self.application = application
        super().__init__(*args, **kwargs)
        active_review_statuses = {
            StartupApplication.Status.PENDING_REVIEW,
            StartupApplication.Status.UNDER_REVIEW,
            StartupApplication.Status.CHANGES_REQUESTED,
        }
        available_actions = {"save_notes", "send_message"}
        if application.status in active_review_statuses:
            available_actions.update(
                {"under_review", "request_changes", "approve", "reject"}
            )
        elif application.status == StartupApplication.Status.APPROVED:
            available_actions.update({"schedule_publish", "publish"})
        elif application.status == StartupApplication.Status.PUBLISHING_SCHEDULED:
            available_actions.add("publish")
        elif application.status == StartupApplication.Status.PUBLISHED:
            available_actions.add("unpublish")
        self.fields["action"].choices = [
            choice
            for choice in self.fields["action"].choices
            if choice[0] in available_actions
        ]
        if not self.is_bound:
            self.initial["admin_notes"] = application.admin_notes
            if application.scheduled_publish_at:
                self.initial["scheduled_publish_at"] = publication_localtime(
                    application.scheduled_publish_at
                )

    def clean(self):
        cleaned_data = super().clean()
        action = cleaned_data.get("action")
        if (
            action in {"request_changes", "reject"}
            and not cleaned_data.get("feedback", "").strip()
        ):
            self.add_error("feedback", "Add a message for the founder.")
        if action == "send_message" and not cleaned_data.get(
            "owner_message", ""
        ).strip():
            self.add_error("owner_message", "Write a message for the founder.")
        if action == "schedule_publish":
            scheduled = cleaned_data.get("scheduled_publish_at")
            if self.application.status != StartupApplication.Status.APPROVED:
                self.add_error("action", "Approve the application before scheduling publication.")
            if not scheduled:
                self.add_error("scheduled_publish_at", "Choose a publication date and time.")
            else:
                scheduled = local_datetime(scheduled)
                if scheduled <= timezone.now():
                    self.add_error("scheduled_publish_at", "Choose a future publication time.")
                if not is_working_time(scheduled):
                    self.add_error(
                        "scheduled_publish_at",
                        "Choose a weekday and time between 9am and 5pm Asia/Kolkata.",
                    )
                if (
                    self.application.publication_due_at
                    and scheduled > self.application.publication_due_at
                ):
                    self.add_error(
                        "scheduled_publish_at",
                        "The publication time must meet the 24-working-hour deadline.",
                    )
        if self.application.status == StartupApplication.Status.PUBLISHED:
            if action not in {"save_notes", "unpublish", "send_message"}:
                self.add_error(
                    "action",
                    "Unpublish this startup before changing its review status.",
                )
        if action == "publish" and self.application.status not in {
            StartupApplication.Status.APPROVED,
            StartupApplication.Status.PUBLISHING_SCHEDULED,
        }:
            self.add_error("action", "Approve the application before publishing it.")
        return cleaned_data


class ContactFollowUpForm(forms.Form):
    status = forms.ChoiceField(choices=[])
    owner_response = forms.CharField(
        required=False,
        max_length=3000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    assigned_to = forms.ModelChoiceField(
        queryset=get_user_model().objects.filter(is_active=True, is_superuser=True),
        required=False,
        empty_label="Unassigned",
        label="Assigned owner",
    )

    def __init__(self, *args, instance, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        if isinstance(instance, Enquiry):
            self.fields["status"].choices = Enquiry.Status.choices
        elif isinstance(instance, InvestorOffer):
            self.fields["status"].choices = InvestorOffer.Status.choices
        elif isinstance(instance, MentorOffer):
            self.fields["status"].choices = MentorOffer.Status.choices
        if not self.is_bound:
            self.initial.update(
                status=instance.status,
                owner_response=instance.owner_response,
                assigned_to=instance.assigned_to_id,
            )


class OwnerStartupForm(StartupRegistrationForm):
    owner = forms.ModelChoiceField(
        queryset=get_user_model().objects.filter(
            is_active=True,
            is_staff=False,
            is_superuser=False,
        ),
        required=False,
        empty_label="Unassigned",
        help_text="Assign an account only after verifying startup ownership.",
    )

    class Meta(StartupRegistrationForm.Meta):
        model = Startup
        fields = StartupRegistrationForm.Meta.fields + ["owner"]
