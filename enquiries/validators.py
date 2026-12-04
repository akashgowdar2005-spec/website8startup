from django.core.exceptions import ValidationError


MAX_IMAGE_UPLOAD_SIZE = 5 * 1024 * 1024
MAX_PITCH_DECK_SIZE = 15 * 1024 * 1024


def validate_upload_size(upload, *, limit):
    if upload.size > limit:
        raise ValidationError("This file is too large.")


def validate_image_upload(upload):
    validate_upload_size(upload, limit=MAX_IMAGE_UPLOAD_SIZE)


def validate_pitch_deck(upload):
    validate_upload_size(upload, limit=MAX_PITCH_DECK_SIZE)
    opened_here = hasattr(upload, "_file") and upload._file is None
    if opened_here:
        upload.open("rb")
    position = upload.tell()
    try:
        header = upload.read(5)
    finally:
        upload.seek(position)
        if opened_here:
            upload.close()
    if header != b"%PDF-":
        raise ValidationError("Upload a valid PDF pitch deck.")
