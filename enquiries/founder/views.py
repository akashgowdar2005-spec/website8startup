from functools import wraps
import mimetypes
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.conf import settings
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
    redirect_to_login,
)
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Lower, TruncDate, TruncMonth
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import FormView

from ..models import (
    ApplicationMessage,
    FounderProfile,
    InvestorOffer,
    MentorOffer,
    Startup,
    StartupApplication,
    StartupApplicationImage,
    StartupPageView,
    StartupPageViewEvent,
)
from .forms import (
    FounderAuthenticationForm,
    FounderPasswordResetForm,
    FounderProfileForm,
    FounderSignupForm,
    StartupApplicationForm,
)


def _is_founder(user):
    return (
        user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and FounderProfile.objects.filter(user=user).exists()
    )


def _founder_access_denied(request):
    return render(
        request,
        "founder/founder_access_denied.html",
        status=403,
    )


def founder_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("founder_login"))
        if not _is_founder(request.user):
            return _founder_access_denied(request)
        return view(request, *args, **kwargs)

    return wrapped


class FounderLoginView(LoginView):
    template_name = "founder/founder_login.html"
    authentication_form = FounderAuthenticationForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if _is_founder(request.user):
                return redirect("founder_dashboard")
            return _founder_access_denied(request)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if not _is_founder(form.get_user()):
            form.add_error(None, "This account does not have founder access.")
            return self.form_invalid(form)
        response = super().form_valid(form)
        self.request.session.set_expiry(
            settings.SESSION_COOKIE_AGE if form.cleaned_data["remember_me"] else 0
        )
        return response

    def get_success_url(self):
        return self.get_redirect_url() or reverse("founder_dashboard")


class FounderSignupView(FormView):
    template_name = "founder/founder_register.html"
    form_class = FounderSignupForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if _is_founder(request.user):
                return redirect("founder_dashboard")
            return _founder_access_denied(request)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            user = form.save()
            profile = FounderProfile.objects.create(
                user=user,
                full_name=form.cleaned_data["founder_name"],
                email=form.cleaned_data["email"],
                phone=form.cleaned_data["phone"],
            )
            StartupApplication.objects.create(
                founder_profile=profile,
                startup_name=form.cleaned_data["startup_name"],
                category=form.cleaned_data["category"],
                website=form.cleaned_data["website"],
                status=StartupApplication.Status.DRAFT,
            )
        login(
            self.request,
            user,
            backend="enquiries.founder.auth.EmailOrUsernameBackend",
        )
        self.request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        messages.success(
            self.request,
            "Your founder account is ready. Your startup draft is saved in your dashboard.",
        )
        return redirect("founder_dashboard")


founder_logout_view = LogoutView.as_view(next_page="founder_login")


def _profile_for(user):
    return get_object_or_404(FounderProfile, user=user)


def _month_starts(today, count=6):
    current_month = today.year * 12 + today.month
    months = []
    for offset in range(count - 1, -1, -1):
        year, month = divmod(current_month - offset - 1, 12)
        months.append(date(year, month + 1, 1))
    return months


def _engagement_chart(
    periods,
    page_views,
    visitors,
    investors,
    mentors,
    label_format,
):
    rows = [
        {
            "label": period.strftime(label_format),
            "full_label": period.strftime("%b %d, %Y")
            if label_format != "%b %Y"
            else period.strftime("%B %Y"),
            "page_views": page_views.get(period, 0),
            "visitors": visitors.get(period, 0),
            "investors": investors.get(period, 0),
            "mentors": mentors.get(period, 0),
        }
        for period in periods
    ]
    maximum = max(
        (
            row[key]
            for row in rows
            for key in ("page_views", "visitors", "investors", "mentors")
        ),
        default=0,
    )
    for row in rows:
        for key in ("page_views", "visitors", "investors", "mentors"):
            row[f"{key}_height"] = (
                round(row[key] / maximum * 100) if maximum and row[key] else 0
            )
    return rows


