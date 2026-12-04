import uuid

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models.functions import Lower

from .validators import (
    validate_image_upload,
    validate_pitch_deck,
)


def _upload_path(folder, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    extension = f".{suffix}" if suffix else ""
    return f"{folder}/{uuid.uuid4().hex}{extension}"


def _founder_image_path(instance, filename):
    return _upload_path("founder_uploads/images", filename)


def _founder_logo_path(instance, filename):
    return _upload_path("founder_uploads/logos", filename)


def _founder_pitch_deck_path(instance, filename):
    return _upload_path("founder_uploads/pitch_decks", filename)


_IMAGE_EXTENSIONS = ["bmp", "gif", "ico", "jpeg", "jpg", "png", "tif", "tiff", "webp"]


class Startup(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="owned_startups",
        null=True,
        blank=True,
    )
    public_id = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=160)
    tagline = models.CharField(max_length=300)
    category = models.CharField(max_length=80)
    founded = models.CharField(max_length=40)
    founders = models.CharField(max_length=200)
    market_value = models.PositiveBigIntegerField()
    website = models.URLField(max_length=500, blank=True)
    video_url = models.URLField(max_length=500, blank=True)
    story = models.TextField(max_length=5000)
    logo = models.ImageField(
        upload_to=_founder_logo_path,
        blank=True,
        validators=[
            FileExtensionValidator(_IMAGE_EXTENSIONS),
            validate_image_upload,
        ],
    )
    problem_statement = models.TextField(max_length=5000, blank=True)
    proposed_solution = models.TextField(max_length=5000, blank=True)
    target_audience = models.TextField(max_length=3000, blank=True)
    business_model = models.TextField(max_length=3000, blank=True)
    technology_used = models.TextField(max_length=3000, blank=True)
    funding_requirement = models.PositiveBigIntegerField(null=True, blank=True)
    milestones = models.JSONField(default=list)
    accent = models.CharField(max_length=80, default="from-emerald-500 to-teal-600")
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "name"]

    def __str__(self):
        return self.name


class FounderProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="founder_profile",
    )
    full_name = models.CharField(max_length=160)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="unique_founder_profile_email_ci",
            )
        ]
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


