import json
import hashlib
import hmac
import mimetypes
import secrets
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import ensure_csrf_cookie

from .forms import EnquiryForm
from .models import (
    InvestorOffer,
    InvestorProfile,
    MentorOffer,
    MentorProfile,
    Startup,
    StartupApplicationImage,
    StartupPageView,
    StartupPageViewEvent,
)
from .venture_forms import (
    InvestorOfferForm,
    MentorOfferForm,
    StartupVideoForm,
)


@ensure_csrf_cookie
def home(request):
    return render(request, "enquiries/venturepulse.html")


def _json_body(request):
    if request.content_type != "application/json":
        return None, JsonResponse(
            {"error": "Content-Type must be application/json."},
            status=415,
        )
    try:
        payload = json.loads(request.body)
    except RequestDataTooBig:
        return None, JsonResponse({"error": "Request body is too large."}, status=413)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse(
            {"error": "Request body must contain valid JSON."},
            status=400,
        )
    if not isinstance(payload, dict):
        return None, JsonResponse(
            {"error": "JSON body must be an object."},
            status=400,
        )
    return payload, None


def _form_errors(form):
    return JsonResponse({"errors": form.errors.get_json_data()}, status=400)


def _offer_submission_fingerprint(kind, startup_id, identity):
    value = f"{kind}\0{startup_id}\0{identity.strip().casefold()}"
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _serialize_milestones(milestones):
    if isinstance(milestones, dict):
        milestones = milestones.get("milestones", [])
    if not isinstance(milestones, list):
        return []

    serialized = []
    for milestone in milestones:
        if isinstance(milestone, str):
            serialized.append(milestone)
        elif isinstance(milestone, dict):
            title = milestone.get("title")
            if not isinstance(title, str) or not title.strip():
                continue
            year = milestone.get("year")
            if isinstance(year, (int, str)) and str(year).strip():
                serialized.append(f"{year}: {title.strip()}")
            else:
                serialized.append(title.strip())
    return serialized


def _serialize_startup(startup):
    return {
        "id": startup.public_id,
        "name": startup.name,
        "tagline": startup.tagline,
        "category": startup.category,
        "founded": startup.founded,
        "founders": startup.founders,
        "marketValue": startup.market_value,
        "website": startup.website,
        "videoUrl": startup.video_url,
        "story": startup.story,
        "logo": reverse_public_logo_url(startup),
        "problemStatement": startup.problem_statement,
        "proposedSolution": startup.proposed_solution,
        "targetAudience": startup.target_audience,
        "businessModel": startup.business_model,
        "technologyUsed": startup.technology_used,
        "fundingRequirement": startup.funding_requirement,
        "images": [
            f"/api/startup-images/{image.pk}/"
            for image in startup.source_application.images.all()
        ] if hasattr(startup, "source_application") else [],
        "milestones": _serialize_milestones(startup.milestones),
        "accent": startup.accent,
    }


def reverse_public_logo_url(startup):
    return f"/api/startups/{startup.public_id}/logo/" if startup.logo else ""


@require_GET
def startups(request):
    records = Startup.objects.filter(is_approved=True).prefetch_related(
        "source_application__images"
    )
    return JsonResponse({"startups": [_serialize_startup(s) for s in records]})


@require_POST
def record_startup_view(request, public_id):
    startup = get_object_or_404(Startup, public_id=public_id, is_approved=True)
    cookie_name = "startup_visitor"
    visitor_token = request.COOKIES.get(cookie_name)
    if not visitor_token:
        visitor_token = secrets.token_urlsafe(32)
    visitor_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        visitor_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    StartupPageViewEvent.objects.create(
        startup=startup,
        visitor_hash=visitor_hash,
    )
    StartupPageView.objects.get_or_create(
        startup=startup,
        visitor_hash=visitor_hash,
        viewed_on=timezone.localdate(),
    )
    response = JsonResponse({"recorded": True})
    if not request.COOKIES.get(cookie_name):
        response.set_cookie(
            cookie_name,
            visitor_token,
            max_age=60 * 60 * 24 * 365,
            httponly=True,
            secure=request.is_secure(),
            samesite="Lax",
        )
    return response


@require_GET
def public_startup_logo(request, public_id):
    startup = get_object_or_404(
        Startup,
        public_id=public_id,
        is_approved=True,
    )
    if not startup.logo:
        raise Http404
    content_type = mimetypes.guess_type(startup.logo.name)[0] or "application/octet-stream"
    try:
        handle = startup.logo.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    return FileResponse(handle, content_type=content_type)


@require_GET
def public_startup_image(request, image_id):
    image = get_object_or_404(
        StartupApplicationImage.objects.select_related("application__public_startup"),
        pk=image_id,
        application__status="published",
        application__public_startup__is_approved=True,
    )
    content_type = mimetypes.guess_type(image.image.name)[0] or "application/octet-stream"
    try:
        handle = image.image.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    return FileResponse(handle, content_type=content_type)