@founder_required
def founder_dashboard(request):
    profile = _profile_for(request.user)
    applications = list(
        StartupApplication.objects.filter(founder_profile=profile)
        .select_related("public_startup")
        .prefetch_related("images")
    )
    startups = list(Startup.objects.filter(owner=request.user))
    published_startups = [startup for startup in startups if startup.is_approved]
    startup_ids = [startup.pk for startup in published_startups]
    today = timezone.localdate()
    week_start = today - timedelta(days=6)
    month_start = today.replace(day=1)

    investor_offers = InvestorOffer.objects.filter(
        startup_id__in=startup_ids,
    ).select_related("startup", "investor_profile")
    mentor_offers = MentorOffer.objects.filter(
        startup_id__in=startup_ids,
    ).select_related("startup", "mentor_profile")
    investor_totals = investor_offers.aggregate(
        enquiry_count=Count("pk"),
        interested_count=Count(Lower("email"), distinct=True),
        contact_requests=Count("pk", filter=Q(email__gt="")),
        today=Count("pk", filter=Q(created_at__date=today)),
        week=Count("pk", filter=Q(created_at__date__gte=week_start)),
        month=Count("pk", filter=Q(created_at__date__gte=month_start)),
        investment_total=Sum("amount"),
    )
    mentor_totals = mentor_offers.aggregate(
        enquiry_count=Count("pk"),
        interested_count=Count(Lower("contact"), distinct=True),
        contact_requests=Count("pk", filter=Q(contact__gt="")),
        today=Count("pk", filter=Q(created_at__date=today)),
        week=Count("pk", filter=Q(created_at__date__gte=week_start)),
        month=Count("pk", filter=Q(created_at__date__gte=month_start)),
    )
    page_views = StartupPageView.objects.filter(startup_id__in=startup_ids)
    page_view_events = StartupPageViewEvent.objects.filter(
        startup_id__in=startup_ids
    )
    page_view_totals = page_view_events.aggregate(
        total=Count("pk"),
        today=Count("pk", filter=Q(created_at__date=today)),
        week=Count("pk", filter=Q(created_at__date__gte=week_start)),
        month=Count("pk", filter=Q(created_at__date__gte=month_start)),
    )
    page_view_summary = {
        row["startup_id"]: row
        for row in page_view_events.values("startup_id").annotate(
            total=Count("pk"),
            today=Count("pk", filter=Q(created_at__date=today)),
            week=Count("pk", filter=Q(created_at__date__gte=week_start)),
            month=Count("pk", filter=Q(created_at__date__gte=month_start)),
        )
    }
    visitor_totals = page_views.aggregate(
        total=Count("visitor_hash", distinct=True),
        today=Count(
            "visitor_hash",
            distinct=True,
            filter=Q(viewed_on=today),
        ),
        week=Count(
            "visitor_hash",
            distinct=True,
            filter=Q(viewed_on__gte=week_start, viewed_on__lte=today),
        ),
        month=Count(
            "visitor_hash",
            distinct=True,
            filter=Q(viewed_on__gte=month_start, viewed_on__lte=today),
        ),
    )

    investor_summary = {
        row["startup_id"]: row
        for row in investor_offers
        .values("startup_id")
        .annotate(
            count=Count("pk"),
            unique_investors=Count(Lower("email"), distinct=True),
            amount=Sum("amount"),
            today=Count("pk", filter=Q(created_at__date=today)),
            week=Count("pk", filter=Q(created_at__date__gte=week_start)),
            month=Count("pk", filter=Q(created_at__date__gte=month_start)),
        )
    }
    mentor_summary = {
        row["startup_id"]: row
        for row in mentor_offers
        .values("startup_id")
        .annotate(
            count=Count("pk"),
            unique_mentors=Count(Lower("contact"), distinct=True),
            today=Count("pk", filter=Q(created_at__date=today)),
            week=Count("pk", filter=Q(created_at__date__gte=week_start)),
            month=Count("pk", filter=Q(created_at__date__gte=month_start)),
        )
    }
    view_summary = {
        row["startup_id"]: row
        for row in page_views
        .values("startup_id")
        .annotate(
            visitors=Count("visitor_hash", distinct=True),
            today=Count("visitor_hash", distinct=True, filter=Q(viewed_on=today)),
            week=Count(
                "visitor_hash",
                distinct=True,
                filter=Q(viewed_on__gte=week_start, viewed_on__lte=today),
            ),
            month=Count(
                "visitor_hash",
                distinct=True,
                filter=Q(viewed_on__gte=month_start, viewed_on__lte=today),
            ),
        )
    }
    daily_periods = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    daily_views = {
        row["day"]: row["total"]
        for row in page_view_events.filter(
            created_at__date__gte=daily_periods[0],
            created_at__date__lte=today,
        )
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("pk"))
    }
    daily_unique_visitors = {
        row["viewed_on"]: row["total"]
        for row in page_views.filter(
            viewed_on__gte=daily_periods[0],
            viewed_on__lte=today,
        )
        .values("viewed_on")
        .annotate(total=Count("visitor_hash", distinct=True))
    }

    def grouped_offers_by_day(offers):
        return {
            row["day"]: row["total"]
            for row in offers.filter(
                created_at__date__gte=daily_periods[0],
                created_at__date__lte=today,
            )
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(total=Count("pk"))
        }

    daily_investors = grouped_offers_by_day(investor_offers)
    daily_mentors = grouped_offers_by_day(mentor_offers)
    daily_engagement = _engagement_chart(
        daily_periods,
        daily_views,
        daily_unique_visitors,
        daily_investors,
        daily_mentors,
        "%a",
    )

    month_periods = _month_starts(today)
    month_start = month_periods[0]

    def grouped_offers_by_month(offers):
        return {
            (row["month"].year, row["month"].month): row["total"]
            for row in offers.filter(created_at__date__gte=month_start)
            .annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(total=Count("pk"))
        }

    monthly_views = {
        (row["month"].year, row["month"].month): row["total"]
        for row in page_view_events.filter(created_at__date__gte=month_start)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(total=Count("pk"))
    }
    monthly_unique_visitors = {
        (row["month"].year, row["month"].month): row["total"]
        for row in page_views.filter(viewed_on__gte=month_start)
        .annotate(month=TruncMonth("viewed_on"))
        .values("month")
        .annotate(total=Count("visitor_hash", distinct=True))
    }
    monthly_investors = grouped_offers_by_month(investor_offers)
    monthly_mentors = grouped_offers_by_month(mentor_offers)
    monthly_engagement = _engagement_chart(
        month_periods,
        {
            month: monthly_views.get((month.year, month.month), 0)
            for month in month_periods
        },
        {
            month: monthly_unique_visitors.get((month.year, month.month), 0)
            for month in month_periods
        },
        {
            month: monthly_investors.get((month.year, month.month), 0)
            for month in month_periods
        },
        {
            month: monthly_mentors.get((month.year, month.month), 0)
            for month in month_periods
        },
        "%b %Y",
    )

    offered_investors = investor_offers.order_by("-created_at")
    offered_mentors = mentor_offers.order_by("-created_at")
    recent_activities = [
        {
            "kind": "Investor enquiry",
            "name": offer.investor_name,
            "startup": offer.startup.name,
            "created_at": offer.created_at,
            "summary": f"Investment interest ₹{offer.amount:,.0f}",
            "status": offer.get_status_display(),
        }
        for offer in offered_investors[:8]
    ] + [
        {
            "kind": "Mentor enquiry",
            "name": offer.mentor_name,
            "startup": offer.startup.name,
            "created_at": offer.created_at,
            "summary": offer.domain,
            "status": offer.get_status_display(),
        }
        for offer in offered_mentors[:8]
    ]
    recent_activities.sort(key=lambda activity: activity["created_at"], reverse=True)
    unread_message_count = ApplicationMessage.objects.filter(
        application__founder_profile=profile,
        read_at__isnull=True,
    ).count()
    ApplicationMessage.objects.filter(
        application__founder_profile=profile,
        read_at__isnull=True,
    ).update(read_at=timezone.now())
    return render(
        request,
        "founder/founder_dashboard.html",
        {
            "profile": profile,
            "applications": applications,
            "application_count": len(applications),
            "pending_count": sum(
                application.status
                in {
                    StartupApplication.Status.PENDING_REVIEW,
                    StartupApplication.Status.UNDER_REVIEW,
                }
                for application in applications
            ),
            "published_count": sum(
                application.status == StartupApplication.Status.PUBLISHED
                for application in applications
            ),
            "legacy_startups": startups,
            "visitor_count": visitor_totals["total"] or 0,
            "page_view_count": page_view_totals["total"] or 0,
            "page_view_today": page_view_totals["today"] or 0,
            "page_view_week": page_view_totals["week"] or 0,
            "page_view_month": page_view_totals["month"] or 0,
            "visitor_today": visitor_totals["today"] or 0,
            "visitor_week": visitor_totals["week"] or 0,
            "visitor_month": visitor_totals["month"] or 0,
            "investor_count": investor_totals["interested_count"] or 0,
            "investor_enquiry_count": investor_totals["enquiry_count"] or 0,
            "investor_contact_requests": investor_totals["contact_requests"] or 0,
            "investor_today": investor_totals["today"] or 0,
            "investor_week": investor_totals["week"] or 0,
            "investor_month": investor_totals["month"] or 0,
            "investment_total": investor_totals["investment_total"] or 0,
            "mentor_count": mentor_totals["interested_count"] or 0,
            "mentor_enquiry_count": mentor_totals["enquiry_count"] or 0,
            "mentor_contact_requests": mentor_totals["contact_requests"] or 0,
            "mentor_today": mentor_totals["today"] or 0,
            "mentor_week": mentor_totals["week"] or 0,
            "mentor_month": mentor_totals["month"] or 0,
            "total_contact_requests": (
                investor_totals["contact_requests"]
                + mentor_totals["contact_requests"]
            ),
            "investor_offers": offered_investors,
            "mentor_offers": offered_mentors,
            "recent_activities": recent_activities[:10],
            "daily_engagement": daily_engagement,
            "monthly_engagement": monthly_engagement,
            "unread_message_count": unread_message_count,
            "startup_analytics": [
                {
                    "startup": startup,
                    "visitors": view_summary.get(startup.pk, {}).get("visitors", 0),
                    "page_views": page_view_summary.get(startup.pk, {}).get("total", 0),
                    "page_view_today": page_view_summary.get(startup.pk, {}).get("today", 0),
                    "page_view_week": page_view_summary.get(startup.pk, {}).get("week", 0),
                    "page_view_month": page_view_summary.get(startup.pk, {}).get("month", 0),
                    "today": view_summary.get(startup.pk, {}).get("today", 0),
                    "week": view_summary.get(startup.pk, {}).get("week", 0),
                    "month": view_summary.get(startup.pk, {}).get("month", 0),
                    "investors": investor_summary.get(startup.pk, {}).get("unique_investors", 0),
                    "investor_enquiries": investor_summary.get(startup.pk, {}).get("count", 0),
                    "investor_today": investor_summary.get(startup.pk, {}).get("today", 0),
                    "investor_week": investor_summary.get(startup.pk, {}).get("week", 0),
                    "investor_month": investor_summary.get(startup.pk, {}).get("month", 0),
                    "mentors": mentor_summary.get(startup.pk, {}).get("unique_mentors", 0),
                    "mentor_enquiries": mentor_summary.get(startup.pk, {}).get("count", 0),
                    "mentor_today": mentor_summary.get(startup.pk, {}).get("today", 0),
                    "mentor_week": mentor_summary.get(startup.pk, {}).get("week", 0),
                    "mentor_month": mentor_summary.get(startup.pk, {}).get("month", 0),
                }
                for startup in published_startups
            ],
        },
    )


