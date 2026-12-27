from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Event
from .services import children_for, daily_summary, day_bounds


def _child(request):
    return children_for(request.user).order_by("pk").first()


def _number(value, low, high, default=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if low <= number <= high else default


def _ago(request):
    """Heure de la saisie : maintenant, moins le nombre de minutes choisi."""
    return timezone.now() - timedelta(minutes=_number(request.POST.get("ago"), 0, 1440, 0))


def _save(request, child, **fields):
    Event.objects.create(child=child, created_by=request.user, **fields)
    messages.success(request, "C'est noté.")
    return redirect("baby:home")


@login_required
def home(request):
    child = _child(request)
    if child is None:
        return render(request, "baby/no_child.html")
    events = child.events.all()
    return render(request, "baby/home.html", {
        "child": child,
        "clear_timer": request.session.pop("clear_timer", ""),
        "summary": _readable(daily_summary(child, timezone.localdate())),
        "last_feed": events.filter(kind__in=["breast", "bottle"]).first(),
        "last_diaper": events.filter(kind="diaper").first(),
        "last_sleep": events.filter(kind="sleep").first(),
    })


def _readable(summary):
    hours, rest = divmod(summary["sleep_seconds"], 3600)
    return {
        "sleep": f"{hours} h {rest // 60:02d}",
        "feeds": summary["breast_count"] + summary["bottle_count"],
        "ml": summary["bottle_ml"],
        "diapers": sum(summary["diapers"].values()),
    }


@login_required
def breast(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST":
        left = _number(request.POST.get("left"), 0, 7200, 0)
        right = _number(request.POST.get("right"), 0, 7200, 0)
        side = request.POST.get("first_side")
        if left + right and side in ("L", "R"):
            elapsed = _number(request.POST.get("elapsed"), 0, 86400, left + right)
            end = timezone.now()
            response = _save(request, child, kind="breast", left_seconds=left, right_seconds=right,
                             first_side=side, started_at=end - timedelta(seconds=elapsed), ended_at=end)
            # Lu par la page d'accueil pour vider le chronomètre, une fois la tétée enregistrée.
            request.session["clear_timer"] = f"tetee-{child.pk}"
            return response
        messages.error(request, "Lance le chronomètre avant de terminer.")
    last = child.events.filter(kind="breast").first()
    return render(request, "baby/breast.html", {"child": child, "last": last})


@login_required
def bottle(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST":
        amount = _number(request.POST.get("amount_ml"), 1, 500)
        milk = request.POST.get("milk")
        if amount and milk in Event.Milk.values:
            return _save(request, child, kind="bottle", amount_ml=amount, milk=milk,
                         started_at=_ago(request))
        messages.error(request, "Indique une quantité entre 1 et 500 ml.")
    last = child.events.filter(kind="bottle").first()
    return render(request, "baby/bottle.html", {
        "child": child,
        "amount": last.amount_ml if last else 90,
        "milk": last.milk if last else "formula",
        "milks": Event.Milk.choices,
    })


@login_required
def diaper(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    if request.method == "POST" and request.POST.get("diaper") in Event.Diaper.values:
        return _save(request, child, kind="diaper", diaper=request.POST["diaper"],
                     started_at=_ago(request))
    return render(request, "baby/diaper.html", {"child": child, "choices": Event.Diaper.choices})


@login_required
@require_POST
def sleep(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    # "start" ou "stop" explicite : un double appui ne doit pas rouvrir un dodo.
    action = request.POST.get("action")
    current = child.events.filter(kind="sleep", ended_at__isnull=True).first()
    if action == "stop" and current:
        current.ended_at = max(timezone.now(), current.started_at)
        current.save(update_fields=["ended_at", "updated_at"])
        messages.success(request, "Réveil noté.")
    elif action == "start" and not current:
        try:
            with transaction.atomic():
                Event.objects.create(child=child, kind="sleep", created_by=request.user)
            messages.success(request, "Bonne sieste.")
        except IntegrityError:
            pass
    return redirect("baby:home")


@login_required
def journal(request):
    child = _child(request)
    if child is None:
        return redirect("baby:home")
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("jour", ""))
    except ValueError:
        day = today
    day = min(max(day, child.birth_date - timedelta(days=1)), today)
    start, end = day_bounds(day)
    return render(request, "baby/journal.html", {
        "child": child,
        "day": day,
        "previous": day - timedelta(days=1),
        "next": day + timedelta(days=1) if day < today else None,
        "events": child.events.filter(started_at__gte=start, started_at__lt=end),
        "summary": _readable(daily_summary(child, day)),
    })


@login_required
@require_POST
def delete(request, uid):
    event = get_object_or_404(Event, uid=uid, child__in=children_for(request.user))
    day = timezone.localtime(event.started_at).date()
    event.delete()
    messages.success(request, "Saisie supprimée.")
    return redirect(f"/baby/journal/?jour={day.isoformat()}")
