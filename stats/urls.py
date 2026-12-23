from django.urls import path

from .views import MyYearView, OverviewView, VolunteerCardView

urlpatterns = [
    path("api/stats/overview/", OverviewView.as_view(), name="stats-overview"),
    path("api/stats/volunteers/<int:pk>/", VolunteerCardView.as_view(), name="stats-volunteer"),
    path("api/stats/my-year/", MyYearView.as_view(), name="stats-my-year"),
]
