"""URLs para el módulo ranking."""

from django.urls import path

from ranking.views import RankingFiltrosView, RankingListView

app_name = "ranking"

urlpatterns = [
    path("", RankingListView.as_view(), name="ranking-list"),
    path("filtros/", RankingFiltrosView.as_view(), name="ranking-filtros"),
]
