from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError

from ..models import Enquiry, InvestorOffer, MentorOffer, Startup, StartupApplication
from ..venture_forms import VideoURLField


class OwnerAdminSite(admin.AdminSite):
    def has_permission(self, request):
        return request.user.is_active and request.user.is_superuser


owner_admin_site = OwnerAdminSite(name="admin")


class StartupAdminForm(forms.ModelForm):
    video_url = VideoURLField(max_length=500, required=False)

    class Meta:
        model = Startup
        fields = "__all__"

    def clean_is_approved(self):
        approved = self.cleaned_data["is_approved"]
        if (
            self.instance.pk
            and StartupApplication.objects.filter(public_startup=self.instance).exists()
            and approved != self.instance.is_approved
        ):
            raise ValidationError(
                "Use the application review controls to publish this startup."
            )
        return approved


@admin.register(Enquiry, site=owner_admin_site)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "interest", "status", "created_at")
    list_filter = ("status", "interest", "created_at")
    search_fields = ("name", "email", "message")
    readonly_fields = ("created_at",)
    ordering = ("-created_at",)


@admin.register(Startup, site=owner_admin_site)
class StartupAdmin(admin.ModelAdmin):
    form = StartupAdminForm
    list_display = ("name", "category", "founders", "is_approved", "created_at")
    list_filter = ("is_approved", "category", "created_at")
    search_fields = ("name", "founders", "tagline")
    list_editable = ("is_approved",)
    readonly_fields = ("created_at",)


@admin.register(InvestorOffer, site=owner_admin_site)
class InvestorOfferAdmin(admin.ModelAdmin):
    list_display = (
        "investor_name",
        "startup",
        "amount",
        "estimated_equity",
        "created_at",
    )
    list_filter = ("created_at",)
    search_fields = ("investor_name", "email", "startup__name")
    readonly_fields = (
        "startup",
        "investor_name",
        "email",
        "amount",
        "estimated_equity",
        "created_at",
    )


@admin.register(MentorOffer, site=owner_admin_site)
class MentorOfferAdmin(admin.ModelAdmin):
    list_display = ("mentor_name", "startup", "domain", "created_at")
    list_filter = ("domain", "created_at")
    search_fields = ("mentor_name", "contact", "startup__name", "note")
    readonly_fields = (
        "startup",
        "mentor_name",
        "contact",
        "domain",
        "note",
        "created_at",
    )
