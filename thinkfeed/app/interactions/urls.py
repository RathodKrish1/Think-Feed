from django.urls import path, re_path
from . import views

urlpatterns = [
    re_path(r"^interact/(?P<arxiv_id>.+)/$", views.interact, name="interact"),
    re_path(r"^doc-interact/(?P<doc_id>.+)/$", views.doc_interact, name="doc_interact"),
    path("saved/",  views.saved_papers, name="saved"),
    path("liked/",  views.liked_papers, name="liked"),
    path("report/", views.report_item, name="report_item"),
    path("review/", views.review_item, name="review_item"),
]