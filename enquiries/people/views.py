from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView, redirect_to_login
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.generic import FormView

from ..models import InvestorOffer, InvestorProfile, MentorOffer, MentorProfile
from .forms import PeopleAuthenticationForm, PeopleSignupForm


ROLE_MODELS = {
    "investor": (InvestorProfile, InvestorOffer),
    "mentor": (MentorProfile, MentorOffer),
}


def _role_route(role, action):
    return f"{role}_{action}"


class RoleLoginView(LoginView):
    template_name = "people/login.html"
    authentication_form = PeopleAuthenticationForm
    role = "investor"
    redirect_authenticated_user = False

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if hasattr(request.user, f"{self.role}_profile"):
                return redirect(_role_route(self.role, "dashboard"))
            return HttpResponseForbidden("This account does not have access to this portal.")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if not hasattr(form.get_user(), f"{self.role}_profile"):
            form.add_error(None, "This account does not have access to this portal.")
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["role"] = self.role
        context["register_url"] = reverse(_role_route(self.role, "register"))
        return context

    def get_success_url(self):
        return reverse(_role_route(self.role, "dashboard"))


class InvestorLoginView(RoleLoginView):
    role = "investor"


class MentorLoginView(RoleLoginView):
    role = "mentor"


class RoleSignupView(FormView):
    template_name = "people/register.html"
    form_class = PeopleSignupForm
    role = "investor"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["role"] = self.role
        return kwargs

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if hasattr(request.user, f"{self.role}_profile"):
                return redirect(_role_route(self.role, "dashboard"))
            return HttpResponseForbidden("This account does not have access to this portal.")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            user = form.save_user()
            form.save_profile(user)
        messages.success(
            self.request,
            "Registration received. Sign in to view your account; the owner will review your profile.",
        )
        return redirect(_role_route(self.role, "login"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["role"] = self.role
        context["login_url"] = reverse(_role_route(self.role, "login"))
        return context


class InvestorSignupView(RoleSignupView):
    role = "investor"


class MentorSignupView(RoleSignupView):
    role = "mentor"


investor_logout = LogoutView.as_view(next_page="investor_login")
mentor_logout = LogoutView.as_view(next_page="mentor_login")


def role_required(role):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            login_url = reverse(_role_route(role, "login"))
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), login_url)
            if not hasattr(request.user, f"{role}_profile"):
                return HttpResponseForbidden("This account does not have access to this portal.")
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


@role_required("investor")
def investor_dashboard(request):
    profile, offer_model = ROLE_MODELS["investor"]
    profile = profile.objects.get(user=request.user)
    offers = offer_model.objects.filter(investor_profile=profile).select_related("startup")
    return render(
        request,
        "people/dashboard.html",
        {"role": "investor", "profile": profile, "offers": offers},
    )


@role_required("mentor")
def mentor_dashboard(request):
    profile, offer_model = ROLE_MODELS["mentor"]
    profile = profile.objects.get(user=request.user)
    offers = offer_model.objects.filter(mentor_profile=profile).select_related("startup")
    return render(
        request,
        "people/dashboard.html",
        {"role": "mentor", "profile": profile, "offers": offers},
    )
