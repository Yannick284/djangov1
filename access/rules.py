"""Qui peut voir quoi. Un seul endroit pour toutes les applis."""
from .models import CLOSE_GROUP, DEFAULTS, Level, SectionAccess


def level_of(user) -> int:
    if not user.is_authenticated:
        return Level.PUBLIC
    if user.is_superuser:
        return Level.ADMIN
    if not hasattr(user, "_access_level"):
        close = user.groups.filter(name=CLOSE_GROUP).exists()
        user._access_level = Level.CLOSE if close else Level.MEMBER
    return user._access_level


def can_see_private(user) -> bool:
    """Articles et projets non publics."""
    return level_of(user) >= Level.CLOSE


def required_levels() -> dict:
    return {**DEFAULTS, **dict(SectionAccess.objects.values_list("section", "minimum"))}


def allowed_sections(user) -> dict:
    level = level_of(user)
    return {str(section): level >= minimum for section, minimum in required_levels().items()}
