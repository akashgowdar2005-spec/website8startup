from django.urls import path

from . import views

urlpatterns = [
    path("investor/register/", views.InvestorSignupView.as_view(), name="investor_register"),
    path("investor/login/", views.InvestorLoginView.as_view(), name="investor_login"),
    path("investor/logout/", views.investor_logout, name="investor_logout"),
    path("investor/dashboard/", views.investor_dashboard, name="investor_dashboard"),
    path("mentor/register/", views.MentorSignupView.as_view(), name="mentor_register"),
    path("mentor/login/", views.MentorLoginView.as_view(), name="mentor_login"),
    path("mentor/logout/", views.mentor_logout, name="mentor_logout"),
    path("mentor/dashboard/", views.mentor_dashboard, name="mentor_dashboard"),
]
