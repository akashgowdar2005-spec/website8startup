from django.urls import path

from . import views

urlpatterns = [
    path("owner/login/", views.OwnerLoginView.as_view(), name="owner_login"),
    path("owner/logout/", views.owner_logout_view, name="owner_logout"),
    path("owner/", views.owner_dashboard, name="owner_dashboard"),
    path("owner/startups/", views.owner_startups, name="owner_startups"),
    path(
        "owner/startups/add/",
        views.owner_startup_form,
        name="owner_startup_add",
    ),
    path(
        "owner/startups/<slug:public_id>/edit/",
        views.owner_startup_form,
        name="owner_startup_edit",
    ),
    path(
        "owner/startups/<slug:public_id>/delete/",
        views.owner_startup_delete,
        name="owner_startup_delete",
    ),
    path(
        "owner/startups/<slug:public_id>/approval/",
        views.owner_startup_approval,
        name="owner_startup_approval",
    ),
    path("owner/investors/", views.owner_investors, name="owner_investors"),
    path("owner/mentors/", views.owner_mentors, name="owner_mentors"),
    path(
        "owner/investor-registrations/",
        views.owner_people_registrations,
        {"role": "investors"},
        name="owner_investor_registrations",
    ),
    path(
        "owner/mentor-registrations/",
        views.owner_people_registrations,
        {"role": "mentors"},
        name="owner_mentor_registrations",
    ),
    path(
        "owner/people/<str:role>/<int:profile_id>/status/",
        views.owner_people_status,
        name="owner_people_status",
    ),
    path("owner/enquiries/", views.owner_enquiries, name="owner_enquiries"),
    path(
        "owner/applications/",
        views.owner_applications,
        {"status": "all"},
        name="owner_applications",
    ),
    path(
        "owner/applications/<str:status>/",
        views.owner_applications,
        name="owner_applications_status",
    ),
    path(
        "owner/applications/<int:application_id>/review/",
        views.owner_application_detail,
        name="owner_application_detail",
    ),
    path(
        "owner/applications/<int:application_id>/delete/",
        views.owner_application_delete,
        name="owner_application_delete",
    ),
    path(
        "owner/enquiries/<int:enquiry_id>/status/",
        views.owner_enquiry_status,
        name="owner_enquiry_status",
    ),
    path(
        "owner/enquiries/<str:record_type>/<int:record_id>/follow-up/",
        views.owner_enquiry_follow_up,
        name="owner_enquiry_follow_up",
    ),
]
