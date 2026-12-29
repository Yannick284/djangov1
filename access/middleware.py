from django.contrib.auth.views import redirect_to_login
from django.http import Http404

from .models import Section
from .rules import level_of, required_levels


class SectionAccessMiddleware:
    """Bloque toutes les pages d'une rubrique (y compris API et exports) selon son niveau."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        section = request.path_info.strip("/").split("/")[0]
        if section not in Section.values:
            return None
        if level_of(request.user) >= required_levels()[section]:
            return None
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        raise Http404
