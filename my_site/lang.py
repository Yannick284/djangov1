"""Site vitrine en deux langues. Dans les gabarits : {% t "Texte français" "English text" %}.

Choix de la langue : ?lang=fr|en (mémorisé dans un cookie), sinon le cookie,
sinon la langue du navigateur. Les contenus saisis dans l'admin ne sont pas traduits.
"""
from django import template
from django.utils import translation
from django.utils.cache import patch_vary_headers

LANGS = ("fr", "en")
COOKIE = "site_lang"
# Pages publiques : les dates et messages de Django suivent la langue choisie.
# Les outils (immo, dividendes…) gardent leurs formats.
PUBLIC_PREFIXES = {"", "posts", "projects", "cv", "legal", "read-later"}

register = template.Library()


def pick(request) -> str:
    for value in (request.GET.get("lang"), request.COOKIES.get(COOKIE)):
        if value in LANGS:
            return value
    first = request.META.get("HTTP_ACCEPT_LANGUAGE", "")[:2].lower()
    return "fr" if first in ("", "fr", "*") else "en"


def tr(request, fr: str, en: str) -> str:
    return en if getattr(request, "lang", "fr") == "en" else fr


@register.simple_tag(takes_context=True, name="t")
def translate(context, fr, en):
    return tr(context.get("request"), fr, en)


@register.simple_tag(takes_context=True)
def status_label(context, status):
    labels = {"ongoing": ("En cours", "In progress"), "done": ("Terminé", "Completed"), "paused": ("En pause", "On hold")}
    return tr(context.get("request"), *labels.get(status, (status, status)))


def context(request):
    lang = getattr(request, "lang", "fr")
    params = request.GET.copy()
    params["lang"] = "en" if lang == "fr" else "fr"
    return {"lang": lang, "other_lang": params["lang"], "other_lang_url": "?" + params.urlencode()}


class LanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.lang = pick(request)
        if request.path_info.strip("/").split("/")[0] in PUBLIC_PREFIXES:
            with translation.override(request.lang):
                response = self.get_response(request)
        else:
            response = self.get_response(request)
        chosen = request.GET.get("lang")
        if chosen in LANGS:
            response.set_cookie(COOKIE, chosen, max_age=365 * 24 * 3600, samesite="Lax", secure=request.is_secure())
        patch_vary_headers(response, ["Accept-Language", "Cookie"])
        return response
