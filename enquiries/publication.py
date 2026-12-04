import uuid
from datetime import time, timedelta, timezone as datetime_timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import ApplicationMessage, Startup, StartupApplication


def _calendar_settings():
    return (
        ZoneInfo(getattr(settings, "PUBLICATION_TIME_ZONE", "Asia/Kolkata")),
        time.fromisoformat(getattr(settings, "PUBLICATION_WORKING_START", "09:00")),
        time.fromisoformat(getattr(settings, "PUBLICATION_WORKING_END", "17:00")),
        set(getattr(settings, "PUBLICATION_HOLIDAYS", ())),
    )


def add_working_hours(start, hours):
    zone, work_start, work_end, holidays = _calendar_settings()
    current = timezone.localtime(start, zone)
    remaining = timedelta(hours=hours)
    while remaining > timedelta(0):
        if current.weekday() >= 5 or current.date().isoformat() in holidays:
            current = (current + timedelta(days=1)).replace(
                hour=work_start.hour,
                minute=work_start.minute,
                second=0,
                microsecond=0,
            )
            continue
        opening = current.replace(
            hour=work_start.hour,
            minute=work_start.minute,
            second=0,
            microsecond=0,
        )
        closing = current.replace(
            hour=work_end.hour,
            minute=work_end.minute,
            second=0,
            microsecond=0,
        )
        if current < opening:
            current = opening
        elif current >= closing:
            current = (current + timedelta(days=1)).replace(
                hour=work_start.hour,
                minute=work_start.minute,
                second=0,
                microsecond=0,
            )
            continue
        available = closing - current
        if remaining <= available:
            current += remaining
            remaining = timedelta(0)
        else:
            remaining -= available
            current = (current + timedelta(days=1)).replace(
                hour=work_start.hour,
                minute=work_start.minute,
                second=0,
                microsecond=0,
            )
    return current.astimezone(datetime_timezone.utc)


def local_datetime(value):
    zone, _, _, _ = _calendar_settings()
    if timezone.is_naive(value):
        value = timezone.make_aware(value, zone)
    return value.astimezone(datetime_timezone.utc)


def publication_localtime(value):
    zone, _, _, _ = _calendar_settings()
    return timezone.localtime(value, zone)


def is_working_time(value):
    zone, work_start, work_end, holidays = _calendar_settings()
    local_value = timezone.localtime(value, zone)
    return (
        local_value.weekday() < 5
        and local_value.date().isoformat() not in holidays
        and work_start <= local_value.time().replace(tzinfo=None) < work_end
    )


@transaction.atomic
def publish_application(application, sender=None):
    if application.status not in {
        StartupApplication.Status.APPROVED,
        StartupApplication.Status.PUBLISHING_SCHEDULED,
    }:
        raise ValueError("Only approved applications can be published.")
    profile = application.founder_profile
    startup = application.public_startup or Startup()
    if not startup.public_id:
        startup.public_id = f"st-{uuid.uuid4().hex[:16]}"
    startup.name = application.startup_name
    startup.tagline = application.tagline
    startup.category = application.category
    startup.founded = application.founded or str(timezone.localdate().year)
    startup.founders = profile.full_name if profile else "Founder"
    market_value = (
        application.market_value
        or application.funding_requirement
        or (startup.market_value if startup.pk else None)
    )
    if market_value is None:
        raise ValueError(
            "Add a market value or funding requirement before publishing this startup."
        )
    startup.market_value = market_value
    startup.website = application.website
    startup.video_url = application.video_url
    startup.story = application.detailed_description
    startup.problem_statement = application.problem_statement
    startup.proposed_solution = application.proposed_solution
    startup.target_audience = application.target_audience
    startup.business_model = application.business_model
    startup.technology_used = application.technology_used
    startup.funding_requirement = application.funding_requirement
    startup.logo = application.logo.name if application.logo else ""
    startup.owner = profile.user if profile else None
    startup.milestones = []
    startup.is_approved = True
    startup.save()
    application.public_startup = startup
    application.status = StartupApplication.Status.PUBLISHED
    application.published_at = timezone.now()
    application.reviewed_at = timezone.now()
    application.save(
        update_fields=[
            "public_startup",
            "status",
            "published_at",
            "reviewed_at",
            "updated_at",
        ]
    )
    ApplicationMessage.objects.create(
        application=application,
        sender=sender,
        kind=ApplicationMessage.Kind.STATUS,
        message="Your approved startup is now published on the 80startup showcase.",
    )
    application.publication_alerts.filter(resolved_at__isnull=True).update(
        resolved_at=timezone.now()
    )
    return startup


@transaction.atomic
def approve_and_publish_application(application, sender=None):
    application = StartupApplication.objects.select_for_update().get(
        pk=application.pk
    )
    if application.status not in {
        StartupApplication.Status.PENDING_REVIEW,
        StartupApplication.Status.UNDER_REVIEW,
        StartupApplication.Status.CHANGES_REQUESTED,
    }:
        raise ValueError("Only an active review can be approved.")

    now = timezone.now()
    application.status = StartupApplication.Status.APPROVED
    application.admin_feedback = ""
    application.reviewed_at = now
    application.approved_at = now
    application.publication_due_at = None
    application.scheduled_publish_at = None
    application.save(
        update_fields=[
            "status",
            "admin_feedback",
            "reviewed_at",
            "approved_at",
            "publication_due_at",
            "scheduled_publish_at",
            "updated_at",
        ]
    )
    application.publication_alerts.filter(resolved_at__isnull=True).update(
        resolved_at=now
    )
    return publish_application(application, sender)
