from django.urls import path, include
from core.api import api

urlpatterns = [
    path("", api.urls)
]