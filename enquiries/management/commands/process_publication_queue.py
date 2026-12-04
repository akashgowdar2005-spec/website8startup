from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from enquiries.models import PublicationDeadlineAlert, StartupApplication
from enquiries.publication import add_working_hours, publish_application


class Command(BaseCommand):
    help = "Publish approved startup applications when their publication time is due."

    def handle(self, *args, **options):
        now = timezone.now()
        published = 0
        alerts_created = 0
        applications = StartupApplication.objects.filter(
            status__in=[
                StartupApplication.Status.APPROVED,
                StartupApplication.Status.PUBLISHING_SCHEDULED,
            ]
        ).select_related("founder_profile", "public_startup")

        for application in applications.iterator():
            due_at = (
                application.scheduled_publish_at
                if application.status == StartupApplication.Status.PUBLISHING_SCHEDULED
                else application.publication_due_at
            )
            if due_at is None:
                continue
            if due_at <= now:
                with transaction.atomic():
                    locked = StartupApplication.objects.select_for_update().get(
                        pk=application.pk
                    )
                    locked_due = (
                        locked.scheduled_publish_at
                        if locked.status == StartupApplication.Status.PUBLISHING_SCHEDULED
                        else locked.publication_due_at
                    )
                    if (
                        locked.status
                        in {
                            StartupApplication.Status.APPROVED,
                            StartupApplication.Status.PUBLISHING_SCHEDULED,
                        }
                        and locked_due
                        and locked_due <= timezone.now()
                    ):
                        publish_application(locked)
                        published += 1
            elif add_working_hours(now, 4) >= due_at:
                alert, created = PublicationDeadlineAlert.objects.get_or_create(
                    application=application,
                    alert_key="approaching",
                )
                if not created and alert.resolved_at:
                    alert.resolved_at = None
                    alert.created_at = now
                    alert.save(update_fields=["resolved_at", "created_at"])
                    created = True
                alerts_created += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Publication queue processed: {published} published, "
                f"{alerts_created} new deadline alert(s)."
            )
        )
