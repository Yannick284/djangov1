from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group, User

from .models import CLOSE_GROUP, SectionAccess


@admin.register(SectionAccess)
class SectionAccessAdmin(admin.ModelAdmin):
    list_display = ("__str__", "minimum")
    list_editable = ("minimum",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.action(description="Donner l'accès « Proches »", permissions=["change"])
def make_close(modeladmin, request, queryset):
    group, _ = Group.objects.get_or_create(name=CLOSE_GROUP)
    group.user_set.add(*queryset)


@admin.action(description="Retirer l'accès « Proches »", permissions=["change"])
def remove_close(modeladmin, request, queryset):
    group, _ = Group.objects.get_or_create(name=CLOSE_GROUP)
    group.user_set.remove(*queryset)


class AccessUserAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "is_close", "is_superuser", "date_joined")
    actions = [make_close, remove_close]

    @admin.display(boolean=True, description="Proche")
    def is_close(self, user):
        return user.groups.filter(name=CLOSE_GROUP).exists()


admin.site.unregister(User)
admin.site.register(User, AccessUserAdmin)
