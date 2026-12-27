from django.urls import path

from . import views

app_name = "baby"

urlpatterns = [
    path("", views.home, name="home"),
    path("tetee/", views.breast, name="breast"),
    path("biberon/", views.bottle, name="bottle"),
    path("couche/", views.diaper, name="diaper"),
    path("dodo/", views.sleep, name="sleep"),
    path("journal/", views.journal, name="journal"),
    path("supprimer/<uuid:uid>/", views.delete, name="delete"),
]
