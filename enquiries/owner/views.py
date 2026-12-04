import uuid
from datetime import date, timedelta
from functools import wraps
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView, redirect_to_login
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ..models import (
    ApplicationMessage,
    Enquiry,
    InvestorOffer,
    InvestorProfile,
    MentorOffer,
    MentorProfile,
    PublicationDeadlineAlert,
    Startup,
    StartupApplication,
    StartupPageView,
)
from ..deletion import permanently_delete_startup
from ..publication import (
    approve_and_publish_application,
    local_datetime,
    publication_localtime,
    publish_application,
)
from .forms import (
    ContactFollowUpForm,
    EnquiryStatusForm,
    OwnerStartupForm,
    StartupApplicationReviewForm,
)


def owner_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("owner_login"))
        if not request.user.is_superuser:
            return HttpResponseForbidden("Owner access only.")
        return view(request, *args, **kwargs)

    return wrapped


class OwnerLoginView(LoginView):
    template_name = "owner/owner_login.html"
    redirect_authenticated_user = False

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if request.user.is_superuser:
                return redirect("owner_dashboard")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if not form.get_user().is_superuser:
            form.add_error(None, "This account does not have owner access.")
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return self.get_redirect_url() or reverse("owner_dashboard")

    def get_redirect_url(self):
        redirect_to = self.request.POST.get(
            self.redirect_field_name,
            self.request.GET.get(self.redirect_field_name, ""),
        )
        if redirect_to and url_has_allowed_host_and_scheme(
            url=redirect_to,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return redirect_to
        return ""


owner_logout_view = LogoutView.as_view(next_page=reverse_lazy("owner_login"))


def _month_start(year_month):
    year, month = divmod(year_month - 1, 12)
    return date(year, month + 1, 1)


@owner_required
def owner_dashboard(request):
    today = timezone.localdate()
    current_month = today.year * 12 + today.month
    months = [_month_start(current_month - offset) for offset in range(5, -1, -1)]
    first_month = months[0]

    startup_activity = {
        (item["month"].year, item["month"].month): item["total"]
        for item in Startup.objects.filter(created_at__date__gte=first_month)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(total=Count("pk"))
    }
    offer_activity = {
        (item["month"].year, item["month"].month): item["total"]
        for item in InvestorOffer.objects.filter(created_at__date__gte=first_month)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(total=Count("pk"))
    }
    chart_max = max(
        [*startup_activity.values(), *offer_activity.values(), 1]
    )
    monthly_activity = []
    for month in months:
        key = (month.year, month.month)
        startups = startup_activity.get(key, 0)
        offers = offer_activity.get(key, 0)
        monthly_activity.append(
            {
                "label": month.strftime("%b"),
                "startups": startups,
                "offers": offers,
                "startup_height": round(startups / chart_max * 100) if startups else 0,
                "offer_height": round(offers / chart_max * 100) if offers else 0,
            }
        )

    investment_summary = InvestorOffer.objects.aggregate(
        count=Count("pk"),
        amount=Sum("amount"),
    )
    top_startups = (
        Startup.objects.annotate(
            investor_count=Count("investor_offers"),
            investment_total=Sum("investor_offers__amount"),
        )
        .filter(investor_count__gt=0)
        .order_by("-investor_count", "-investment_total", "name")[:5]
    )
    today = timezone.localdate()
    view_counts = {
        "daily_unique_views": StartupPageView.objects.filter(
            viewed_on=today
        ).values("visitor_hash").distinct().count(),
        "weekly_unique_views": StartupPageView.objects.filter(
            viewed_on__gte=today - timedelta(days=6),
            viewed_on__lte=today,
        ).values("visitor_hash").distinct().count(),
        "monthly_unique_views": StartupPageView.objects.filter(
            viewed_on__year=today.year,
            viewed_on__month=today.month,
        ).values("visitor_hash").distinct().count(),
    }
    active_publication_alerts = PublicationDeadlineAlert.objects.filter(
        resolved_at__isnull=True,
        application__status__in=[
            StartupApplication.Status.APPROVED,
            StartupApplication.Status.PUBLISHING_SCHEDULED,
        ],
    ).select_related("application")[:10]
    context = {
        "startup_count": Startup.objects.count()
        + StartupApplication.objects.filter(public_startup__isnull=True)
        .exclude(
            status__in=[
                StartupApplication.Status.DRAFT,
                StartupApplication.Status.REMOVED,
            ]
        )
        .count(),
        "approved_count": Startup.objects.filter(is_approved=True).count(),
        "pending_count": Startup.objects.filter(is_approved=False).count(),
        "application_count": StartupApplication.objects.exclude(
            status=StartupApplication.Status.DRAFT
        ).count(),
        "applications_pending_count": StartupApplication.objects.filter(
            status=StartupApplication.Status.PENDING_REVIEW
        ).count(),
        "investor_count": investment_summary["count"],
        "investment_total": investment_summary["amount"] or 0,
        "mentor_count": MentorOffer.objects.count(),
        "new_enquiry_count": (
            Enquiry.objects.filter(status=Enquiry.Status.NEW).count()
            + InvestorOffer.objects.filter(status=InvestorOffer.Status.NEW).count()
            + MentorOffer.objects.filter(status=MentorOffer.Status.NEW).count()
        ),
        "monthly_activity": monthly_activity,
        "top_startups": top_startups,
        "recent_enquiries": Enquiry.objects.order_by("-created_at")[:5],
        "investor_profile_count": InvestorProfile.objects.count(),
        "pending_investor_profiles": InvestorProfile.objects.filter(
            status=InvestorProfile.Status.PENDING_REVIEW
        ).count(),
        "mentor_profile_count": MentorProfile.objects.count(),
        "pending_mentor_profiles": MentorProfile.objects.filter(
            status=MentorProfile.Status.PENDING_REVIEW
        ).count(),
        "active_publication_alerts": active_publication_alerts,
        **view_counts,
    }
    return render(request, "owner/owner_dashboard.html", context)


@owner_required
def owner_startups(request):
    search = request.GET.get("q", "").strip()
    startups = Startup.objects.all()
    if search:
        startups = startups.filter(
            Q(name__icontains=search)
            | Q(founders__icontains=search)
            | Q(category__icontains=search)
        )
    paginator = Paginator(startups, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "owner/owner_startups.html",
        {"page": page, "search": search},
    )


@owner_required
def owner_startup_form(request, public_id=None):
    startup = (
        get_object_or_404(Startup, public_id=public_id)
        if public_id
        else None
    )
    if startup and StartupApplication.objects.filter(public_startup=startup).exists():
        application = StartupApplication.objects.get(public_startup=startup)
        messages.info(request, "Manage this startup from its application review page.")
        return redirect("owner_application_detail", application_id=application.pk)
    form = OwnerStartupForm(request.POST or None, instance=startup)
    if request.method == "POST" and form.is_valid():
        startup = form.save(commit=False)
        is_new = startup.pk is None
        if is_new:
            startup.public_id = uuid.uuid4().hex[:16]
            startup.is_approved = True
        startup.save()
        if is_new:
            messages.success(request, f"{startup.name} was saved and published.")
        else:
            messages.success(request, f"{startup.name} was saved.")
        return redirect("owner_startups")
    return render(
        request,
        "owner/owner_startup_form.html",
        {"form": form, "startup": startup},
    )


@owner_required
def owner_startup_delete(request, public_id):
    startup = get_object_or_404(Startup, public_id=public_id)
    if request.method == "POST":
        failed_files = permanently_delete_startup(startup=startup)
        if failed_files:
            messages.error(
                request,
                "Startup records were deleted, but some media files could not be removed. "
                "Check the server log for cleanup details.",
            )
        else:
            messages.success(
                request,
                "The startup and its related submissions, enquiries, analytics, and files were deleted.",
            )
        return redirect("owner_startups")
    return render(
        request,
        "owner/owner_confirm_delete.html",
        {
            "object_name": startup.name,
            "cancel_url": reverse("owner_startups"),
        },
    )


@owner_required
def owner_application_delete(request, application_id):
    application = get_object_or_404(
        StartupApplication.objects.select_related("public_startup"),
        pk=application_id,
    )
    if request.method == "POST":
        failed_files = permanently_delete_startup(application=application)
        if failed_files:
            messages.error(
                request,
                "The application and startup records were deleted, but some media files "
                "could not be removed. Check the server log for cleanup details.",
            )
        else:
            messages.success(
                request,
                "The application, startup, related enquiries, analytics, and files were deleted.",
            )
        return redirect("owner_applications")
    return render(
        request,
        "owner/owner_confirm_delete.html",
        {
            "object_name": application.startup_name or f"Application {application.pk}",
            "cancel_url": reverse(
                "owner_application_detail",
                args=[application.pk],
            ),
        },
    )


@owner_required
@require_POST
def owner_startup_approval(request, public_id):
    startup = get_object_or_404(Startup, public_id=public_id)
    if StartupApplication.objects.filter(public_startup=startup).exists():
        application = StartupApplication.objects.get(public_startup=startup)
        messages.error(
            request,
            "Use the application review controls to approve and publish this startup.",
        )
        return redirect("owner_application_detail", application_id=application.pk)
    approval_value = request.POST.get("is_approved")
    if approval_value not in {"true", "false"}:
        messages.error(request, "Choose whether to publish or unpublish the startup.")
        return redirect("owner_startups")
    startup.is_approved = approval_value == "true"
    startup.save(update_fields=["is_approved"])
    status = "published" if startup.is_approved else "moved to pending"
    messages.success(request, f"{startup.name} was {status}.")
    return redirect("owner_startups")


@owner_required
def owner_investors(request):
    search = request.GET.get("q", "").strip()
    offers = InvestorOffer.objects.select_related("startup")
    if search:
        offers = offers.filter(
            Q(investor_name__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
            | Q(organization__icontains=search)
            | Q(message__icontains=search)
            | Q(startup__name__icontains=search)
        )
    page = Paginator(offers, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "owner/owner_investors.html",
        {"page": page, "search": search},
    )


@owner_required
def owner_mentors(request):
    search = request.GET.get("q", "").strip()
    offers = MentorOffer.objects.select_related("startup")
    if search:
        offers = offers.filter(
            Q(mentor_name__icontains=search)
            | Q(contact__icontains=search)
            | Q(phone__icontains=search)
            | Q(organization__icontains=search)
            | Q(domain__icontains=search)
            | Q(startup__name__icontains=search)
        )
    page = Paginator(offers, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "owner/owner_mentors.html",
        {"page": page, "search": search},
    )


@owner_required
def owner_enquiries(request):
    search = request.GET.get("q", "").strip()
    general = Enquiry.objects.select_related("startup", "assigned_to")
    investors = InvestorOffer.objects.select_related("startup", "assigned_to")
    mentors = MentorOffer.objects.select_related("startup", "assigned_to")
    if search:
        general = general.filter(
            Q(name__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
            | Q(organization__icontains=search)
            | Q(message__icontains=search)
        )
        investors = investors.filter(
            Q(investor_name__icontains=search)
            | Q(email__icontains=search)
            | Q(message__icontains=search)
            | Q(startup__name__icontains=search)
        )
        mentors = mentors.filter(
            Q(mentor_name__icontains=search)
            | Q(contact__icontains=search)
            | Q(note__icontains=search)
            | Q(startup__name__icontains=search)
        )
    rows = []
    for item in general:
        rows.append(
            {
                "kind": "general",
                "record": item,
                "name": item.name,
                "email": item.email,
                "phone": item.phone,
                "organization": item.organization,
                "startup_name": item.startup.name if item.startup_id else "",
                "interest": item.get_interest_display(),
                "message": item.message,
                "status": item.status,
                "status_label": item.get_status_display(),
                "created_at": item.created_at,
            }
        )
    for item in investors:
        rows.append(
            {
                "kind": "investor",
                "record": item,
                "name": item.investor_name,
                "email": item.email,
                "phone": item.phone,
                "organization": item.organization,
                "startup_name": item.startup.name,
                "interest": "Investor connection",
                "message": item.message or f"Investment offer ₹{item.amount:,}",
                "status": item.status,
                "status_label": item.get_status_display(),
                "created_at": item.created_at,
            }
        )
    for item in mentors:
        rows.append(
            {
                "kind": "mentor",
                "record": item,
                "name": item.mentor_name,
                "email": item.contact,
                "phone": item.phone,
                "organization": item.organization,
                "startup_name": item.startup.name,
                "interest": f"Mentor · {item.domain}",
                "message": item.note,
                "status": item.status,
                "status_label": item.get_status_display(),
                "created_at": item.created_at,
            }
        )
    rows.sort(key=lambda row: row["created_at"], reverse=True)
    page = Paginator(rows, 20).get_page(request.GET.get("page"))
    enquiry_rows = []
    for row in page:
        row["form"] = ContactFollowUpForm(instance=row["record"])
        enquiry_rows.append(row)
    return render(
        request,
        "owner/owner_enquiries.html",
        {"page": page, "search": search, "enquiry_rows": enquiry_rows},
    )


@owner_required
@require_POST
def owner_enquiry_follow_up(request, record_type, record_id):
    models_by_type = {
        "general": Enquiry,
        "investor": InvestorOffer,
        "mentor": MentorOffer,
    }
    model = models_by_type.get(record_type)
    if model is None:
        raise Http404
    record = get_object_or_404(model, pk=record_id)
    form = ContactFollowUpForm(request.POST, instance=record)
    if form.is_valid():
        owner_response = form.cleaned_data["owner_response"].strip()
        needs_email = owner_response and owner_response != record.owner_response
        email_sent = False
        response_cannot_be_emailed = False
        if needs_email:
            if record_type == "mentor":
                recipient = (
                    record.mentor_profile.email
                    if record.mentor_profile_id
                    else record.contact
                )
            else:
                recipient = record.email
            try:
                validate_email(recipient)
            except ValidationError:
                response_cannot_be_emailed = True
            else:
                try:
                    sent_count = send_mail(
                        f"80startup response about {record.startup.name if getattr(record, 'startup_id', None) else 'your enquiry'}",
                        owner_response,
                        settings.DEFAULT_FROM_EMAIL,
                        [recipient],
                        fail_silently=False,
                    )
                except (SMTPException, OSError) as error:
                    messages.error(
                        request,
                        f"Email delivery failed and no changes were saved: {error}",
                    )
                    return redirect("owner_enquiries")
                if sent_count != 1:
                    messages.error(request, "The email could not be sent; no changes were saved.")
                    return redirect("owner_enquiries")
                email_sent = True
        record.status = form.cleaned_data["status"]
        record.owner_response = owner_response
        record.assigned_to = form.cleaned_data["assigned_to"]
        record.save(update_fields=["status", "owner_response", "assigned_to"])
        messages.success(request, "The contact record was updated.")
        if email_sent:
            messages.success(request, "The reply was emailed to the contact.")
        elif response_cannot_be_emailed:
            messages.warning(
                request,
                "The reply was saved in the owner console, but this contact has no valid email address.",
            )
    else:
        messages.error(request, "Correct the contact status and try again.")
    return redirect("owner_enquiries")


@owner_required
def owner_people_registrations(request, role):
    if role == "investors":
        model = InvestorProfile
        title = "Investor registrations"
    elif role == "mentors":
        model = MentorProfile
        title = "Mentor registrations"
    else:
        raise Http404
    search = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "")
    records = model.objects.select_related("user")
    if search:
        records = records.filter(
            Q(full_name__icontains=search)
            | Q(email__icontains=search)
            | Q(organization__icontains=search)
        )
    statuses = dict(model.Status.choices)
    if status_filter:
        if status_filter not in statuses:
            raise Http404
        records = records.filter(status=status_filter)
    page = Paginator(records, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "owner/owner_people_registrations.html",
        {
            "role": role,
            "title": title,
            "page": page,
            "search": search,
            "status_filter": status_filter,
            "statuses": model.Status.choices,
        },
    )


@owner_required
@require_POST
def owner_people_status(request, role, profile_id):
    models_by_role = {
        "investors": InvestorProfile,
        "mentors": MentorProfile,
    }
    model = models_by_role.get(role)
    if model is None:
        raise Http404
    profile = get_object_or_404(model, pk=profile_id)
    next_status = request.POST.get("status")
    allowed = {value for value, _ in model.Status.choices}
    feedback = request.POST.get("review_feedback", "").strip()
    if next_status not in allowed or (
        next_status == model.Status.REJECTED and not feedback
    ):
        messages.error(request, "Choose a status and provide feedback when rejecting.")
    else:
        profile.status = next_status
        profile.review_feedback = feedback
        profile.save(update_fields=["status", "review_feedback"])
        messages.success(request, f"{profile.full_name}'s registration was updated.")
    return redirect(
        "owner_investor_registrations"
        if role == "investors"
        else "owner_mentor_registrations"
    )


@owner_required
@require_POST
def owner_enquiry_status(request, enquiry_id):
    enquiry = get_object_or_404(Enquiry, pk=enquiry_id)
    form = EnquiryStatusForm(request.POST, instance=enquiry)
    if form.is_valid():
        form.save()
        messages.success(request, "The enquiry status was updated.")
    else:
        messages.error(request, "Choose a valid enquiry status.")
    return redirect("owner_enquiries")


@owner_required
def owner_applications(request, status="all"):
    statuses = dict(StartupApplication.Status.choices)
    applications = (
        StartupApplication.objects.select_related(
            "founder_profile",
            "public_startup",
        )
        .exclude(status=StartupApplication.Status.DRAFT)
        .exclude(status=StartupApplication.Status.REMOVED)
    )
    if status == "new":
        applications = applications.filter(
            status=StartupApplication.Status.PENDING_REVIEW,
            submitted_at__gte=timezone.now() - timedelta(days=7),
        )
    elif status != "all":
        if status not in statuses:
            raise Http404
        applications = applications.filter(status=status)
    page = Paginator(applications, 20).get_page(request.GET.get("page"))
    tabs = [
        ("all", "All Applications"),
        ("new", "New Registrations"),
        (StartupApplication.Status.PENDING_REVIEW, "Pending Review"),
        (StartupApplication.Status.UNDER_REVIEW, "Under Review"),
        (StartupApplication.Status.CHANGES_REQUESTED, "Changes Requested"),
        (StartupApplication.Status.APPROVED, "Approved"),
        (StartupApplication.Status.PUBLISHING_SCHEDULED, "Publishing Scheduled"),
        (StartupApplication.Status.REJECTED, "Rejected"),
        (StartupApplication.Status.PUBLISHED, "Published"),
    ]
    return render(
        request,
        "owner/owner_applications.html",
        {"page": page, "active_status": status, "tabs": tabs},
    )


@owner_required
def owner_application_detail(request, application_id):
    application = get_object_or_404(
        StartupApplication.objects.select_related(
            "founder_profile__user",
            "public_startup",
        ).prefetch_related("images"),
        pk=application_id,
    )
    application.approved_at_local = (
        publication_localtime(application.approved_at)
        if application.approved_at
        else None
    )
    application.publication_due_at_local = (
        publication_localtime(application.publication_due_at)
        if application.publication_due_at
        else None
    )
    application.scheduled_publish_at_local = (
        publication_localtime(application.scheduled_publish_at)
        if application.scheduled_publish_at
        else None
    )
    form = StartupApplicationReviewForm(
        request.POST or None,
        application=application,
    )
    if request.method == "POST" and form.is_valid():
        action = form.cleaned_data["action"]
        application.admin_notes = form.cleaned_data["admin_notes"].strip()
        feedback = form.cleaned_data["feedback"].strip()
        if action == "save_notes":
            application.save(update_fields=["admin_notes", "updated_at"])
            messages.success(request, "Private notes were saved.")
            return redirect("owner_application_detail", application_id=application.pk)
        if action == "under_review":
            if application.status not in {
                StartupApplication.Status.PENDING_REVIEW,
                StartupApplication.Status.CHANGES_REQUESTED,
            }:
                form.add_error("action", "Only pending applications can enter review.")
            else:
                application.status = StartupApplication.Status.UNDER_REVIEW
                application.reviewed_at = timezone.now()
                ApplicationMessage.objects.create(
                    application=application,
                    sender=request.user,
                    message="The owner has started reviewing your startup application.",
                )
        elif action == "request_changes":
            if application.status in {
                StartupApplication.Status.REJECTED,
                StartupApplication.Status.PUBLISHED,
            }:
                form.add_error("action", "This application cannot be changed in its current state.")
            else:
                application.status = StartupApplication.Status.CHANGES_REQUESTED
                application.admin_feedback = feedback
                application.reviewed_at = timezone.now()
                application.scheduled_publish_at = None
                application.publication_alerts.filter(
                    resolved_at__isnull=True
                ).update(resolved_at=timezone.now())
                ApplicationMessage.objects.create(
                    application=application,
                    sender=request.user,
                    kind=ApplicationMessage.Kind.FEEDBACK,
                    message=feedback,
                )
        elif action == "approve":
            if application.status not in {
                StartupApplication.Status.PENDING_REVIEW,
                StartupApplication.Status.UNDER_REVIEW,
                StartupApplication.Status.CHANGES_REQUESTED,
            }:
                form.add_error("action", "Only an active review can be approved.")
            else:
                application.save(update_fields=["admin_notes", "updated_at"])
                try:
                    approve_and_publish_application(application, request.user)
                except ValueError as error:
                    form.add_error("action", str(error))
                else:
                    messages.success(request, "The startup was approved and published.")
                    return redirect(
                        "owner_application_detail",
                        application_id=application.pk,
                    )
        elif action == "reject":
            if application.status in {
                StartupApplication.Status.REJECTED,
                StartupApplication.Status.PUBLISHED,
            }:
                form.add_error("action", "This application cannot be rejected in its current state.")
            else:
                application.status = StartupApplication.Status.REJECTED
                application.admin_feedback = feedback
                application.reviewed_at = timezone.now()
                application.scheduled_publish_at = None
                application.publication_alerts.filter(
                    resolved_at__isnull=True
                ).update(resolved_at=timezone.now())
                ApplicationMessage.objects.create(
                    application=application,
                    sender=request.user,
                    kind=ApplicationMessage.Kind.FEEDBACK,
                    message=feedback,
                )
        elif action == "schedule_publish":
            scheduled_at = local_datetime(form.cleaned_data["scheduled_publish_at"])
            application.status = StartupApplication.Status.PUBLISHING_SCHEDULED
            application.scheduled_publish_at = scheduled_at
            application.reviewed_at = timezone.now()
            application.publication_alerts.filter(
                resolved_at__isnull=True
            ).update(resolved_at=timezone.now())
            ApplicationMessage.objects.create(
                application=application,
                sender=request.user,
                message=(
                    "Your startup is approved and scheduled for publication at "
                    f"{publication_localtime(scheduled_at).strftime('%Y-%m-%d %H:%M %Z')}."
                ),
            )
        elif action == "publish":
            if application.status not in {
                StartupApplication.Status.APPROVED,
                StartupApplication.Status.PUBLISHING_SCHEDULED,
            }:
                form.add_error("action", "Approve the application before publishing it.")
            else:
                publish_application(application, request.user)
                messages.success(request, "The approved startup is now public.")
                return redirect("owner_application_detail", application_id=application.pk)
        elif action == "unpublish":
            if application.status != StartupApplication.Status.PUBLISHED:
                form.add_error("action", "Only published applications can be unpublished.")
            else:
                if application.public_startup:
                    application.public_startup.is_approved = False
                    application.public_startup.save(update_fields=["is_approved"])
                application.status = StartupApplication.Status.APPROVED
                application.reviewed_at = timezone.now()
                application.scheduled_publish_at = None
                ApplicationMessage.objects.create(
                    application=application,
                    sender=request.user,
                    message="The owner unpublished your startup from the public showcase.",
                )
                if application.publication_alerts.filter(resolved_at__isnull=True).exists():
                    application.publication_alerts.filter(
                        resolved_at__isnull=True
                    ).update(resolved_at=timezone.now())
        elif action == "send_message":
            ApplicationMessage.objects.create(
                application=application,
                sender=request.user,
                kind=ApplicationMessage.Kind.OWNER_MESSAGE,
                message=form.cleaned_data["owner_message"].strip(),
            )

        if not form.errors:
            application.save()
            if action == "send_message":
                messages.success(request, "Your private message was sent to the founder.")
            elif action == "schedule_publish":
                messages.success(request, "The startup publication was scheduled.")
            else:
                messages.success(request, "Application status was updated.")
            return redirect("owner_application_detail", application_id=application.pk)

    return render(
        request,
        "owner/owner_application_detail.html",
        {"application": application, "form": form},
    )
