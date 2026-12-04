import logging

from django.db import transaction

from .models import (
    Enquiry,
    InvestorOffer,
    MentorOffer,
    Startup,
    StartupApplication,
    StartupApplicationImage,
)


logger = logging.getLogger(__name__)


def _file_references(startup=None, application=None):
    references = []

    def add(field_file):
        if field_file and field_file.name:
            reference = (field_file.storage, field_file.name)
            if not any(
                storage is reference[0] and name == reference[1]
                for storage, name in references
            ):
                references.append(reference)

    if startup:
        add(startup.logo)
    if application:
        add(application.logo)
        add(application.pitch_deck)
        for image in StartupApplicationImage.objects.filter(application=application):
            add(image.image)
    return references


def _file_is_referenced(storage, name):
    return (
        Startup.objects.filter(logo=name).exists()
        or StartupApplication.objects.filter(logo=name).exists()
        or StartupApplication.objects.filter(pitch_deck=name).exists()
        or StartupApplicationImage.objects.filter(image=name).exists()
    )


def permanently_delete_startup(*, startup=None, application=None):
    if startup is None and application is None:
        raise ValueError("A startup or application is required for deletion.")

    with transaction.atomic():
        if application:
            application = StartupApplication.objects.select_for_update().get(
                pk=application.pk
            )
            if startup is None and application.public_startup_id:
                startup = Startup.objects.select_for_update().get(
                    pk=application.public_startup_id
                )
        if startup:
            startup = Startup.objects.select_for_update().get(pk=startup.pk)
            linked_application = (
                StartupApplication.objects.select_for_update()
                .filter(public_startup=startup)
                .first()
            )
            if application is None:
                application = linked_application
            elif linked_application and linked_application.pk != application.pk:
                raise ValueError("The startup is linked to a different application.")

        files = _file_references(startup, application)

        if startup:
            InvestorOffer.objects.filter(startup=startup).delete()
            MentorOffer.objects.filter(startup=startup).delete()
            Enquiry.objects.filter(startup=startup).delete()
            startup.delete()
        if application:
            application.delete()

    failed_files = []
    for storage, name in files:
        if _file_is_referenced(storage, name):
            continue
        try:
            storage.delete(name)
        except OSError:
            logger.exception("Could not remove deleted startup media file %s", name)
            failed_files.append(name)
    return failed_files
