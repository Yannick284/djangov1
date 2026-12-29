from django.utils.functional import SimpleLazyObject

from .rules import allowed_sections


def sections(request):
    """{% if can.reels %} dans les gabarits : n'affiche que les liens utilisables."""
    return {"can": SimpleLazyObject(lambda: allowed_sections(request.user))}
