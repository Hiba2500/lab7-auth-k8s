from django.urls import path

from .views import (
    LoginView,
    LogoutView,
    MeView,
    PublicKeyView,
    RegisterView,
    UsersView,
)

urlpatterns = [
    path("login", LoginView.as_view()),
    path("register", RegisterView.as_view()),
    path("logout", LogoutView.as_view()),
    path("me", MeView.as_view()),
    path("users", UsersView.as_view()),
    path("public-key", PublicKeyView.as_view()),
]