@founder_required
def founder_messages(request):
    profile = _profile_for(request.user)
    unread_message_count = ApplicationMessage.objects.filter(
        application__founder_profile=profile,
        read_at__isnull=True,
    ).count()
    ApplicationMessage.objects.filter(
        application__founder_profile=profile,
        read_at__isnull=True,
    ).update(read_at=timezone.now())
    messages_for_founder = ApplicationMessage.objects.filter(
        application__founder_profile=profile,
    ).select_related("application", "sender")
    return render(
        request,
        "founder/founder_messages.html",
        {
            "messages_for_founder": messages_for_founder,
            "unread_message_count": unread_message_count,
        },
    )


@founder_required
def founder_offer_response(request, offer_kind, offer_id):
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")
    if offer_kind == "investor":
        offer = get_object_or_404(
            InvestorOffer,
            pk=offer_id,
            startup__owner=request.user,
        )
    elif offer_kind == "mentor":
        offer = get_object_or_404(
            MentorOffer,
            pk=offer_id,
            startup__owner=request.user,
        )
    else:
        raise Http404
    response_text = request.POST.get("response", "").strip()
    if not response_text or len(response_text) > 3000:
        messages.error(request, "Enter a reply of no more than 3,000 characters.")
    else:
        offer.founder_response = response_text
        offer.founder_response_at = timezone.now()
        offer.status = offer.Status.CONTACTED
        offer.save(
            update_fields=[
                "founder_response",
                "founder_response_at",
                "status",
            ]
        )
        messages.success(request, "Your reply was recorded.")
    return redirect("founder_dashboard")


