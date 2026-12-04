import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
import tempfile

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .admin import StartupAdminForm
from .models import (
    ApplicationMessage,
    Enquiry,
    FounderProfile,
    InvestorOffer,
    InvestorProfile,
    MentorOffer,
    MentorProfile,
    StartupPageView,
    StartupPageViewEvent,
    Startup,
    StartupApplication,
    StartupApplicationImage,
)


class EnquiryEndpointTests(TestCase):
    def setUp(self):
        self.url = reverse("create_enquiry")
        self.valid_payload = {
            "name": "Alex Founder",
            "email": "alex@example.com",
            "interest": Enquiry.Interest.STARTUP,
            "message": "I would like to share my startup.",
        }

    def test_removed_legacy_page_is_not_routed(self):
        response = self.client.get("/legacy/")

        self.assertEqual(response.status_code, 404)

    def test_root_homepage_is_the_existing_showcase_without_a_home_nav_item(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "80startup")
        self.assertContains(response, "Register Your Startup")
        self.assertContains(response, "Founder Login")
        self.assertNotContains(response, "Founder Portal")
        self.assertNotContains(response, ">Home</a>")
        self.assertIn("csrftoken", response.cookies)

    def test_venturepulse_homepage_sets_csrf_cookie(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "80startup")
        self.assertContains(response, 'href="/founder/login/"')
        self.assertContains(response, 'href="/founder/register/"')
        self.assertNotContains(response, 'id="register-startup-modal"')
        self.assertNotContains(response, 'id="reg-name"')
        self.assertIn("csrftoken", response.cookies)

    def test_valid_enquiry_is_saved(self):
        response = self.client.post(
            self.url,
            data=json.dumps(self.valid_payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Enquiry.objects.count(), 1)
        self.assertEqual(Enquiry.objects.get().email, "alex@example.com")

    def test_enquiry_submission_accepts_csrf_token_from_homepage(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("home"))
        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            self.url,
            data=json.dumps(self.valid_payload),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Enquiry.objects.count(), 1)

    def test_enquiry_submission_rejects_missing_csrf_token(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post(
            self.url,
            data=json.dumps(self.valid_payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Enquiry.objects.count(), 0)

    def test_invalid_enquiry_is_rejected_without_saving(self):
        payload = {**self.valid_payload, "email": "not-an-email"}

        response = self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())
        self.assertEqual(Enquiry.objects.count(), 0)

    def test_non_json_request_is_rejected(self):
        response = self.client.post(self.url, data=self.valid_payload)

        self.assertEqual(response.status_code, 415)
        self.assertEqual(Enquiry.objects.count(), 0)


class VenturePulseApiTests(TestCase):
    def test_admin_investor_list_displays_large_equity_percentages(self):
        startup = Startup.objects.get(public_id="st-1")
        startup.market_value = 15_000
        startup.save(update_fields=["market_value"])
        InvestorOffer.objects.create(
            startup=startup,
            investor_name="Large Equity Investor",
            email="investor@example.com",
            amount=5_000_000,
            estimated_equity=Decimal("33333.333"),
        )
        admin_user = get_user_model().objects.create_superuser(
            username="investor-admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(admin_user)

        response = self.client.get(
            reverse("admin:enquiries_investoroffer_changelist")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Large Equity Investor")

    def test_admin_startup_form_accepts_youtube_iframe_embed_code(self):
        embed_code = (
            '<iframe src="https://www.youtube.com/embed/BPZkZpGMpXA?si=example&amp;start=154">'
            "</iframe>"
        )
        field = StartupAdminForm.base_fields["video_url"]

        self.assertEqual(
            field.clean(embed_code),
            "https://www.youtube.com/embed/BPZkZpGMpXA?si=example&start=154",
        )
        self.assertIsInstance(field.widget, forms.TextInput)

    def test_public_startup_list_only_contains_approved_profiles(self):
        response = self.client.get(reverse("startups"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["startups"]), 5)
        self.assertTrue(all(
            "email" not in startup and "investor_offers" not in startup
            for startup in response.json()["startups"]
        ))

    def test_startup_list_serializes_nested_milestones_for_profile_modal(self):
        startup = Startup.objects.get(public_id="st-1")
        startup.milestones = {
            "milestones": [
                {"year": 2025, "title": "Prototype Created", "description": "Built v1"}
            ]
        }
        startup.save(update_fields=["milestones"])

        response = self.client.get(reverse("startups"))
        serialized = next(
            item for item in response.json()["startups"] if item["id"] == "st-1"
        )

        self.assertEqual(serialized["milestones"], ["2025: Prototype Created"])

    def test_startup_submissions_cannot_bypass_founder_review_workflow(self):
        response = self.client.post(
            reverse("startups"),
            data=json.dumps({"name": "Unreviewed"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 405)
        self.assertFalse(Startup.objects.filter(name="Unreviewed").exists())

    def test_investor_offer_is_saved_and_equity_is_calculated(self):
        payload = {
            "startup_id": "st-1",
            "investor_name": "A. Investor",
            "email": "investor@example.com",
            "amount": 250_000,
        }

        response = self.client.post(
            reverse("create_investor_offer"),
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        offer = InvestorOffer.objects.get()
        self.assertEqual(str(offer.estimated_equity), "0.556")
        self.assertEqual(len(offer.submission_fingerprint), 64)

    def test_duplicate_investor_interest_is_rejected_without_new_record(self):
        payload = {
            "startup_id": "st-1",
            "investor_name": "A. Investor",
            "email": "investor@example.com",
            "amount": 250_000,
        }
        for _ in range(2):
            response = self.client.post(
                reverse("create_investor_offer"),
                data=json.dumps(payload),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(InvestorOffer.objects.count(), 1)

    def test_out_of_range_investment_is_rejected(self):
        payload = {
            "startup_id": "st-1",
            "investor_name": "A. Investor",
            "email": "investor@example.com",
            "amount": 10_000,
        }

        response = self.client.post(
            reverse("create_investor_offer"),
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(InvestorOffer.objects.count(), 0)

    def test_mentor_offer_is_saved(self):
        payload = {
            "startup_id": "st-1",
            "mentor_name": "M. Mentor",
            "contact": "mentor@example.com",
            "domain": "Product-Led Growth & UX",
            "note": "I can help with product strategy.",
            "experience": 12,
        }

        response = self.client.post(
            reverse("create_mentor_offer"),
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        offer = MentorOffer.objects.get()
        self.assertEqual(offer.startup.public_id, "st-1")
        self.assertEqual(offer.experience, 12)
        self.assertEqual(len(offer.submission_fingerprint), 64)

    def test_duplicate_mentor_interest_is_rejected_without_new_record(self):
        payload = {
            "startup_id": "st-1",
            "mentor_name": "M. Mentor",
            "contact": "mentor@example.com",
            "domain": "Product",
            "note": "I can help.",
        }
        for _ in range(2):
            response = self.client.post(
                reverse("create_mentor_offer"),
                data=json.dumps(payload),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(MentorOffer.objects.count(), 1)

    def test_non_staff_cannot_update_startup_video(self):
        response = self.client.post(
            reverse("update_startup_video", args=["st-1"]),
            data=json.dumps({"video_url": "https://example.com/video.mp4"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_can_save_video_from_youtube_iframe_embed_code(self):
        user = get_user_model().objects.create_user(
            username="video-admin",
            password="test-password",
            is_staff=True,
        )
        self.client.force_login(user)
        embed_code = (
            '<iframe width="560" height="315" '
            'src="https://www.youtube.com/embed/BPZkZpGMpXA?si=example" '
            'title="YouTube video player"></iframe>'
        )

        response = self.client.post(
            reverse("update_startup_video", args=["st-1"]),
            data=json.dumps({"video_url": embed_code}),
            content_type="application/json",
        )

        expected_url = "https://www.youtube.com/embed/BPZkZpGMpXA?si=example"
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["video_url"], expected_url)
        self.assertEqual(
            Startup.objects.get(public_id="st-1").video_url,
            expected_url,
        )


class OwnerDashboardTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser(
            username="site-owner",
            email="owner@example.com",
            password="owner-password",
        )
        self.client.force_login(self.owner)

    def test_owner_pages_require_a_superuser_account(self):
        self.client.logout()
        response = self.client.get(reverse("owner_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("owner_login"), response.url)

        regular_user = get_user_model().objects.create_user(
            username="regular-user",
            password="regular-password",
        )
        self.client.force_login(regular_user)
        self.assertEqual(
            self.client.get(reverse("owner_dashboard")).status_code,
            403,
        )

        self.client.logout()
        response = self.client.post(
            reverse("owner_login"),
            {"username": "regular-user", "password": "regular-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, "does not have owner access")

    def test_owner_login_accepts_superuser_and_admin_fallback_rejects_staff(self):
        self.client.logout()
        response = self.client.post(
            reverse("owner_login"),
            {"username": "site-owner", "password": "owner-password"},
        )
        self.assertRedirects(response, reverse("owner_dashboard"))
        self.assertTrue(response.wsgi_request.user.is_superuser)

        self.client.logout()
        staff_user = get_user_model().objects.create_user(
            username="staff-user",
            password="staff-password",
            is_staff=True,
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("admin:enquiries_investoroffer_changelist")
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("admin:login"), response.url)

    def test_owner_login_can_switch_from_a_regular_session_to_superuser(self):
        regular_user = get_user_model().objects.create_user(
            username="owner-login-regular",
            email="owner-login-regular@example.com",
            password="regular-password",
        )
        self.client.force_login(regular_user)

        response = self.client.get(reverse("owner_login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Owner sign in")

        response = self.client.post(
            reverse("owner_login"),
            {"username": self.owner.username, "password": "owner-password"},
        )
        self.assertRedirects(response, reverse("owner_dashboard"))
        self.assertTrue(response.wsgi_request.user.is_superuser)

    def test_dashboard_reports_and_owner_lists_render(self):
        startup = Startup.objects.get(public_id="st-1")
        InvestorOffer.objects.create(
            startup=startup,
            investor_name="Owner dashboard investor",
            email="private-investor@example.com",
            amount=250_000,
            estimated_equity=Decimal("0.556"),
        )
        MentorOffer.objects.create(
            startup=startup,
            mentor_name="Owner dashboard mentor",
            contact="mentor@example.com",
            domain="Product",
            note="Ready to advise.",
        )
        Enquiry.objects.create(
            name="Dashboard visitor",
            email="visitor@example.com",
            interest=Enquiry.Interest.STARTUP,
            message="Please review this enquiry.",
        )

        response = self.client.get(reverse("owner_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["investor_count"], 1)
        self.assertEqual(response.context["investment_total"], 250_000)
        self.assertEqual(response.context["mentor_count"], 1)
        self.assertEqual(response.context["new_enquiry_count"], 3)
        self.assertEqual(len(response.context["monthly_activity"]), 6)

        for route_name in (
            "owner_startups",
            "owner_investors",
            "owner_mentors",
            "owner_enquiries",
        ):
            with self.subTest(route=route_name):
                self.assertEqual(self.client.get(reverse(route_name)).status_code, 200)

        investor_response = self.client.get(reverse("owner_investors"))
        self.assertContains(investor_response, "private-investor@example.com")

    def test_owner_created_startups_publish_immediately_and_remain_editable(self):
        data = {
            "name": "Owner Managed Startup",
            "tagline": "Building useful tools",
            "category": "Technology",
            "founded": "2026",
            "founders": "Owner Founder",
            "market_value": "1000000",
            "website": "https://owner-managed.example",
            "video_url": "",
            "story": "An owner-created startup profile.",
        }
        response = self.client.post(reverse("owner_startup_add"), data)
        self.assertRedirects(response, reverse("owner_startups"))
        startup = Startup.objects.get(name="Owner Managed Startup")
        self.assertTrue(startup.is_approved)
        self.assertTrue(startup.public_id)
        public_names = [
            item["name"]
            for item in self.client.get(reverse("startups")).json()["startups"]
        ]
        self.assertIn(startup.name, public_names)

        data["name"] = "Updated Owner Startup"
        response = self.client.post(
            reverse("owner_startup_edit", args=[startup.public_id]),
            data,
        )
        self.assertRedirects(response, reverse("owner_startups"))
        startup.refresh_from_db()
        self.assertEqual(startup.name, "Updated Owner Startup")
        self.assertTrue(startup.is_approved)

    def test_owner_can_update_enquiry_status_and_permanently_delete_linked_startup(self):
        enquiry = Enquiry.objects.create(
            name="Follow-up Needed",
            email="followup@example.com",
            interest=Enquiry.Interest.GENERAL,
            message="Please call me back.",
        )
        response = self.client.post(
            reverse("owner_enquiry_status", args=[enquiry.pk]),
            {"status": Enquiry.Status.IN_PROGRESS},
        )
        self.assertRedirects(response, reverse("owner_enquiries"))
        enquiry.refresh_from_db()
        self.assertEqual(enquiry.status, Enquiry.Status.IN_PROGRESS)

        startup = Startup.objects.get(public_id="st-1")
        InvestorOffer.objects.create(
            startup=startup,
            investor_name="Protected investor",
            email="protected@example.com",
            amount=100_000,
            estimated_equity=Decimal("0.250"),
        )
        MentorOffer.objects.create(
            startup=startup,
            mentor_name="Protected mentor",
            contact="protected-mentor@example.com",
            domain="Product",
            note="I can help.",
        )
        linked_enquiry = Enquiry.objects.create(
            name="Linked contact",
            email="linked-contact@example.com",
            interest=Enquiry.Interest.STARTUP,
            message="Please contact us.",
            startup=startup,
        )
        StartupPageView.objects.create(
            startup=startup,
            visitor_hash="a" * 64,
            viewed_on=timezone.localdate(),
        )
        response = self.client.get(
            reverse("owner_startup_delete", args=[startup.public_id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be undone")
        response = self.client.post(
            reverse("owner_startup_delete", args=[startup.public_id])
        )
        self.assertRedirects(response, reverse("owner_startups"))
        self.assertFalse(Startup.objects.filter(pk=startup.pk).exists())
        self.assertFalse(InvestorOffer.objects.filter(startup=startup).exists())
        self.assertFalse(MentorOffer.objects.filter(startup=startup).exists())
        self.assertFalse(Enquiry.objects.filter(pk=linked_enquiry.pk).exists())
        self.assertFalse(StartupPageView.objects.filter(startup=startup).exists())
        self.assertFalse(StartupPageViewEvent.objects.filter(startup=startup).exists())


class FounderDashboardTests(TestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_directory.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)
        user_model = get_user_model()
        self.founder = user_model.objects.create_user(
            username="founder-one",
            email="founder@example.com",
            password="founder-password",
        )
        self.profile = FounderProfile.objects.create(
            user=self.founder,
            full_name="Founder One",
            email="founder@example.com",
            phone="+1 555 0100",
        )
        self.other_founder = user_model.objects.create_user(
            username="founder-two",
            email="other-founder@example.com",
            password="other-founder-password",
        )
        self.other_profile = FounderProfile.objects.create(
            user=self.other_founder,
            full_name="Founder Two",
            email="other-founder@example.com",
            phone="+1 555 0101",
        )
        self.startup = Startup.objects.get(public_id="st-1")
        self.startup.owner = self.founder
        self.startup.save(update_fields=["owner"])
        self.client.force_login(self.founder)

    @staticmethod
    def image_upload(name):
        content = BytesIO()
        Image.new("RGB", (8, 8), "red").save(content, format="PNG")
        return SimpleUploadedFile(name, content.getvalue(), content_type="image/png")

    def application_payload(self):
        return {
            "startup_name": "Founder Portal Startup",
            "tagline": "A founder-owned profile",
            "category": "Technology",
            "founded": "2026",
            "website": "https://founder-portal.example",
            "video_url": "",
            "problem_statement": "A clearly defined customer problem.",
            "proposed_solution": "A practical solution to the problem.",
            "detailed_description": "A complete description for public display.",
            "target_audience": "Small businesses.",
            "business_model": "Subscription SaaS.",
            "technology_used": "Django and Python.",
            "funding_requirement": "1000000",
            "market_value": "2000000",
            "team_details": "Founder One, CEO.",
            "contact_information": "founder@example.com",
            "logo": self.image_upload("logo.png"),
            "pitch_deck": SimpleUploadedFile(
                "pitch.pdf",
                b"%PDF-1.4\nFounder pitch content\n%%EOF",
                content_type="application/pdf",
            ),
            "images": [self.image_upload("startup.png")],
            "action": "submit",
        }

    def assert_file_response(self, url, expected_status):
        response = self.client.get(url)
        try:
            self.assertEqual(response.status_code, expected_status)
        finally:
            response.close()

    def test_dashboard_shows_only_interest_for_owned_startups(self):
        self.startup.is_approved = True
        self.startup.save(update_fields=["is_approved"])
        InvestorOffer.objects.create(
            startup=self.startup,
            investor_name="Private Founder Investor",
            email="private-investor@example.com",
            amount=250_000,
            estimated_equity=Decimal("0.556"),
        )
        MentorOffer.objects.create(
            startup=self.startup,
            mentor_name="Private Founder Mentor",
            contact="private-mentor@example.com",
            domain="Product Strategy",
            note="Private mentor note.",
        )
        StartupPageView.objects.create(
            startup=self.startup,
            visitor_hash="b" * 64,
            viewed_on=timezone.localdate(),
        )
        StartupPageViewEvent.objects.create(
            startup=self.startup,
            visitor_hash="b" * 64,
        )
        unpublished_startup = Startup.objects.get(public_id="st-3")
        unpublished_startup.owner = self.founder
        unpublished_startup.is_approved = False
        unpublished_startup.save(update_fields=["owner", "is_approved"])
        InvestorOffer.objects.create(
            startup=unpublished_startup,
            investor_name="Unpublished Investor",
            email="unpublished-investor@example.com",
            amount=250_000,
            estimated_equity=Decimal("0.556"),
        )
        other_startup = Startup.objects.get(public_id="st-2")
        other_startup.owner = self.other_founder
        other_startup.save(update_fields=["owner"])
        InvestorOffer.objects.create(
            startup=other_startup,
            investor_name="Another Startup Investor",
            email="other-investor@example.com",
            amount=900_000,
            estimated_equity=Decimal("1.250"),
        )

        response = self.client.get(reverse("founder_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["investor_count"], 1)
        self.assertEqual(response.context["investor_enquiry_count"], 1)
        self.assertEqual(response.context["investment_total"], 250_000)
        self.assertEqual(response.context["mentor_enquiry_count"], 1)
        self.assertEqual(response.context["visitor_count"], 1)
        self.assertEqual(response.context["page_view_count"], 1)
        self.assertEqual(response.context["total_contact_requests"], 2)
        self.assertEqual(response.context["daily_engagement"][-1]["page_views"], 1)
        self.assertEqual(response.context["startup_analytics"][0]["page_views"], 1)
        self.assertEqual(len(response.context["daily_engagement"]), 7)
        self.assertEqual(len(response.context["monthly_engagement"]), 6)
        self.assertContains(response, "Founder One")
        self.assertContains(response, "Startup Performance")
        self.assertContains(response, "Startup Page Views")
        self.assertContains(response, "Investor Interest")
        self.assertContains(response, "Mentor Interest")
        self.assertContains(response, "Private Founder Investor")
        self.assertContains(response, "private-investor@example.com")
        self.assertContains(response, "Private Founder Mentor")
        self.assertContains(response, "private-mentor@example.com")
        self.assertContains(response, "Private mentor note.")
        self.assertNotContains(response, "Another Startup Investor")
        self.assertNotContains(response, "other-investor@example.com")
        self.assertNotContains(response, "Unpublished Investor")
        self.assertNotContains(response, "unpublished-investor@example.com")

    def test_signup_creates_a_draft_and_logs_founder_into_dashboard(self):
        self.client.logout()
        response = self.client.get(reverse("founder_register"))
        self.assertContains(response, "Startup Name")
        self.assertContains(response, "Founder Name")
        self.assertContains(response, "Email Address")
        self.assertContains(response, "Phone Number")
        self.assertContains(response, "Startup Category")

        registration_data = {
            "startup_name": "New Venture",
            "founder_name": "New Founder",
            "email": "new-founder@example.com",
            "phone": "+1 555 0133",
            "category": "Climate",
            "website": "https://new-venture.example",
            "password1": "Venture!Atlas_2026_lx",
            "password2": "Venture!Atlas_2026_lx",
        }
        response = self.client.post(reverse("founder_register"), registration_data)

        self.assertRedirects(response, reverse("founder_dashboard"))
        user = get_user_model().objects.get(email="new-founder@example.com")
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        profile = FounderProfile.objects.get(user=user)
        application = StartupApplication.objects.get(founder_profile=profile)
        self.assertEqual(application.startup_name, "New Venture")
        self.assertEqual(application.status, StartupApplication.Status.DRAFT)
        self.assertContains(self.client.get(reverse("founder_dashboard")), "New Venture")
        self.assertRedirects(
            self.client.get(reverse("founder_register")),
            reverse("founder_dashboard"),
        )

        self.client.logout()
        duplicate_data = {
            **registration_data,
            "email": "NEW-FOUNDER@example.com",
        }
        duplicate_response = self.client.post(
            reverse("founder_register"),
            duplicate_data,
        )
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertContains(duplicate_response, "An account with this email already exists.")
        self.assertEqual(
            get_user_model().objects.filter(email__iexact="new-founder@example.com").count(),
            1,
        )

        response = self.client.post(
            reverse("founder_login"),
            {"username": "new-founder@example.com", "password": "Venture!Atlas_2026_lx"},
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_remember_me_session_survives_browser_reopen_and_logout_protects_dashboard(self):
        self.client.logout()
        response = self.client.post(
            reverse("founder_login"),
            {
                "username": self.founder.email,
                "password": "founder-password",
                "remember_me": "on",
            },
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        expiry_age = self.client.session.get_expiry_age()
        self.assertLessEqual(expiry_age, 60 * 60 * 24 * 14)
        self.assertGreater(expiry_age, 60 * 60 * 24 * 14 - 10)

        reopened_browser = Client()
        reopened_browser.cookies[settings.SESSION_COOKIE_NAME] = self.client.cookies[
            settings.SESSION_COOKIE_NAME
        ].value
        self.assertEqual(
            reopened_browser.get(reverse("founder_dashboard")).status_code,
            200,
        )
        response = reopened_browser.post(reverse("founder_logout"))
        self.assertRedirects(response, reverse("founder_login"))
        response = reopened_browser.get(reverse("founder_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("founder_login"), response.url)

        temporary_session = Client()
        temporary_session.post(
            reverse("founder_login"),
            {
                "username": self.founder.email,
                "password": "founder-password",
            },
        )
        self.assertTrue(temporary_session.session.get_expire_at_browser_close())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_forgot_password_sends_reset_link_only_for_founders(self):
        self.client.logout()
        response = self.client.post(
            reverse("founder_password_reset"),
            {"email": self.founder.email},
        )
        self.assertRedirects(response, reverse("founder_password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("founder/reset/", mail.outbox[0].body)

        get_user_model().objects.create_user(
            username="not-a-founder",
            email="not-a-founder@example.com",
            password="regular-password",
        )
        self.client.post(
            reverse("founder_password_reset"),
            {"email": "not-a-founder@example.com"},
        )
        self.assertEqual(len(mail.outbox), 1)

    def test_owner_approval_publishes_application_and_notifies_founder(self):
        response = self.client.get(reverse("founder_application_add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pitch deck")
        self.assertContains(response, "Submit for review")

        response = self.client.post(
            reverse("founder_application_add"),
            self.application_payload(),
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        application = StartupApplication.objects.get(
            founder_profile=self.profile,
            startup_name="Founder Portal Startup",
        )
        self.assertEqual(application.status, StartupApplication.Status.PENDING_REVIEW)
        self.assertEqual(application.images.count(), 1)
        self.assertFalse(Startup.objects.filter(name=application.startup_name).exists())

        public_response = self.client.get(reverse("startups"))
        self.assertNotIn(
            "Founder Portal Startup",
            [item["name"] for item in public_response.json()["startups"]],
        )
        self.assertEqual(
            self.client.get(
                reverse("owner_application_detail", args=[application.pk])
            ).status_code,
            403,
        )

        owner = get_user_model().objects.create_superuser(
            username="review-owner",
            email="review-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        response = self.client.get(reverse("owner_applications_status", args=["pending_review"]))
        self.assertContains(response, "Founder Portal Startup")
        self.assertEqual(
            self.client.get(
                reverse("owner_application_detail", args=[application.pk])
            ).status_code,
            200,
        )

        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "under_review"},
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.UNDER_REVIEW)

        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "approve"},
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        public_startup = application.public_startup
        self.assertEqual(application.status, StartupApplication.Status.PUBLISHED)
        self.assertTrue(public_startup.is_approved)
        self.assertTrue(
            ApplicationMessage.objects.filter(
                application=application,
                message__icontains="now published",
            ).exists()
        )
        serialized = next(
            item
            for item in self.client.get(reverse("startups")).json()["startups"]
            if item["name"] == "Founder Portal Startup"
        )
        self.assertTrue(serialized["logo"].endswith("/logo/"))
        self.assertEqual(len(serialized["images"]), 1)
        self.assertNotIn("pitch", str(serialized).lower())
        self.assert_file_response(serialized["logo"], 200)
        self.assert_file_response(serialized["images"][0], 200)

        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "unpublish"},
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.APPROVED)
        self.assertFalse(application.public_startup.is_approved)

    def test_owner_permanently_deletes_application_startup_and_uploaded_files(self):
        application = StartupApplication.objects.create(
            founder_profile=self.profile,
            startup_name="Delete Workflow Startup",
            tagline="Delete test",
            category="Technology",
            detailed_description="This record will be deleted.",
            funding_requirement=500_000,
            logo=self.image_upload("delete-logo.png"),
            pitch_deck=SimpleUploadedFile(
                "delete-pitch.pdf",
                b"%PDF-1.4\nPrivate pitch\n%%EOF",
                content_type="application/pdf",
            ),
            status=StartupApplication.Status.PUBLISHED,
        )
        startup = Startup.objects.create(
            public_id="delete-workflow",
            name=application.startup_name,
            tagline=application.tagline,
            category=application.category,
            founded="2026",
            founders=self.profile.full_name,
            market_value=500_000,
            story=application.detailed_description,
            logo=application.logo.name,
            owner=self.founder,
            is_approved=True,
        )
        application.public_startup = startup
        application.save(update_fields=["public_startup"])
        image = StartupApplicationImage.objects.create(
            application=application,
            image=self.image_upload("delete-image.png"),
        )
        InvestorOffer.objects.create(
            startup=startup,
            investor_name="Delete Investor",
            email="delete-investor@example.com",
            amount=100_000,
            estimated_equity=Decimal("20.000"),
        )
        MentorOffer.objects.create(
            startup=startup,
            mentor_name="Delete Mentor",
            contact="delete-mentor@example.com",
            domain="Product",
            note="Delete this enquiry.",
        )
        Enquiry.objects.create(
            name="Delete Contact",
            email="delete-contact@example.com",
            interest=Enquiry.Interest.STARTUP,
            message="Delete this linked enquiry.",
            startup=startup,
        )
        ApplicationMessage.objects.create(
            application=application,
            message="Delete this notification.",
        )
        StartupPageView.objects.create(
            startup=startup,
            visitor_hash="c" * 64,
            viewed_on=timezone.localdate(),
        )
        media_files = [application.logo, application.pitch_deck, image.image]
        self.assertTrue(
            all(
                media_file.storage.exists(media_file.name)
                for media_file in media_files
            )
        )

        owner = get_user_model().objects.create_superuser(
            username="delete-owner",
            email="delete-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        delete_url = reverse("owner_application_delete", args=[application.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 200)
        response = self.client.post(delete_url)

        self.assertRedirects(response, reverse("owner_applications"))
        self.assertFalse(StartupApplication.objects.filter(pk=application.pk).exists())
        self.assertFalse(Startup.objects.filter(pk=startup.pk).exists())
        self.assertFalse(InvestorOffer.objects.filter(startup=startup).exists())
        self.assertFalse(MentorOffer.objects.filter(startup=startup).exists())
        self.assertFalse(Enquiry.objects.filter(startup=startup).exists())
        self.assertFalse(
            ApplicationMessage.objects.filter(application=application).exists()
        )
        self.assertFalse(StartupPageView.objects.filter(startup=startup).exists())
        self.assertFalse(StartupPageViewEvent.objects.filter(startup=startup).exists())
        self.assertTrue(
            all(
                not media_file.storage.exists(media_file.name)
                for media_file in media_files
            )
        )

    def test_application_rejects_non_image_filename_for_uploaded_logo(self):
        image = self.image_upload("logo.png")
        payload = self.application_payload()
        payload["logo"] = SimpleUploadedFile(
            "logo.html",
            image.read(),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("founder_application_add"),
            payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "File extension")
        self.assertFalse(
            StartupApplication.objects.filter(
                founder_profile=self.profile,
                startup_name="Founder Portal Startup",
            ).exists()
        )

    def test_rejection_and_change_request_require_founder_feedback(self):
        application = StartupApplication.objects.create(
            founder_profile=self.profile,
            startup_name="Review Feedback Venture",
            status=StartupApplication.Status.PENDING_REVIEW,
        )
        owner = get_user_model().objects.create_superuser(
            username="feedback-owner",
            email="feedback-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        self.assertEqual(
            self.client.get(reverse("owner_investor_registrations")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("owner_mentor_registrations")).status_code,
            200,
        )
        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "request_changes"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add a message for the founder.")
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PENDING_REVIEW)

        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {
                "action": "request_changes",
                "feedback": "Please add a clearer funding plan.",
                "admin_notes": "Internal: verify funding assumptions.",
            },
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.CHANGES_REQUESTED)
        self.assertEqual(application.admin_feedback, "Please add a clearer funding plan.")

        self.client.force_login(self.founder)
        response = self.client.get(reverse("founder_dashboard"))
        self.assertContains(response, "Please add a clearer funding plan.")
        self.assertNotContains(response, "verify funding assumptions")
        self.assertContains(response, "Edit application")

    def test_founder_can_resubmit_after_changes_are_requested(self):
        response = self.client.post(
            reverse("founder_application_add"),
            self.application_payload(),
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        application = StartupApplication.objects.get(
            founder_profile=self.profile,
            startup_name="Founder Portal Startup",
        )
        owner = get_user_model().objects.create_superuser(
            username="resubmit-owner",
            email="resubmit-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "request_changes", "feedback": "Clarify the target audience."},
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.CHANGES_REQUESTED)

        self.client.force_login(self.founder)
        data = self.application_payload()
        data.pop("logo")
        data.pop("pitch_deck")
        data.pop("images")
        data["startup_name"] = "Founder Portal Startup Updated"
        response = self.client.post(
            reverse("founder_application_edit", args=[application.pk]),
            data,
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PENDING_REVIEW)
        self.assertEqual(application.startup_name, "Founder Portal Startup Updated")
        self.assertFalse(application.admin_feedback)

    def test_founders_cannot_read_or_edit_another_founders_application(self):
        application = StartupApplication.objects.create(
            founder_profile=self.other_profile,
            startup_name="Private Other Startup",
            status=StartupApplication.Status.DRAFT,
        )

        response = self.client.get(
            reverse("founder_application_edit", args=[application.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(reverse("founder_dashboard")), "Private Other Startup")

    def test_application_uploads_are_private_to_founder_and_owner(self):
        application = StartupApplication.objects.create(
            founder_profile=self.profile,
            startup_name="Private Files Venture",
            logo=self.image_upload("private-logo.png"),
        )
        image = StartupApplicationImage.objects.create(
            application=application,
            image=self.image_upload("private-gallery.png"),
        )
        logo_url = reverse(
            "founder_application_file",
            args=[application.pk, "logo"],
        )
        image_url = reverse("founder_application_image", args=[image.pk])
        self.assert_file_response(logo_url, 200)
        self.assert_file_response(image_url, 200)

        self.client.force_login(self.other_founder)
        self.assert_file_response(logo_url, 403)
        self.assert_file_response(image_url, 403)

        self.client.logout()
        self.assert_file_response(logo_url, 302)

        owner = get_user_model().objects.create_superuser(
            username="private-file-owner",
            email="private-file-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        self.assert_file_response(logo_url, 200)
        self.assert_file_response(image_url, 200)

    def test_founder_dashboard_requires_founder_profile_and_rejects_admin_login(self):
        self.client.logout()
        response = self.client.get(reverse("founder_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("founder_login"), response.url)

        owner = get_user_model().objects.create_superuser(
            username="founder-blocked-owner",
            email="founder-blocked@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        response = self.client.get(reverse("founder_dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Founder access only", status_code=403)
        self.assertContains(response, "Sign out and continue", status_code=403)
        self.assertContains(
            response,
            'action="/founder/logout/"',
            status_code=403,
        )

        response = self.client.post(reverse("founder_logout"))
        self.assertRedirects(response, reverse("founder_login"))
        response = self.client.post(
            reverse("founder_login"),
            {"username": self.founder.email, "password": "founder-password"},
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        self.assertEqual(self.client.get(reverse("founder_dashboard")).status_code, 200)

        self.client.logout()
        response = self.client.post(
            reverse("founder_login"),
            {"username": owner.email, "password": "owner-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "does not have founder access")

    def test_founder_profile_can_be_updated(self):
        response = self.client.post(
            reverse("founder_profile_edit"),
            {
                "full_name": "Founder One Updated",
                "email": "founder-updated@example.com",
                "phone": "+1 555 0200",
            },
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        self.profile.refresh_from_db()
        self.founder.refresh_from_db()
        self.assertEqual(self.profile.full_name, "Founder One Updated")
        self.assertEqual(self.profile.email, self.founder.email)
        self.assertEqual(self.founder.email, "founder-updated@example.com")

    def test_owner_can_assign_a_verified_founder_to_an_existing_startup(self):
        owner = get_user_model().objects.create_superuser(
            username="ownership-admin",
            email="ownership-admin@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        startup = Startup.objects.get(public_id="st-1")
        response = self.client.post(
            reverse("owner_startup_edit", args=[startup.public_id]),
            {
                "name": startup.name,
                "tagline": startup.tagline,
                "category": startup.category,
                "founded": startup.founded,
                "founders": startup.founders,
                "market_value": startup.market_value,
                "website": startup.website,
                "video_url": startup.video_url,
                "story": startup.story,
                "owner": self.founder.pk,
            },
        )

        self.assertRedirects(response, reverse("owner_startups"))
        startup.refresh_from_db()
        self.assertEqual(startup.owner, self.founder)


class ExtendedPlatformWorkflowTests(TestCase):
    def setUp(self):
        self.startup = Startup.objects.get(public_id="st-1")

    def test_investor_and_mentor_registration_create_reviewable_accounts(self):
        investor_password = "Investor!Strong_2026"
        response = self.client.post(
            reverse("investor_register"),
            {
                "full_name": "Ari Investor",
                "email": "ari-investor@example.com",
                "phone": "+1 555 0180",
                "organization": "North Fund",
                "password1": investor_password,
                "password2": investor_password,
            },
        )
        self.assertRedirects(response, reverse("investor_login"))
        investor = InvestorProfile.objects.get(email="ari-investor@example.com")
        self.assertEqual(investor.status, InvestorProfile.Status.PENDING_REVIEW)
        response = self.client.post(
            reverse("investor_login"),
            {"username": investor.email, "password": investor_password},
        )
        self.assertRedirects(response, reverse("investor_dashboard"))
        self.assertContains(self.client.get(reverse("investor_dashboard")), "Pending Review")

        self.client.logout()
        mentor_password = "Mentor!Strong_2026"
        response = self.client.post(
            reverse("mentor_register"),
            {
                "full_name": "Mina Mentor",
                "email": "mina-mentor@example.com",
                "phone": "+1 555 0181",
                "organization": "Product Guild",
                "expertise": "Product strategy",
                "experience": 12,
                "password1": mentor_password,
                "password2": mentor_password,
            },
        )
        self.assertRedirects(response, reverse("mentor_login"))
        mentor = MentorProfile.objects.get(email="mina-mentor@example.com")
        self.assertEqual(mentor.status, MentorProfile.Status.PENDING_REVIEW)

        owner = get_user_model().objects.create_superuser(
            username="account-review-owner",
            email="account-review-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        response = self.client.post(
            reverse("owner_people_status", args=["investors", investor.pk]),
            {"status": InvestorProfile.Status.APPROVED},
        )
        self.assertRedirects(response, reverse("owner_investor_registrations"))
        investor.refresh_from_db()
        self.assertEqual(investor.status, InvestorProfile.Status.APPROVED)

    def test_people_roles_cannot_sign_in_to_the_other_role_portal(self):
        user = get_user_model().objects.create_user(
            username="role-isolation",
            email="role-isolation@example.com",
            password="Investor!Strong_2026",
        )
        InvestorProfile.objects.create(
            user=user,
            full_name="Role Isolation",
            email=user.email,
            phone="+1 555 0182",
        )
        response = self.client.post(
            reverse("mentor_login"),
            {"username": user.email, "password": "Investor!Strong_2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "does not have access to this portal")

    def test_signed_in_investor_offers_are_linked_to_their_account_identity(self):
        user = get_user_model().objects.create_user(
            username="linked-investor",
            email="linked-investor@example.com",
            password="Investor!Strong_2026",
        )
        profile = InvestorProfile.objects.create(
            user=user,
            full_name="Linked Investor",
            email=user.email,
            phone="+1 555 0187",
            organization="Linked Fund",
        )
        self.client.force_login(user)
        response = self.client.post(
            reverse("create_investor_offer"),
            data=json.dumps(
                {
                    "startup_id": self.startup.public_id,
                    "investor_name": "Spoofed Name",
                    "email": "spoofed@example.com",
                    "amount": 150_000,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        offer = InvestorOffer.objects.get()
        self.assertEqual(offer.investor_profile, profile)
        self.assertEqual(offer.investor_name, profile.full_name)
        self.assertEqual(offer.email, profile.email)
        self.assertContains(
            self.client.get(reverse("investor_dashboard")),
            self.startup.name,
        )

    def test_startup_views_count_unique_cookie_visitors_per_startup_and_day(self):
        url = reverse("record_startup_view", args=[self.startup.public_id])
        first_response = self.client.post(url, data={})
        self.assertEqual(first_response.status_code, 200)
        visitor_token = self.client.cookies["startup_visitor"].value
        self.client.post(url, data={})
        self.assertEqual(StartupPageView.objects.count(), 1)
        self.assertEqual(StartupPageViewEvent.objects.count(), 2)
        self.assertNotEqual(
            StartupPageView.objects.get().visitor_hash,
            visitor_token,
        )

        second_browser = Client()
        second_browser.cookies["startup_visitor"] = "independent-browser-token"
        second_browser.post(url, data={})
        self.assertEqual(StartupPageView.objects.count(), 2)
        self.assertEqual(StartupPageViewEvent.objects.count(), 3)

    @override_settings(PUBLICATION_TIME_ZONE="Asia/Kolkata")
    def test_publication_deadline_skips_weekend_and_counts_only_work_hours(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from .publication import add_working_hours

        friday_at_four = datetime(
            2026,
            3,
            6,
            16,
            0,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        )
        deadline = add_working_hours(friday_at_four, 2)
        self.assertEqual(
            timezone.localtime(deadline, ZoneInfo("Asia/Kolkata")),
            datetime(2026, 3, 9, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        )

    def test_due_publication_queue_publishes_approved_startups(self):
        user = get_user_model().objects.create_user(
            username="scheduled-founder",
            email="scheduled-founder@example.com",
            password="founder-password",
        )
        profile = FounderProfile.objects.create(
            user=user,
            full_name="Scheduled Founder",
            email=user.email,
            phone="+1 555 0183",
        )
        application = StartupApplication.objects.create(
            founder_profile=profile,
            startup_name="Queued Startup",
            tagline="Queue test",
            category="Technology",
            detailed_description="A queued publication test.",
            funding_requirement=500_000,
            status=StartupApplication.Status.APPROVED,
            approved_at=timezone.now() - timedelta(days=1),
            publication_due_at=timezone.now() - timedelta(minutes=1),
        )

        call_command("process_publication_queue")

        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PUBLISHED)
        self.assertTrue(application.public_startup.is_approved)
        self.assertTrue(application.messages.exists())

    def test_owner_approval_and_private_message_reach_founder_inbox(self):
        user = get_user_model().objects.create_user(
            username="message-founder",
            email="message-founder@example.com",
            password="founder-password",
        )
        profile = FounderProfile.objects.create(
            user=user,
            full_name="Message Founder",
            email=user.email,
            phone="+1 555 0184",
        )
        application = StartupApplication.objects.create(
            founder_profile=profile,
            startup_name="Messaging Startup",
            funding_requirement=500_000,
            status=StartupApplication.Status.PENDING_REVIEW,
        )
        owner = get_user_model().objects.create_superuser(
            username="message-owner",
            email="message-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "approve"},
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PUBLISHED)
        self.assertTrue(application.public_startup.is_approved)
        self.assertIsNone(application.publication_due_at)
        self.assertTrue(
            ApplicationMessage.objects.filter(
                application=application,
                message__contains="now published",
            ).exists()
        )
        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {
                "action": "send_message",
                "owner_message": "Please update your team contact information.",
            },
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )

        self.client.force_login(user)
        response = self.client.get(reverse("founder_messages"))
        self.assertContains(response, "Please update your team contact information.")
        self.assertTrue(
            ApplicationMessage.objects.filter(
                application=application,
                read_at__isnull=False,
            ).exists()
        )

    def test_owner_cannot_publish_startup_without_market_value_or_funding(self):
        user = get_user_model().objects.create_user(
            username="incomplete-founder",
            email="incomplete-founder@example.com",
            password="founder-password",
        )
        profile = FounderProfile.objects.create(
            user=user,
            full_name="Incomplete Founder",
            email=user.email,
            phone="+1 555 0185",
        )
        application = StartupApplication.objects.create(
            founder_profile=profile,
            startup_name="Incomplete Startup",
            status=StartupApplication.Status.PENDING_REVIEW,
        )
        owner = get_user_model().objects.create_superuser(
            username="incomplete-owner",
            email="incomplete-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)

        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "approve"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add a market value or funding requirement")
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PENDING_REVIEW)
        self.assertIsNone(application.public_startup)

    def test_owner_can_schedule_and_manually_publish_an_approved_application(self):
        from .publication import (
            add_working_hours,
            is_working_time,
            publication_localtime,
        )

        user = get_user_model().objects.create_user(
            username="schedule-founder",
            email="schedule-founder@example.com",
            password="founder-password",
        )
        profile = FounderProfile.objects.create(
            user=user,
            full_name="Schedule Founder",
            email=user.email,
            phone="+1 555 0186",
        )
        application = StartupApplication.objects.create(
            founder_profile=profile,
            startup_name="Schedule Workflow Startup",
            tagline="Scheduling test",
            category="Technology",
            detailed_description="Scheduled publication test.",
            funding_requirement=500_000,
            status=StartupApplication.Status.APPROVED,
            approved_at=timezone.now(),
            publication_due_at=add_working_hours(timezone.now(), 24),
        )
        owner = get_user_model().objects.create_superuser(
            username="schedule-owner",
            email="schedule-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        scheduled_at = None
        for hours in (0.25, 0.5, 1, 2, 4, 8):
            candidate = add_working_hours(application.approved_at, hours)
            if candidate <= application.publication_due_at and is_working_time(candidate):
                scheduled_at = candidate
                break
        self.assertIsNotNone(scheduled_at)
        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {
                "action": "schedule_publish",
                "scheduled_publish_at": publication_localtime(scheduled_at).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
            },
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        self.assertEqual(
            application.status,
            StartupApplication.Status.PUBLISHING_SCHEDULED,
        )
        response = self.client.post(
            reverse("owner_application_detail", args=[application.pk]),
            {"action": "publish"},
        )
        self.assertRedirects(
            response,
            reverse("owner_application_detail", args=[application.pk]),
        )
        application.refresh_from_db()
        self.assertEqual(application.status, StartupApplication.Status.PUBLISHED)

    def test_founder_can_reply_only_to_offers_for_owned_startups(self):
        user = get_user_model().objects.create_user(
            username="reply-founder",
            email="reply-founder@example.com",
            password="founder-password",
        )
        FounderProfile.objects.create(
            user=user,
            full_name="Reply Founder",
            email=user.email,
            phone="+1 555 0185",
        )
        self.startup.owner = user
        self.startup.save(update_fields=["owner"])
        offer = InvestorOffer.objects.create(
            startup=self.startup,
            investor_name="Reply Investor",
            email="reply-investor@example.com",
            amount=200_000,
            estimated_equity=Decimal("0.500"),
        )
        other_startup = Startup.objects.get(public_id="st-2")
        other_offer = InvestorOffer.objects.create(
            startup=other_startup,
            investor_name="Private Other Investor",
            email="other-investor@example.com",
            amount=250_000,
            estimated_equity=Decimal("0.600"),
        )
        self.client.force_login(user)
        response = self.client.get(reverse("founder_dashboard"))
        self.assertContains(response, "reply-investor@example.com")
        self.assertNotContains(response, "other-investor@example.com")
        response = self.client.post(
            reverse("founder_offer_response", args=["investor", offer.pk]),
            {"response": "Thank you for reaching out."},
        )
        self.assertRedirects(response, reverse("founder_dashboard"))
        offer.refresh_from_db()
        self.assertEqual(offer.founder_response, "Thank you for reaching out.")
        response = self.client.post(
            reverse("founder_offer_response", args=["investor", other_offer.pk]),
            {"response": "Not my startup."},
        )
        self.assertEqual(response.status_code, 404)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_owner_follow_up_emails_and_saves_reply(self):
        offer = InvestorOffer.objects.create(
            startup=self.startup,
            investor_name="Follow-up investor",
            email="follow-up@example.com",
            amount=100_000,
            estimated_equity=Decimal("0.250"),
        )
        owner = get_user_model().objects.create_superuser(
            username="follow-up-owner",
            email="follow-up-owner@example.com",
            password="owner-password",
        )
        self.client.force_login(owner)
        response = self.client.post(
            reverse("owner_enquiry_follow_up", args=["investor", offer.pk]),
            {
                "status": InvestorOffer.Status.CONTACTED,
                "owner_response": "Thank you; we will follow up this week.",
                "assigned_to": "",
            },
        )

        self.assertRedirects(response, reverse("owner_enquiries"))
        offer.refresh_from_db()
        self.assertEqual(offer.status, InvestorOffer.Status.CONTACTED)
        self.assertEqual(
            offer.owner_response,
            "Thank you; we will follow up this week.",
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("follow-up@example.com", mail.outbox[0].to)