class StartupApplication(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_REVIEW = "pending_review", "Pending Review"
        UNDER_REVIEW = "under_review", "Under Review"
        CHANGES_REQUESTED = "changes_requested", "Changes Requested"
        APPROVED = "approved", "Approved"
        PUBLISHING_SCHEDULED = "publishing_scheduled", "Publishing Scheduled"
        REJECTED = "rejected", "Rejected"
        PUBLISHED = "published", "Published"
        REMOVED = "removed", "Removed"

    founder_profile = models.ForeignKey(
        FounderProfile,
        on_delete=models.SET_NULL,
        related_name="applications",
        null=True,
        blank=True,
    )
    public_startup = models.OneToOneField(
        Startup,
        on_delete=models.SET_NULL,
        related_name="source_application",
        null=True,
        blank=True,
    )
    startup_name = models.CharField(max_length=160, blank=True)
    tagline = models.CharField(max_length=300, blank=True)
    category = models.CharField(max_length=80, blank=True)
    founded = models.CharField(max_length=40, blank=True)
    website = models.URLField(max_length=500, blank=True)
    video_url = models.URLField(max_length=500, blank=True)
    logo = models.ImageField(
        upload_to=_founder_image_path,
        blank=True,
        validators=[
            FileExtensionValidator(_IMAGE_EXTENSIONS),
            validate_image_upload,
        ],
    )
    problem_statement = models.TextField(max_length=5000, blank=True)
    proposed_solution = models.TextField(max_length=5000, blank=True)
    detailed_description = models.TextField(max_length=5000, blank=True)
    target_audience = models.TextField(max_length=3000, blank=True)
    business_model = models.TextField(max_length=3000, blank=True)
    technology_used = models.TextField(max_length=3000, blank=True)
    funding_requirement = models.PositiveBigIntegerField(null=True, blank=True)
    market_value = models.PositiveBigIntegerField(null=True, blank=True)
    team_details = models.TextField(max_length=3000, blank=True)
    contact_information = models.TextField(max_length=2000, blank=True)
    pitch_deck = models.FileField(
        upload_to=_founder_pitch_deck_path,
        blank=True,
        validators=[
            FileExtensionValidator(["pdf"]),
            validate_pitch_deck,
        ],
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    admin_feedback = models.TextField(max_length=3000, blank=True)
    admin_notes = models.TextField(max_length=5000, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    publication_due_at = models.DateTimeField(null=True, blank=True)
    scheduled_publish_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-created_at"]

    def __str__(self):
        return self.startup_name or f"Startup application {self.pk}"


class StartupApplicationImage(models.Model):
    application = models.ForeignKey(
        StartupApplication,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(
        upload_to=_founder_image_path,
        validators=[
            FileExtensionValidator(_IMAGE_EXTENSIONS),
            validate_image_upload,
        ],
    )
    caption = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return self.caption or f"Image for {self.application}"


class InvestorOffer(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        RESOLVED = "resolved", "Resolved"

    startup = models.ForeignKey(
        Startup,
        on_delete=models.PROTECT,
        related_name="investor_offers",
    )
    investor_name = models.CharField(max_length=160)
    email = models.EmailField(max_length=254)
    amount = models.PositiveBigIntegerField()
    estimated_equity = models.DecimalField(max_digits=12, decimal_places=3)
    phone = models.CharField(max_length=32, blank=True)
    organization = models.CharField(max_length=160, blank=True)
    message = models.TextField(max_length=3000, blank=True)
    submission_fingerprint = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    owner_response = models.TextField(max_length=3000, blank=True)
    founder_response = models.TextField(max_length=3000, blank=True)
    founder_response_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_investor_offers",
        null=True,
        blank=True,
    )
    investor_profile = models.ForeignKey(
        "InvestorProfile",
        on_delete=models.SET_NULL,
        related_name="offers",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.investor_name} - {self.startup.name}"


class MentorOffer(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        RESOLVED = "resolved", "Resolved"

    startup = models.ForeignKey(
        Startup,
        on_delete=models.PROTECT,
        related_name="mentor_offers",
    )
    mentor_name = models.CharField(max_length=160)
    contact = models.CharField(max_length=254)
    domain = models.CharField(max_length=120)
    note = models.TextField(max_length=3000)
    phone = models.CharField(max_length=32, blank=True)
    organization = models.CharField(max_length=160, blank=True)
    experience = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    owner_response = models.TextField(max_length=3000, blank=True)
    founder_response = models.TextField(max_length=3000, blank=True)
    founder_response_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_mentor_offers",
        null=True,
        blank=True,
    )
    mentor_profile = models.ForeignKey(
        "MentorProfile",
        on_delete=models.SET_NULL,
        related_name="offers",
        null=True,
        blank=True,
    )
    submission_fingerprint = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.mentor_name} - {self.startup.name}"


class Enquiry(models.Model):
    class Interest(models.TextChoices):
        STARTUP = "startup", "Startup enquiry"
        INVESTOR = "investor", "Investor connection"
        MENTOR = "mentor", "Mentor connection"
        FOUNDER = "founder", "Founder registration"
        COMMUNITY = "community", "Community connection"
        GENERAL = "general", "General enquiry"

    class Status(models.TextChoices):
        NEW = "new", "New"
        IN_PROGRESS = "in_progress", "In progress"
        CLOSED = "closed", "Closed"
        PENDING = "pending", "Pending"
        CONTACTED = "contacted", "Contacted"
        RESOLVED = "resolved", "Resolved"

    name = models.CharField(max_length=120)
    email = models.EmailField(max_length=254)
    interest = models.CharField(max_length=20, choices=Interest.choices)
    message = models.TextField(max_length=5000)
    phone = models.CharField(max_length=32, blank=True)
    organization = models.CharField(max_length=160, blank=True)
    startup = models.ForeignKey(
        Startup,
        on_delete=models.SET_NULL,
        related_name="enquiries",
        null=True,
        blank=True,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_enquiries",
        null=True,
        blank=True,
    )
    owner_response = models.TextField(max_length=3000, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_interest_display()} from {self.name}"


class InvestorProfile(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", "Pending Review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="investor_profile",
    )
    full_name = models.CharField(max_length=160)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=32)
    organization = models.CharField(max_length=160, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_REVIEW,
    )
    review_feedback = models.TextField(max_length=3000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_investor_profile_email_ci")
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return self.full_name


class MentorProfile(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", "Pending Review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mentor_profile",
    )
    full_name = models.CharField(max_length=160)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=32)
    organization = models.CharField(max_length=160, blank=True)
    expertise = models.CharField(max_length=160)
    experience = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_REVIEW,
    )
    review_feedback = models.TextField(max_length=3000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_mentor_profile_email_ci")
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return self.full_name


class ApplicationMessage(models.Model):
    class Kind(models.TextChoices):
        STATUS = "status", "Status update"
        FEEDBACK = "feedback", "Review feedback"
        OWNER_MESSAGE = "owner_message", "Owner message"

    application = models.ForeignKey(
        StartupApplication,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="startup_application_messages",
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.STATUS)
    message = models.TextField(max_length=5000)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class StartupPageView(models.Model):
    startup = models.ForeignKey(
        Startup,
        on_delete=models.CASCADE,
        related_name="page_views",
    )
    visitor_hash = models.CharField(max_length=64)
    viewed_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["startup", "visitor_hash", "viewed_on"],
                name="unique_startup_visitor_per_day",
            )
        ]
        indexes = [models.Index(fields=["startup", "viewed_on"])]


class StartupPageViewEvent(models.Model):
    startup = models.ForeignKey(
        Startup,
        on_delete=models.CASCADE,
        related_name="page_view_events",
    )
    visitor_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["startup", "created_at"])]


class PublicationDeadlineAlert(models.Model):
    application = models.ForeignKey(
        StartupApplication,
        on_delete=models.CASCADE,
        related_name="publication_alerts",
    )
    alert_key = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["application", "alert_key"],
                name="unique_publication_alert_per_application",
            )
        ]
        ordering = ["-created_at"]
