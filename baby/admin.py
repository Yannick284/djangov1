from django.contrib import admin

from .models import Caregiver, Child, Event, Measurement


class CaregiverInline(admin.TabularInline):
    model = Caregiver
    extra = 1


@admin.register(Child)
class ChildAdmin(admin.ModelAdmin):
    list_display = ("name", "birth_date", "sex")
    inlines = [CaregiverInline]


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("started_at", "child", "kind", "source")
    list_filter = ("kind", "child", "source")
    date_hierarchy = "started_at"


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("measured_on", "child", "weight_kg", "length_cm")
