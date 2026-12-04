from django.urls import include, path

from enquiries.owner.admin import owner_admin_site
from enquiries import views

urlpatterns = [
    path("admin/", owner_admin_site.urls),
    path("", include("enquiries.founder.urls")),
    path("", include("enquiries.owner.urls")),
    path("", include("enquiries.people.urls")),
    path("api/", include("enquiries.urls")),
    path("", views.home, name="home"),
    path("site/", views.home, name="site"),
]