@founder_required
def founder_application_form(request, application_id=None):
    profile = _profile_for(request.user)
    application = (
        get_object_or_404(
            StartupApplication,
            pk=application_id,
            founder_profile=profile,
        )
        if application_id
        else None
    )
    if application and application.status not in {
        StartupApplication.Status.DRAFT,
        StartupApplication.Status.CHANGES_REQUESTED,
    }:
        messages.error(
            request,
            "This application is locked while it is being reviewed. You can edit it after changes are requested.",
        )
        return redirect("founder_dashboard")

    form = StartupApplicationForm(
        request.POST or None,
        request.FILES or None,
        instance=application,
    )
    if request.method == "POST" and form.is_valid():
        action = request.POST.get("action", "draft")
        if action not in {"draft", "submit"}:
            form.add_error(None, "Choose whether to save a draft or submit for review.")
        elif action == "submit" and not form.validate_for_submission():
            pass
        else:
            is_new = application is None
            application = form.save(commit=False)
            application.founder_profile = profile
            if action == "submit":
                application.status = StartupApplication.Status.PENDING_REVIEW
                application.submitted_at = timezone.now()
                application.admin_feedback = ""
            elif is_new:
                application.status = StartupApplication.Status.DRAFT
            application.save()
            for image in form.cleaned_data["remove_images"]:
                image.delete()
            for image in form.cleaned_data["images"]:
                StartupApplicationImage.objects.create(
                    application=application,
                    image=image,
                )
            message = (
                "Your application was submitted for owner review."
                if action == "submit"
                else "Your draft was saved."
            )
            messages.success(request, message)
            return redirect("founder_dashboard")

    return render(
        request,
        "founder/founder_application_form.html",
        {"form": form, "application": application},
    )


