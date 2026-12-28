from django.urls import path

from . import views

app_name = "baby"

urlpatterns = [
    path("", views.home, name="home"),
    path("breastfeed/", views.breast, name="breast"),
    path("bottle/", views.bottle, name="bottle"),
    path("diaper/", views.diaper, name="diaper"),
    path("sleep/", views.sleep, name="sleep"),
    path("import/", views.import_report, name="import"),
    path("growth/", views.growth_page, name="growth"),
    path("growth/delete/<int:pk>/", views.delete_measurement, name="delete-measurement"),
    path("data/", views.data_page, name="data"),
    path("export/<str:what>.csv", views.export, name="export"),
    path("child/", views.child_page, name="child"),
    path("child/new/", views.child_new, name="child-new"),
    path("child/switch/", views.switch_child, name="switch"),
    path("child/remove/<int:pk>/", views.remove_caregiver, name="remove-caregiver"),
    path("journal/", views.journal, name="journal"),
    path("delete/<uuid:uid>/", views.delete, name="delete"),
]