@require_POST
def create_investor_offer(request):
    payload, error = _json_body(request)
    if error:
        return error

    startup_id = payload.get("startup_id")
    if not isinstance(startup_id, str) or not startup_id.strip():
        return JsonResponse(
            {"errors": {"startup_id": [{"message": "Select a startup."}]}},
            status=400,
        )
    try:
        startup = Startup.objects.get(public_id=startup_id, is_approved=True)
    except Startup.DoesNotExist:
        return JsonResponse({"error": "Startup not found."}, status=404)

    form = InvestorOfferForm(payload)
    if not form.is_valid():
        return _form_errors(form)

    amount = form.cleaned_data["amount"]
    equity = (Decimal(amount) / Decimal(startup.market_value) * 100).quantize(
        Decimal("0.001"),
        rounding=ROUND_HALF_UP,
    )
    offer = form.save(commit=False)
    offer.startup = startup
    offer.estimated_equity = equity
    if request.user.is_authenticated:
        profile = InvestorProfile.objects.filter(
            user=request.user,
        ).first()
        offer.investor_profile = profile
        if profile:
            offer.investor_name = profile.full_name
            offer.email = profile.email
            offer.phone = profile.phone
            offer.organization = profile.organization
    existing_offer = InvestorOffer.objects.filter(
        startup=startup,
        email__iexact=offer.email,
    ).first()
    if existing_offer:
        return JsonResponse(
            {"error": "You have already submitted investor interest for this startup."},
            status=409,
        )
    fingerprint = _offer_submission_fingerprint(
        "investor",
        startup.pk,
        offer.email,
    )
    offer.submission_fingerprint = fingerprint
    try:
        with transaction.atomic():
            offer.save()
    except IntegrityError:
        if InvestorOffer.objects.filter(submission_fingerprint=fingerprint).exists():
            return JsonResponse(
                {"error": "You have already submitted investor interest for this startup."},
                status=409,
            )
        raise
    return JsonResponse(
        {
            "id": offer.pk,
            "message": "Your investment interest was submitted for review.",
        },
        status=201,
    )


@require_POST
def create_mentor_offer(request):
    payload, error = _json_body(request)
    if error:
        return error

    startup_id = payload.get("startup_id")
    if not isinstance(startup_id, str) or not startup_id.strip():
        return JsonResponse(
            {"errors": {"startup_id": [{"message": "Select a startup."}]}},
            status=400,
        )
    try:
        startup = Startup.objects.get(public_id=startup_id, is_approved=True)
    except Startup.DoesNotExist:
        return JsonResponse({"error": "Startup not found."}, status=404)

    form = MentorOfferForm(payload)
    if not form.is_valid():
        return _form_errors(form)

    offer = form.save(commit=False)
    offer.startup = startup
    if request.user.is_authenticated:
        profile = MentorProfile.objects.filter(
            user=request.user,
        ).first()
        offer.mentor_profile = profile
        if profile:
            offer.mentor_name = profile.full_name
            offer.contact = profile.email
            offer.phone = profile.phone
            offer.organization = profile.organization
            offer.domain = profile.expertise
            offer.experience = profile.experience
    existing_offer = MentorOffer.objects.filter(
        startup=startup,
        contact__iexact=offer.contact,
    ).first()
    if existing_offer:
        return JsonResponse(
            {"error": "You have already submitted mentor interest for this startup."},
            status=409,
        )
    fingerprint = _offer_submission_fingerprint(
        "mentor",
        startup.pk,
        offer.contact,
    )
    offer.submission_fingerprint = fingerprint
    try:
        with transaction.atomic():
            offer.save()
    except IntegrityError:
        if MentorOffer.objects.filter(submission_fingerprint=fingerprint).exists():
            return JsonResponse(
                {"error": "You have already submitted mentor interest for this startup."},
                status=409,
            )
        raise
    return JsonResponse(
        {"id": offer.pk, "message": "Your mentor offer was submitted for review."},
        status=201,
    )


@require_POST
def update_startup_video(request, public_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({"error": "Staff access is required."}, status=403)
    payload, error = _json_body(request)
    if error:
        return error

    try:
        startup = Startup.objects.get(public_id=public_id)
    except Startup.DoesNotExist:
        return JsonResponse({"error": "Startup not found."}, status=404)

    form = StartupVideoForm(payload)
    if not form.is_valid():
        return _form_errors(form)

    startup.video_url = form.cleaned_data["video_url"]
    startup.save(update_fields=["video_url"])
    return JsonResponse(
        {
            "message": "Startup video link updated.",
            "video_url": startup.video_url,
        }
    )


@require_POST
def create_enquiry(request):
    payload, error = _json_body(request)
    if error:
        return error

    form = EnquiryForm(payload)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)

    startup = None
    startup_id = payload.get("startup_id")
    if startup_id:
        if not isinstance(startup_id, str):
            return JsonResponse({"error": "Select a valid startup."}, status=400)
        startup = Startup.objects.filter(
            public_id=startup_id.strip(),
            is_approved=True,
        ).first()
        if startup is None:
            return JsonResponse({"error": "Startup not found."}, status=404)
    enquiry = form.save(commit=False)
    enquiry.startup = startup
    enquiry.save()
    return JsonResponse(
        {
            "id": enquiry.pk,
            "message": "Thank you. Your enquiry has been received.",
        },
        status=201,
    )
