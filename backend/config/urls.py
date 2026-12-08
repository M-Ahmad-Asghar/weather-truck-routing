from django.urls import path

from routing_app.api import api

urlpatterns = [path("api/", api.urls)]
