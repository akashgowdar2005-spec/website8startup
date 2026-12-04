from django.urls import path

from . import views

urlpatterns = [
    path("startups/", views.startups, name="startups"),
    path(
        "startups/<slug:public_id>/logo/",
        views.public_startup_logo,
        name="public_startup_logo",
    ),
    path(
        "startup-images/<int:image_id>/",
        views.public_startup_image,
        name="public_startup_image",
    ),
    path(
        "startups/<slug:public_id>/view/",
        views.record_startup_view,
        name="record_startup_view",
    ),
    path(
        "startups/<slug:public_id>/video/",
        views.update_startup_video,
        name="update_startup_video",
    ),
    path("investor-offers/", views.create_investor_offer, name="create_investor_offer"),
    path("mentor-offers/", views.create_mentor_offer, name="create_mentor_offer"),
    path("enquiries/", views.create_enquiry, name="create_enquiry"),
]
