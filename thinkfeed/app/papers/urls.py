from django.urls import path, re_path
from . import views

urlpatterns = [
    path("feed/",   views.feed,   name="feed"),
    # ← use re_path to allow slashes in arxiv_id
    re_path(r"^paper/(?P<arxiv_id>.+)/$", views.detail, name="detail"),
    re_path(r"^doc/(?P<doc_id>.+)/$", views.doc_detail, name="doc_detail"),
    path("search/", views.search, name="search"),
    path("api/search/recent/", views.api_search_recent, name="api_search_recent"),
    path("api/search/suggest/", views.api_search_suggest, name="api_search_suggest"),
]