@founder_required
def founder_profile_edit(request):
    profile = _profile_for(request.user)
    form = FounderProfileForm(request.POST or None, profile=profile)
    if request.method == "POST" and form.is_valid():
        profile.full_name = form.cleaned_data["full_name"].strip()
        profile.email = form.cleaned_data["email"]
        profile.phone = form.cleaned_data["phone"].strip()
        profile.save(update_fields=["full_name", "email", "phone"])
        request.user.email = profile.email
        request.user.save(update_fields=["email"])
        messages.success(request, "Your profile was updated.")
        return redirect("founder_dashboard")
    return render(
        request,
        "founder/founder_profile_edit.html",
        {"profile": profile, "form": form},
    )


def _can_access_application(user, application):
    return user.is_superuser or (
        application.founder_profile_id
        and application.founder_profile.user_id == user.pk
    )


def _require_application_access(request, application):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse("founder_login"))
    if not _can_access_application(request.user, application):
        return HttpResponseForbidden("Application access only.")
    return None


def founder_application_file(request, application_id, file_type):
    application = get_object_or_404(StartupApplication, pk=application_id)
    denied = _require_application_access(request, application)
    if denied:
        return denied
    if file_type == "pitch":
        field = application.pitch_deck
        content_type = "application/pdf"
        as_attachment = False
    elif file_type == "logo":
        field = application.logo
        content_type = mimetypes.guess_type(field.name)[0] or "application/octet-stream"
        as_attachment = False
    else:
        raise Http404
    if not field:
        raise Http404
    try:
        handle = field.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    return FileResponse(
        handle,
        content_type=content_type,
        as_attachment=as_attachment,
        filename=field.name.rsplit("/", 1)[-1],
    )


def founder_application_image(request, image_id):
    image = get_object_or_404(
        StartupApplicationImage.objects.select_related("application__founder_profile"),
        pk=image_id,
    )
    denied = _require_application_access(request, image.application)
    if denied:
        return denied
    content_type = mimetypes.guess_type(image.image.name)[0] or "application/octet-stream"
    try:
        handle = image.image.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    return FileResponse(handle, content_type=content_type)


class FounderPasswordResetView(PasswordResetView):
    form_class = FounderPasswordResetForm
    template_name = "founder/password_reset_form.html"
    email_template_name = "founder/password_reset_email.html"
    subject_template_name = "founder/password_reset_subject.txt"
    success_url = reverse_lazy("founder_password_reset_done")


class FounderPasswordResetDoneView(PasswordResetDoneView):
    template_name = "founder/password_reset_done.html"


class FounderPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "founder/password_reset_confirm.html"
    success_url = reverse_lazy("founder_password_reset_complete")


class FounderPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "founder/password_reset_complete.html"
