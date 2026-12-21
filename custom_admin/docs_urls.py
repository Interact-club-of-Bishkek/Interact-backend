from django.urls import path

from .docs import docs_page

urlpatterns = [
    path("", docs_page, name="admin_docs"),
    path("<slug:slug>/", docs_page, name="admin_docs_page"),
]
