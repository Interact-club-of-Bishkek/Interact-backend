from django.urls import path

from .views import LeavingFormDecisionView, LeavingFormListView, MyLeavingFormView

urlpatterns = [
    path("api/leaving/", MyLeavingFormView.as_view(), name="leaving-mine"),
    path("api/leaving/all/", LeavingFormListView.as_view(), name="leaving-all"),
    path("api/leaving/<int:pk>/decision/", LeavingFormDecisionView.as_view(), name="leaving-decision"),
]
