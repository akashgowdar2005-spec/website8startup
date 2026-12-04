from django.urls import path

from . import views

urlpatterns = [
    path("founder/login/", views.FounderLoginView.as_view(), name="founder_login"),
    path("founder/register/", views.FounderSignupView.as_view(), name="founder_register"),
    path("founder/logout/", views.founder_logout_view, name="founder_logout"),
    path("founder/", views.founder_dashboard, name="founder_dashboard"),
    path("founder/messages/", views.founder_messages, name="founder_messages"),
    path(
        "founder/offers/<str:offer_kind>/<int:offer_id>/reply/",
        views.founder_offer_response,
        name="founder_offer_response",
    ),
    path(
        "founder/applications/add/",
        views.founder_application_form,
        name="founder_application_add",
    ),
    path(
        "founder/applications/<int:application_id>/edit/",
        views.founder_application_form,
        name="founder_application_edit",
    ),
    path(
        "founder/profile/",
        views.founder_profile_edit,
        name="founder_profile_edit",
    ),
    path(
        "founder/applications/<int:application_id>/files/<str:file_type>/",
        views.founder_application_file,
        name="founder_application_file",
    ),
    path(
        "founder/application-images/<int:image_id>/",
        views.founder_application_image,
        name="founder_application_image",
    ),
    path(
        "founder/password-reset/",
        views.FounderPasswordResetView.as_view(),
        name="founder_password_reset",
    ),
    path(
        "founder/password-reset/done/",
        views.FounderPasswordResetDoneView.as_view(),
        name="founder_password_reset_done",
    ),
    path(
        "founder/reset/<uidb64>/<token>/",
        views.FounderPasswordResetConfirmView.as_view(),
        name="founder_password_reset_confirm",
    ),
    path(
        "founder/reset/complete/",
        views.FounderPasswordResetCompleteView.as_view(),
        name="founder_password_reset_complete",
    ),
]
