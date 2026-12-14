from django.urls import path

from accounts.views import (
    LoginView,
    MeView,
    ResetDemoDatabaseView,
    SocioTokenRefreshView,
)

app_name = "accounts"

urlpatterns = [
    path("login/", LoginView.as_view(), name="login"),
    path("refresh/", SocioTokenRefreshView.as_view(), name="refresh"),
    path("me/", MeView.as_view(), name="me"),
    path("reset-demo-db/", ResetDemoDatabaseView.as_view(), name="reset-demo-db"),
]
